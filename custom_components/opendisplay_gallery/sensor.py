"""Sensors: current image, upload status, next change."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import STATUSES
from .entity import GalleryEntity, setup_screen_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up sensors."""
    setup_screen_entities(
        hass,
        entry,
        async_add_entities,
        lambda m, d: [
            CurrentImageSensor(m, d, "current_image"),
            StatusSensor(m, d, "status"),
            NextChangeSensor(m, d, "next_change"),
        ],
    )


class CurrentImageSensor(GalleryEntity, SensorEntity):
    """Title of the image on the screen."""

    _attr_icon = "mdi:image-frame"

    @property
    def native_value(self) -> str | None:
        """Image title."""
        current = self.screen.get("current")
        return (current.get("title") or current["media_content_id"])[:255] if current else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Details of the current image."""
        current = self.screen.get("current") or {}
        playlist = self.manager.store.playlists.get(current.get("playlist_id") or "")
        position = self.manager.store.position_info(self.device_id, self.screen["playlist_id"])
        return {
            "media_content_id": current.get("media_content_id"),
            "playlist": playlist["name"] if playlist else None,
            "item_id": current.get("item_id"),
            "shown_at": current.get("shown_at"),
            "position": position["index"] if position else None,
            "playlist_length": position["total"] if position else None,
        }


class StatusSensor(GalleryEntity, SensorEntity):
    """Upload status."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATUSES
    _attr_icon = "mdi:upload-network-outline"

    @property
    def native_value(self) -> str:
        """idle / uploading / error."""
        return self.manager.runtime[self.device_id].status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Last error and pending image."""
        runtime = self.manager.runtime[self.device_id]
        return {
            "error": runtime.error,
            "uploading": (runtime.pending or {}).get("title"),
        }


class NextChangeSensor(GalleryEntity, SensorEntity):
    """When the next automatic change happens."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:clock-outline"

    @property
    def native_value(self) -> datetime | None:
        """Next change time."""
        value = self.screen.get("next_change")
        return dt_util.parse_datetime(value) if value else None
