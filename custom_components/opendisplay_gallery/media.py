"""Image loading, thumbnails, previews and uploads."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import timedelta
import io
import logging
from pathlib import Path
import re
import time
from typing import Any
from urllib.parse import unquote
import uuid

import aiohttp
from PIL import Image, ImageEnhance, ImageOps, UnidentifiedImageError

from homeassistant.components.http.auth import async_sign_path
from homeassistant.components.media_source import async_resolve_media
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import get_url

from .compat import device_entry_ids
from .ai import is_ai
from .const import (
    ADJUST_KEYS,
    ADJUST_RANGE,
    AI_FOLDER,
    AI_SOURCE_MAX,
    AI_WORK_FOLDER,
    ALLOWED_UPLOAD_EXTENSIONS,
    DASHBOARD_CACHE_SECONDS,
    DASHBOARD_RENDER_FOLDER,
    OPENDISPLAY_DOMAIN,
    PREPARED_FOLDER,
)
from .renderer import DashboardRenderer, dashboard_path, is_dashboard

_LOGGER = logging.getLogger(__name__)

THUMB_CACHE_SIZE = 400
PREVIEW_CACHE_SIZE = 40
SOURCE_CACHE_SIZE = 8
MAX_WORKING_SIZE = 2400
DEFAULT_RENDER_SIZE = (800, 480)

# Fallback palettes used for previews when the library can't be used.
_SCHEME_COLORS: dict[str, list[tuple[int, int, int]]] = {
    "MONO": [(0, 0, 0), (255, 255, 255)],
    "BWR": [(0, 0, 0), (255, 255, 255), (200, 0, 0)],
    "BWY": [(0, 0, 0), (255, 255, 255), (230, 200, 0)],
    "BWRY": [(0, 0, 0), (255, 255, 255), (200, 0, 0), (230, 200, 0)],
    "BWGBRY": [
        (0, 0, 0),
        (255, 255, 255),
        (40, 120, 40),
        (30, 60, 160),
        (200, 0, 0),
        (230, 200, 0),
    ],
}


class _LRU(OrderedDict):
    """Tiny LRU cache."""

    def __init__(self, size: int) -> None:
        super().__init__()
        self._size = size

    def get(self, key: Any, default: Any = None) -> Any:
        if key in self:
            self.move_to_end(key)
            return self[key]
        return default

    def put(self, key: Any, value: Any) -> None:
        self[key] = value
        self.move_to_end(key)
        while len(self) > self._size:
            self.popitem(last=False)


@dataclass
class ScreenInfo:
    """What we know about a screen's panel."""

    width: int | None
    height: int | None
    color_scheme: str | None
    config: Any  # opendisplay GlobalConfig, when the device is loaded


class MediaHelper:
    """Image utilities shared by the manager, HTTP views and entities."""

    def __init__(
        self,
        hass: HomeAssistant,
        upload_folder: str,
        renderer: DashboardRenderer | None = None,
    ) -> None:
        """Initialise."""
        self.hass = hass
        self.upload_folder = upload_folder
        self.renderer = renderer
        self._thumbs = _LRU(THUMB_CACHE_SIZE)
        self._previews = _LRU(PREVIEW_CACHE_SIZE)
        self._sources = _LRU(SOURCE_CACHE_SIZE)

    # ------------------------------------------------------------ screen info

    def screen_info(self, device_id: str) -> ScreenInfo:
        """Return the panel size and colour scheme of an OpenDisplay device."""
        device = dr.async_get(self.hass).async_get(device_id)
        if device is None:
            return ScreenInfo(None, None, None, None)
        for entry_id in device_entry_ids(device):
            entry = self.hass.config_entries.async_get_entry(entry_id)
            if (
                entry is None
                or entry.domain != OPENDISPLAY_DOMAIN
                or entry.state is not ConfigEntryState.LOADED
            ):
                continue
            config = getattr(getattr(entry, "runtime_data", None), "device_config", None)
            displays = getattr(config, "displays", None)
            if not displays:
                continue
            display = displays[0]
            scheme = getattr(display, "color_scheme_enum", None)
            scheme_name = getattr(scheme, "name", None) or (
                str(scheme) if scheme is not None else None
            )
            width, height = display.pixel_width, display.pixel_height
            # Report the size as the viewer sees it (after the panel's own rotation).
            if getattr(display, "rotation", 0) in (1, 3, 90, 270):
                width, height = height, width
            return ScreenInfo(width, height, scheme_name, config)
        return ScreenInfo(None, None, None, None)

    # ------------------------------------------------------------- loading

    async def async_load(
        self, media_content_id: str, size: tuple[int, int] | None = None
    ) -> Image.Image:
        """Load an image from any media source (cached briefly).

        Dashboard pages are rendered at ``size`` (the screen's frame) and cached
        for a couple of minutes only, as their content changes.
        """
        key: Any = media_content_id
        if is_dashboard(media_content_id):
            size = size or DEFAULT_RENDER_SIZE
            key = (media_content_id, size, cache_bucket(media_content_id))
        if (cached := self._sources.get(key)) is not None:
            return cached.copy()
        if is_dashboard(media_content_id):
            data = await self.async_render_dashboard(media_content_id, size)
        elif is_ai(media_content_id):
            # An AI prompt item: its most recent image.
            data = await self._async_fetch_bytes(self.ai_latest_id(media_content_id))
        else:
            data = await self._async_fetch_bytes(media_content_id)
        image = await self.hass.async_add_executor_job(_open_limited, data)
        self._sources.put(key, image)
        return image.copy()

    async def async_render_dashboard(
        self, media_content_id: str, size: tuple[int, int]
    ) -> bytes:
        """Render a dashboard page with the configured renderer app."""
        if self.renderer is None:
            raise HomeAssistantError("No dashboard renderer is set up")
        return await self.renderer.async_render(
            dashboard_path(media_content_id), size[0], size[1]
        )

    async def _async_fetch_bytes(self, media_content_id: str) -> bytes:
        hass = self.hass
        # Camera / image entities: take a snapshot.
        for domain in ("camera", "image"):
            prefix = f"media-source://{domain}/"
            if media_content_id.startswith(prefix):
                component = __import__(
                    f"homeassistant.components.{domain}", fromlist=["async_get_image"]
                )
                snapshot = await component.async_get_image(
                    hass, media_content_id.removeprefix(prefix)
                )
                return snapshot.content

        media = await async_resolve_media(hass, media_content_id, None)
        if getattr(media, "path", None) is not None:
            try:
                return await hass.async_add_executor_job(Path(media.path).read_bytes)
            except FileNotFoundError as err:
                raise HomeAssistantError(f"Image not found: {media_content_id}") from err
        url = media.url
        if not url.startswith(("http://", "https://")):
            url = get_url(hass) + async_sign_path(
                hass, url, timedelta(minutes=5), use_content_user=True
            )
        session = async_get_clientsession(hass)
        try:
            async with session.get(url) as resp:
                resp.raise_for_status()
                return await resp.read()
        except aiohttp.ClientError as err:
            raise HomeAssistantError(f"Could not download image: {err}") from err

    # ---------------------------------------------------------- thumbnails

    async def async_thumbnail(self, media_content_id: str, size: int) -> bytes:
        """Return a JPEG thumbnail."""
        key = (media_content_id, size, cache_bucket(media_content_id))
        if (cached := self._thumbs.get(key)) is not None:
            return cached
        image = await self.async_load(media_content_id)
        data = await self.hass.async_add_executor_job(_thumbnail, image, size)
        self._thumbs.put(key, data)
        return data

    # ------------------------------------------------------------- previews

    async def async_preview(
        self,
        device_id: str,
        media_content_id: str,
        *,
        fit: str,
        rotation: int,
        dither_mode: str,
        tone_compression: float | None = None,
        mount_rotation: int = 0,
        adjust: dict[str, Any] | None = None,
    ) -> bytes:
        """Return a PNG showing how the image will look on the screen.

        ``rotation`` is the total rotation sent to the screen (mounting plus the
        image's own). The preview is drawn as the screen is seen once mounted,
        so the frame keeps the screen's shape and only the image's own rotation
        shows, fitted into that frame.
        """
        info = self.screen_info(device_id)
        key = (
            device_id,
            media_content_id,
            fit,
            rotation,
            mount_rotation,
            dither_mode,
            tone_compression,
            info.width,
            info.height,
            info.color_scheme,
            cache_bucket(media_content_id),
            adjust_key(adjust),
        )
        if (cached := self._previews.get(key)) is not None:
            return cached
        image = await self.async_load(
            media_content_id, render_size(info, rotation, mount_rotation)
        )
        data = await self.hass.async_add_executor_job(
            _render_preview,
            apply_adjustments(image, adjust),
            info,
            fit,
            rotation,
            dither_mode,
            tone_compression,
            mount_rotation,
        )
        self._previews.put(key, data)
        return data

    def invalidate(self, media_content_id: str | None = None) -> None:
        """Drop cached previews (e.g. after a settings change or a new render)."""
        if media_content_id is None:
            self._previews.clear()
            return
        for key in [k for k in self._previews if k[1] == media_content_id]:
            del self._previews[key]
        for key in [k for k in self._thumbs if k[0] == media_content_id]:
            del self._thumbs[key]
        for key in [k for k in self._sources if k == media_content_id or (isinstance(k, tuple) and k[0] == media_content_id)]:
            del self._sources[key]

    async def _async_save_image(
        self,
        subfolder: str,
        name: str,
        image_or_data: Image.Image | bytes,
        *,
        fmt: str = "PNG",
        max_size: int | None = None,
        unique: bool = False,
        error: str = "Not a valid image",
    ) -> str:
        """Save an image in the media library (under the upload folder); return its media id.

        Hidden subfolders (starting with ".") aren't listed by the media browser,
        but the official upload action reads them like any image.
        """
        key, folder = self.upload_target()
        folder = folder / subfolder

        def _write() -> str:
            image = image_or_data if isinstance(image_or_data, Image.Image) else _open_image(image_or_data)
            image = _flatten(image)
            if max_size and max(image.size) > max_size:
                image.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / name
            if unique and target.exists():
                stem, dot, ext = name.rpartition(".")
                target = folder / f"{stem}-{uuid.uuid4().hex[:6]}{dot}{ext}"
            out = io.BytesIO()
            image.save(out, fmt, **({"quality": 92} if fmt == "JPEG" else {}))
            target.write_bytes(out.getvalue())
            return target.name

        try:
            saved = await self.hass.async_add_executor_job(_write)
        except (UnidentifiedImageError, OSError) as err:
            raise HomeAssistantError(f"{error}: {err}") from err
        media_id = f"media-source://media_source/{key}/{self.upload_folder}/{subfolder}/{saved}"
        self.invalidate(media_id)
        return media_id

    async def async_save_render(self, device_id: str, data: bytes) -> str:
        """Save a rendered dashboard page for a screen; return its media id."""
        return await self._async_save_image(
            DASHBOARD_RENDER_FOLDER,
            f"{_slug(device_id)}.png",
            data,
            error="The dashboard renderer did not return an image",
        )

    async def async_save_adjusted(
        self, device_id: str, media_content_id: str, adjust: dict[str, Any]
    ) -> str:
        """Save a screen's photo with its adjustments applied; return its media id."""
        image = await self.async_load(media_content_id)
        image = await self.hass.async_add_executor_job(apply_adjustments, image, adjust)
        return await self._async_save_image(PREPARED_FOLDER, f"{_slug(device_id)}.png", image)

    # ------------------------------------------------------------------- AI

    def ai_latest_id(self, media_content_id: str) -> str:
        """Media id of the latest image of an AI prompt item."""
        key, _ = self.upload_target()
        name = _slug(media_content_id.rsplit("/", 1)[-1])
        return f"media-source://media_source/{key}/{self.upload_folder}/{AI_WORK_FOLDER}/{name}.png"

    async def async_save_ai_latest(self, media_content_id: str, data: bytes) -> str:
        """Keep the newest image of an AI prompt item; return its media id."""
        name = _slug(media_content_id.rsplit("/", 1)[-1])
        saved = await self._async_save_image(
            AI_WORK_FOLDER, f"{name}.png", data, error="The AI did not return an image"
        )
        self.invalidate(media_content_id)
        return saved

    async def async_save_generated(
        self, title: str, data: bytes | Image.Image
    ) -> dict[str, str]:
        """Save a generated image in the visible AI folder; return a playlist item."""
        stem = re.sub(r"[^A-Za-z0-9_-]+", "_", title).strip("_")[:50] or "ai_image"
        media_id = await self._async_save_image(
            AI_FOLDER, f"{stem}.png", data, unique=True, error="The AI did not return an image"
        )
        return {
            "media_content_id": media_id,
            "media_content_type": "image/png",
            "title": title[:80] or "AI image",
        }

    async def async_ai_source(self, media_content_id: str) -> str:
        """A local copy of a photo the AI can read as an attachment.

        AI Task only reads local files, so camera snapshots, remote media and
        large photos are saved (scaled down) to a hidden folder first.
        """
        image = await self.async_load(media_content_id)
        return await self._async_save_image(
            AI_WORK_FOLDER, "restyle_source.jpg", image, fmt="JPEG", max_size=AI_SOURCE_MAX
        )

    # -------------------------------------------------------------- uploads

    def upload_target(self) -> tuple[str, Path]:
        """Return (media dir key, absolute folder) for uploads."""
        media_dirs = self.hass.config.media_dirs
        if not media_dirs:
            raise HomeAssistantError("No media folder is configured in Home Assistant")
        key = "local" if "local" in media_dirs else next(iter(media_dirs))
        return key, Path(media_dirs[key]) / self.upload_folder

    async def async_save_upload(self, filename: str, data: bytes) -> dict[str, str]:
        """Validate and save an uploaded image into the media library."""
        key, folder = self.upload_target()
        name = _safe_filename(filename)
        if not name.lower().endswith(ALLOWED_UPLOAD_EXTENSIONS):
            raise HomeAssistantError(f"Unsupported file type: {filename}")

        def _write() -> str:
            _open_image(data)  # validates it really is an image
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / name
            if target.exists():
                stem, dot, ext = name.rpartition(".")
                target = folder / f"{stem}-{uuid.uuid4().hex[:6]}{dot}{ext}"
            target.write_bytes(data)
            return target.name

        try:
            saved = await self.hass.async_add_executor_job(_write)
        except (UnidentifiedImageError, OSError) as err:
            raise HomeAssistantError(f"Not a valid image: {filename}") from err
        ext = saved.rsplit(".", 1)[-1].lower()
        mime = {"jpg": "jpeg", "tif": "tiff"}.get(ext, ext)
        return {
            "media_content_id": f"media-source://media_source/{key}/{self.upload_folder}/{saved}",
            "media_content_type": f"image/{mime}",
            "title": saved.rsplit(".", 1)[0],
        }


# ---------------------------------------------------------------- helpers


def cache_bucket(media_content_id: str) -> int:
    """Time slot used in cache keys: dashboard pages go stale, images don't."""
    if is_dashboard(media_content_id):
        return int(time.monotonic() // DASHBOARD_CACHE_SECONDS)
    return 0


def render_size(info: ScreenInfo, rotation: int, mount_rotation: int) -> tuple[int, int]:
    """Size to render a dashboard page so it exactly fills the screen.

    That's the screen as hung (mounting rotation applied), turned once more if
    the page itself is rotated.
    """
    width, height = info.width or DEFAULT_RENDER_SIZE[0], info.height or DEFAULT_RENDER_SIZE[1]
    if mount_rotation % 180 == 90:
        width, height = height, width
    if (rotation - mount_rotation) % 180 == 90:
        width, height = height, width
    return width, height


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", value)


def _clamp(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 1.0
    return max(ADJUST_RANGE[0], min(ADJUST_RANGE[1], number))


def normalize_adjust(settings: dict[str, Any] | None) -> dict[str, Any]:
    """The photo adjustments in a settings dict (defaults filled in)."""
    settings = settings or {}
    return {
        "auto_levels": bool(settings.get("auto_levels")),
        **{k: _clamp(settings.get(k, 1.0)) for k in ADJUST_KEYS},
    }


def has_adjustments(adjust: dict[str, Any] | None) -> bool:
    """True when any adjustment changes the photo."""
    adjust = normalize_adjust(adjust)
    return adjust["auto_levels"] or any(abs(adjust[k] - 1.0) > 0.005 for k in ADJUST_KEYS)


def adjust_key(adjust: dict[str, Any] | None) -> tuple:
    """Hashable form of the adjustments for cache keys."""
    if not has_adjustments(adjust):
        return ()
    adjust = normalize_adjust(adjust)
    return (adjust["auto_levels"], *(round(adjust[k], 3) for k in ADJUST_KEYS))


def apply_adjustments(image: Image.Image, adjust: dict[str, Any] | None) -> Image.Image:
    """Tune a photo: auto levels, brightness, contrast, saturation, sharpness."""
    if not has_adjustments(adjust):
        return image
    adjust = normalize_adjust(adjust)
    image = _flatten(image)
    if adjust["auto_levels"]:
        # Stretch the tones to the full range (ignoring the extreme 1%), keeping
        # the colours' balance: lifts dull or hazy photos.
        image = ImageOps.autocontrast(image, cutoff=1, preserve_tone=True)
    for key, enhancer in (
        ("brightness", ImageEnhance.Brightness),
        ("contrast", ImageEnhance.Contrast),
        ("saturation", ImageEnhance.Color),
        ("sharpness", ImageEnhance.Sharpness),
    ):
        if abs(adjust[key] - 1.0) > 0.005:
            image = enhancer(image).enhance(adjust[key])
    return image


def _flatten(image: Image.Image) -> Image.Image:
    """RGB image, transparency on white."""
    if image.mode in ("RGBA", "P", "LA", "PA"):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", image.size, "white")
        background.paste(rgba, mask=rgba)
        return background
    return image.convert("RGB")


def _safe_filename(filename: str) -> str:
    name = Path(unquote(filename or "image")).name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "image"
    if "." not in name:
        name += ".jpg"
    return name[-120:]


def _open_image(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    image.load()
    image = ImageOps.exif_transpose(image)
    if image.mode not in ("RGB", "RGBA", "L", "P"):
        image = image.convert("RGB")
    return image


def _open_limited(data: bytes) -> Image.Image:
    """Open an image and cap its size; previews never need more than this."""
    image = _open_image(data)
    if max(image.size) > MAX_WORKING_SIZE:
        image.thumbnail((MAX_WORKING_SIZE, MAX_WORKING_SIZE), Image.Resampling.LANCZOS)
    return image


def _thumbnail(image: Image.Image, size: int) -> bytes:
    image.thumbnail((size, size), Image.Resampling.LANCZOS)
    image = _flatten(image)
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=82)
    return out.getvalue()


def _render_preview(
    image: Image.Image,
    info: ScreenInfo,
    fit: str,
    rotation: int,
    dither_mode: str,
    tone_compression: float | None,
    mount_rotation: int = 0,
) -> bytes:
    """Render the dithered preview, using py-opendisplay when possible."""
    result: Image.Image | None = None
    if info.config is not None:
        try:
            result = _library_preview(
                image, info.config, fit, rotation, dither_mode, tone_compression, mount_rotation
            )
        except Exception:  # noqa: BLE001 - fall back to the simple preview
            _LOGGER.debug("py-opendisplay preview failed, using fallback", exc_info=True)
    if result is None:
        result = _fallback_preview(image, info, fit, (rotation - mount_rotation) % 360, mount_rotation, dither_mode)
    out = io.BytesIO()
    result.convert("RGB").save(out, "PNG", optimize=True)
    return out.getvalue()


def _enum_member(enum_cls: Any, value: str) -> Any:
    try:
        return enum_cls(value)
    except (ValueError, KeyError):
        return enum_cls[value.upper()]


def _library_preview(
    image: Image.Image,
    config: Any,
    fit: str,
    rotation: int,
    dither_mode: str,
    tone_compression: float | None,
    mount_rotation: int = 0,
) -> Image.Image:
    import opendisplay  # noqa: PLC0415 - provided by the opendisplay integration

    rotate = opendisplay.Rotation(rotation % 360)
    kwargs: dict[str, Any] = {
        "config": config,
        "dither_mode": _enum_member(opendisplay.DitherMode, dither_mode),
        "compress": False,
        "fit": _enum_member(opendisplay.FitMode, fit),
        "rotate": rotate,
    }
    if tone_compression is not None:
        kwargs["tone"] = tone_compression / 100.0
    _, _, processed = opendisplay.prepare_image(image, **kwargs)
    # Undo only the mounting rotation: the frame then faces the way the screen
    # is hung, and the image's own rotation stays visible inside it.
    mount = opendisplay.Rotation(mount_rotation % 360)
    if hasattr(opendisplay, "preview_image"):
        return opendisplay.preview_image(processed, config=config, rotate=mount)
    # Older library: undo the mounting rotation ourselves.
    return processed.convert("RGB").rotate(mount_rotation % 360, expand=True)


def _fallback_preview(
    image: Image.Image,
    info: ScreenInfo,
    fit: str,
    image_rotation: int,
    mount_rotation: int,
    dither_mode: str,
) -> Image.Image:
    """Simple preview: the image turned clockwise by its own rotation, fitted
    into the screen as seen once mounted."""
    width, height = info.width or 800, info.height or 480
    if mount_rotation % 180 == 90:
        width, height = height, width
    image = image.convert("RGB")
    if image_rotation:
        image = image.rotate(-image_rotation, expand=True)
    size = (width, height)
    if fit == "stretch":
        image = image.resize(size, Image.Resampling.LANCZOS)
    elif fit == "contain":
        image = ImageOps.pad(image, size, Image.Resampling.LANCZOS, color="white")
    elif fit == "crop":
        canvas = Image.new("RGB", size, "white")
        canvas.paste(image, ((width - image.width) // 2, (height - image.height) // 2))
        image = canvas
    else:
        image = ImageOps.fit(image, size, Image.Resampling.LANCZOS)
    colors = _SCHEME_COLORS.get(info.color_scheme or "", None)
    if colors:
        palette_img = Image.new("P", (1, 1))
        flat = [c for rgb in colors for c in rgb]
        palette_img.putpalette(flat + [0] * (768 - len(flat)))
        dither = (
            Image.Dither.NONE if dither_mode == "none" else Image.Dither.FLOYDSTEINBERG
        )
        image = image.quantize(palette=palette_img, dither=dither).convert("RGB")
    return image
