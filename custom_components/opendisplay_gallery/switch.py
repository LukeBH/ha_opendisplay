"""Auto-advance (timed rotation) switch."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import GalleryEntity, setup_screen_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up switches."""
    setup_screen_entities(
        hass, entry, async_add_entities, lambda m, d: [AutoAdvanceSwitch(m, d, "auto_advance")]
    )


class AutoAdvanceSwitch(GalleryEntity, SwitchEntity):
    """Rotate through the playlist on its interval."""

    _attr_icon = "mdi:timer-sync-outline"

    @property
    def is_on(self) -> bool:
        """Return True if auto advance is on."""
        return bool(self.screen["auto_advance"])

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Resume rotation."""
        await self.manager.async_set_auto_advance(self.device_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Pause rotation."""
        await self.manager.async_set_auto_advance(self.device_id, False)
