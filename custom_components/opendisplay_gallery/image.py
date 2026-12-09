"""Image entity showing a preview of what is on the screen."""

from __future__ import annotations

from datetime import datetime
import logging

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .entity import GalleryEntity, setup_screen_entities
from .manager import GalleryManager

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up image entities."""
    setup_screen_entities(
        hass, entry, async_add_entities, lambda m, d: [NowShowingImage(hass, m, d)]
    )


class NowShowingImage(GalleryEntity, ImageEntity):
    """The current image, fitted and dithered as the screen shows it."""

    _attr_content_type = "image/png"

    def __init__(self, hass: HomeAssistant, manager: GalleryManager, device_id: str) -> None:
        """Initialise."""
        GalleryEntity.__init__(self, manager, device_id, "now_showing")
        ImageEntity.__init__(self, hass)
        self._shown_key: tuple | None = None
        self._update_key()

    @callback
    def _update_key(self) -> None:
        current = self.screen.get("current")
        if not current:
            self._shown_key = None
            self._attr_image_last_updated = None
            return
        key = (
            current.get("media_content_id"),
            current.get("shown_at"),
            tuple(sorted(self.manager.applied_settings(self.device_id, current).items())),
        )
        if key != self._shown_key:
            self._shown_key = key
            self._attr_image_last_updated = (
                dt_util.parse_datetime(current["shown_at"]) if current.get("shown_at") else dt_util.utcnow()
            )

    @callback
    def _handle_update(self) -> None:
        self._update_key()
        self.async_write_ha_state()

    @property
    def image_last_updated(self) -> datetime | None:
        """When the image changed."""
        return self._attr_image_last_updated

    async def async_image(self) -> bytes | None:
        """Render the preview of the current image."""
        current = self.screen.get("current")
        if not current:
            return None
        settings = self.manager.applied_settings(self.device_id, current)
        try:
            return await self.manager.media.async_preview(
                self.device_id,
                # A dashboard page shows what was rendered and sent, not a new render.
                current.get("rendered_media_content_id") or current["media_content_id"],
                fit=settings["fit"],
                rotation=settings["rotation"],
                dither_mode=settings["dither_mode"],
                tone_compression=settings["tone_compression"],
                mount_rotation=settings["mount_rotation"],
            )
        except (HomeAssistantError, OSError, ValueError) as err:
            _LOGGER.debug("Preview unavailable: %s", err)
            return None
