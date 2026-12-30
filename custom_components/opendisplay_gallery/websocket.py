"""Websocket API used by the dashboard card."""

from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from . import photo
from .compat import vol
from .const import (
    DITHER_MODES,
    DOMAIN,
    FIT_MODES,
    REFRESH_MODES,
    ROTATIONS,
    VERSION,
)
from .manager import GalleryManager

PREFIX = f"{DOMAIN}/"

ITEM_SCHEMA = vol.Schema(
    {
        vol.Required("media_content_id"): str,
        vol.Optional("media_content_type"): vol.Any(str, None),
        vol.Optional("title"): vol.Any(str, None),
        # AI prompt items
        vol.Optional("prompt"): str,
        vol.Optional("ai_entity_id"): vol.Any(str, None),
        vol.Optional("epaper"): bool,
    }
)
OPTIMISE_SCHEMA = vol.Any(
    None,
    bool,
    {
        vol.Optional(name): vol.All(vol.Coerce(float), vol.Range(min=low, max=high))
        for name, (_, low, high) in photo.PARAMS.items()
    },
)
FOCUS_SCHEMA = vol.Any(
    None, vol.All([vol.All(vol.Coerce(float), vol.Range(min=0, max=1))], vol.Length(min=2, max=2))
)
RULE_SCHEMA = vol.Schema(
    {
        vol.Optional("id"): vol.Any(str, None),
        vol.Required("time"): vol.Match(r"^([01]?\d|2[0-3]):[0-5]\d$"),
        vol.Optional("days"): [vol.All(int, vol.Range(min=0, max=6))],
        vol.Required("playlist_id"): str,
        vol.Optional("enabled"): bool,
    }
)


def _manager(hass: HomeAssistant) -> GalleryManager:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise HomeAssistantError("OpenDisplay Gallery is not loaded")
    return entries[0].runtime_data


def _handler(func: Any) -> Any:
    """Wrap a handler: resolve the manager, report errors, return result."""

    @websocket_api.async_response
    async def _wrapped(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
        try:
            result = await func(_manager(hass), msg)
        except HomeAssistantError as err:
            connection.send_error(msg["id"], "failed", str(err))
            return
        except KeyError as err:
            connection.send_error(msg["id"], "not_found", f"Not found: {err}")
            return
        connection.send_result(msg["id"], result)

    return _wrapped


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register all websocket commands."""
    for command in (
        ws_subscribe,
        ws_playlist_create,
        ws_playlist_update,
        ws_playlist_delete,
        ws_playlist_add_items,
        ws_playlist_remove_item,
        ws_playlist_reorder,
        ws_image_update,
        ws_playlist_optimise,
        ws_image_lift,
        ws_playlist_update_item,
        ws_ai_generate,
        ws_ai_add_prompt,
        ws_ai_keep,
        ws_screen_update,
        ws_screen_set_playlist,
        ws_screen_show,
        ws_screen_step,
        ws_screen_refresh,
    ):
        websocket_api.async_register_command(hass, command)


# --------------------------------------------------------------------- state


@websocket_api.websocket_command({vol.Required("type"): PREFIX + "subscribe"})
@callback
def ws_subscribe(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send the full state now and whenever it changes."""
    try:
        manager = _manager(hass)
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "not_loaded", str(err))
        return

    def _payload() -> dict[str, Any]:
        return {
            **manager.full_state(),
            "version": VERSION,
            "options": {
                "fit_modes": FIT_MODES,
                "dither_modes": DITHER_MODES,
                "refresh_modes": REFRESH_MODES,
                "rotations": ROTATIONS,
                # The e-paper look's settings: name -> [default, min, max]
                "optimise": {name: list(spec) for name, spec in photo.PARAMS.items()},
            },
        }

    @callback
    def _send() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], _payload()))

    connection.subscriptions[msg["id"]] = manager.async_add_listener(_send)
    connection.send_result(msg["id"])
    _send()


# ----------------------------------------------------------------- playlists


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "playlist/create",
        vol.Required("name"): str,
        vol.Optional("interval", default=60): vol.All(int, vol.Range(min=0)),
        vol.Optional("shuffle", default=False): bool,
        vol.Optional("copy_from"): str,
        vol.Optional("items"): [ITEM_SCHEMA],
    }
)
@_handler
async def ws_playlist_create(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Create a playlist."""
    playlist = manager.store.create_playlist(
        msg["name"],
        interval=msg["interval"],
        shuffle=msg["shuffle"],
        copy_from=msg.get("copy_from"),
    )
    if msg.get("items"):
        manager.store.add_items(playlist["id"], msg["items"])
    manager.playlists_changed(playlist["id"])
    return playlist


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "playlist/update",
        vol.Required("playlist_id"): str,
        vol.Optional("name"): str,
        vol.Optional("interval"): vol.All(int, vol.Range(min=0)),
        vol.Optional("shuffle"): bool,
    }
)
@_handler
async def ws_playlist_update(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Rename a playlist or change its interval/shuffle."""
    playlist = manager.store.playlists[msg["playlist_id"]]
    if "name" in msg:
        playlist["name"] = manager.store.unique_name(msg["name"], playlist["id"])
    if "shuffle" in msg:
        playlist["shuffle"] = msg["shuffle"]
    interval_changed = "interval" in msg and msg["interval"] != playlist["interval"]
    if "interval" in msg:
        playlist["interval"] = msg["interval"]
    manager.store.async_save()
    if interval_changed:
        manager.interval_changed(playlist["id"])
    manager.playlists_changed(playlist["id"])
    return playlist


@websocket_api.websocket_command(
    {vol.Required("type"): PREFIX + "playlist/delete", vol.Required("playlist_id"): str}
)
@_handler
async def ws_playlist_delete(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Delete a playlist."""
    manager.store.delete_playlist(msg["playlist_id"])
    manager.playlists_changed()
    return None


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "playlist/add_items",
        vol.Required("playlist_id"): str,
        vol.Required("items"): [ITEM_SCHEMA],
        vol.Optional("position"): vol.All(int, vol.Range(min=0)),
    }
)
@_handler
async def ws_playlist_add_items(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Add images to a playlist."""
    items = manager.store.add_items(msg["playlist_id"], msg["items"], msg.get("position"))
    manager.playlists_changed(msg["playlist_id"])
    return items


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "playlist/remove_item",
        vol.Required("playlist_id"): str,
        vol.Required("item_id"): str,
    }
)
@_handler
async def ws_playlist_remove_item(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Remove an image from a playlist."""
    manager.store.remove_item(msg["playlist_id"], msg["item_id"])
    manager.playlists_changed(msg["playlist_id"])
    return None


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "playlist/reorder",
        vol.Required("playlist_id"): str,
        vol.Required("item_ids"): [str],
    }
)
@_handler
async def ws_playlist_reorder(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Reorder a playlist."""
    manager.store.reorder(msg["playlist_id"], msg["item_ids"])
    manager.playlists_changed(msg["playlist_id"])
    return None


# -------------------------------------------------------------------- images


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "image/update",
        vol.Required("media_content_id"): str,
        vol.Optional("fit"): vol.In(FIT_MODES),
        vol.Optional("rotation"): vol.All(vol.Coerce(int), vol.In(ROTATIONS)),
        vol.Optional("dither_mode"): vol.Any(None, vol.In(DITHER_MODES)),
        # The e-paper look: true (defaults), its settings, or null (off).
        vol.Optional("optimise"): OPTIMISE_SCHEMA,
        # Crop position for "Crop to fill": [x, y] from 0 to 1, or null (centre).
        vol.Optional("focus"): FOCUS_SCHEMA,
    }
)
@_handler
async def ws_image_update(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Change how an image is fitted, rotated, dithered and prepared."""
    keys = ("fit", "rotation", "dither_mode", "optimise", "focus")
    changes = {k: msg[k] for k in keys if k in msg}
    manager.store.set_image_settings(msg["media_content_id"], **changes)
    manager.media.invalidate(msg["media_content_id"])
    manager.notify()
    return manager.store.image_settings(msg["media_content_id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "image/lift",
        vol.Required("device_id"): str,
        vol.Required("media_content_id"): str,
        vol.Optional("fit"): vol.In(FIT_MODES),
        vol.Optional("rotation"): vol.All(vol.Coerce(int), vol.In(ROTATIONS)),
    }
)
@_handler
async def ws_image_lift(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """The brightness lift that automatic lift chooses for a photo on a screen."""
    target = {k: msg[k] for k in ("media_content_id", "fit", "rotation") if k in msg}
    settings = manager.effective_settings(msg["device_id"], target)
    try:
        lift = await manager.media.async_chosen_lift(
            msg["device_id"],
            msg["media_content_id"],
            fit=settings["fit"],
            rotation=settings["rotation"],
            mount_rotation=settings["mount_rotation"],
            optimise={**photo.DEFAULTS, **(settings["optimise"] or {}), "auto_lift": 1.0},
        )
    except (ValueError, OSError) as err:
        raise HomeAssistantError(f"Could not read the photo: {err}") from err
    return {"lift": lift}


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "playlist/optimise",
        vol.Required("playlist_id"): str,
        vol.Required("enabled"): bool,
        # Give every photo the default settings, not just those without the look.
        vol.Optional("reset", default=False): bool,
    }
)
@_handler
async def ws_playlist_optimise(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Turn the e-paper look on or off for every photo in a playlist."""
    count = manager.optimise_playlist(msg["playlist_id"], enabled=msg["enabled"], reset=msg["reset"])
    return {"photos": count}


# ------------------------------------------------------------------- screens


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "screen/update",
        vol.Required("device_id"): str,
        vol.Optional("rotation"): vol.All(vol.Coerce(int), vol.In(ROTATIONS)),
        vol.Optional("dither_mode"): vol.In(DITHER_MODES),
        vol.Optional("refresh_mode"): vol.In(REFRESH_MODES),
        vol.Optional("tone_compression"): vol.Any(None, vol.All(vol.Coerce(float), vol.Range(min=0, max=100))),
        vol.Optional("auto_advance"): bool,
        vol.Optional("schedule"): [RULE_SCHEMA],
    }
)
@_handler
async def ws_screen_update(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Update screen settings or schedule."""
    changes = {k: v for k, v in msg.items() if k not in ("id", "type", "device_id")}
    await manager.async_update_screen(msg["device_id"], changes)
    if any(k in changes for k in ("rotation", "dither_mode", "tone_compression")):
        manager.media.invalidate()
    return manager.screen_state(msg["device_id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "screen/set_playlist",
        vol.Required("device_id"): str,
        vol.Required("playlist_id"): vol.Any(str, None),
        vol.Optional("show", default=True): bool,
    }
)
@_handler
async def ws_screen_set_playlist(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Change the Now Showing playlist."""
    await manager.async_set_playlist(msg["device_id"], msg["playlist_id"], msg["show"])
    return None


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "screen/show",
        vol.Required("device_id"): str,
        vol.Optional("playlist_id"): str,
        vol.Optional("item_id"): str,
        vol.Optional("media_content_id"): str,
        vol.Optional("media_content_type"): str,
        vol.Optional("title"): str,
    }
)
@_handler
async def ws_screen_show(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Show a playlist item, or any image once."""
    if msg.get("playlist_id") and msg.get("item_id"):
        await manager.async_show_item(msg["device_id"], msg["playlist_id"], msg["item_id"])
    elif msg.get("media_content_id"):
        await manager.async_show_media(
            msg["device_id"],
            msg["media_content_id"],
            msg.get("media_content_type"),
            msg.get("title"),
        )
    else:
        raise HomeAssistantError("Give playlist_id + item_id, or media_content_id")
    return None


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "screen/step",
        vol.Required("device_id"): str,
        vol.Required("delta"): vol.All(int, vol.Range(min=-1, max=1)),
    }
)
@_handler
async def ws_screen_step(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Next / previous image."""
    await manager.async_step(msg["device_id"], msg["delta"])
    return None


@websocket_api.websocket_command(
    {vol.Required("type"): PREFIX + "screen/refresh", vol.Required("device_id"): str}
)
@_handler
async def ws_screen_refresh(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Re-send the current image."""
    await manager.async_refresh(msg["device_id"])
    return None


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "playlist/update_item",
        vol.Required("playlist_id"): str,
        vol.Required("item_id"): str,
        vol.Optional("title"): str,
        vol.Optional("prompt"): vol.All(str, vol.Length(min=1)),
        vol.Optional("ai_entity_id"): vol.Any(str, None),
        vol.Optional("epaper"): bool,
    }
)
@_handler
async def ws_playlist_update_item(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Rename an item or change an AI item's prompt."""
    changes = {k: msg[k] for k in ("title", "prompt", "ai_entity_id", "epaper") if k in msg}
    item = manager.store.update_item(msg["playlist_id"], msg["item_id"], **changes)
    manager.playlists_changed(msg["playlist_id"])
    return item


# ------------------------------------------------------------------------ AI


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "ai/generate",
        vol.Required("prompt"): str,
        vol.Optional("entity_id"): vol.Any(str, None),
        vol.Optional("device_id"): vol.Any(str, None),
        vol.Optional("source"): vol.Any(str, None),
        vol.Optional("epaper", default=True): bool,
        vol.Optional("title"): vol.Any(str, None),
        vol.Optional("playlist_id"): vol.Any(str, None),
        vol.Optional("show", default=False): bool,
    }
)
@_handler
async def ws_ai_generate(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Generate (or restyle) one image; optionally add it to a playlist / show it."""
    item = await manager.async_generate_image(
        msg["prompt"],
        entity_id=msg.get("entity_id"),
        device_id=msg.get("device_id"),
        source=msg.get("source"),
        epaper=msg["epaper"],
        title=msg.get("title"),
    )
    return await _place(manager, item, msg.get("playlist_id"), msg.get("device_id"), msg["show"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "ai/add_prompt",
        vol.Required("playlist_id"): str,
        vol.Required("prompt"): str,
        vol.Optional("title"): vol.Any(str, None),
        vol.Optional("entity_id"): vol.Any(str, None),
        vol.Optional("epaper", default=True): bool,
        vol.Optional("position"): vol.All(int, vol.Range(min=0)),
    }
)
@_handler
async def ws_ai_add_prompt(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Add an AI prompt item: a new image is generated each time it comes up."""
    manager.require_playlist(msg["playlist_id"])
    item = manager.new_ai_item(
        msg["prompt"], title=msg.get("title"), entity_id=msg.get("entity_id"), epaper=msg["epaper"]
    )
    added = manager.store.add_items(msg["playlist_id"], [item], msg.get("position"))
    manager.playlists_changed(msg["playlist_id"])
    return added[0]


@websocket_api.websocket_command(
    {
        vol.Required("type"): PREFIX + "ai/keep",
        vol.Required("media_content_id"): str,
        vol.Optional("title"): vol.Any(str, None),
        vol.Optional("playlist_id"): vol.Any(str, None),
    }
)
@_handler
async def ws_ai_keep(manager: GalleryManager, msg: dict[str, Any]) -> Any:
    """Save the latest image of an AI prompt item as a normal image."""
    item = await manager.async_keep_ai_image(msg["media_content_id"], msg.get("title"))
    return await _place(manager, item, msg.get("playlist_id"), None, False)


async def _place(
    manager: GalleryManager,
    item: dict[str, Any],
    playlist_id: str | None,
    device_id: str | None,
    show: bool,
) -> dict[str, Any]:
    """Add a new image to a playlist and/or show it."""
    result = dict(item)
    if playlist_id:
        playlist = manager.require_playlist(playlist_id)
        added = manager.store.add_items(playlist["id"], [item])
        manager.playlists_changed(playlist["id"])
        result["playlist_id"] = playlist["id"]
        result["item_id"] = added[0]["id"]
        if show and device_id:
            await manager.async_show_item(device_id, playlist["id"], added[0]["id"])
            return result
    if show and device_id:
        await manager.async_show_media(
            device_id, item["media_content_id"], item["media_content_type"], item["title"]
        )
    return result
