"""Fixtures for OpenDisplay Gallery tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image
import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component

from pytest_homeassistant_custom_component.common import MockConfigEntry

# Import our package before the test harness puts its own custom_components on sys.path.
import custom_components  # noqa: F401,E402

DOMAIN = "opendisplay_gallery"
ADDRESS = "AA:BB:CC:DD:EE:FF"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: Any) -> None:
    """Enable loading custom_components."""


@pytest.fixture
def media_dir(hass: HomeAssistant, tmp_path: Path) -> Path:
    """A media folder with a few test images."""
    folder = tmp_path / "media"
    (folder / "photos").mkdir(parents=True)
    colors = {"red": (220, 30, 30), "green": (30, 200, 60), "blue": (30, 60, 220)}
    for name, color in colors.items():
        Image.new("RGB", (1200, 900), color).save(folder / "photos" / f"{name}.jpg")
    hass.config.media_dirs = {"local": str(folder)}
    return folder


@pytest.fixture
def upload_calls(hass: HomeAssistant) -> list[ServiceCall]:
    """Fake the official opendisplay integration and record upload calls."""
    calls: list[ServiceCall] = []
    hass.data["fail_uploads"] = False

    async def _upload(call: ServiceCall) -> None:
        if hass.data["fail_uploads"]:
            from homeassistant.exceptions import HomeAssistantError

            raise HomeAssistantError("Device not in range")
        calls.append(call)

    hass.services.async_register("opendisplay", "upload_image", _upload)
    hass.config.components.add("opendisplay")
    return calls


@pytest.fixture
async def screen(hass: HomeAssistant, upload_calls: list) -> dr.DeviceEntry:
    """An OpenDisplay device owned by a (fake) loaded opendisplay entry."""
    entry = MockConfigEntry(domain="opendisplay", unique_id=ADDRESS, title="Kitchen")
    entry.add_to_hass(hass)
    entry.mock_state(hass, ConfigEntryState.LOADED)
    yield dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        connections={(dr.CONNECTION_BLUETOOTH, ADDRESS)},
        name="Kitchen display",
        manufacturer="Seeed",
        model='7.3" BWGBRY',
    )
    entry.mock_state(hass, ConfigEntryState.NOT_LOADED)


@pytest.fixture
async def gallery(hass: HomeAssistant, media_dir: Path, screen: dr.DeviceEntry) -> MockConfigEntry:
    """Set up OpenDisplay Gallery."""
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain=DOMAIN, title="OpenDisplay Gallery")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def media_id(name: str) -> str:
    """Media source id for a test photo."""
    return f"media-source://media_source/local/photos/{name}.jpg"
