"""Persistent data model for OpenDisplay Gallery.

Everything the integration remembers lives in one JSON document in
``.storage/opendisplay_gallery``:

* ``playlists`` – saved playlists, shared by every screen.
* ``images`` – per-image display settings (fit, rotation, dither override),
  keyed by media content id so a setting follows the image into every playlist.
* ``screens`` – per-screen settings and playback position, keyed by the
  device id of the OpenDisplay device.
"""

from __future__ import annotations

import random
from typing import Any
import uuid

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import (
    AI_ITEM_KEYS,
    DEFAULT_DITHER,
    DEFAULT_FIT,
    DEFAULT_REFRESH,
    DASHBOARD_PREFIX,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .photo import normalize_focus, normalize_optimise

SAVE_DELAY = 2


def new_id() -> str:
    """Return a short random id."""
    return uuid.uuid4().hex[:12]


def default_screen() -> dict[str, Any]:
    """Return the default settings/state for a screen."""
    return {
        "playlist_id": None,
        "auto_advance": True,
        "rotation": 0,
        "dither_mode": DEFAULT_DITHER,
        "refresh_mode": DEFAULT_REFRESH,
        "tone_compression": None,
        "schedule": [],
        # Playback state per playlist: current item id and shuffle order.
        "positions": {},
        "orders": {},
        "current": None,
        "next_change": None,
    }


def default_image_settings() -> dict[str, Any]:
    """Return default per-image settings."""
    return {
        "fit": DEFAULT_FIT,
        "rotation": 0,
        "dither_mode": None,
        "optimise": None,  # e-paper look: None (off) or its settings (see photo.py)
        "focus": None,  # crop position for "Crop to fill": None (centre) or [x, y]
    }


# Photo sliders of version 0.5.0, replaced by the e-paper look.
_LEGACY_ADJUST = ("auto_levels", "brightness", "contrast", "saturation", "sharpness")


def _migrate_image(settings: dict[str, Any]) -> dict[str, Any]:
    """Bring settings saved by older versions up to date."""
    optimise = settings.get("optimise")
    if isinstance(optimise, dict) and "auto_lift" not in optimise:
        # Optimised before automatic lift (0.6): keep the lift that was chosen.
        settings = {**settings, "optimise": {**optimise, "auto_lift": 0.0}}
    if not any(key in settings for key in _LEGACY_ADJUST):
        return settings
    # Photos adjusted with the sliders of 0.5.0 get the e-paper look instead.
    adjusted = settings.get("auto_levels") or any(
        abs(float(settings.get(key, 1.0)) - 1.0) > 0.005 for key in _LEGACY_ADJUST[1:]
    )
    settings = {k: v for k, v in settings.items() if k not in _LEGACY_ADJUST}
    if adjusted and not settings.get("optimise"):
        settings["optimise"] = normalize_optimise(True)
    return settings


class GalleryStore:
    """Load, mutate and persist gallery data."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialise the store."""
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, STORAGE_KEY
        )
        self.playlists: dict[str, dict[str, Any]] = {}
        self.images: dict[str, dict[str, Any]] = {}
        self.screens: dict[str, dict[str, Any]] = {}
        self.flags: dict[str, Any] = {}

    async def async_load(self) -> None:
        """Load data from disk."""
        data = await self._store.async_load() or {}
        self.playlists = data.get("playlists", {})
        self.images = {
            media_id: _migrate_image(settings)
            for media_id, settings in data.get("images", {}).items()
        }
        self.flags = data.get("flags", {})
        self.screens = {
            dev_id: {**default_screen(), **screen}
            for dev_id, screen in data.get("screens", {}).items()
        }

    @callback
    def async_save(self) -> None:
        """Schedule a save."""
        self._store.async_delay_save(self._data, SAVE_DELAY)

    async def async_flush(self) -> None:
        """Write immediately (used on unload)."""
        await self._store.async_save(self._data())

    async def async_remove(self) -> None:
        """Delete the stored data."""
        await self._store.async_remove()

    def _data(self) -> dict[str, Any]:
        return {
            "playlists": self.playlists,
            "images": self.images,
            "screens": self.screens,
            "flags": self.flags,
        }

    # ------------------------------------------------------------------ screens

    @callback
    def screen(self, device_id: str) -> dict[str, Any]:
        """Return (creating if needed) the record for a screen."""
        if device_id not in self.screens:
            self.screens[device_id] = default_screen()
            self.async_save()
        return self.screens[device_id]

    # ---------------------------------------------------------------- playlists

    @callback
    def find_playlist(self, ref: str) -> dict[str, Any] | None:
        """Find a playlist by id or (case-insensitive) name."""
        if ref in self.playlists:
            return self.playlists[ref]
        lowered = ref.strip().casefold()
        for playlist in self.playlists.values():
            if playlist["name"].casefold() == lowered:
                return playlist
        return None

    @callback
    def create_playlist(
        self,
        name: str,
        *,
        interval: int = 60,
        shuffle: bool = False,
        copy_from: str | None = None,
    ) -> dict[str, Any]:
        """Create a playlist, optionally copying another's items/settings."""
        playlist: dict[str, Any] = {
            "id": new_id(),
            "name": self.unique_name(name),
            "interval": interval,
            "shuffle": shuffle,
            "items": [],
        }
        if copy_from and (source := self.playlists.get(copy_from)):
            playlist["interval"] = source["interval"]
            playlist["shuffle"] = source["shuffle"]
            playlist["items"] = [
                {**item, "id": new_id()} for item in source["items"]
            ]
        self.playlists[playlist["id"]] = playlist
        self.async_save()
        return playlist

    @callback
    def unique_name(self, name: str, exclude_id: str | None = None) -> str:
        """Return ``name`` or ``name (n)`` so playlist names stay unique."""
        name = name.strip() or "Playlist"
        taken = {
            p["name"].casefold()
            for p in self.playlists.values()
            if p["id"] != exclude_id
        }
        candidate, n = name, 2
        while candidate.casefold() in taken:
            candidate = f"{name} ({n})"
            n += 1
        return candidate

    @callback
    def delete_playlist(self, playlist_id: str) -> None:
        """Delete a playlist and clear references to it."""
        self.playlists.pop(playlist_id, None)
        for screen in self.screens.values():
            if screen["playlist_id"] == playlist_id:
                screen["playlist_id"] = None
                screen["next_change"] = None
            screen["positions"].pop(playlist_id, None)
            screen["orders"].pop(playlist_id, None)
            screen["schedule"] = [
                rule
                for rule in screen["schedule"]
                if rule.get("playlist_id") != playlist_id
            ]
        self.async_save()

    @callback
    def add_items(
        self,
        playlist_id: str,
        items: list[dict[str, Any]],
        position: int | None = None,
    ) -> list[dict[str, Any]]:
        """Add images to a playlist; returns the new item records."""
        playlist = self.playlists[playlist_id]
        new_items = []
        for item in items:
            record = {
                "id": new_id(),
                "media_content_id": item["media_content_id"],
                "media_content_type": item.get("media_content_type") or "image/jpeg",
                "title": item.get("title")
                or item["media_content_id"].rstrip("/").rsplit("/", 1)[-1]
                or item["media_content_id"],
            }
            # AI prompt items carry their prompt and options.
            record.update({k: item[k] for k in AI_ITEM_KEYS if k in item})
            new_items.append(record)
        if position is None:
            playlist["items"].extend(new_items)
        else:
            playlist["items"][position:position] = new_items
        self.async_save()
        return new_items

    @callback
    def update_item(self, playlist_id: str, item_id: str, **changes: Any) -> dict[str, Any]:
        """Change an item's title or AI prompt options."""
        item = self.item(playlist_id, item_id)
        if item is None:
            raise KeyError(item_id)
        item.update(changes)
        self.async_save()
        return item

    @callback
    def remove_item(self, playlist_id: str, item_id: str) -> None:
        """Remove an item from a playlist."""
        playlist = self.playlists[playlist_id]
        playlist["items"] = [i for i in playlist["items"] if i["id"] != item_id]
        self.async_save()

    @callback
    def reorder(self, playlist_id: str, item_ids: list[str]) -> None:
        """Reorder a playlist. Unknown ids are ignored, missing ids keep order at the end."""
        playlist = self.playlists[playlist_id]
        by_id = {i["id"]: i for i in playlist["items"]}
        ordered = [by_id.pop(i) for i in item_ids if i in by_id]
        ordered.extend(i for i in playlist["items"] if i["id"] in by_id)
        playlist["items"] = ordered
        self.async_save()

    # ------------------------------------------------------------------- images

    @callback
    def image_settings(self, media_content_id: str) -> dict[str, Any]:
        """Return settings for an image (defaults if never set)."""
        return {**default_image_settings(), **self.images.get(media_content_id, {})}

    @callback
    def set_image_settings(self, media_content_id: str, **changes: Any) -> None:
        """Update per-image settings."""
        settings = self.image_settings(media_content_id)
        settings.update({k: v for k, v in changes.items() if k in settings})
        settings["optimise"] = normalize_optimise(settings["optimise"])
        focus = normalize_focus(settings["focus"])
        settings["focus"] = list(focus) if focus else None
        defaults = default_image_settings()
        # Store only what differs from the defaults.
        changed = {k: v for k, v in settings.items() if v != defaults[k]}
        if changed:
            self.images[media_content_id] = changed
        else:
            self.images.pop(media_content_id, None)
        self.async_save()

    def optimise_playlist(self, playlist_id: str, *, enabled: bool, reset: bool = False) -> int:
        """Turn the e-paper look on or off for every photo in a playlist.

        Turning it on keeps the settings of photos that already have it, unless
        ``reset``. Dashboard pages are skipped. Returns the number of photos.
        """
        photos = {
            item["media_content_id"]
            for item in self.playlists[playlist_id]["items"]
            if not item["media_content_id"].startswith(DASHBOARD_PREFIX)
        }
        for media_id in photos:
            current = self.image_settings(media_id)["optimise"]
            optimise = (current if current and not reset else True) if enabled else None
            self.set_image_settings(media_id, optimise=optimise)
        return len(photos)

    # ------------------------------------------------------------------ playback

    @callback
    def sequence(self, device_id: str, playlist_id: str) -> list[str]:
        """Return the play order (item ids) of a playlist on a screen.

        Sequential playlists follow the playlist order. Shuffled playlists keep a
        per-screen random order that survives edits: removed items drop out and
        newly added ones are slotted in at random positions after the current one.
        """
        playlist = self.playlists[playlist_id]
        item_ids = [i["id"] for i in playlist["items"]]
        if not playlist.get("shuffle"):
            return item_ids
        screen = self.screen(device_id)
        order = [i for i in screen["orders"].get(playlist_id, []) if i in item_ids]
        missing = [i for i in item_ids if i not in order]
        if missing:
            current = screen["positions"].get(playlist_id)
            start = order.index(current) + 1 if current in order else 0
            for item_id in missing:
                order.insert(random.randint(start, len(order)), item_id)
        if order != screen["orders"].get(playlist_id):
            screen["orders"][playlist_id] = order
            self.async_save()
        return order

    @callback
    def reshuffle(self, device_id: str, playlist_id: str, avoid_first: str | None) -> list[str]:
        """Create a fresh random order, avoiding repeating the last image first."""
        item_ids = [i["id"] for i in self.playlists[playlist_id]["items"]]
        random.shuffle(item_ids)
        if len(item_ids) > 1 and item_ids[0] == avoid_first:
            item_ids.append(item_ids.pop(0))
        self.screen(device_id)["orders"][playlist_id] = item_ids
        self.async_save()
        return item_ids

    @callback
    def step(self, device_id: str, playlist_id: str, delta: int) -> dict[str, Any] | None:
        """Move the screen's position in a playlist by ``delta``; return the item."""
        playlist = self.playlists.get(playlist_id)
        if not playlist or not playlist["items"]:
            return None
        screen = self.screen(device_id)
        order = self.sequence(device_id, playlist_id)
        current = screen["positions"].get(playlist_id)
        if current in order:
            index = order.index(current) + delta
        else:
            index = 0 if delta >= 0 else len(order) - 1
        if index >= len(order) and playlist.get("shuffle") and delta > 0:
            order = self.reshuffle(device_id, playlist_id, current)
            index = 0
        index %= len(order)
        screen["positions"][playlist_id] = order[index]
        self.async_save()
        return self.item(playlist_id, order[index])

    @callback
    def current_item(self, device_id: str, playlist_id: str) -> dict[str, Any] | None:
        """Return the item at the screen's position (first item if none)."""
        playlist = self.playlists.get(playlist_id)
        if not playlist or not playlist["items"]:
            return None
        current = self.screen(device_id)["positions"].get(playlist_id)
        if (item := self.item(playlist_id, current)) is not None:
            return item
        return self.step(device_id, playlist_id, 0)

    @callback
    def set_position(self, device_id: str, playlist_id: str, item_id: str) -> None:
        """Set the screen's position in a playlist."""
        self.screen(device_id)["positions"][playlist_id] = item_id
        self.async_save()

    @callback
    def position_info(self, device_id: str, playlist_id: str | None) -> dict[str, int] | None:
        """Return ``{"index": n, "total": m}`` (1-based) for display."""
        if not playlist_id or playlist_id not in self.playlists:
            return None
        order = self.sequence(device_id, playlist_id)
        current = self.screen(device_id)["positions"].get(playlist_id)
        return {
            "index": order.index(current) + 1 if current in order else 0,
            "total": len(order),
        }

    @callback
    def item(self, playlist_id: str, item_id: str | None) -> dict[str, Any] | None:
        """Return a playlist item by id."""
        playlist = self.playlists.get(playlist_id)
        if not playlist or item_id is None:
            return None
        return next((i for i in playlist["items"] if i["id"] == item_id), None)
