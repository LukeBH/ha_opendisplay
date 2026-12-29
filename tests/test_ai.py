"""AI images (through Home Assistant's AI Task integration) and photo adjustments."""

from __future__ import annotations

from datetime import timedelta
import io
from pathlib import Path
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from PIL import Image
import pytest

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util

from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.opendisplay_gallery.ai import compose_instructions, image_entities, plain_title
from custom_components.opendisplay_gallery.media import apply_adjustments, has_adjustments

from .conftest import DOMAIN, media_id
from .test_dashboard import _state, _ws

AI_FOLDER = "opendisplay_gallery/ai"


@pytest.fixture
def ai_calls(hass: HomeAssistant, media_dir: Path) -> list[ServiceCall]:
    """Fake an AI Task entity that generates images."""
    calls: list[ServiceCall] = []
    hass.states.async_set(
        "ai_task.gemini", "unknown", {"friendly_name": "Gemini", "supported_features": 7}
    )
    hass.states.async_set(
        "ai_task.chat_only", "unknown", {"friendly_name": "Chat only", "supported_features": 3}
    )
    hass.data["fail_ai"] = False

    async def _generate(call: ServiceCall) -> dict[str, Any]:
        if hass.data["fail_ai"]:
            raise HomeAssistantError("Quota exceeded")
        calls.append(call)
        folder = media_dir / "ai_task" / "image"
        folder.mkdir(parents=True, exist_ok=True)
        name = f"gen{len(calls)}.png"
        shade = 40 * len(calls) % 255
        Image.new("RGB", (1024, 640), (shade, 100, 200)).save(folder / name)
        return {
            "conversation_id": "abc",
            "mime_type": "image/png",
            "media_source_id": f"media-source://media_source/local/ai_task/image/{name}",
            "revised_prompt": "revised: " + call.data["instructions"][:20],
        }

    hass.services.async_register(
        "ai_task", "generate_image", _generate, supports_response=SupportsResponse.ONLY
    )
    return calls


# ---------------------------------------------------------------- helpers


def test_compose_instructions() -> None:
    """The AI is told the frame's shape and the screen's colours."""
    text = compose_instructions("A lighthouse", width=800, height=480, color_scheme="BWGBRY")
    assert text.startswith("A lighthouse")
    assert "Landscape image, aspect ratio 800:480" in text
    assert "black, white, green, blue, red and yellow" in text
    plain = compose_instructions("A lighthouse", width=480, height=800, epaper=False)
    assert "Portrait" in plain and "e-paper" not in plain
    restyle = compose_instructions("As an Edwardian Christmas card", restyle=True)
    assert "attached photo" in restyle


def test_plain_title() -> None:
    """Template code isn't shown in titles."""
    assert plain_title("A {{ now().strftime('%B') }} garden,\n {% if x %}sunny{% endif %}") == "A … garden, …sunny…"


async def test_image_entities(hass: HomeAssistant, ai_calls) -> None:
    """Only AI Task entities that can generate images are offered."""
    assert [e["entity_id"] for e in image_entities(hass)] == ["ai_task.gemini"]
    assert image_entities(hass)[0]["attachments"] is True


def test_adjustments() -> None:
    """Adjustments brighten, saturate and stretch a dull photo; defaults change nothing."""
    dull = Image.new("RGB", (40, 40), (120, 110, 100))
    dull.paste((140, 120, 100), (0, 0, 20, 40))
    assert not has_adjustments({"brightness": 1.0, "auto_levels": False})
    assert apply_adjustments(dull, {}) is dull
    vivid = apply_adjustments(dull, {"auto_levels": True, "saturation": 1.6})
    left, right = vivid.getpixel((5, 5)), vivid.getpixel((30, 5))
    assert max(left) - min(left) > 40  # stronger colour
    assert sum(left) != sum(right)
    assert apply_adjustments(dull, {"brightness": 1.5}).getpixel((30, 5))[0] > 140


# ------------------------------------------------------------- generation


async def test_generate_image_to_playlist(
    hass: HomeAssistant,
    gallery,
    screen: dr.DeviceEntry,
    ai_calls,
    upload_calls,
    media_dir: Path,
    hass_ws_client,
) -> None:
    """One image is generated, saved in the AI folder, added to a playlist and shown."""
    _, call = await _ws(hass_ws_client, hass)
    state = await _state(hass_ws_client, hass)
    assert state["ai"]["entities"][0]["entity_id"] == "ai_task.gemini"
    playlist = await call("playlist/create", name="Art")
    result = await call(
        "ai/generate",
        prompt="A fox in the snow",
        device_id=screen.id,
        playlist_id=playlist["id"],
        show=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    (generated,) = ai_calls
    assert generated.data["entity_id"] == "ai_task.gemini"  # the only image AI
    assert generated.data["instructions"].startswith("A fox in the snow")
    assert "800:480" in generated.data["instructions"]
    assert result["media_content_id"] == (
        f"media-source://media_source/local/{AI_FOLDER}/A_fox_in_the_snow.png"
    )
    assert (media_dir / AI_FOLDER / "A_fox_in_the_snow.png").exists()
    assert result["revised_prompt"].startswith("revised:")
    assert len(upload_calls) == 1
    assert upload_calls[0].data["image"]["media_content_id"] == result["media_content_id"]
    state = await _state(hass_ws_client, hass)
    art = next(p for p in state["playlists"] if p["id"] == playlist["id"])
    assert art["items"][0]["title"] == "A fox in the snow"
    assert state["screens"][0]["current"]["item_id"] == result["item_id"]


async def test_generate_without_ai(
    hass: HomeAssistant, gallery, screen: dr.DeviceEntry, hass_ws_client
) -> None:
    """With no image AI set up, the person is told what to add."""
    client, _ = await _ws(hass_ws_client, hass)
    await client.send_json({"id": 50, "type": f"{DOMAIN}/ai/generate", "prompt": "A fox"})
    msg = await client.receive_json()
    assert not msg["success"]
    assert "No AI that can generate images" in msg["error"]["message"]


async def test_restyle_photo(
    hass: HomeAssistant,
    gallery,
    screen: dr.DeviceEntry,
    ai_calls,
    media_dir: Path,
) -> None:
    """A photo is sent to the AI (as a local, scaled copy) to be restyled."""
    response = await hass.services.async_call(
        DOMAIN,
        "generate_image",
        {
            "prompt": "As an Edwardian Christmas card",
            "restyle_image": {"media_content_id": media_id("red"), "media_content_type": "image/jpeg"},
            "device_id": screen.id,
            "title": "Edwardian Christmas",
        },
        blocking=True,
        return_response=True,
    )
    (generated,) = ai_calls
    (attachment,) = generated.data["attachments"]
    assert attachment["media_content_id"].endswith("/opendisplay_gallery/.ai/restyle_source.jpg")
    assert "attached photo" in generated.data["instructions"]
    assert response["title"] == "Edwardian Christmas"
    assert (media_dir / AI_FOLDER / "Edwardian_Christmas.png").exists()


async def test_ai_prompt_playlist(
    hass: HomeAssistant,
    gallery,
    screen: dr.DeviceEntry,
    ai_calls,
    upload_calls,
    media_dir: Path,
    hass_ws_client,
    hass_client,
    freezer: FrozenDateTimeFactory,
) -> None:
    """An AI prompt item makes a fresh image every time it comes up."""
    hass.states.async_set("weather.home", "snowy")
    _, call = await _ws(hass_ws_client, hass)
    playlist = await call("playlist/create", name="AI art", interval=30)
    item = await call(
        "ai/add_prompt",
        playlist_id=playlist["id"],
        prompt="A village, the weather is {{ states('weather.home') }}",
        title="Village",
        entity_id="ai_task.gemini",
    )
    assert item["media_content_id"].startswith(f"{DOMAIN}://ai/")
    assert item["media_content_type"] == "ai"

    # Before any image exists there's nothing to preview.
    client = await hass_client()
    resp = await client.get(f"/api/{DOMAIN}/thumbnail", params={"media_content_id": item["media_content_id"]})
    assert resp.status == 404

    await call("screen/set_playlist", device_id=screen.id, playlist_id=playlist["id"])
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(ai_calls) == 1
    assert "the weather is snowy" in ai_calls[0].data["instructions"]
    sent = upload_calls[0].data["image"]["media_content_id"]
    assert sent.endswith(f"/opendisplay_gallery/.ai/{item['media_content_id'].rsplit('/', 1)[-1]}.png")
    state = await _state(hass_ws_client, hass)
    assert state["screens"][0]["current"]["rendered_media_content_id"] == sent
    assert state["screens"][0]["current"]["prompt"].startswith("A village")

    # The latest image can be previewed now.
    resp = await client.get(f"/api/{DOMAIN}/thumbnail", params={"media_content_id": item["media_content_id"]})
    assert resp.status == 200

    # On the timer a new image is generated, even with only one item.
    freezer.tick(timedelta(minutes=31))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(ai_calls) == 2
    assert len(upload_calls) == 2

    # Keep the latest one as a normal image.
    kept = await call("ai/keep", media_content_id=item["media_content_id"], playlist_id=playlist["id"])
    assert kept["title"] == "Village"
    assert (media_dir / AI_FOLDER / "Village.png").exists()

    # Change the prompt.
    updated = await call(
        "playlist/update_item", playlist_id=playlist["id"], item_id=item["id"], prompt="A harbour"
    )
    assert updated["prompt"] == "A harbour"


async def test_ai_failure_reported(
    hass: HomeAssistant,
    gallery,
    screen: dr.DeviceEntry,
    ai_calls,
    upload_calls,
    hass_ws_client,
) -> None:
    """When the AI fails, the screen shows the error and nothing is sent."""
    hass.data["fail_ai"] = True
    await hass.services.async_call(
        DOMAIN, "add_ai_prompt", {"playlist": "My images", "prompt": "A robot"}, blocking=True
    )
    _, call = await _ws(hass_ws_client, hass)
    state = await _state(hass_ws_client, hass)
    playlist = next(p for p in state["playlists"] if p["name"] == "My images")
    await call("screen/show", device_id=screen.id, playlist_id=playlist["id"], item_id=playlist["items"][-1]["id"])
    await hass.async_block_till_done(wait_background_tasks=True)
    state = await _state(hass_ws_client, hass)
    assert state["screens"][0]["status"] == "error"
    assert "Quota exceeded" in state["screens"][0]["error"]
    assert not upload_calls


# ------------------------------------------------------------ adjustments


async def test_adjusted_photo_is_sent(
    hass: HomeAssistant,
    gallery,
    screen: dr.DeviceEntry,
    upload_calls,
    media_dir: Path,
    hass_ws_client,
    hass_client,
) -> None:
    """A photo with adjustments is sent as an adjusted copy; previews follow the adjustments."""
    _, call = await _ws(hass_ws_client, hass)
    settings = await call("image/update", media_content_id=media_id("green"), preset="epaper")
    assert settings["auto_levels"] is True
    assert settings["saturation"] == 1.4
    await hass.services.async_call(
        DOMAIN,
        "show_image",
        {"device_id": screen.id, "image": {"media_content_id": media_id("green")}},
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    sent = upload_calls[0].data["image"]
    assert sent["media_content_id"].endswith(f"/opendisplay_gallery/.screens/{screen.id}.png")
    assert (media_dir / "opendisplay_gallery" / ".screens" / f"{screen.id}.png").exists()
    state = await _state(hass_ws_client, hass)
    assert state["screens"][0]["current"]["applied"]["adjust"]["saturation"] == 1.4

    client = await hass_client()
    base = {"device_id": screen.id, "media_content_id": media_id("green"), "dither_mode": "none"}
    plain = await client.get(f"/api/{DOMAIN}/preview", params={**base, "adjust": "0,1,1,1,1"})
    tuned = await client.get(f"/api/{DOMAIN}/preview", params={**base, "adjust": "0,1.6,1,1,1"})
    assert plain.status == tuned.status == 200
    assert await plain.read() != await tuned.read()
    bad = await client.get(f"/api/{DOMAIN}/preview", params={**base, "adjust": "1,2"})
    assert bad.status == 400

    # Resetting goes back to sending the original.
    await hass.services.async_call(
        DOMAIN, "adjust_image", {"image": {"media_content_id": media_id("green")}, "preset": "none"}, blocking=True
    )
    await call("screen/refresh", device_id=screen.id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert upload_calls[-1].data["image"]["media_content_id"] == media_id("green")
    state = await _state(hass_ws_client, hass)
    assert media_id("green") not in state["images"]
