"""Now Showing playlist selector."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import GalleryEntity, setup_screen_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up selects."""
    setup_screen_entities(
        hass, entry, async_add_entities, lambda m, d: [PlaylistSelect(m, d, "playlist")]
    )


class PlaylistSelect(GalleryEntity, SelectEntity):
    """Choose the screen's Now Showing playlist."""

    _attr_icon = "mdi:playlist-play"

    @property
    def options(self) -> list[str]:
        """Playlist names."""
        return [p["name"] for p in self.manager.store.playlists.values()]

    @property
    def current_option(self) -> str | None:
        """The active playlist."""
        playlist = self.manager.active_playlist(self.device_id)
        return playlist["name"] if playlist else None

    async def async_select_option(self, option: str) -> None:
        """Switch playlist and show its current image."""
        playlist = self.manager.require_playlist(option)
        await self.manager.async_set_playlist(self.device_id, playlist["id"], show=True)
