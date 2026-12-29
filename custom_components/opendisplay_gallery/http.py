"""HTTP endpoints: upload, thumbnails and dithered previews."""

from __future__ import annotations

from http import HTTPStatus
import logging

from aiohttp import BodyPartReader, web

from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.exceptions import HomeAssistantError

from .ai import is_ai
from .const import ADJUST_KEYS, API_BASE, DOMAIN, FIT_MODES, MAX_UPLOAD_BYTES
from .manager import GalleryManager
from .media import normalize_adjust
from .renderer import is_dashboard

_LOGGER = logging.getLogger(__name__)


def _manager(request: web.Request) -> GalleryManager | None:
    entries = request.app[KEY_HASS].config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


class UploadView(HomeAssistantView):
    """Receive images uploaded from the browser and save them to the media folder."""

    url = f"{API_BASE}/upload"
    name = f"api:{DOMAIN}:upload"

    async def post(self, request: web.Request) -> web.Response:
        """Handle a multipart upload (fields: file (repeatable), playlist_id)."""
        manager = _manager(request)
        if manager is None:
            return self.json_message("Not loaded", HTTPStatus.SERVICE_UNAVAILABLE)
        reader = await request.multipart()
        saved: list[dict[str, str]] = []
        errors: list[str] = []
        playlist_id: str | None = None
        while (part := await reader.next()) is not None:
            if not isinstance(part, BodyPartReader):
                continue
            if part.name == "playlist_id":
                playlist_id = (await part.text()).strip() or None
                continue
            if part.name != "file":
                continue
            data = bytearray()
            while chunk := await part.read_chunk(256 * 1024):
                data.extend(chunk)
                if len(data) > MAX_UPLOAD_BYTES:
                    return self.json_message(
                        f"{part.filename} is larger than {MAX_UPLOAD_BYTES // 1048576} MB",
                        HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    )
            try:
                saved.append(await manager.media.async_save_upload(part.filename or "image.jpg", bytes(data)))
            except HomeAssistantError as err:
                errors.append(str(err))

        items = saved
        if playlist_id and saved:
            if playlist_id not in manager.store.playlists:
                return self.json_message("Playlist not found", HTTPStatus.NOT_FOUND)
            items = manager.store.add_items(playlist_id, saved)
            manager.playlists_changed(playlist_id)
        if not saved and errors:
            return self.json_message("; ".join(errors), HTTPStatus.BAD_REQUEST)
        return self.json({"items": items, "errors": errors})


class ThumbnailView(HomeAssistantView):
    """Small JPEG thumbnails of any media-source image."""

    url = f"{API_BASE}/thumbnail"
    name = f"api:{DOMAIN}:thumbnail"

    async def get(self, request: web.Request) -> web.Response:
        """Return a thumbnail (?media_content_id=...&size=256)."""
        manager = _manager(request)
        if manager is None:
            return web.Response(status=HTTPStatus.SERVICE_UNAVAILABLE)
        media_id = request.query.get("media_content_id")
        if not media_id:
            return web.Response(status=HTTPStatus.BAD_REQUEST)
        try:
            size = max(32, min(1024, int(request.query.get("size", "256"))))
            data = await manager.media.async_thumbnail(media_id, size)
        except (HomeAssistantError, ValueError, OSError) as err:
            _LOGGER.debug("Thumbnail failed for %s: %s", media_id, err)
            return web.Response(status=HTTPStatus.NOT_FOUND)
        return web.Response(
            body=data,
            content_type="image/jpeg",
            headers={
                "Cache-Control": f"private, max-age={60 if is_dashboard(media_id) or is_ai(media_id) else 86400}"
            },
        )


class PreviewView(HomeAssistantView):
    """How an image will look on a specific screen (fitted and dithered)."""

    url = f"{API_BASE}/preview"
    name = f"api:{DOMAIN}:preview"

    async def get(self, request: web.Request) -> web.Response:
        """Return a PNG preview.

        Query: device_id, media_content_id, and optional fit / rotation /
        dither_mode overrides (otherwise the stored settings are used).
        """
        manager = _manager(request)
        if manager is None:
            return web.Response(status=HTTPStatus.SERVICE_UNAVAILABLE)
        device_id = request.query.get("device_id")
        media_id = request.query.get("media_content_id")
        if not device_id or not media_id or device_id not in manager.runtime:
            return web.Response(status=HTTPStatus.BAD_REQUEST)
        target: dict = {"media_content_id": media_id}
        if (fit := request.query.get("fit")) in FIT_MODES:
            target["fit"] = fit
        if (rotation := request.query.get("rotation")) is not None:
            try:
                target["rotation"] = int(rotation)
            except ValueError:
                return web.Response(status=HTTPStatus.BAD_REQUEST)
        settings = manager.effective_settings(device_id, target)
        if dither := request.query.get("dither_mode"):
            settings["dither_mode"] = dither
        if (total := request.query.get("rotation_total")) is not None:
            # Exact rotation an image was sent with (already includes the screen's).
            try:
                settings["rotation"] = int(total) % 360
            except ValueError:
                return web.Response(status=HTTPStatus.BAD_REQUEST)
        if (mount := request.query.get("mount_rotation")) not in (None, ""):
            # Mounting rotation an image was sent with (Now Showing).
            try:
                settings["mount_rotation"] = int(mount) % 360
            except ValueError:
                return web.Response(status=HTTPStatus.BAD_REQUEST)
        if "adjust" in request.query:
            # Live adjustments from the card, "auto_levels,brightness,contrast,saturation,sharpness".
            parts = request.query["adjust"].split(",")
            if len(parts) != 1 + len(ADJUST_KEYS):
                return web.Response(status=HTTPStatus.BAD_REQUEST)
            try:
                settings["adjust"] = normalize_adjust(
                    {
                        "auto_levels": parts[0] in ("1", "true"),
                        **{k: float(v) for k, v in zip(ADJUST_KEYS, parts[1:], strict=True)},
                    }
                )
            except ValueError:
                return web.Response(status=HTTPStatus.BAD_REQUEST)
        if (tone := request.query.get("tone_compression")) is not None:
            try:
                settings["tone_compression"] = float(tone) if tone else None
            except ValueError:
                return web.Response(status=HTTPStatus.BAD_REQUEST)
        try:
            data = await manager.media.async_preview(
                device_id,
                media_id,
                fit=settings["fit"],
                rotation=settings["rotation"],
                dither_mode=settings["dither_mode"],
                tone_compression=settings["tone_compression"],
                mount_rotation=settings["mount_rotation"],
                adjust=settings["adjust"],
            )
        except (HomeAssistantError, ValueError, OSError) as err:
            _LOGGER.debug("Preview failed for %s: %s", media_id, err)
            return web.Response(status=HTTPStatus.NOT_FOUND)
        return web.Response(
            body=data,
            content_type="image/png",
            headers={
                "Cache-Control": f"private, max-age={60 if is_dashboard(media_id) or is_ai(media_id) else 3600}"
            },
        )
