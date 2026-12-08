"""Config flow for OpenDisplay Gallery."""

from __future__ import annotations

import re
from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback

from .compat import vol
from .const import CONF_UPLOAD_FOLDER, DEFAULT_UPLOAD_FOLDER, DOMAIN, OPENDISPLAY_DOMAIN


class GalleryConfigFlow(ConfigFlow, domain=DOMAIN):
    """Single-instance setup: no questions needed."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Confirm setup."""
        if user_input is not None:
            return self.async_create_entry(title="OpenDisplay Gallery", data={})
        screens = len(self.hass.config_entries.async_entries(OPENDISPLAY_DOMAIN))
        return self.async_show_form(
            step_id="user",
            description_placeholders={"screens": str(screens)},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return GalleryOptionsFlow()


class GalleryOptionsFlow(OptionsFlow):
    """Options: where uploads are stored."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            folder = user_input[CONF_UPLOAD_FOLDER].strip().strip("/")
            if not re.fullmatch(r"[A-Za-z0-9_\- ]+(/[A-Za-z0-9_\- ]+)*", folder):
                errors[CONF_UPLOAD_FOLDER] = "invalid_folder"
            else:
                return self.async_create_entry(data={CONF_UPLOAD_FOLDER: folder})
        current = self.config_entry.options.get(CONF_UPLOAD_FOLDER, DEFAULT_UPLOAD_FOLDER)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {vol.Required(CONF_UPLOAD_FOLDER, default=current): str}
            ),
            errors=errors,
        )
