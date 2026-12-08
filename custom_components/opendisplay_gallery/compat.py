"""Compatibility helpers across Home Assistant versions."""

from __future__ import annotations

try:  # Home Assistant 2026.10+ uses probatio (a voluptuous-compatible fork).
    import probatio as vol
except ImportError:  # pragma: no cover - older Home Assistant
    import voluptuous as vol  # type: ignore[no-redef]

from homeassistant.helpers import device_registry as dr


def device_entry_ids(device: dr.DeviceEntry) -> set[str]:
    """Config entry ids of a device (HA 2026.10+ has exactly one)."""
    entry_id = getattr(device, "config_entry_id", None)
    if entry_id is not None:
        return {entry_id}
    return set(getattr(device, "config_entries", ()))


__all__ = ["device_entry_ids", "vol"]
