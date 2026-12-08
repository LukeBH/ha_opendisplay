"""OpenDisplay Gallery: playlists and an image library for OpenDisplay e-paper screens."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import (
    CARD_FILENAME,
    CONF_UPLOAD_FOLDER,
    DEFAULT_UPLOAD_FOLDER,
    DOMAIN,
    URL_BASE,
    VERSION,
)
from .http import PreviewView, ThumbnailView, UploadView
from .manager import GalleryManager
from .media import MediaHelper
from .services import async_setup_services
from .store import GalleryStore
from .websocket import async_register as async_register_websocket

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.IMAGE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type GalleryConfigEntry = ConfigEntry[GalleryManager]

DATA_FRONTEND = f"{DOMAIN}_frontend"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register actions, websocket commands and HTTP views (once)."""
    async_setup_services(hass)
    async_register_websocket(hass)
    hass.http.register_view(UploadView())
    hass.http.register_view(ThumbnailView())
    hass.http.register_view(PreviewView())
    await _async_register_card(hass)
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the dashboard card and load it on every dashboard."""
    if hass.data.get(DATA_FRONTEND):
        return
    hass.data[DATA_FRONTEND] = True
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                URL_BASE,
                str(Path(__file__).parent / "frontend"),
                cache_headers=False,
            )
        ]
    )
    add_extra_js_url(hass, f"{URL_BASE}/{CARD_FILENAME}?v={VERSION}")


async def async_setup_entry(hass: HomeAssistant, entry: GalleryConfigEntry) -> bool:
    """Set up from a config entry."""
    store = GalleryStore(hass)
    await store.async_load()
    if not store.playlists:
        store.create_playlist("My images", interval=60)
    media = MediaHelper(
        hass, entry.options.get(CONF_UPLOAD_FOLDER, DEFAULT_UPLOAD_FOLDER)
    )
    manager = GalleryManager(hass, entry, store, media)
    entry.runtime_data = manager
    await manager.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: GalleryConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GalleryConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: GalleryConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Allow removing a Gallery device whose screen no longer exists."""
    return not any(
        ident[0] == DOMAIN and ident[1] in entry.runtime_data.runtime
        and entry.runtime_data.device(ident[1]) is not None
        for ident in device.identifiers
    )


async def async_remove_entry(hass: HomeAssistant, entry: GalleryConfigEntry) -> None:
    """Delete stored playlists when the integration is removed."""
    await GalleryStore(hass).async_remove()
