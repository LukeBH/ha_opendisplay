"""AI image generation through Home Assistant's AI Task integration.

Any AI a person has set up in Home Assistant that can generate images (Google
Gemini, OpenAI, …) shows up as an ``ai_task`` entity with the *generate image*
feature. We call the ``ai_task.generate_image`` action with it, so nothing here
is tied to one provider.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from homeassistant.components.media_source import async_resolve_media
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, TemplateError
from homeassistant.helpers.template import Template

from .const import AI_PREFIX

_LOGGER = logging.getLogger(__name__)

AI_TASK_DOMAIN = "ai_task"
FEATURE_SUPPORT_ATTACHMENTS = 2
FEATURE_GENERATE_IMAGE = 4

# How a screen's colours are described to the AI.
SCHEME_WORDS: dict[str, str] = {
    "MONO": "black and white only",
    "BWR": "black, white and red only",
    "BWY": "black, white and yellow only",
    "BWRY": "black, white, red and yellow only",
    "BWGBRY": "six inks only: black, white, green, blue, red and yellow",
    "GRAYSCALE_4": "four shades of grey",
    "GRAYSCALE_16": "sixteen shades of grey",
    "SEVEN_COLOR": "seven inks only: black, white, green, blue, red, yellow and orange",
}


def is_ai(media_content_id: str | None) -> bool:
    """Return True for a playlist item that generates a fresh AI image."""
    return bool(media_content_id) and media_content_id.startswith(AI_PREFIX)


@callback
def image_entities(hass: HomeAssistant) -> list[dict[str, Any]]:
    """AI Task entities that can generate images, the preferred one first."""
    preferred = preferred_entity(hass)
    found = []
    for state in hass.states.async_all(AI_TASK_DOMAIN):
        features = int(state.attributes.get("supported_features") or 0)
        if not features & FEATURE_GENERATE_IMAGE:
            continue
        found.append(
            {
                "entity_id": state.entity_id,
                "name": state.attributes.get("friendly_name") or state.entity_id,
                "attachments": bool(features & FEATURE_SUPPORT_ATTACHMENTS),
            }
        )
    found.sort(key=lambda e: (e["entity_id"] != preferred, e["name"].casefold()))
    return found


@callback
def preferred_entity(hass: HomeAssistant) -> str | None:
    """The image entity chosen in Settings → AI Task, if any."""
    prefs = hass.data.get("ai_task_preferences")
    return getattr(prefs, "gen_image_entity_id", None)


@callback
def default_entity(hass: HomeAssistant) -> str | None:
    """The entity to use when none is chosen."""
    entities = image_entities(hass)
    return entities[0]["entity_id"] if entities else None


def orientation_words(width: int | None, height: int | None) -> str:
    """Describe the frame's shape for the prompt."""
    if not width or not height:
        return ""
    if abs(width - height) / max(width, height) < 0.08:
        return "Square image."
    shape = "Landscape" if width > height else "Portrait"
    return f"{shape} image, aspect ratio {width}:{height}, filling the whole frame."


def compose_instructions(
    prompt: str,
    *,
    width: int | None = None,
    height: int | None = None,
    color_scheme: str | None = None,
    epaper: bool = True,
    restyle: bool = False,
) -> str:
    """Add what the AI should know about the screen to a person's prompt."""
    parts = [prompt.strip()]
    if restyle:
        parts.append("Base the new image on the attached photo, keeping its people, composition and key details recognisable.")
    if shape := orientation_words(width, height):
        parts.append(shape)
    if epaper:
        inks = SCHEME_WORDS.get(color_scheme or "")
        parts.append(
            "It will be shown on a colour e-paper display"
            + (f" that can show {inks}" if inks else "")
            + ": use bold, saturated colours, strong contrast, clear outlines and large simple shapes."
            " Avoid fine texture, subtle gradients, pastel tones and small text."
        )
    return " ".join(p for p in parts if p)


def plain_title(prompt: str) -> str:
    """A prompt without its template code, for showing as a title."""
    text = re.sub(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", "…", prompt, flags=re.S)
    return re.sub(r"\s+", " ", text).strip() or "AI image"


def render_prompt(hass: HomeAssistant, prompt: str) -> str:
    """Render a prompt as a template, so it can use states, dates, the weather…"""
    if "{" not in prompt:
        return prompt
    try:
        return str(Template(prompt, hass).async_render(parse_result=False))
    except TemplateError as err:
        raise HomeAssistantError(f"The prompt's template has an error: {err}") from err


async def async_generate(
    hass: HomeAssistant,
    *,
    entity_id: str | None,
    instructions: str,
    task_name: str,
    attachment: dict[str, str] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Generate an image; return its bytes and AI Task's response.

    AI Task keeps a copy in its own media folder. We take the image and remove
    that copy, so regenerating playlists don't fill the disk.
    """
    entity_id = entity_id or default_entity(hass)
    if not entity_id:
        raise HomeAssistantError(
            "No AI that can generate images is set up. Add one (for example Google Gemini or OpenAI) "
            "under Settings → Devices & services, then check Settings → AI Task"
        )
    data: dict[str, Any] = {
        "task_name": task_name[:60] or "OpenDisplay image",
        "instructions": instructions,
        "entity_id": entity_id,
    }
    if attachment:
        data["attachments"] = [attachment]
    _LOGGER.debug("Generating image with %s: %s", entity_id, instructions)
    try:
        response = await hass.services.async_call(
            AI_TASK_DOMAIN, "generate_image", data, blocking=True, return_response=True
        )
    except HomeAssistantError:
        raise
    except Exception as err:  # noqa: BLE001 - providers raise all sorts
        raise HomeAssistantError(f"Image generation failed: {err}") from err
    media_id = (response or {}).get("media_source_id")
    if not media_id:
        raise HomeAssistantError("The AI did not return an image")
    media = await async_resolve_media(hass, media_id, None)
    path = getattr(media, "path", None)
    if path is None:
        raise HomeAssistantError("Could not read the generated image")
    image = await hass.async_add_executor_job(_read_and_remove, Path(path), media_id)
    return image, dict(response)


def _read_and_remove(path: Path, media_id: str) -> bytes:
    data = path.read_bytes()
    if media_id.startswith(f"media-source://{AI_TASK_DOMAIN}/"):
        try:
            path.unlink()
        except OSError:
            _LOGGER.debug("Could not remove %s", path)
    return data
