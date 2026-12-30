"""Prepare photos for colour e-paper: crop position and the e-paper "look".

The look is a tone and colour treatment, worked out on a Seeed 7.3" Spectra 6
panel (the "Edwardian Christmas" settings are the defaults):

1. Tone, in CIELAB lightness: levels (black and white points), a brightness
   lift (chosen from the photo's own brightness, unless set by hand) and
   midtone curve, local contrast and sharpening, a white ceiling just
   below paper white, and colour that follows the brightness lift.
2. Colour: pinks, burgundies and purples are pushed towards the panel's red,
   and yellow/blue (and to a lesser degree red/green) is reduced in the
   highlights, where the panel's yellow ink otherwise swamps pale tones.

The result is not dithered: the OpenDisplay upload does that.

Only numpy and Pillow are used (both come with the OpenDisplay integration).
"""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image

# name: (default, minimum, maximum)
PARAMS: dict[str, tuple[float, float, float]] = {
    "auto_lift": (1.0, 0.0, 1.0),  # 1 = choose the lift from the photo, 0 = use "lift"
    "lift": (2.8, 1.0, 4.0),  # brightness; 1 = none, 2.8 suits a very dark photo
    "midtones": (0.87, 0.5, 1.5),  # extra midtone lift (gamma); 1 = none
    "black_point": (0.03, 0.0, 0.3),  # lightness mapped to black (0-1)
    "white_point": (0.90, 0.6, 1.0),  # lightness mapped to white (0-1)
    "local_contrast": (0.25, 0.0, 1.0),  # 0 = none
    "sharpen": (0.7, 0.0, 2.0),  # 0 = none
    "keep_yellow": (0.62, 0.0, 1.0),  # yellow/blue kept in highlights; 1 = all
    "keep_red": (0.95, 0.0, 1.0),  # red/green kept in highlights; 1 = all
    "red_shift": (0.75, 0.0, 2.0),  # pinks/purples towards red; 0 = off
}
DEFAULTS: dict[str, float] = {name: spec[0] for name, spec in PARAMS.items()}

# Fixed parts of the treatment, sized for an 800x480 panel.
LOCAL_CONTRAST_RADIUS = 14
SHARPEN_RADIUS = 1.0
WHITE_CEILING = 0.97
MAX_CHROMA_BOOST = 1.7
# Automatic lift brings the photo's median lightness (after levels) to this,
# which gives the hand-tuned 2.8 for a very dark photo (median lightness ~25)
# and next to no lift for a well exposed one.
AUTO_LIFT_TARGET = 0.6
SWITCHES = ("auto_lift",)  # on/off settings: 0 or 1


# ------------------------------------------------------------------ settings


def normalize_optimise(value: Any) -> dict[str, float] | None:
    """The look's settings with defaults filled in, or None when it's off.

    ``True`` means the defaults; a dict overrides some of them.
    """
    if not value:
        return None
    given = value if isinstance(value, dict) else {}
    result = {}
    for name, (default, low, high) in PARAMS.items():
        try:
            number = float(given.get(name, default))
        except (TypeError, ValueError):
            number = default
        number = min(high, max(low, number))
        result[name] = float(round(number)) if name in SWITCHES else round(number, 4)
    return result


def normalize_focus(value: Any) -> tuple[float, float] | None:
    """Crop position (0-1 across, 0-1 down), or None for the centre."""
    try:
        x, y = (min(1.0, max(0.0, float(v))) for v in value)
    except (TypeError, ValueError):
        return None
    if abs(x - 0.5) < 0.005 and abs(y - 0.5) < 0.005:
        return None
    return (round(x, 3), round(y, 3))


def to_param(optimise: dict[str, float] | None) -> str:
    """Compact form for URLs: "off", or the values in PARAMS order."""
    if not optimise:
        return "off"
    return ",".join(f"{optimise[name]:g}" for name in PARAMS)


def from_param(text: str) -> dict[str, float] | None:
    """Parse ``to_param``'s output. Raises ValueError when malformed."""
    if text in ("", "off", "0"):
        return None
    values = [float(v) for v in text.split(",")]
    if len(values) != len(PARAMS):
        raise ValueError("wrong number of values")
    return normalize_optimise(dict(zip(PARAMS, values, strict=True)))


def cache_key(optimise: dict[str, float] | None, focus: tuple[float, float] | None) -> tuple:
    """Hashable form of the preparation, for cache keys."""
    return (to_param(optimise), focus)


def needs_preparing(optimise: Any, focus: Any, fit: str) -> bool:
    """True when the photo must be changed before it's sent."""
    return bool(optimise) or (fit == "cover" and focus is not None)


# --------------------------------------------------------------- preparation


def prepare(
    image: Image.Image,
    frame: tuple[int, int],
    fit: str,
    optimise: dict[str, float] | None,
    focus: tuple[float, float] | None,
) -> Image.Image:
    """Crop (at the crop position) and apply the look, ready for the upload.

    ``frame`` is the screen's size in the photo's own orientation. With *Crop to
    fill* the photo is cropped to the frame's shape here, so the upload only has
    to scale it. The look is applied at about the screen's resolution, as its
    radii are tuned for it.
    """
    if image.mode in ("RGBA", "LA", "PA", "P"):
        rgba = image.convert("RGBA")
        image = Image.new("RGB", image.size, "white")
        image.paste(rgba, mask=rgba)  # transparency on white, as on paper
    else:
        image = image.convert("RGB")
    if fit == "cover":
        image = crop_to_shape(image, frame, focus or (0.5, 0.5))
    if not optimise:
        return image
    image = _scale_for(image, frame, fit)
    rgb = np.asarray(image, dtype=np.float64) / 255.0
    # Each stage ends in displayable 8-bit colour, which clips colours the
    # tone stage pushed out of gamut before the colour stage sees them.
    rgb = _to_8bit(lab_to_rgb(_tone(rgb_to_lab(rgb), optimise)))
    rgb = _to_8bit(lab_to_rgb(_colour(rgb_to_lab(rgb), optimise)))
    return Image.fromarray((rgb * 255).astype(np.uint8))


def _to_8bit(rgb: np.ndarray) -> np.ndarray:
    return (np.clip(rgb, 0.0, 1.0) * 255).round() / 255


def crop_to_shape(image: Image.Image, frame: tuple[int, int], focus: tuple[float, float]) -> Image.Image:
    """Crop to the frame's shape (never stretching), at the crop position."""
    width, height = image.size
    ratio = frame[0] / frame[1]
    if width / height > ratio:
        crop_w, crop_h = round(height * ratio), height
    else:
        crop_w, crop_h = width, round(width / ratio)
    if (crop_w, crop_h) == (width, height):
        return image
    x = round((width - crop_w) * focus[0])
    y = round((height - crop_h) * focus[1])
    return image.crop((x, y, x + crop_w, y + crop_h))


def _scale_for(image: Image.Image, frame: tuple[int, int], fit: str) -> Image.Image:
    """Scale to the size it will have on the screen."""
    if fit == "crop":  # centred without scaling
        return image
    sx, sy = frame[0] / image.width, frame[1] / image.height
    scale = min(sx, sy) if fit == "contain" else max(sx, sy)
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    if size == image.size:
        return image
    return image.resize(size, Image.Resampling.LANCZOS)


def auto_lift(lightness: np.ndarray, midtones: float) -> float:
    """The lift that brings the median lightness (0-1, after levels) to the target.

    Solves (1 - (1 - median) ** lift) ** midtones = target for lift.
    """
    _, low, high = PARAMS["lift"]
    median = float(np.median(lightness))
    if median >= 1.0:
        return low
    if median <= 0.0:
        return high
    reach = 1 - AUTO_LIFT_TARGET ** (1 / max(midtones, 0.01))
    if reach <= 0:
        return high
    return round(min(high, max(low, np.log(reach) / np.log(1 - median))), 2)


def _levels(lab: np.ndarray, o: dict[str, float]) -> np.ndarray:
    return np.clip(
        (lab[..., 0] / 100 - o["black_point"]) / max(o["white_point"] - o["black_point"], 0.01),
        0.0,
        1.0,
    )


def chosen_lift(image: Image.Image, frame: tuple[int, int], fit: str, optimise: dict[str, float]) -> float:
    """The lift the look uses for this photo (the automatic one, or the setting)."""
    if not optimise.get("auto_lift"):
        return optimise["lift"]
    image = prepare(image, frame, fit, None, None)
    image.thumbnail((200, 200))
    lab = rgb_to_lab(np.asarray(image, dtype=np.float64) / 255.0)
    return auto_lift(_levels(lab, optimise), optimise["midtones"])


def _tone(lab: np.ndarray, o: dict[str, float]) -> np.ndarray:
    lightness = _levels(lab, o)
    lift = auto_lift(lightness, o["midtones"]) if o.get("auto_lift") else o["lift"]
    t = (1 - (1 - lightness) ** lift) ** o["midtones"]
    t = t + o["local_contrast"] * (t - gaussian_blur(t, LOCAL_CONTRAST_RADIUS))
    t = t + o["sharpen"] * (t - gaussian_blur(t, SHARPEN_RADIUS))
    t = np.clip(t, 0.0, 1.0) * WHITE_CEILING
    boost = np.clip((t + 0.05) / (lightness + 0.05), 1.0, MAX_CHROMA_BOOST)
    out = lab.copy()
    out[..., 0] = t * 100
    out[..., 1] *= boost
    out[..., 2] *= boost
    return out


def _colour(lab: np.ndarray, o: dict[str, float]) -> np.ndarray:
    out = lab.copy()
    highlights = np.clip(out[..., 0] / 100 * 1.6 - 0.3, 0.0, 1.0)  # 0 in shadows, 1 in highlights
    a = out[..., 1]
    if o["red_shift"] > 0:
        # Reddish colours with a blue cast (pink, burgundy, purple) move towards red.
        out[..., 2] = np.maximum(out[..., 2], np.where(a > 10, (a - 10) * o["red_shift"], -np.inf))
    out[..., 1] *= 1 - (1 - o["keep_red"]) * highlights
    out[..., 2] *= 1 - (1 - o["keep_yellow"]) * highlights
    return out


# ------------------------------------------------------------- colour maths
# sRGB (D65) <-> CIELAB, as scikit-image computes it.

_RGB_TO_XYZ = np.array(
    [
        [0.412453, 0.357580, 0.180423],
        [0.212671, 0.715160, 0.072169],
        [0.019334, 0.119193, 0.950227],
    ]
)
_XYZ_TO_RGB = np.linalg.inv(_RGB_TO_XYZ)
_WHITE = np.array([0.95047, 1.0, 1.08883])


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0-1) to CIELAB."""
    linear = np.where(rgb > 0.04045, ((rgb + 0.055) / 1.055) ** 2.4, rgb / 12.92)
    xyz = linear @ _RGB_TO_XYZ.T / _WHITE
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack(
        (116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])),
        axis=-1,
    )


def lab_to_rgb(lab: np.ndarray) -> np.ndarray:
    """CIELAB to sRGB (0-1, not clipped)."""
    fy = (lab[..., 0] + 16) / 116
    fx = lab[..., 1] / 500 + fy
    fz = np.maximum(fy - lab[..., 2] / 200, 0.0)
    f = np.stack((fx, fy, fz), axis=-1)
    xyz = np.where(f > 0.2068966, f**3, (f - 16 / 116) / 7.787) * _WHITE
    linear = xyz @ _XYZ_TO_RGB.T
    return np.where(
        linear > 0.0031308,
        1.055 * np.power(np.maximum(linear, 0.0031308), 1 / 2.4) - 0.055,
        12.92 * linear,
    )


def gaussian_blur(values: np.ndarray, sigma: float) -> np.ndarray:
    """2-D Gaussian blur with mirrored edges (as scipy's gaussian_filter)."""
    radius = int(4.0 * sigma + 0.5)
    offsets = np.arange(-radius, radius + 1)
    kernel = np.exp(-0.5 * (offsets / sigma) ** 2)
    kernel /= kernel.sum()
    result = values
    for axis in (0, 1):
        moved = np.moveaxis(result, axis, 0)
        padded = np.pad(moved, [(radius, radius), (0, 0)], mode="symmetric")
        length = moved.shape[0]
        blurred = np.zeros_like(moved)
        for start, weight in enumerate(kernel):
            blurred += weight * padded[start : start + length]
        result = np.moveaxis(blurred, 0, axis)
    return result
