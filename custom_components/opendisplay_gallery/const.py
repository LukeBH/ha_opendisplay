"""Constants for OpenDisplay Gallery."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "opendisplay_gallery"
OPENDISPLAY_DOMAIN: Final = "opendisplay"
VERSION: Final = "0.1.0"

STORAGE_KEY: Final = DOMAIN
STORAGE_VERSION: Final = 1

CONF_UPLOAD_FOLDER: Final = "upload_folder"
DEFAULT_UPLOAD_FOLDER: Final = "opendisplay_gallery"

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
