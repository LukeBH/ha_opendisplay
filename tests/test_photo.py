"""Preparing photos for e-paper: the e-paper look and the crop position."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from custom_components.opendisplay_gallery import photo
from custom_components.opendisplay_gallery.store import _migrate_image

from .conftest import DOMAIN, media_id
from .test_dashboard import _state, _ws

FIXTURES = Path(__file__).parent / "fixtures"


def _pixels(image: Image.Image) -> np.ndarray:
    return np.asarray(image.convert("RGB"), dtype=int)


# ------------------------------------------------------------------ the look


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        ({"auto_lift": 0}, "photo_expected.png"),
        ({"auto_lift": 0, "lift": 1.6, "red_shift": 0}, "photo_expected_no_red_shift.png"),
    ],
)
def test_matches_reference(settings, expected: str) -> None:
    """The look matches the original script (scipy + scikit-image), whose output is saved here."""
    source = Image.open(FIXTURES / "photo_input.png")
    result = photo.prepare(source, source.size, "cover", photo.normalize_optimise(settings), None)
    diff = np.abs(_pixels(result) - _pixels(Image.open(FIXTURES / expected)))
    assert diff.max() <= 1


def test_auto_lift() -> None:
    """Automatic lift gives a dark photo a lot of lift and a bright one little."""
    settings = photo.normalize_optimise(True)
    assert settings["auto_lift"] == 1.0
    frame = (200, 120)

    def lift_for(level: int) -> float:
        rng = np.random.default_rng(1)
        noise = rng.normal(level, 20, (120, 200, 3)).clip(0, 255).astype("uint8")
        return photo.chosen_lift(Image.fromarray(noise), frame, "cover", settings)

    dark, normal = lift_for(60), lift_for(130)
    assert 2.3 <= dark <= 3.3  # about the hand-tuned 2.8 for a very dark photo
    assert normal < 1.4
    assert photo.chosen_lift(Image.new("RGB", (10, 10)), frame, "cover", settings) == 4.0
    assert photo.chosen_lift(Image.new("RGB", (10, 10), "white"), frame, "cover", settings) == 1.0
    fixed = {**settings, "auto_lift": 0.0, "lift": 1.7}
    assert photo.chosen_lift(Image.new("RGB", (10, 10)), frame, "cover", fixed) == 1.7

    # The automatic look matches the look with that lift set by hand.
    source = Image.open(FIXTURES / "photo_input.png")
    chosen = photo.chosen_lift(source, source.size, "cover", settings)
    auto = photo.prepare(source, source.size, "cover", settings, None)
    by_hand = photo.prepare(source, source.size, "cover", {**fixed, "lift": chosen}, None)
    assert np.abs(_pixels(auto) - _pixels(by_hand)).mean() < 1.5


def test_colour_conversion() -> None:
    """sRGB <-> CIELAB round-trips and matches known values."""
    red = photo.rgb_to_lab(np.array([[[1.0, 0.0, 0.0]]]))[0, 0]
    assert red == pytest.approx([53.24, 80.09, 67.20], abs=0.02)
    rgb = np.random.default_rng(3).random((8, 8, 3))
    assert photo.lab_to_rgb(photo.rgb_to_lab(rgb)) == pytest.approx(rgb, abs=1e-6)


def test_blur() -> None:
    """The blur keeps flat areas flat and spreads a point evenly."""
    flat = np.full((20, 30), 0.4)
    assert photo.gaussian_blur(flat, 3) == pytest.approx(flat)
    point = np.zeros((41, 41))
    point[20, 20] = 1
    blurred = photo.gaussian_blur(point, 2)
    assert blurred.sum() == pytest.approx(1)
    assert blurred[20, 18] == pytest.approx(blurred[18, 20]) == pytest.approx(blurred[22, 20])


def test_settings() -> None:
    """Settings are filled in, clamped and passed in URLs."""
    assert photo.normalize_optimise(None) is None
    assert photo.normalize_optimise(True) == photo.DEFAULTS
    custom = photo.normalize_optimise({"lift": 9, "sharpen": "x"})
    assert custom["lift"] == 4.0 and custom["sharpen"] == photo.DEFAULTS["sharpen"]
    assert photo.from_param(photo.to_param(custom)) == custom
    assert photo.from_param("off") is None
    with pytest.raises(ValueError):
        photo.from_param("1,2")
    assert photo.normalize_focus([0.5, 0.5]) is None
    assert photo.normalize_focus(["0.2", 2]) == (0.2, 1.0)
    assert photo.normalize_focus("nonsense") is None


def test_crop_position() -> None:
    """With Crop to fill, the crop position chooses which part is kept."""
    image = Image.new("RGB", (300, 100), "white")
    image.paste((255, 0, 0), (0, 0, 100, 100))  # red on the left
    left = photo.prepare(image, (100, 100), "cover", None, (0.0, 0.5))
    right = photo.prepare(image, (100, 100), "cover", None, (1.0, 0.5))
    assert left.size == right.size == (100, 100)
    assert left.getpixel((50, 50)) == (255, 0, 0)
    assert right.getpixel((50, 50)) == (255, 255, 255)
    # Other fits are left for the upload to do.
    assert photo.prepare(image, (100, 100), "contain", None, (0.0, 0.5)).size == (300, 100)
    assert not photo.needs_preparing(None, (0.0, 0.5), "contain")


def test_old_sliders_migrate() -> None:
    """Photos adjusted with 0.5.0's sliders get the e-paper look."""
    assert _migrate_image({"fit": "contain", "saturation": 1.4, "auto_levels": True}) == {
        "fit": "contain",
        "optimise": photo.DEFAULTS,
    }
    assert _migrate_image({"brightness": 1.0, "auto_levels": False}) == {}
    assert _migrate_image({"rotation": 90}) == {"rotation": 90}
    # Optimised before automatic lift: keeps the lift that was set.
    before = {**photo.DEFAULTS, "lift": 2.1}
    del before["auto_lift"]
    assert _migrate_image({"optimise": before})["optimise"]["auto_lift"] == 0.0


# ----------------------------------------------------------- in the gallery


async def test_optimised_photo_is_sent(
    hass: HomeAssistant,
    gallery,
    screen: dr.DeviceEntry,
    upload_calls,
    media_dir: Path,
    hass_ws_client,
    hass_client,
) -> None:
    """An optimised photo is sent as a prepared copy; previews follow the settings being tried."""
    _, call = await _ws(hass_ws_client, hass)
    state = await _state(hass_ws_client, hass)
    assert state["options"]["optimise"]["lift"] == [2.8, 1.0, 4.0]
    assert state["options"]["optimise"]["auto_lift"] == [1.0, 0.0, 1.0]
    settings = await call(
        "image/update", media_content_id=media_id("green"), optimise=True, focus=[0.2, 0.5]
    )
    assert settings["optimise"] == photo.DEFAULTS
    assert settings["focus"] == [0.2, 0.5]
    await hass.services.async_call(
        DOMAIN,
        "show_image",
        {"device_id": screen.id, "image": {"media_content_id": media_id("green")}},
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    sent = upload_calls[0].data["image"]
    assert sent["media_content_id"].endswith(f"/opendisplay_gallery/.screens/{screen.id}.png")
    prepared = Image.open(media_dir / "opendisplay_gallery" / ".screens" / f"{screen.id}.png")
    assert prepared.size == (800, 480)  # cropped to the screen's shape and scaled for it
    state = await _state(hass_ws_client, hass)
    assert state["screens"][0]["current"]["applied"]["optimise"]["lift"] == 2.8
    # The card shows the lift that automatic lift picks.
    chosen = await call("image/lift", device_id=screen.id, media_content_id=media_id("green"))
    assert 1.0 <= chosen["lift"] <= 4.0

    client = await hass_client()
    base = {"device_id": screen.id, "media_content_id": media_id("green"), "dither_mode": "none"}
    plain = await client.get(f"/api/{DOMAIN}/preview", params={**base, "optimise": "off"})
    tried = await client.get(
        f"/api/{DOMAIN}/preview",
        params={**base, "optimise": photo.to_param(photo.normalize_optimise({"lift": 1.2}))},
    )
    assert plain.status == tried.status == 200
    assert await plain.read() != await tried.read()
    assert Image.open(io.BytesIO(await tried.read())).size == (800, 480)
    bad = await client.get(f"/api/{DOMAIN}/preview", params={**base, "optimise": "1,2"})
    assert bad.status == 400

    # The action changes single settings, or turns the look off.
    await hass.services.async_call(
        DOMAIN,
        "optimise_photo",
        {"image": {"media_content_id": media_id("green")}, "lift": 1.5, "crop_y": 0},
        blocking=True,
    )
    state = await _state(hass_ws_client, hass)
    stored = state["images"][media_id("green")]
    assert stored["optimise"]["lift"] == 1.5
    assert stored["optimise"]["auto_lift"] == 0.0  # a lift given by hand replaces the automatic one
    assert stored["optimise"]["keep_yellow"] == photo.DEFAULTS["keep_yellow"]
    assert stored["focus"] == [0.2, 0.0]
    await hass.services.async_call(
        DOMAIN,
        "optimise_photo",
        {"image": {"media_content_id": media_id("green")}, "enabled": False, "reset": True},
        blocking=True,
    )
    await call("screen/refresh", device_id=screen.id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert upload_calls[-1].data["image"]["media_content_id"] == media_id("green")
    state = await _state(hass_ws_client, hass)
    assert media_id("green") not in state["images"]


async def test_optimise_playlist(
    hass: HomeAssistant, gallery, screen: dr.DeviceEntry, hass_ws_client
) -> None:
    """A whole playlist can be optimised at once; dashboard pages are skipped."""
    _, call = await _ws(hass_ws_client, hass)
    state = await _state(hass_ws_client, hass)
    playlist = state["playlists"][0]
    photos = [media_id(n) for n in ("red", "green", "blue")]
    await call(
        "playlist/add_items",
        playlist_id=playlist["id"],
        items=[{"media_content_id": m} for m in photos]
        + [{"media_content_id": f"{DOMAIN}://dashboard/lovelace/0", "title": "Home"}],
    )
    custom = {**photo.DEFAULTS, "auto_lift": 0.0, "lift": 1.9}
    await call("image/update", media_content_id=photos[0], optimise=custom)

    result = await call("playlist/optimise", playlist_id=playlist["id"], enabled=True)
    assert result == {"photos": len(photos)}
    images = (await _state(hass_ws_client, hass))["images"]
    assert images[photos[0]]["optimise"] == custom  # kept its own settings
    assert all(images[m]["optimise"] == photo.DEFAULTS for m in photos[1:])
    assert f"{DOMAIN}://dashboard/lovelace/0" not in images

    response = await hass.services.async_call(
        DOMAIN, "optimise_playlist", {"playlist": playlist["name"], "reset": True},
        blocking=True, return_response=True,
    )
    assert response == {"photos": len(photos)}
    images = (await _state(hass_ws_client, hass))["images"]
    assert images[photos[0]]["optimise"] == photo.DEFAULTS

    await call("playlist/optimise", playlist_id=playlist["id"], enabled=False)
    images = (await _state(hass_ws_client, hass))["images"]
    assert not any(m in images for m in photos)
