"""Dithered previews use py-opendisplay with the screen's real configuration."""

from __future__ import annotations

import io
from unittest.mock import MagicMock

from opendisplay.models.config import DisplayConfig, GlobalConfig
from PIL import Image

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


def _render(rotation: int, fit: str = "cover") -> Image.Image:
    source = Image.linear_gradient("L").resize((1200, 900)).convert("RGB")
    info = ScreenInfo(800, 480, "BWGBRY", _spectra6_config())
    data = _render_preview(source, info, fit, rotation, "burkes", None)
    return Image.open(io.BytesIO(data)).convert("RGB")


def test_spectra6_preview_uses_six_colours() -> None:
    """The preview is the panel size and only uses the panel's inks."""
    preview = _render(0)
    assert preview.size == (800, 480)
    colours = preview.getcolors(maxcolors=4096)
    assert colours is not None and 2 <= len(colours) <= 6


def test_portrait_mount_preview_faces_viewer() -> None:
    """A screen mounted at 90 degrees previews in portrait."""
    assert _render(90).size == (480, 800)
