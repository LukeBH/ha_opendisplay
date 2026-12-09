"""Turn Home Assistant dashboard pages into images.

Home Assistant can't screenshot itself, so a separate app does it:

* ``puppet`` – the Puppet app renders any dashboard path on demand at the
  requested size: ``{base}/{path}?viewport={width}x{height}``.
* ``kindle`` – the Lovelace Kindle Screensaver app renders the numbered pages
  set up in its own settings: ``{base}/{page}?refresh=1``. The size comes from
  that app's settings.
* ``url`` – any URL template that returns an image, with ``{path}``,
  ``{width}`` and ``{height}`` placeholders.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    DASHBOARD_PREFIX,
    DEFAULT_RENDERER,
    DEFAULT_RENDERER_URLS,
    RENDER_TIMEOUT_SECONDS,
    RENDERER_KINDLE,
    RENDERER_PUPPET,
)

_LOGGER = logging.getLogger(__name__)


def is_dashboard(media_content_id: str | None) -> bool:
    """Return True for a playlist item that is a dashboard page."""
    return bool(media_content_id) and media_content_id.startswith(DASHBOARD_PREFIX)


def dashboard_path(media_content_id: str) -> str:
    """Return the dashboard path (or Kindle page number) of a dashboard item."""
    return media_content_id.removeprefix(DASHBOARD_PREFIX)


def dashboard_media_id(path: str) -> str:
    """Return the media content id used for a dashboard page."""
    return DASHBOARD_PREFIX + normalize_path(path)


def normalize_path(path: str) -> str:
    """Tidy a dashboard path typed by a person.

    Accepts a full URL (``http://ha.local:8123/lovelace/0``) or a path, with or
    without the leading slash, and returns ``lovelace/0`` (keeping any query).
    """
    path = path.strip()
    if "://" in path:
        parts = urlsplit(path)
        path = parts.path + (f"?{parts.query}" if parts.query else "")
    return path.lstrip("/")


@dataclass
class RendererConfig:
    """How dashboard pages are rendered."""

    kind: str = DEFAULT_RENDERER
    url: str = DEFAULT_RENDERER_URLS[DEFAULT_RENDERER]
    options: str = ""


def build_url(config: RendererConfig, path: str, width: int, height: int) -> str:
    """Return the renderer URL for a page at a size."""
    path = normalize_path(path)
    if config.kind == RENDERER_PUPPET:
        page, _, page_query = path.partition("?")
        query = parse_qsl(page_query, keep_blank_values=True)
        query += parse_qsl(config.options.strip().lstrip("?&"), keep_blank_values=True)
        query = [(k, v) for k, v in query if k != "viewport"]
        query.insert(0, ("viewport", f"{width}x{height}"))
        return f"{config.url.rstrip('/')}/{quote(page, safe='/-_.~')}?{urlencode(query, quote_via=quote)}"
    if config.kind == RENDERER_KINDLE:
        page = path.split("?", 1)[0].strip("/") or "1"
        if not page.isdigit() or int(page) < 1:
            raise HomeAssistantError(
                f"Kindle Screensaver pages are numbers (1, 2, 3…), not '{path}'"
            )
        suffix = "" if int(page) == 1 else f"/{int(page)}"
        return f"{config.url.rstrip('/')}{suffix}?refresh=1"
    try:
        return config.url.format(
            path=quote(path, safe="/-_.~?=&"), width=width, height=height
        )
    except (KeyError, IndexError, ValueError) as err:
        raise HomeAssistantError(f"Renderer URL template is not valid: {err}") from err


class DashboardRenderer:
    """Fetch rendered dashboard pages from the renderer app."""

    def __init__(self, hass: HomeAssistant, config: RendererConfig) -> None:
        """Initialise."""
        self.hass = hass
        self.config = config
        self._lock = asyncio.Lock()

    async def async_render(self, path: str, width: int, height: int) -> bytes:
        """Return image bytes of a dashboard page."""
        url = build_url(self.config, path, width, height)
        session = async_get_clientsession(self.hass)
        # One page at a time: the renderer apps run a single browser.
        async with self._lock:
            _LOGGER.debug("Rendering dashboard page %s", url)
            try:
                async with asyncio.timeout(RENDER_TIMEOUT_SECONDS):
                    async with session.get(url) as resp:
                        body = await resp.read()
                        status = resp.status
                        content_type = resp.headers.get("Content-Type", "")
                        render_status = resp.headers.get("X-Render-Status", "")
            except TimeoutError as err:
                raise HomeAssistantError(
                    f"The dashboard renderer took longer than {RENDER_TIMEOUT_SECONDS} s"
                ) from err
            except aiohttp.ClientError as err:
                raise HomeAssistantError(
                    f"Could not reach the dashboard renderer at {self.config.url}: {err}"
                ) from err
        if status != 200 or not content_type.startswith("image/"):
            detail = body[:200].decode("utf-8", "replace").strip()
            raise HomeAssistantError(
                f"The dashboard renderer returned {status} {content_type or ''}: {detail}".strip()
            )
        if render_status == "failed":
            raise HomeAssistantError("The Kindle Screensaver app could not render the page")
        return body
