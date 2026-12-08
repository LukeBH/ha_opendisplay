"""Base entity attached to the OpenDisplay screen's own device."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_SCREENS_ADDED, SIGNAL_STATE_UPDATED
from .manager import GalleryManager


class GalleryEntity(Entity):
    """Common behaviour for per-screen entities."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: GalleryManager, device_id: str, key: str) -> None:
        """Initialise."""
        self.manager = manager
        self.device_id = device_id
        self._attr_unique_id = f"{device_id}_{key}"
        self._attr_translation_key = key
        # Home Assistant devices belong to one integration, so each screen gets a
        # companion "<screen> Gallery" device that holds these entities.
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=f"{manager.screen_name(device_id)} Gallery",
            manufacturer="OpenDisplay Gallery",
            model="Playlist player",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def screen(self) -> dict:
        """The stored record for this screen."""
        return self.manager.store.screen(self.device_id)

    @property
    def available(self) -> bool:
        """Entities are usable as long as the device exists."""
        return self.manager.device(self.device_id) is not None

    async def async_added_to_hass(self) -> None:
        """Subscribe to state changes."""
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_STATE_UPDATED, self._handle_update)
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()


def setup_screen_entities(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    factory: Callable[[GalleryManager, str], Iterable[Entity]],
) -> None:
    """Create entities for every current and future screen."""
    manager: GalleryManager = entry.runtime_data

    @callback
    def _add(device_ids: list[str]) -> None:
        async_add_entities(
            entity for device_id in device_ids for entity in factory(manager, device_id)
        )

    _add(list(manager.runtime))
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_SCREENS_ADDED, _add))
