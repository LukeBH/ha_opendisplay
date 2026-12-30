"""Dithered previews use py-opendisplay with the screen's real configuration."""

from __future__ import annotations

import io
from unittest.mock import MagicMock

from opendisplay.models.config import DisplayConfig, GlobalConfig
from PIL import Image, ImageStat

from custom_components.opendisplay_gallery.media import ScreenInfo, _render_preview


def _spectra6_config(rotation: int = 0) -> GlobalConfig:
    display = DisplayConfig(
        instance_number=0,
        display_technology=0,
        panel_ic_type=0,
        pixel_width=800,
        pixel_height=480,
        active_width_mm=163,
        active_height_mm=98,
        tag_type=0,
        rotation=rotation,
        reset_pin=0xFF,
        busy_pin=0xFF,
        dc_pin=0xFF,
        cs_pin=0xFF,
        data_pin=0,
        partial_update_support=0,
        color_scheme=4,  # BWGBRY (Spectra 6)
        transmission_modes=0,
        clk_pin=0,
        reserved_pins=b"\x00" * 7,
        full_update_mC=0,
    )
    return GlobalConfig(system=MagicMock(), manufacturer=MagicMock(), power=MagicMock(), displays=[display])


import pytest


@pytest.fixture(autouse=True)
def no_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail if the simple fallback is used instead of the library."""

    def _fail(*args, **kwargs):
        raise AssertionError("fallback preview used")

    monkeypatch.setattr("custom_components.opendisplay_gallery.media._fallback_preview", _fail)


def _render(rotation: int, fit: str = "cover", mount: int = 0, upright: bool = False) -> Image.Image:
    """Render a vertical gradient (dark at the top, light at the bottom)."""
    source = Image.linear_gradient("L").resize((1200, 900)).convert("RGB")
    info = ScreenInfo(800, 480, "BWGBRY", _spectra6_config())
    data = _render_preview(source, info, fit, rotation, "burkes", None, mount, upright)
    return Image.open(io.BytesIO(data)).convert("RGB")


def test_spectra6_preview_uses_six_colours() -> None:
    """The preview is the panel size and only uses the panel's inks."""
    preview = _render(0)
    assert preview.size == (800, 480)
    colours = preview.getcolors(maxcolors=4096)
    assert colours is not None and 2 <= len(colours) <= 6


def test_portrait_mount_preview_faces_viewer() -> None:
    """A screen mounted at 90 degrees previews in portrait."""
    assert _render(90, mount=90).size == (480, 800)


def _mean(image: Image.Image, box: tuple[int, int, int, int]) -> float:
    return ImageStat.Stat(image.crop(box).convert("L")).mean[0]


def test_image_rotation_keeps_screen_frame() -> None:
    """Rotating an image turns it inside the frame; the frame keeps the screen's shape."""
    preview = _render(90)
    assert preview.size == (800, 480)
    # Turned clockwise: the gradient's dark top is now on the right.
    assert _mean(preview, (700, 0, 800, 480)) < _mean(preview, (0, 0, 100, 480)) - 50


def test_image_rotation_on_mounted_screen() -> None:
    """With a portrait mount, an image rotated 90 degrees still fills a portrait frame."""
    preview = _render(180, mount=90)
    assert preview.size == (480, 800)
    assert _mean(preview, (380, 0, 480, 800)) < _mean(preview, (0, 0, 100, 800)) - 50


@pytest.mark.parametrize("fit", ["cover", "contain", "stretch", "crop"])
def test_image_rotation_follows_fit(fit: str) -> None:
    """Every fit mode fills the screen frame after rotating the image."""
    preview = _render(90, fit=fit)
    assert preview.size == (800, 480)


@pytest.mark.parametrize(("rotation", "mount", "size"), [(90, 0, (480, 800)), (270, 0, (480, 800)), (180, 90, (800, 480)), (90, 90, (480, 800))])
def test_upright_preview(rotation: int, mount: int, size: tuple[int, int]) -> None:
    """An upright preview shows the image the right way up, in a frame turned to match."""
    preview = _render(rotation, mount=mount, upright=True)
    assert preview.size == size
    width, height = size
    # The gradient's dark top is at the top again.
    assert _mean(preview, (0, 0, width, 60)) < _mean(preview, (0, height - 60, width, height)) - 50
