"""Dashboard pages: rendering through a renderer app and showing them on screens."""

from __future__ import annotations

from datetime import timedelta
import io
from pathlib import Path
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from PIL import Image
import pytest

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util

from pytest_homeassistant_custom_component.common import async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.opendisplay_gallery.renderer import (
    RendererConfig,
    build_url,
    dashboard_media_id,
    normalize_path,
)

from .conftest import DOMAIN

PUPPET = "http://0f1cc410-puppet:10000"


def _png(size: tuple[int, int], color: tuple[int, int, int] = (40, 90, 200)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


async def _ws(hass_ws_client, hass):
    client = await hass_ws_client(hass)
    msg_id = 0

    async def call(type_: str, **kwargs: Any) -> Any:
        nonlocal msg_id
        msg_id += 1
        await client.send_json({"id": msg_id, "type": f"{DOMAIN}/{type_}", **kwargs})
        while True:
            msg = await client.receive_json()
            if msg["id"] == msg_id and msg["type"] == "result":
                assert msg["success"], msg
                return msg["result"]

    return client, call


async def _state(hass_ws_client, hass) -> dict[str, Any]:
    """Read the full state through the card's subscription."""
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/subscribe"})
    assert (await client.receive_json())["success"]
    return (await client.receive_json())["event"]


# ------------------------------------------------------------------ URLs


def test_normalize_path() -> None:
    """People can paste a full address or a path."""
    assert normalize_path("http://ha.local:8123/lovelace-home/0?kiosk") == "lovelace-home/0?kiosk"
    assert normalize_path("/dashboard-inkplate/main") == "dashboard-inkplate/main"
    assert dashboard_media_id("/lovelace/0") == f"{DOMAIN}://dashboard/lovelace/0"


def test_puppet_url() -> None:
    """Puppet gets the page, the screen's size and any extra options."""
    config = RendererConfig("puppet", PUPPET + "/", "theme=Graphite E-ink Light&dark")
    assert build_url(config, "lovelace-home/0?kiosk", 800, 480) == (
        f"{PUPPET}/lovelace-home/0?viewport=800x480&kiosk=&theme=Graphite%20E-ink%20Light&dark="
    )


def test_kindle_url() -> None:
    """Kindle Screensaver pages are numbered; page 1 is the root."""
    config = RendererConfig("kindle", "http://kindle:5000", "")
    assert build_url(config, "1", 800, 480) == "http://kindle:5000?refresh=1"
    assert build_url(config, "3", 800, 480) == "http://kindle:5000/3?refresh=1"
    with pytest.raises(HomeAssistantError):
        build_url(config, "lovelace/0", 800, 480)


def test_custom_url() -> None:
    """A custom template gets the path and size filled in."""
    config = RendererConfig("url", "http://r:1/shot/{path}?w={width}&h={height}", "")
    assert build_url(config, "lovelace/0", 480, 800) == "http://r:1/shot/lovelace/0?w=480&h=800"


# ------------------------------------------------------------- end to end


async def test_dashboard_playlist_created(hass: HomeAssistant, gallery, hass_ws_client) -> None:
    """A 'Dashboard' playlist exists after setup, and isn't recreated once deleted."""
    _, call = await _ws(hass_ws_client, hass)
    state = await _state(hass_ws_client, hass)
    names = [p["name"] for p in state["playlists"]]
    assert names == ["My images", "Dashboard"]
    assert state["renderer"] == {"type": "puppet", "url": PUPPET}

    dashboard = next(p for p in state["playlists"] if p["name"] == "Dashboard")
    await call("playlist/delete", playlist_id=dashboard["id"])
    await hass.config_entries.async_reload(gallery.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    _, call = await _ws(hass_ws_client, hass)
    assert [p["name"] for p in (await _state(hass_ws_client, hass))["playlists"]] == ["My images"]


async def test_show_dashboard_page(
    hass: HomeAssistant,
    gallery,
    screen: dr.DeviceEntry,
    upload_calls,
    media_dir: Path,
    hass_ws_client,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A dashboard page is rendered at the screen's size, saved and sent; it re-renders on the timer."""
    aioclient_mock.get(
        f"{PUPPET}/lovelace-home/0?viewport=800x480",
        content=_png((800, 480)),
        headers={"Content-Type": "image/png"},
    )
    _, call = await _ws(hass_ws_client, hass)
    state = await _state(hass_ws_client, hass)
    dashboard = next(p for p in state["playlists"] if p["name"] == "Dashboard")
    assert dashboard["interval"] == 15
    (item,) = await call(
        "playlist/add_items",
        playlist_id=dashboard["id"],
        items=[
            {
                "media_content_id": dashboard_media_id("lovelace-home/0"),
                "media_content_type": "dashboard",
                "title": "Home",
            }
        ],
    )
    await call("screen/set_playlist", device_id=screen.id, playlist_id=dashboard["id"])
    await hass.async_block_till_done(wait_background_tasks=True)

    assert aioclient_mock.call_count == 1
    assert len(upload_calls) == 1
    sent = upload_calls[0].data["image"]
    assert sent["media_content_id"] == (
        "media-source://media_source/local/opendisplay_gallery/.dashboards/"
        f"{screen.id}.png"
    )
    assert sent["media_content_type"] == "image/png"
    assert upload_calls[0].data["dither_mode"] == "none"  # pages default to sharp, undithered
    saved = media_dir / "opendisplay_gallery" / ".dashboards" / f"{screen.id}.png"
    assert Image.open(saved).size == (800, 480)

    state = await _state(hass_ws_client, hass)
    current = state["screens"][0]["current"]
    assert current["item_id"] == item["id"]
    assert current["rendered_media_content_id"] == sent["media_content_id"]
    assert hass.states.get("sensor.kitchen_display_gallery_current_image").state == "Home"

    # A one-page dashboard playlist is re-rendered and re-sent on its timer.
    freezer.tick(timedelta(minutes=16))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)
    assert aioclient_mock.call_count == 2
    assert len(upload_calls) == 2


async def test_portrait_mount_renders_portrait(
    hass: HomeAssistant,
    gallery,
    screen: dr.DeviceEntry,
    upload_calls,
    hass_ws_client,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """A screen hung in portrait gets a portrait render, rotated when sent."""
    aioclient_mock.get(
        f"{PUPPET}/lovelace/0?viewport=480x800",
        content=_png((480, 800)),
        headers={"Content-Type": "image/png"},
    )
    _, call = await _ws(hass_ws_client, hass)
    await call("screen/update", device_id=screen.id, rotation=90)
    await hass.services.async_call(
        DOMAIN,
        "show_dashboard_page",
        {"device_id": screen.id, "path": "/lovelace/0"},
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert aioclient_mock.call_count == 1
    assert upload_calls[-1].data["rotation"] == 90


async def test_render_failure_reported(
    hass: HomeAssistant,
    gallery,
    screen: dr.DeviceEntry,
    upload_calls,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """If the renderer fails, nothing is sent and the screen shows the error."""
    aioclient_mock.get(
        f"{PUPPET}/lovelace/0?viewport=800x480",
        status=500,
        text="browser crashed",
    )
    await hass.services.async_call(
        DOMAIN, "show_dashboard_page", {"device_id": screen.id, "path": "lovelace/0"}, blocking=True
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert upload_calls == []
    assert hass.states.get("sensor.kitchen_display_gallery_upload_status").state == "error"


async def test_add_dashboard_page_action(hass: HomeAssistant, gallery, hass_ws_client) -> None:
    """The add_dashboard_page action appends a page to a playlist."""
    await hass.services.async_call(
        DOMAIN,
        "add_dashboard_page",
        {"playlist": "dashboard", "path": "http://ha.local:8123/lovelace-home/energy", "title": "Energy"},
        blocking=True,
    )
    _, call = await _ws(hass_ws_client, hass)
    dashboard = next(p for p in (await _state(hass_ws_client, hass))["playlists"] if p["name"] == "Dashboard")
    (item,) = dashboard["items"]
    assert item["media_content_id"] == dashboard_media_id("lovelace-home/energy")
    assert item["media_content_type"] == "dashboard"
    assert item["title"] == "Energy"


async def test_dashboard_preview(
    hass: HomeAssistant,
    gallery,
    screen: dr.DeviceEntry,
    hass_client,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """The card's preview of a dashboard page is a fresh render."""
    aioclient_mock.get(
        f"{PUPPET}/lovelace/0?viewport=800x480",
        content=_png((800, 480)),
        headers={"Content-Type": "image/png"},
    )
    client = await hass_client()
    resp = await client.get(
        "/api/opendisplay_gallery/preview",
        params={"device_id": screen.id, "media_content_id": dashboard_media_id("lovelace/0")},
    )
    assert resp.status == 200
    assert resp.headers["Cache-Control"] == "private, max-age=60"
    assert Image.open(io.BytesIO(await resp.read())).size == (800, 480)


async def test_options_flow_renderer(hass: HomeAssistant, gallery) -> None:
    """The renderer can be changed in the options; a blank address uses the default."""
    result = await hass.config_entries.options.async_init(gallery.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"upload_folder": "opendisplay_gallery", "renderer": "url", "renderer_url": "http://x/no-path"},
    )
    assert result["errors"] == {"renderer_url": "missing_path"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"upload_folder": "opendisplay_gallery", "renderer": "kindle", "renderer_url": ""},
    )
    assert result["type"] == "create_entry"
    assert gallery.options == {"upload_folder": "opendisplay_gallery", "renderer": "kindle"}
    await hass.async_block_till_done(wait_background_tasks=True)
    assert gallery.runtime_data.media.renderer.config.url == "http://a877bbfb-kindle-screensaver:5000"
