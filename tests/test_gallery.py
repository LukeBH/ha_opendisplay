"""End-to-end tests for OpenDisplay Gallery."""

from __future__ import annotations

from datetime import timedelta
import io
import json
from pathlib import Path
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from PIL import Image

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .conftest import DOMAIN, media_id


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


async def _settle(hass: HomeAssistant) -> None:
    await hass.async_block_till_done()


async def test_setup_creates_entities(hass: HomeAssistant, gallery, screen) -> None:
    """Every screen gets its entities on the OpenDisplay device."""
    ent_reg = er.async_get(hass)
    (gallery_device,) = dr.async_entries_for_config_entry(dr.async_get(hass), gallery.entry_id)
    assert gallery_device.name == "Kitchen display Gallery"
    entries = er.async_entries_for_device(ent_reg, gallery_device.id)
    keys = sorted(e.unique_id.split("_", 1)[1] for e in entries)
    assert keys == [
        "auto_advance",
        "current_image",
        "next_change",
        "next_image",
        "now_showing",
        "playlist",
        "previous_image",
        "refresh",
        "status",
    ]
    select = next(e for e in entries if e.unique_id.endswith("_playlist"))
    state = hass.states.get(select.entity_id)
    assert state.state == "My images"  # default playlist auto-selected


async def test_playlist_flow(hass: HomeAssistant, gallery, screen, upload_calls, hass_ws_client) -> None:
    """Create a playlist, add images, play, step, reorder."""
    _, call = await _ws(hass_ws_client, hass)
    playlist = await call("playlist/create", name="Holiday", interval=30)
    items = await call(
        "playlist/add_items",
        playlist_id=playlist["id"],
        items=[{"media_content_id": media_id(n), "title": n} for n in ("red", "green", "blue")],
    )
    assert [i["title"] for i in items] == ["red", "green", "blue"]

    await call("image/update", media_content_id=media_id("red"), fit="contain", rotation=90)
    await call("screen/update", device_id=screen.id, rotation=180, dither_mode="atkinson")
    await call("screen/set_playlist", device_id=screen.id, playlist_id=playlist["id"])
    await _settle(hass)

    assert len(upload_calls) == 1
    data = upload_calls[0].data
    assert data["device_id"] == screen.id
    assert data["image"]["media_content_id"] == media_id("red")
    assert data["fit_mode"] == "contain"
    assert data["rotation"] == 270  # screen 180 + image 90
    assert data["dither_mode"] == "atkinson"

    await call("screen/step", device_id=screen.id, delta=1)
    await _settle(hass)
    assert upload_calls[-1].data["image"]["media_content_id"] == media_id("green")
    assert upload_calls[-1].data["fit_mode"] == "cover"

    await call("screen/step", device_id=screen.id, delta=-1)
    await call("screen/step", device_id=screen.id, delta=-1)  # wraps to the end
    await _settle(hass)
    assert upload_calls[-1].data["image"]["media_content_id"] == media_id("blue")

    await call(
        "playlist/reorder",
        playlist_id=playlist["id"],
        item_ids=[items[2]["id"], items[0]["id"], items[1]["id"]],
    )
    await call("screen/step", device_id=screen.id, delta=1)
    await _settle(hass)
    assert upload_calls[-1].data["image"]["media_content_id"] == media_id("red")

    # Entities reflect the state
    state = hass.states.get("sensor.kitchen_display_gallery_current_image")
    assert state.state == "red"
    assert state.attributes["playlist"] == "Holiday"
    assert state.attributes["position"] == 2
    assert hass.states.get("select.kitchen_display_gallery_now_showing_playlist").state == "Holiday"
    assert hass.states.get("sensor.kitchen_display_gallery_upload_status").state == "idle"
    assert hass.states.get("sensor.kitchen_display_gallery_next_image_change").state != "unknown"


async def test_timed_rotation_and_shuffle(
    hass: HomeAssistant, gallery, screen, upload_calls, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    """Images rotate on the interval; shuffle plays every image once per round."""
    _, call = await _ws(hass_ws_client, hass)
    playlist = await call("playlist/create", name="Shuffled", interval=10, shuffle=True)
    await call(
        "playlist/add_items",
        playlist_id=playlist["id"],
        items=[{"media_content_id": media_id(n)} for n in ("red", "green", "blue")],
    )
    await call("screen/set_playlist", device_id=screen.id, playlist_id=playlist["id"])
    await _settle(hass)
    for _ in range(5):
        freezer.tick(timedelta(minutes=10, seconds=1))
        async_fire_time_changed(hass)
        await _settle(hass)
    shown = [c.data["image"]["media_content_id"] for c in upload_calls]
    assert len(shown) == 6
    assert set(shown[:3]) == {media_id("red"), media_id("green"), media_id("blue")}
    assert set(shown[3:6]) == {media_id("red"), media_id("green"), media_id("blue")}

    # Pausing stops the timer
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.kitchen_display_gallery_auto_advance"}, blocking=True
    )
    freezer.tick(timedelta(minutes=30))
    async_fire_time_changed(hass)
    await _settle(hass)
    assert len(upload_calls) == 6


async def test_failure_and_retry(
    hass: HomeAssistant, gallery, screen, upload_calls, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    """A failed upload is reported and retried."""
    _, call = await _ws(hass_ws_client, hass)
    state = await _first_state(hass_ws_client, hass)
    playlist_id = state["playlists"][0]["id"]
    await call("playlist/add_items", playlist_id=playlist_id, items=[{"media_content_id": media_id("red")}])
    hass.data["fail_uploads"] = True
    events = []
    hass.bus.async_listen(f"{DOMAIN}_upload_failed", events.append)
    await call("screen/set_playlist", device_id=screen.id, playlist_id=playlist_id)
    await _settle(hass)
    assert hass.states.get("sensor.kitchen_display_gallery_upload_status").state == "error"
    assert "not in range" in hass.states.get("sensor.kitchen_display_gallery_upload_status").attributes["error"]
    assert len(events) == 1

    hass.data["fail_uploads"] = False
    freezer.tick(timedelta(minutes=5, seconds=1))
    async_fire_time_changed(hass)
    await _settle(hass)
    assert len(upload_calls) == 1
    assert hass.states.get("sensor.kitchen_display_gallery_upload_status").state == "idle"


async def _first_state(hass_ws_client, hass) -> dict:
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/subscribe"})
    assert (await client.receive_json())["success"]
    return (await client.receive_json())["event"]


async def test_subscribe_payload(hass: HomeAssistant, gallery, screen, hass_ws_client) -> None:
    """The card gets a full state snapshot."""
    state = await _first_state(hass_ws_client, hass)
    assert state["screens"][0]["name"] == "Kitchen display"
    assert state["screens"][0]["available"] is True
    assert state["playlists"][0]["name"] == "My images"
    assert "burkes" in state["options"]["dither_modes"]
    # The card compares this with its own version to spot an old card still loaded.
    component = Path(__file__).parent.parent / "custom_components" / "opendisplay_gallery"
    manifest = json.loads((component / "manifest.json").read_text())
    card = (component / "frontend" / "opendisplay-gallery-card.js").read_text()
    assert state["version"] == manifest["version"]
    assert f'const CARD_VERSION = "{manifest["version"]}";' in card


async def test_services(hass: HomeAssistant, gallery, screen, upload_calls) -> None:
    """Actions for automations."""
    result = await hass.services.async_call(
        DOMAIN, "create_playlist", {"name": "Evening", "interval": 0}, blocking=True, return_response=True
    )
    assert result["name"] == "Evening"
    for name in ("blue", "green"):
        await hass.services.async_call(
            DOMAIN,
            "add_image",
            {"playlist": "evening", "image": {"media_content_id": media_id(name), "media_content_type": "image/jpeg"}},
            blocking=True,
        )
    await hass.services.async_call(
        DOMAIN, "set_playlist", {"device_id": screen.id, "playlist": "Evening"}, blocking=True
    )
    await _settle(hass)
    assert upload_calls[-1].data["image"]["media_content_id"] == media_id("blue")
    # interval 0 => no automatic change scheduled
    assert hass.states.get("sensor.kitchen_display_gallery_next_image_change").state == "unknown"

    await hass.services.async_call(DOMAIN, "next_image", {"device_id": [screen.id]}, blocking=True)
    await _settle(hass)
    assert upload_calls[-1].data["image"]["media_content_id"] == media_id("green")

    await hass.services.async_call(
        DOMAIN,
        "show_image",
        {
            "device_id": screen.id,
            "image": {"media_content_id": media_id("red"), "media_content_type": "image/jpeg"},
            "fit": "stretch",
            "pause_playlist": True,
        },
        blocking=True,
    )
    await _settle(hass)
    assert upload_calls[-1].data["fit_mode"] == "stretch"
    assert hass.states.get("switch.kitchen_display_gallery_auto_advance").state == "off"

    await hass.services.async_call(
        "button", "press", {"entity_id": "button.kitchen_display_gallery_refresh_image"}, blocking=True
    )
    await _settle(hass)
    assert upload_calls[-1].data["image"]["media_content_id"] == media_id("red")
    assert upload_calls[-1].data["fit_mode"] == "stretch"

    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.kitchen_display_gallery_now_showing_playlist", "option": "My images"},
        blocking=True,
    )
    assert hass.states.get("select.kitchen_display_gallery_now_showing_playlist").state == "My images"


async def test_schedule_rule(
    hass: HomeAssistant, gallery, screen, upload_calls, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    """A schedule rule switches playlist at the set time."""
    _, call = await _ws(hass_ws_client, hass)
    morning = await call("playlist/create", name="Morning", interval=0)
    await call("playlist/add_items", playlist_id=morning["id"], items=[{"media_content_id": media_id("green")}])
    freezer.move_to(dt_util.as_utc(dt_util.now().replace(hour=6, minute=59, second=50)))
    today = dt_util.now().weekday()
    await call(
        "screen/update",
        device_id=screen.id,
        schedule=[{"time": "07:00", "days": [today], "playlist_id": morning["id"]}],
    )
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass)
    await _settle(hass)
    assert upload_calls[-1].data["image"]["media_content_id"] == media_id("green")
    assert hass.states.get("select.kitchen_display_gallery_now_showing_playlist").state == "Morning"


async def test_upload_thumbnail_preview(
    hass: HomeAssistant, gallery, screen, media_dir: Path, hass_client
) -> None:
    """Upload from the browser, then fetch a thumbnail and a dithered preview."""
    client = await hass_client()
    manager = gallery.runtime_data
    playlist_id = next(iter(manager.store.playlists))
    buf = io.BytesIO()
    Image.new("RGB", (640, 480), (250, 200, 0)).save(buf, "PNG")
    import aiohttp

    form = aiohttp.FormData()
    form.add_field("playlist_id", playlist_id)
    form.add_field("file", buf.getvalue(), filename="My Photo.png", content_type="image/png")
    form.add_field("file", b"not an image", filename="bad.png", content_type="image/png")
    resp = await client.post("/api/opendisplay_gallery/upload", data=form)
    assert resp.status == 200, await resp.text()
    body = await resp.json()
    assert len(body["items"]) == 1 and len(body["errors"]) == 1
    item = body["items"][0]
    assert item["media_content_id"] == "media-source://media_source/local/opendisplay_gallery/My_Photo.png"
    assert (media_dir / "opendisplay_gallery" / "My_Photo.png").exists()
    assert manager.store.playlists[playlist_id]["items"][0]["id"] == item["id"]

    resp = await client.get(
        "/api/opendisplay_gallery/thumbnail", params={"media_content_id": item["media_content_id"], "size": 128}
    )
    assert resp.status == 200
    thumb = Image.open(io.BytesIO(await resp.read()))
    assert max(thumb.size) == 128

    resp = await client.get(
        "/api/opendisplay_gallery/preview",
        params={"device_id": screen.id, "media_content_id": media_id("red"), "fit": "contain"},
    )
    assert resp.status == 200
    preview = Image.open(io.BytesIO(await resp.read()))
    assert preview.size == (800, 480)  # fallback size without a live device

    resp = await client.get("/api/opendisplay_gallery/thumbnail", params={"media_content_id": "media-source://media_source/local/nope.jpg"})
    assert resp.status == 404


async def test_delete_playlist_clears_screen(hass: HomeAssistant, gallery, screen, hass_ws_client) -> None:
    """Deleting the active playlist leaves the screen without one."""
    _, call = await _ws(hass_ws_client, hass)
    state = await _first_state(hass_ws_client, hass)
    await call("playlist/delete", playlist_id=state["playlists"][0]["id"])
    state = await _first_state(hass_ws_client, hass)
    assert [p["name"] for p in state["playlists"]] == ["Dashboard"]
    assert state["screens"][0]["playlist_id"] is None
    assert hass.states.get("select.kitchen_display_gallery_now_showing_playlist").state == "unknown"


async def test_new_screen_discovered(hass: HomeAssistant, gallery, upload_calls) -> None:
    """A screen added after setup gets entities automatically."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain="opendisplay", unique_id="11:22:33:44:55:66")
    entry.add_to_hass(hass)
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        connections={(dr.CONNECTION_BLUETOOTH, "11:22:33:44:55:66")},
        name="Hall display",
    )
    await _settle(hass)
    assert hass.states.get("select.hall_display_gallery_now_showing_playlist") is not None


async def test_unload(hass: HomeAssistant, gallery) -> None:
    """The entry unloads cleanly."""
    assert await hass.config_entries.async_unload(gallery.entry_id)
    await _settle(hass)


async def test_applied_settings_are_remembered(
    hass: HomeAssistant, gallery, screen, upload_calls, hass_ws_client
) -> None:
    """Now Showing keeps the settings an image was actually sent with."""
    _, call = await _ws(hass_ws_client, hass)
    state = await _first_state(hass_ws_client, hass)
    playlist_id = state["playlists"][0]["id"]
    await call("playlist/add_items", playlist_id=playlist_id, items=[{"media_content_id": media_id("red")}])
    await call("screen/set_playlist", device_id=screen.id, playlist_id=playlist_id)
    await _settle(hass)
    await call("image/update", media_content_id=media_id("red"), fit="stretch")
    state = await _first_state(hass_ws_client, hass)
    assert state["screens"][0]["current"]["applied"]["fit"] == "cover"
    await call("screen/refresh", device_id=screen.id)
    await _settle(hass)
    state = await _first_state(hass_ws_client, hass)
    assert state["screens"][0]["current"]["applied"]["fit"] == "stretch"
    assert upload_calls[-1].data["fit_mode"] == "stretch"


async def test_battery_entities_found(hass: HomeAssistant, screen, hass_ws_client) -> None:
    """The card is told which sensors hold the screen's battery level and voltage."""
    ent_reg = er.async_get(hass)
    entry_id = next(iter(hass.config_entries.async_entries("opendisplay"))).entry_id
    ent_reg.async_get_or_create(
        "sensor", "opendisplay", "AA:BB:CC:DD:EE:FF-battery",
        device_id=screen.id, config_entry=hass.config_entries.async_get_entry(entry_id),
        original_device_class="battery", suggested_object_id="kitchen_battery",
    )
    ent_reg.async_get_or_create(
        "sensor", "opendisplay", "AA:BB:CC:DD:EE:FF-battery_voltage",
        device_id=screen.id, config_entry=hass.config_entries.async_get_entry(entry_id),
        original_device_class="voltage", suggested_object_id="kitchen_battery_voltage",
    )
    ent_reg.async_get_or_create(
        "sensor", "opendisplay", "AA:BB:CC:DD:EE:FF-temperature",
        device_id=screen.id, config_entry=hass.config_entries.async_get_entry(entry_id),
        original_device_class="temperature", suggested_object_id="kitchen_temperature",
    )
    # Set up the gallery after the sensors exist.
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    assert await async_setup_component(hass, "http", {})
    gallery = MockConfigEntry(domain=DOMAIN)
    gallery.add_to_hass(hass)
    assert await hass.config_entries.async_setup(gallery.entry_id)
    await _settle(hass)

    state = await _first_state(hass_ws_client, hass)
    assert state["screens"][0]["battery_entity_id"] == "sensor.kitchen_battery"
    assert state["screens"][0]["battery_voltage_entity_id"] == "sensor.kitchen_battery_voltage"


async def test_no_battery_entities(hass: HomeAssistant, gallery, screen, hass_ws_client) -> None:
    """Mains-powered screens have no battery sensor."""
    state = await _first_state(hass_ws_client, hass)
    assert state["screens"][0]["battery_entity_id"] is None
