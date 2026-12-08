"""Next / previous / refresh buttons."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import GalleryEntity, setup_screen_entities

BUTTONS = {
    "next_image": ("mdi:skip-next", 1),
    "previous_image": ("mdi:skip-previous", -1),
    "refresh": ("mdi:refresh", 0),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up buttons."""
    setup_screen_entities(
        hass,
        entry,
        async_add_entities,
        lambda m, d: [GalleryButton(m, d, key) for key in BUTTONS],
    )


class GalleryButton(GalleryEntity, ButtonEntity):
    """A playback button."""

    def __init__(self, manager, device_id: str, key: str) -> None:
        """Initialise."""
        super().__init__(manager, device_id, key)
        self._attr_icon, self._delta = BUTTONS[key]

    async def async_press(self) -> None:
        """Handle the press."""
        if self._delta:
            await self.manager.async_step(self.device_id, self._delta)
        else:
            await self.manager.async_refresh(self.device_id)
