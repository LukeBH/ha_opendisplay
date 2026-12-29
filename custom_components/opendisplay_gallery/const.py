"""Constants for OpenDisplay Gallery."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "opendisplay_gallery"
OPENDISPLAY_DOMAIN: Final = "opendisplay"
VERSION: Final = "0.5.0"

STORAGE_KEY: Final = DOMAIN
STORAGE_VERSION: Final = 1

CONF_UPLOAD_FOLDER: Final = "upload_folder"
DEFAULT_UPLOAD_FOLDER: Final = "opendisplay_gallery"

# Dashboard pages
CONF_RENDERER: Final = "renderer"
CONF_RENDERER_URL: Final = "renderer_url"
CONF_RENDERER_OPTIONS: Final = "renderer_options"
RENDERER_PUPPET: Final = "puppet"
RENDERER_KINDLE: Final = "kindle"
RENDERER_URL: Final = "url"
RENDERERS: Final = [RENDERER_PUPPET, RENDERER_KINDLE, RENDERER_URL]
DEFAULT_RENDERER: Final = RENDERER_PUPPET
# Host names of the apps on Home Assistant's internal network.
DEFAULT_RENDERER_URLS: Final = {
    RENDERER_PUPPET: "http://0f1cc410-puppet:10000",
    RENDERER_KINDLE: "http://a877bbfb-kindle-screensaver:5000",
    RENDERER_URL: "http://0f1cc410-puppet:10000/{path}?viewport={width}x{height}",
}
DASHBOARD_PREFIX: Final = f"{DOMAIN}://dashboard/"
DASHBOARD_CONTENT_TYPE: Final = "dashboard"
DASHBOARD_PLAYLIST_NAME: Final = "Dashboard"
DASHBOARD_RENDER_FOLDER: Final = ".dashboards"
# Hidden folders (the media browser doesn't list folders starting with ".").
PREPARED_FOLDER: Final = ".screens"  # adjusted photos, as last sent to each screen
AI_WORK_FOLDER: Final = ".ai"  # latest image of each AI prompt item, restyle sources
AI_FOLDER: Final = "ai"  # generated images (visible in the media browser)
AI_SOURCE_MAX: Final = 1536  # photos sent to the AI for restyling are scaled to this
AI_PREFIX: Final = f"{DOMAIN}://ai/"
AI_CONTENT_TYPE: Final = "ai"
AI_ITEM_KEYS: Final = ("prompt", "ai_entity_id", "epaper")

# Photo adjustments (applied before the image is sent)
ADJUST_KEYS: Final = ("brightness", "contrast", "saturation", "sharpness")
ADJUST_RANGE: Final = (0.3, 3.0)
EPAPER_PRESET: Final = {
    "auto_levels": True,
    "brightness": 1.05,
    "contrast": 1.15,
    "saturation": 1.4,
    "sharpness": 1.4,
}
DASHBOARD_CACHE_SECONDS: Final = 120
RENDER_TIMEOUT_SECONDS: Final = 120

# Upload limits
MAX_UPLOAD_BYTES: Final = 40 * 1024 * 1024
ALLOWED_UPLOAD_EXTENSIONS: Final = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff")

# Image options (names match the official opendisplay.upload_image action)
FIT_MODES: Final = ["cover", "contain", "stretch", "crop"]
DEFAULT_FIT: Final = "cover"
DITHER_MODES: Final = [
    "burkes",
    "floyd_steinberg",
    "atkinson",
    "stucki",
    "sierra",
    "sierra_lite",
    "jarvis_judice_ninke",
    "ordered",
    "none",
]
DEFAULT_DITHER: Final = "burkes"
REFRESH_MODES: Final = ["full", "fast"]
DEFAULT_REFRESH: Final = "full"
ROTATIONS: Final = [0, 90, 180, 270]

# Playback
RETRY_DELAY_SECONDS: Final = 300
MAX_RETRIES: Final = 3
STARTUP_DELAY_SECONDS: Final = 60

STATUS_IDLE: Final = "idle"
STATUS_UPLOADING: Final = "uploading"
STATUS_ERROR: Final = "error"
# What an "uploading" screen is busy with (shown on the card).
STAGE_GENERATING: Final = "generating"
STAGE_RENDERING: Final = "rendering"
STAGE_SENDING: Final = "sending"
STATUSES: Final = [STATUS_IDLE, STATUS_UPLOADING, STATUS_ERROR]

# Signals / events
SIGNAL_STATE_UPDATED: Final = f"{DOMAIN}_state_updated"
SIGNAL_SCREENS_ADDED: Final = f"{DOMAIN}_screens_added"
EVENT_IMAGE_SHOWN: Final = f"{DOMAIN}_image_shown"
EVENT_UPLOAD_FAILED: Final = f"{DOMAIN}_upload_failed"

# Frontend
URL_BASE: Final = "/opendisplay_gallery_static"
CARD_FILENAME: Final = "opendisplay-gallery-card.js"
API_BASE: Final = "/api/opendisplay_gallery"

ATTR_PLAYLIST: Final = "playlist"
ATTR_SHOW_NOW: Final = "show_now"
ATTR_IMAGE: Final = "image"
ATTR_ENABLED: Final = "enabled"
ATTR_TITLE: Final = "title"
ATTR_FIT: Final = "fit"
ATTR_ROTATION: Final = "rotation"
ATTR_PAUSE: Final = "pause_playlist"
ATTR_NAME: Final = "name"
