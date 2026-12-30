"""Playback engine: one 'player' per OpenDisplay screen."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_time_change,
)
from homeassistant.util import dt as dt_util

from . import ai, photo
from .compat import device_entry_ids
from .const import (
    AI_CONTENT_TYPE,
    AI_ITEM_KEYS,
    AI_PREFIX,
    DOMAIN,
    EVENT_IMAGE_SHOWN,
    EVENT_UPLOAD_FAILED,
    MAX_RETRIES,
    OPENDISPLAY_DOMAIN,
    RETRY_DELAY_SECONDS,
    SIGNAL_SCREENS_ADDED,
    STAGE_GENERATING,
    STAGE_RENDERING,
    STAGE_SENDING,
    SIGNAL_STATE_UPDATED,
    STARTUP_DELAY_SECONDS,
    STATUS_ERROR,
    STATUS_IDLE,
    STATUS_UPLOADING,
)
from .media import MediaHelper, render_size
from .renderer import is_dashboard
from .store import GalleryStore, new_id

_LOGGER = logging.getLogger(__name__)

SCREEN_SETTING_KEYS = ("rotation", "dither_mode", "refresh_mode", "tone_compression")


@dataclass
class ScreenRuntime:
    """Non-persistent state for a screen."""

    status: str = STATUS_IDLE
    stage: str | None = None
    error: str | None = None
    pending: dict[str, Any] | None = None
    generation: int = 0
    retries: int = 0
    retry_target: dict[str, Any] | None = None
    unsub_timer: CALLBACK_TYPE | None = None
    unsub_rules: list[CALLBACK_TYPE] = field(default_factory=list)


class GalleryManager:
    """Coordinates playlists, screens and uploads."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        store: GalleryStore,
        media: MediaHelper,
    ) -> None:
        """Initialise."""
        self.hass = hass
        self.entry = entry
        self.store = store
        self.media = media
        self.runtime: dict[str, ScreenRuntime] = {}
        self._listeners: set[Callable[[], None]] = set()
        self._unsubs: list[CALLBACK_TYPE] = []

    # ================================================================ lifecycle

    async def async_start(self) -> None:
        """Discover screens and restore timers."""
        self._discover(arm=False)

        @callback
        def _device_event(event: Event) -> None:
            self._discover(arm=True)

        self._unsubs.append(
            self.hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, _device_event)
        )
        now = dt_util.utcnow()
        for device_id in self.runtime:
            self._restore_timer(device_id, now)
            self._setup_rules(device_id)

    async def async_stop(self) -> None:
        """Cancel timers and save."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        for runtime in self.runtime.values():
            if runtime.unsub_timer:
                runtime.unsub_timer()
            for unsub in runtime.unsub_rules:
                unsub()
        await self.store.async_flush()

    @callback
    def _discover(self, *, arm: bool) -> None:
        """Find OpenDisplay devices and register any new ones as screens."""
        registry = dr.async_get(self.hass)
        added: list[str] = []
        for entry in self.hass.config_entries.async_entries(OPENDISPLAY_DOMAIN):
            for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
                if device.id in self.runtime:
                    continue
                is_new = device.id not in self.store.screens
                self.runtime[device.id] = ScreenRuntime()
                screen = self.store.screen(device.id)
                if is_new and self.store.playlists:
                    # Start new screens on the first playlist (not shown until asked).
                    screen["playlist_id"] = next(iter(self.store.playlists))
                added.append(device.id)
        if added:
            _LOGGER.debug("Discovered OpenDisplay screens: %s", added)
            if arm:
                now = dt_util.utcnow()
                for device_id in added:
                    self._restore_timer(device_id, now)
                    self._setup_rules(device_id)
            async_dispatcher_send(self.hass, SIGNAL_SCREENS_ADDED, added)
            self.notify()

    # ============================================================== state / UI

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Listen for any state change (used by the websocket subscription)."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def notify(self) -> None:
        """Tell entities and the card that something changed."""
        async_dispatcher_send(self.hass, SIGNAL_STATE_UPDATED)
        for listener in list(self._listeners):
            listener()

    @callback
    def device(self, device_id: str) -> dr.DeviceEntry | None:
        """Return the device registry entry for a screen."""
        return dr.async_get(self.hass).async_get(device_id)

    @callback
    def screen_name(self, device_id: str) -> str:
        """Return a friendly name for a screen."""
        device = self.device(device_id)
        if device is None:
            return device_id
        return device.name_by_user or device.name or device_id

    @callback
    def screen_available(self, device_id: str) -> bool:
        """Return True if the OpenDisplay config entry for the screen is loaded."""
        device = self.device(device_id)
        if device is None:
            return False
        for entry_id in device_entry_ids(device):
            entry = self.hass.config_entries.async_get_entry(entry_id)
            if (
                entry
                and entry.domain == OPENDISPLAY_DOMAIN
                and entry.state is ConfigEntryState.LOADED
            ):
                return True
        return False

    @callback
    def require_screen(self, device_id: str) -> dict[str, Any]:
        """Return the stored record for a known screen or raise."""
        if device_id not in self.runtime:
            raise ServiceValidationError(
                f"Device {device_id} is not an OpenDisplay screen"
            )
        return self.store.screen(device_id)

    @callback
    def optimise_playlist(self, playlist_id: str, *, enabled: bool, reset: bool = False) -> int:
        """Turn the e-paper look on or off for a playlist's photos."""
        playlist = self.store.playlists[playlist_id]
        count = self.store.optimise_playlist(playlist_id, enabled=enabled, reset=reset)
        for item in playlist["items"]:
            self.media.invalidate(item["media_content_id"])
        self.notify()
        return count

    def require_playlist(self, ref: str) -> dict[str, Any]:
        """Find a playlist by id or name or raise."""
        playlist = self.store.find_playlist(ref)
        if playlist is None:
            raise ServiceValidationError(f"Playlist '{ref}' not found")
        return playlist

    @callback
    def active_playlist(self, device_id: str) -> dict[str, Any] | None:
        """Return the screen's Now Showing playlist."""
        playlist_id = self.store.screen(device_id)["playlist_id"]
        return self.store.playlists.get(playlist_id) if playlist_id else None

    @callback
    def screen_state(self, device_id: str) -> dict[str, Any]:
        """Serialise one screen for the card."""
        screen = self.store.screen(device_id)
        runtime = self.runtime[device_id]
        info = self.media.screen_info(device_id)
        device = self.device(device_id)
        return {
            "device_id": device_id,
            "name": self.screen_name(device_id),
            "model": device.model if device else None,
            "width": info.width,
            "height": info.height,
            "color_scheme": info.color_scheme,
            "available": self.screen_available(device_id),
            "status": runtime.status,
            "stage": runtime.stage,
            "error": runtime.error,
            "pending": runtime.pending,
            "current": screen["current"],
            "playlist_id": screen["playlist_id"],
            "position": self.store.position_info(device_id, screen["playlist_id"]),
            "auto_advance": screen["auto_advance"],
            "next_change": screen["next_change"],
            "schedule": screen["schedule"],
            "settings": {key: screen[key] for key in SCREEN_SETTING_KEYS},
            **self.battery_entities(device_id),
        }

    @callback
    def battery_entities(self, device_id: str) -> dict[str, str | None]:
        """Find the screen's battery level / voltage sensors from the OpenDisplay integration.

        They only exist for screens configured as battery or solar powered, and the
        voltage sensor is disabled by default.
        """
        found: dict[str, str | None] = {
            "battery_entity_id": None,
            "battery_voltage_entity_id": None,
        }
        for entry in er.async_entries_for_device(er.async_get(self.hass), device_id):
            if entry.domain != "sensor" or entry.disabled_by is not None:
                continue
            device_class = entry.device_class or entry.original_device_class
            unique_id = entry.unique_id or ""
            if device_class == "battery" or unique_id.endswith("-battery"):
                found["battery_entity_id"] = entry.entity_id
            elif unique_id.endswith("-battery_voltage"):
                found["battery_voltage_entity_id"] = entry.entity_id
        return found

    @callback
    def full_state(self) -> dict[str, Any]:
        """Serialise everything for the card."""
        return {
            "screens": [self.screen_state(d) for d in self.runtime],
            "playlists": list(self.store.playlists.values()),
            "images": self.store.images,
            "ai": {
                "entities": ai.image_entities(self.hass),
                "preferred": ai.preferred_entity(self.hass),
            },
            "renderer": {
                "type": self.media.renderer.config.kind if self.media.renderer else None,
                "url": self.media.renderer.config.url if self.media.renderer else None,
            },
        }

    # ================================================================= actions

    async def async_set_playlist(
        self, device_id: str, playlist_id: str | None, show: bool = True
    ) -> None:
        """Make a playlist the screen's Now Showing playlist."""
        screen = self.require_screen(device_id)
        if playlist_id is not None and playlist_id not in self.store.playlists:
            raise ServiceValidationError(f"Playlist '{playlist_id}' not found")
        screen["playlist_id"] = playlist_id
        self.store.async_save()
        runtime = self.runtime[device_id]
        runtime.retry_target = None
        if playlist_id and show and (item := self.store.current_item(device_id, playlist_id)):
            self._start_push(device_id, self._item_target(playlist_id, item))
        else:
            self._schedule_advance(device_id)
        self.notify()

    async def async_step(self, device_id: str, delta: int, *, auto: bool = False) -> None:
        """Show the next (delta=1) or previous (delta=-1) image."""
        screen = self.require_screen(device_id)
        playlist_id = screen["playlist_id"]
        if not playlist_id or playlist_id not in self.store.playlists:
            if not auto:
                raise ServiceValidationError("No playlist is active on this screen")
            return
        item = self.store.step(device_id, playlist_id, delta)
        if item is None:
            self._schedule_advance(device_id)
            self.notify()
            return
        current = screen.get("current") or {}
        if (
            auto
            and current.get("item_id") == item["id"]
            and current.get("media_content_id") == item["media_content_id"]
            and not is_dashboard(item["media_content_id"])
            and not ai.is_ai(item["media_content_id"])
        ):
            # Single-image playlist: don't wear the battery re-sending the same image.
            # (A dashboard page is re-rendered and an AI prompt makes a new image.)
            self._schedule_advance(device_id)
            self.notify()
            return
        self._start_push(device_id, self._item_target(playlist_id, item))

    async def async_refresh(self, device_id: str) -> None:
        """Re-send the current image (e.g. after changing its settings)."""
        screen = self.require_screen(device_id)
        current = screen.get("current")
        if current:
            target = dict(current)
            target.pop("shown_at", None)
            if target.get("item_id") and target.get("playlist_id"):
                item = self.store.item(target["playlist_id"], target["item_id"])
                if item:
                    target = self._item_target(target["playlist_id"], item)
            self._start_push(device_id, target)
            return
        playlist_id = screen["playlist_id"]
        if playlist_id and (item := self.store.current_item(device_id, playlist_id)):
            self._start_push(device_id, self._item_target(playlist_id, item))
            return
        raise ServiceValidationError("Nothing to show on this screen yet")

    async def async_show_item(self, device_id: str, playlist_id: str, item_id: str) -> None:
        """Show a playlist item now; makes that playlist the Now Showing one."""
        screen = self.require_screen(device_id)
        item = self.store.item(playlist_id, item_id)
        if item is None:
            raise ServiceValidationError("Image not found in playlist")
        screen["playlist_id"] = playlist_id
        self.store.set_position(device_id, playlist_id, item_id)
        self._start_push(device_id, self._item_target(playlist_id, item))

    async def async_show_media(
        self,
        device_id: str,
        media_content_id: str,
        media_content_type: str | None = None,
        title: str | None = None,
        *,
        fit: str | None = None,
        rotation: int | None = None,
        pause: bool = False,
    ) -> None:
        """Show any image once, outside of a playlist."""
        screen = self.require_screen(device_id)
        if pause:
            screen["auto_advance"] = False
            self.store.async_save()
        target: dict[str, Any] = {
            "media_content_id": media_content_id,
            "media_content_type": media_content_type or "image/jpeg",
            "title": title or media_content_id.rsplit("/", 1)[-1],
            "playlist_id": None,
            "item_id": None,
        }
        if fit is not None:
            target["fit"] = fit
        if rotation is not None:
            target["rotation"] = rotation
        self._start_push(device_id, target)

    async def async_set_auto_advance(self, device_id: str, enabled: bool) -> None:
        """Pause or resume timed rotation."""
        screen = self.require_screen(device_id)
        screen["auto_advance"] = enabled
        self.store.async_save()
        self._schedule_advance(device_id)
        self.notify()

    async def async_update_screen(self, device_id: str, changes: dict[str, Any]) -> None:
        """Update screen settings and/or schedule."""
        screen = self.require_screen(device_id)
        for key in SCREEN_SETTING_KEYS:
            if key in changes:
                screen[key] = changes[key]
        if "schedule" in changes:
            screen["schedule"] = [
                {
                    "id": rule.get("id") or new_id(),
                    "time": rule["time"],
                    "days": sorted(set(rule.get("days", list(range(7))))),
                    "playlist_id": rule["playlist_id"],
                    "enabled": rule.get("enabled", True),
                }
                for rule in changes["schedule"]
            ]
            self._setup_rules(device_id)
        if "auto_advance" in changes:
            screen["auto_advance"] = changes["auto_advance"]
            self._schedule_advance(device_id)
        self.store.async_save()
        self.notify()

    @callback
    def playlists_changed(self, playlist_id: str | None = None) -> None:
        """Re-evaluate timers after a playlist was edited/deleted."""
        for device_id in self.runtime:
            screen = self.store.screen(device_id)
            if playlist_id is None or screen["playlist_id"] in (playlist_id, None):
                if screen["playlist_id"] is None or screen["next_change"] is None:
                    self._schedule_advance(device_id)
            self._setup_rules(device_id)
        self.notify()

    @callback
    def interval_changed(self, playlist_id: str) -> None:
        """Reschedule screens playing a playlist whose interval changed."""
        for device_id in self.runtime:
            if self.store.screen(device_id)["playlist_id"] == playlist_id:
                self._schedule_advance(device_id)
        self.notify()

    # =================================================================== upload

    @callback
    def _item_target(self, playlist_id: str, item: dict[str, Any]) -> dict[str, Any]:
        return {
            "media_content_id": item["media_content_id"],
            "media_content_type": item.get("media_content_type") or "image/jpeg",
            "title": item.get("title"),
            "playlist_id": playlist_id,
            "item_id": item["id"],
            **{k: item[k] for k in AI_ITEM_KEYS if k in item},
        }

    @callback
    def effective_settings(self, device_id: str, target: dict[str, Any]) -> dict[str, Any]:
        """Combine screen + image settings (+ one-off overrides) for an upload."""
        screen = self.store.screen(device_id)
        page = is_dashboard(target["media_content_id"])
        image = self.store.image_settings(target["media_content_id"])
        fit = target.get("fit") or image["fit"]
        image_rotation = target.get("rotation", image["rotation"]) or 0
        return {
            "fit": fit,
            "rotation": (int(screen["rotation"] or 0) + int(image_rotation)) % 360,
            "mount_rotation": int(screen["rotation"] or 0) % 360,
            # Dashboard pages default to no dithering: flat colours and text stay crisp.
            "dither_mode": image.get("dither_mode")
            or ("none" if page else screen["dither_mode"]),
            "refresh_mode": screen["refresh_mode"],
            "tone_compression": screen.get("tone_compression"),
            # Dashboard pages are drawn for the screen: they are never re-touched.
            "optimise": None if page else photo.normalize_optimise(image["optimise"]),
            "focus": None if page else photo.normalize_focus(image["focus"]),
        }

    @callback
    def applied_settings(self, device_id: str, current: dict[str, Any]) -> dict[str, Any]:
        """Settings an image was actually sent with (falls back to current settings)."""
        applied = current.get("applied")
        if not applied:
            return self.effective_settings(device_id, current)
        if "mount_rotation" not in applied:
            # Sent by an older version: assume the current mounting rotation.
            applied = {**applied, "mount_rotation": self.mount_rotation(device_id)}
        return applied

    @callback
    def mount_rotation(self, device_id: str) -> int:
        """The screen's mounting rotation in degrees."""
        return int(self.store.screen(device_id)["rotation"] or 0) % 360

    @callback
    def _start_push(
        self, device_id: str, target: dict[str, Any], *, retry: bool = False
    ) -> None:
        runtime = self.runtime[device_id]
        runtime.generation += 1
        if not retry:
            runtime.retries = 0
            runtime.retry_target = None
        runtime.pending = target
        runtime.status = STATUS_UPLOADING
        runtime.stage = None
        runtime.error = None
        if runtime.unsub_timer:
            runtime.unsub_timer()
            runtime.unsub_timer = None
        self.notify()
        self.entry.async_create_background_task(
            self.hass,
            self._async_push(device_id, target, runtime.generation),
            f"{DOMAIN} upload {device_id}",
        )

    async def _async_push(self, device_id: str, target: dict[str, Any], generation: int) -> None:
        runtime = self.runtime[device_id]
        settings = self.effective_settings(device_id, target)
        image = {
            "media_content_id": target["media_content_id"],
            "media_content_type": target["media_content_type"],
        }
        rendered: str | None = None
        try:
            if is_dashboard(target["media_content_id"]):
                self._set_stage(device_id, STAGE_RENDERING)
                rendered = await self._async_render(device_id, target, settings)
            elif ai.is_ai(target["media_content_id"]):
                self._set_stage(device_id, STAGE_GENERATING)
                rendered = await self._async_generate(device_id, target, settings)
            if generation != runtime.generation:
                return
            if rendered:
                image = {"media_content_id": rendered, "media_content_type": "image/png"}
            if photo.needs_preparing(settings["optimise"], settings["focus"], settings["fit"]):
                prepared = await self.media.async_save_prepared(
                    device_id,
                    image["media_content_id"],
                    frame=render_size(
                        self.media.screen_info(device_id),
                        settings["rotation"],
                        settings["mount_rotation"],
                    ),
                    fit=settings["fit"],
                    optimise=settings["optimise"],
                    focus=settings["focus"],
                )
                image = {"media_content_id": prepared, "media_content_type": "image/png"}
        except Exception as err:  # noqa: BLE001 - surface any failure in the UI
            if generation == runtime.generation:
                self._handle_failure(device_id, target, err)
            return
        if generation != runtime.generation:
            return
        self._set_stage(device_id, STAGE_SENDING)
        data: dict[str, Any] = {
            "device_id": device_id,
            "image": image,
            "rotation": settings["rotation"],
            "dither_mode": settings["dither_mode"],
            "refresh_mode": settings["refresh_mode"],
            "fit_mode": settings["fit"],
        }
        if settings["tone_compression"] is not None:
            data["tone_compression"] = settings["tone_compression"]

        _LOGGER.debug("Uploading %s to %s", target["media_content_id"], device_id)
        try:
            await self.hass.services.async_call(
                OPENDISPLAY_DOMAIN, "upload_image", data, blocking=True
            )
        except Exception as err:  # noqa: BLE001 - surface any failure in the UI
            if generation != runtime.generation:
                return
            self._handle_failure(device_id, target, err)
            return
        if generation != runtime.generation:
            return  # superseded by a newer request

        screen = self.store.screen(device_id)
        runtime.status = STATUS_IDLE
        runtime.stage = None
        runtime.pending = None
        runtime.retries = 0
        runtime.retry_target = None
        screen["current"] = {
            **target,
            "shown_at": dt_util.utcnow().isoformat(),
            "applied": settings,
        }
        if rendered:
            screen["current"]["rendered_media_content_id"] = rendered
        self.store.async_save()
        self._schedule_advance(device_id)
        self.hass.bus.async_fire(
            EVENT_IMAGE_SHOWN,
            {"device_id": device_id, **target, "screen": self.screen_name(device_id)},
        )
        self.notify()

    async def _async_render(
        self, device_id: str, target: dict[str, Any], settings: dict[str, Any]
    ) -> str:
        """Render a dashboard page at the screen's size; return the saved image's id."""
        size = render_size(
            self.media.screen_info(device_id),
            settings["rotation"],
            settings["mount_rotation"],
        )
        data = await self.media.async_render_dashboard(target["media_content_id"], size)
        return await self.media.async_save_render(device_id, data)

    async def _async_generate(
        self, device_id: str, target: dict[str, Any], settings: dict[str, Any]
    ) -> str:
        """Generate a fresh image for an AI prompt item; return the saved image's id."""
        prompt = (target.get("prompt") or "").strip()
        if not prompt:
            raise HomeAssistantError("This AI item has no prompt")
        info = self.media.screen_info(device_id)
        width, height = render_size(info, settings["rotation"], settings["mount_rotation"])
        instructions = ai.compose_instructions(
            ai.render_prompt(self.hass, prompt),
            width=width,
            height=height,
            color_scheme=info.color_scheme,
            epaper=target.get("epaper", True),
        )
        data, _ = await ai.async_generate(
            self.hass,
            entity_id=target.get("ai_entity_id"),
            instructions=instructions,
            task_name=target.get("title") or prompt,
        )
        return await self.media.async_save_ai_latest(target["media_content_id"], data)

    async def async_generate_image(
        self,
        prompt: str,
        *,
        entity_id: str | None = None,
        device_id: str | None = None,
        source: str | None = None,
        epaper: bool = True,
        title: str | None = None,
    ) -> dict[str, Any]:
        """Generate (or, with a source photo, restyle) one image and save it.

        Returns a playlist item for the saved image. The screen, when given,
        sets the image's shape and the colours the AI is told about.
        """
        prompt = (prompt or "").strip()
        if not prompt:
            raise ServiceValidationError("Describe the image to generate")
        width = height = None
        scheme = None
        if device_id:
            self.require_screen(device_id)
            info = self.media.screen_info(device_id)
            mount = self.mount_rotation(device_id)
            width, height = render_size(info, mount, mount)
            scheme = info.color_scheme
        attachment = None
        if source:
            if is_dashboard(source):
                raise ServiceValidationError("A dashboard page can't be restyled")
            attachment = {
                "media_content_id": await self.media.async_ai_source(source),
                "media_content_type": "image/jpeg",
            }
        instructions = ai.compose_instructions(
            ai.render_prompt(self.hass, prompt),
            width=width,
            height=height,
            color_scheme=scheme,
            epaper=epaper,
            restyle=bool(source),
        )
        data, response = await ai.async_generate(
            self.hass,
            entity_id=entity_id,
            instructions=instructions,
            task_name=title or prompt,
            attachment=attachment,
        )
        item = await self.media.async_save_generated(title or prompt, data)
        if source:
            # A restyled photo keeps the original's fit and rotation.
            original = self.store.image_settings(source)
            self.store.set_image_settings(
                item["media_content_id"], fit=original["fit"], rotation=original["rotation"]
            )
        return {**item, "revised_prompt": response.get("revised_prompt")}

    async def async_keep_ai_image(
        self, media_content_id: str, title: str | None = None
    ) -> dict[str, Any]:
        """Copy the latest image of an AI prompt item to the AI images folder."""
        if not ai.is_ai(media_content_id):
            raise ServiceValidationError("That isn't an AI prompt item")
        try:
            image = await self.media.async_load(media_content_id)
        except HomeAssistantError as err:
            raise ServiceValidationError("This AI item hasn't made an image yet") from err
        name = title or self._ai_title(media_content_id) or "AI image"
        item = await self.media.async_save_generated(name, image)
        settings = self.store.image_settings(media_content_id)
        self.store.set_image_settings(
            item["media_content_id"],
            **{k: v for k, v in settings.items() if k != "dither_mode" or v},
        )
        return item

    @callback
    def _ai_title(self, media_content_id: str) -> str | None:
        for playlist in self.store.playlists.values():
            for item in playlist["items"]:
                if item["media_content_id"] == media_content_id:
                    return item.get("title")
        return None

    @callback
    def new_ai_item(
        self,
        prompt: str,
        *,
        title: str | None = None,
        entity_id: str | None = None,
        epaper: bool = True,
    ) -> dict[str, Any]:
        """A playlist item that generates a fresh image from a prompt each time."""
        prompt = (prompt or "").strip()
        if not prompt:
            raise ServiceValidationError("Describe the image to generate")
        item: dict[str, Any] = {
            "media_content_id": f"{AI_PREFIX}{new_id()}",
            "media_content_type": AI_CONTENT_TYPE,
            "title": (title or ai.plain_title(prompt))[:80],
            "prompt": prompt,
            "epaper": epaper,
        }
        if entity_id:
            item["ai_entity_id"] = entity_id
        return item

    @callback
    def _set_stage(self, device_id: str, stage: str) -> None:
        runtime = self.runtime[device_id]
        if runtime.stage != stage:
            runtime.stage = stage
            self.notify()

    @callback
    def _handle_failure(self, device_id: str, target: dict[str, Any], err: Exception) -> None:
        runtime = self.runtime[device_id]
        message = str(err) or type(err).__name__
        _LOGGER.warning(
            "Could not update %s with %s: %s",
            self.screen_name(device_id),
            target.get("title") or target["media_content_id"],
            message,
        )
        runtime.status = STATUS_ERROR
        runtime.stage = None
        runtime.error = message
        runtime.pending = None
        self.hass.bus.async_fire(
            EVENT_UPLOAD_FAILED, {"device_id": device_id, **target, "error": message}
        )
        if runtime.retries < MAX_RETRIES:
            runtime.retries += 1
            runtime.retry_target = target
            self._schedule_advance(
                device_id,
                dt_util.utcnow() + timedelta(seconds=RETRY_DELAY_SECONDS),
                force=True,
            )
        else:
            runtime.retries = 0
            runtime.retry_target = None
            self._schedule_advance(device_id)
        self.notify()

    # ================================================================== timers

    @callback
    def _interval(self, device_id: str) -> int:
        playlist = self.active_playlist(device_id)
        return int(playlist.get("interval") or 0) if playlist else 0

    @callback
    def _schedule_advance(
        self, device_id: str, when: datetime | None = None, *, force: bool = False
    ) -> None:
        """(Re)arm the screen's timer for the next change or a retry."""
        runtime = self.runtime[device_id]
        screen = self.store.screen(device_id)
        if runtime.unsub_timer:
            runtime.unsub_timer()
            runtime.unsub_timer = None
        interval = self._interval(device_id)
        playlist = self.active_playlist(device_id)
        enabled = bool(screen["auto_advance"] and playlist and playlist["items"] and interval > 0)
        if not enabled and not force:
            if screen["next_change"] is not None:
                screen["next_change"] = None
                self.store.async_save()
            return
        if when is None:
            when = dt_util.utcnow() + timedelta(minutes=interval)
        screen["next_change"] = when.isoformat()
        self.store.async_save()

        @callback
        def _fire(_now: datetime) -> None:
            runtime.unsub_timer = None
            if runtime.retry_target is not None:
                target, runtime.retry_target = runtime.retry_target, None
                self._start_push(device_id, target, retry=True)
                return
            self.hass.async_create_task(self.async_step(device_id, 1, auto=True))

        runtime.unsub_timer = async_track_point_in_utc_time(self.hass, _fire, when)

    @callback
    def _restore_timer(self, device_id: str, now: datetime) -> None:
        """After a restart, continue where we left off without an immediate refresh."""
        screen = self.store.screen(device_id)
        if not screen["auto_advance"] or self._interval(device_id) <= 0:
            self._schedule_advance(device_id)
            return
        stored = dt_util.parse_datetime(screen["next_change"]) if screen["next_change"] else None
        earliest = now + timedelta(seconds=STARTUP_DELAY_SECONDS)
        when = stored if stored and stored > earliest else earliest
        self._schedule_advance(device_id, when)

    @callback
    def _setup_rules(self, device_id: str) -> None:
        """Arm the time-of-day schedule rules for a screen."""
        runtime = self.runtime[device_id]
        for unsub in runtime.unsub_rules:
            unsub()
        runtime.unsub_rules = []
        for rule in self.store.screen(device_id)["schedule"]:
            if not rule.get("enabled", True):
                continue
            try:
                hour, minute = (int(x) for x in rule["time"].split(":")[:2])
            except (ValueError, KeyError):
                _LOGGER.warning("Ignoring schedule rule with bad time: %s", rule)
                continue
            runtime.unsub_rules.append(
                async_track_time_change(
                    self.hass,
                    self._rule_callback(device_id, rule),
                    hour=hour,
                    minute=minute,
                    second=0,
                )
            )

    def _rule_callback(self, device_id: str, rule: dict[str, Any]) -> Callable[[datetime], None]:
        @callback
        def _run(now: datetime) -> None:
            if dt_util.as_local(now).weekday() not in rule.get("days", range(7)):
                return
            if rule["playlist_id"] not in self.store.playlists:
                return
            _LOGGER.debug("Schedule rule %s switching %s", rule, device_id)
            self.hass.async_create_task(
                self._async_run_rule(device_id, rule["playlist_id"])
            )

        return _run

    async def _async_run_rule(self, device_id: str, playlist_id: str) -> None:
        try:
            await self.async_set_playlist(device_id, playlist_id, show=True)
        except HomeAssistantError as err:
            _LOGGER.warning("Schedule rule failed: %s", err)
