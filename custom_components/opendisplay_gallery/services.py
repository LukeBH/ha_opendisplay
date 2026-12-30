"""Actions (services) for automations and scripts."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from . import photo
from .compat import vol
from .const import (
    ATTR_ENABLED,
    ATTR_FIT,
    ATTR_IMAGE,
    ATTR_NAME,
    ATTR_PAUSE,
    ATTR_PLAYLIST,
    ATTR_ROTATION,
    ATTR_SHOW_NOW,
    ATTR_TITLE,
    DASHBOARD_CONTENT_TYPE,
    DOMAIN,
    FIT_MODES,
    ROTATIONS,
)
from .manager import GalleryManager
from .renderer import dashboard_media_id, normalize_path

ATTR_PATH = "path"

ATTR_DEVICE_ID = "device_id"

DEVICES = vol.All(cv.ensure_list, [cv.string])
IMAGE = vol.Schema(
    {
        vol.Required("media_content_id"): cv.string,
        vol.Optional("media_content_type"): cv.string,
    },
    extra=vol.ALLOW_EXTRA,
)

SCHEMA_DEVICES = vol.Schema({vol.Required(ATTR_DEVICE_ID): DEVICES})
SCHEMA_SET_PLAYLIST = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): DEVICES,
        vol.Required(ATTR_PLAYLIST): cv.string,
        vol.Optional(ATTR_SHOW_NOW, default=True): cv.boolean,
    }
)
SCHEMA_AUTO_ADVANCE = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): DEVICES,
        vol.Required(ATTR_ENABLED): cv.boolean,
    }
)
SCHEMA_SHOW_IMAGE = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): DEVICES,
        vol.Required(ATTR_IMAGE): IMAGE,
        vol.Optional(ATTR_FIT): vol.In(FIT_MODES),
        vol.Optional(ATTR_ROTATION): vol.All(vol.Coerce(int), vol.In(ROTATIONS)),
        vol.Optional(ATTR_PAUSE, default=False): cv.boolean,
    }
)
SCHEMA_ADD_IMAGE = vol.Schema(
    {
        vol.Required(ATTR_PLAYLIST): cv.string,
        vol.Required(ATTR_IMAGE): IMAGE,
        vol.Optional(ATTR_TITLE): cv.string,
    }
)
SCHEMA_ADD_DASHBOARD = vol.Schema(
    {
        vol.Required(ATTR_PLAYLIST): cv.string,
        vol.Required(ATTR_PATH): cv.string,
        vol.Optional(ATTR_TITLE): cv.string,
    }
)
SCHEMA_SHOW_DASHBOARD = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): DEVICES,
        vol.Required(ATTR_PATH): cv.string,
        vol.Optional(ATTR_PAUSE, default=False): cv.boolean,
    }
)
ATTR_PROMPT = "prompt"
ATTR_AI_ENTITY = "ai_entity_id"
ATTR_EPAPER = "optimise_for_epaper"
ATTR_RESET = "reset"
ATTR_CROP_X = "crop_x"
ATTR_CROP_Y = "crop_y"

SCHEMA_GENERATE = vol.Schema(
    {
        vol.Required(ATTR_PROMPT): cv.string,
        vol.Optional(ATTR_AI_ENTITY): cv.entity_id,
        vol.Optional(ATTR_DEVICE_ID): cv.string,
        vol.Optional("restyle_image"): IMAGE,
        vol.Optional(ATTR_PLAYLIST): cv.string,
        vol.Optional(ATTR_SHOW_NOW, default=False): cv.boolean,
        vol.Optional(ATTR_EPAPER, default=True): cv.boolean,
        vol.Optional(ATTR_TITLE): cv.string,
    }
)
SCHEMA_ADD_AI_PROMPT = vol.Schema(
    {
        vol.Required(ATTR_PLAYLIST): cv.string,
        vol.Required(ATTR_PROMPT): cv.string,
        vol.Optional(ATTR_TITLE): cv.string,
        vol.Optional(ATTR_AI_ENTITY): cv.entity_id,
        vol.Optional(ATTR_EPAPER, default=True): cv.boolean,
    }
)
SCHEMA_OPTIMISE = vol.Schema(
    {
        vol.Required(ATTR_IMAGE): IMAGE,
        vol.Optional(ATTR_ENABLED, default=True): cv.boolean,
        vol.Optional(ATTR_RESET, default=False): cv.boolean,
        **{
            vol.Optional(name): (
                vol.All(cv.boolean, vol.Coerce(float))
                if name in photo.SWITCHES
                else vol.All(vol.Coerce(float), vol.Range(min=low, max=high))
            )
            for name, (_, low, high) in photo.PARAMS.items()
        },
        vol.Optional(ATTR_CROP_X): vol.All(vol.Coerce(float), vol.Range(min=0, max=1)),
        vol.Optional(ATTR_CROP_Y): vol.All(vol.Coerce(float), vol.Range(min=0, max=1)),
    }
)
SCHEMA_OPTIMISE_PLAYLIST = vol.Schema(
    {
        vol.Required(ATTR_PLAYLIST): cv.string,
        vol.Optional(ATTR_ENABLED, default=True): cv.boolean,
        vol.Optional(ATTR_RESET, default=False): cv.boolean,
    }
)
SCHEMA_CREATE_PLAYLIST = vol.Schema(
    {
        vol.Required(ATTR_NAME): cv.string,
        vol.Optional("interval", default=60): vol.All(vol.Coerce(int), vol.Range(min=0)),
        vol.Optional("shuffle", default=False): cv.boolean,
    }
)


def _manager(hass: HomeAssistant) -> GalleryManager:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError("OpenDisplay Gallery is not set up")
    return entries[0].runtime_data


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration's actions."""

    async def set_playlist(call: ServiceCall) -> None:
        manager = _manager(hass)
        playlist = manager.require_playlist(call.data[ATTR_PLAYLIST])
        for device_id in call.data[ATTR_DEVICE_ID]:
            await manager.async_set_playlist(device_id, playlist["id"], call.data[ATTR_SHOW_NOW])

    async def next_image(call: ServiceCall) -> None:
        manager = _manager(hass)
        for device_id in call.data[ATTR_DEVICE_ID]:
            await manager.async_step(device_id, 1)

    async def previous_image(call: ServiceCall) -> None:
        manager = _manager(hass)
        for device_id in call.data[ATTR_DEVICE_ID]:
            await manager.async_step(device_id, -1)

    async def refresh(call: ServiceCall) -> None:
        manager = _manager(hass)
        for device_id in call.data[ATTR_DEVICE_ID]:
            await manager.async_refresh(device_id)

    async def set_auto_advance(call: ServiceCall) -> None:
        manager = _manager(hass)
        for device_id in call.data[ATTR_DEVICE_ID]:
            await manager.async_set_auto_advance(device_id, call.data[ATTR_ENABLED])

    async def show_image(call: ServiceCall) -> None:
        manager = _manager(hass)
        image: dict[str, Any] = call.data[ATTR_IMAGE]
        for device_id in call.data[ATTR_DEVICE_ID]:
            await manager.async_show_media(
                device_id,
                image["media_content_id"],
                image.get("media_content_type"),
                fit=call.data.get(ATTR_FIT),
                rotation=call.data.get(ATTR_ROTATION),
                pause=call.data[ATTR_PAUSE],
            )

    async def add_image(call: ServiceCall) -> None:
        manager = _manager(hass)
        playlist = manager.require_playlist(call.data[ATTR_PLAYLIST])
        image = call.data[ATTR_IMAGE]
        manager.store.add_items(
            playlist["id"],
            [
                {
                    "media_content_id": image["media_content_id"],
                    "media_content_type": image.get("media_content_type"),
                    "title": call.data.get(ATTR_TITLE),
                }
            ],
        )
        manager.playlists_changed(playlist["id"])

    async def add_dashboard_page(call: ServiceCall) -> None:
        manager = _manager(hass)
        playlist = manager.require_playlist(call.data[ATTR_PLAYLIST])
        path = normalize_path(call.data[ATTR_PATH])
        if not path:
            raise ServiceValidationError("Enter a dashboard page, for example lovelace/0")
        manager.store.add_items(
            playlist["id"],
            [
                {
                    "media_content_id": dashboard_media_id(path),
                    "media_content_type": DASHBOARD_CONTENT_TYPE,
                    "title": call.data.get(ATTR_TITLE) or path,
                }
            ],
        )
        manager.playlists_changed(playlist["id"])

    async def show_dashboard_page(call: ServiceCall) -> None:
        manager = _manager(hass)
        path = normalize_path(call.data[ATTR_PATH])
        if not path:
            raise ServiceValidationError("Enter a dashboard page, for example lovelace/0")
        for device_id in call.data[ATTR_DEVICE_ID]:
            await manager.async_show_media(
                device_id,
                dashboard_media_id(path),
                DASHBOARD_CONTENT_TYPE,
                title=path,
                pause=call.data[ATTR_PAUSE],
            )

    async def generate_image(call: ServiceCall) -> dict[str, Any]:
        manager = _manager(hass)
        device_id = call.data.get(ATTR_DEVICE_ID)
        if call.data[ATTR_SHOW_NOW] and not device_id:
            raise ServiceValidationError("Choose a screen to show the image on")
        playlist = manager.require_playlist(call.data[ATTR_PLAYLIST]) if call.data.get(ATTR_PLAYLIST) else None
        source = call.data.get("restyle_image")
        item = await manager.async_generate_image(
            call.data[ATTR_PROMPT],
            entity_id=call.data.get(ATTR_AI_ENTITY),
            device_id=device_id,
            source=source["media_content_id"] if source else None,
            epaper=call.data[ATTR_EPAPER],
            title=call.data.get(ATTR_TITLE),
        )
        if playlist:
            added = manager.store.add_items(playlist["id"], [item])
            manager.playlists_changed(playlist["id"])
            if call.data[ATTR_SHOW_NOW]:
                await manager.async_show_item(device_id, playlist["id"], added[0]["id"])
        elif call.data[ATTR_SHOW_NOW]:
            await manager.async_show_media(
                device_id, item["media_content_id"], item["media_content_type"], item["title"]
            )
        return item

    async def add_ai_prompt(call: ServiceCall) -> None:
        manager = _manager(hass)
        playlist = manager.require_playlist(call.data[ATTR_PLAYLIST])
        item = manager.new_ai_item(
            call.data[ATTR_PROMPT],
            title=call.data.get(ATTR_TITLE),
            entity_id=call.data.get(ATTR_AI_ENTITY),
            epaper=call.data[ATTR_EPAPER],
        )
        manager.store.add_items(playlist["id"], [item])
        manager.playlists_changed(playlist["id"])

    async def optimise_photo(call: ServiceCall) -> None:
        manager = _manager(hass)
        media_id = call.data[ATTR_IMAGE]["media_content_id"]
        current = manager.store.image_settings(media_id)
        changes: dict[str, Any] = {}
        if call.data[ATTR_ENABLED]:
            # Settings given here change the current ones (or the defaults).
            base = {} if call.data[ATTR_RESET] else current["optimise"] or {}
            given = {k: call.data[k] for k in photo.PARAMS if k in call.data}
            if "lift" in given and "auto_lift" not in given:
                given["auto_lift"] = 0.0  # a lift given by hand replaces the automatic one
            changes["optimise"] = {**photo.DEFAULTS, **base, **given}
        else:
            changes["optimise"] = None
        if ATTR_CROP_X in call.data or ATTR_CROP_Y in call.data or call.data[ATTR_RESET]:
            x, y = current["focus"] or (0.5, 0.5)
            if call.data[ATTR_RESET]:
                x = y = 0.5
            changes["focus"] = [call.data.get(ATTR_CROP_X, x), call.data.get(ATTR_CROP_Y, y)]
        manager.store.set_image_settings(media_id, **changes)
        manager.media.invalidate(media_id)
        manager.notify()

    async def optimise_playlist(call: ServiceCall) -> dict[str, Any]:
        manager = _manager(hass)
        playlist = manager.require_playlist(call.data[ATTR_PLAYLIST])
        count = manager.optimise_playlist(
            playlist["id"], enabled=call.data[ATTR_ENABLED], reset=call.data[ATTR_RESET]
        )
        return {"photos": count}

    async def create_playlist(call: ServiceCall) -> dict[str, Any]:
        manager = _manager(hass)
        playlist = manager.store.create_playlist(
            call.data[ATTR_NAME],
            interval=call.data["interval"],
            shuffle=call.data["shuffle"],
        )
        manager.playlists_changed(playlist["id"])
        return {"playlist_id": playlist["id"], "name": playlist["name"]}

    register = hass.services.async_register
    register(DOMAIN, "set_playlist", set_playlist, SCHEMA_SET_PLAYLIST)
    register(DOMAIN, "next_image", next_image, SCHEMA_DEVICES)
    register(DOMAIN, "previous_image", previous_image, SCHEMA_DEVICES)
    register(DOMAIN, "refresh", refresh, SCHEMA_DEVICES)
    register(DOMAIN, "set_auto_advance", set_auto_advance, SCHEMA_AUTO_ADVANCE)
    register(DOMAIN, "show_image", show_image, SCHEMA_SHOW_IMAGE)
    register(DOMAIN, "add_image", add_image, SCHEMA_ADD_IMAGE)
    register(DOMAIN, "add_dashboard_page", add_dashboard_page, SCHEMA_ADD_DASHBOARD)
    register(DOMAIN, "show_dashboard_page", show_dashboard_page, SCHEMA_SHOW_DASHBOARD)
    register(DOMAIN, "add_ai_prompt", add_ai_prompt, SCHEMA_ADD_AI_PROMPT)
    register(DOMAIN, "optimise_photo", optimise_photo, SCHEMA_OPTIMISE)
    hass.services.async_register(
        DOMAIN,
        "optimise_playlist",
        optimise_playlist,
        SCHEMA_OPTIMISE_PLAYLIST,
        supports_response=SupportsResponse.OPTIONAL,
    )
    register(
        DOMAIN,
        "generate_image",
        generate_image,
        SCHEMA_GENERATE,
        supports_response=SupportsResponse.OPTIONAL,
    )
    register(
        DOMAIN,
        "create_playlist",
        create_playlist,
        SCHEMA_CREATE_PLAYLIST,
        supports_response=SupportsResponse.OPTIONAL,
    )
