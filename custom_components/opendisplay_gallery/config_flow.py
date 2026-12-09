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
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .compat import vol
from .const import (
    CONF_RENDERER,
    CONF_RENDERER_OPTIONS,
    CONF_RENDERER_URL,
    CONF_UPLOAD_FOLDER,
    DEFAULT_RENDERER,
    DEFAULT_RENDERER_URLS,
    DEFAULT_UPLOAD_FOLDER,
    DOMAIN,
    OPENDISPLAY_DOMAIN,
    RENDERER_URL,
    RENDERERS,
)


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
    """Options: where uploads are stored and how dashboard pages are rendered."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage options."""
        errors: dict[str, str] = {}
        options = self.config_entry.options
        if user_input is not None:
            folder = user_input[CONF_UPLOAD_FOLDER].strip().strip("/")
            kind = user_input.get(CONF_RENDERER, DEFAULT_RENDERER)
            url = (user_input.get(CONF_RENDERER_URL) or "").strip()
            extra = (user_input.get(CONF_RENDERER_OPTIONS) or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9_\- ]+(/[A-Za-z0-9_\- ]+)*", folder):
                errors[CONF_UPLOAD_FOLDER] = "invalid_folder"
            if url and not url.startswith(("http://", "https://")):
                errors[CONF_RENDERER_URL] = "invalid_url"
            elif kind == RENDERER_URL and url and "{path}" not in url:
                errors[CONF_RENDERER_URL] = "missing_path"
            if not errors:
                data: dict[str, Any] = {CONF_UPLOAD_FOLDER: folder, CONF_RENDERER: kind}
                # A blank address means the app's usual address on Home Assistant.
                if url and url != DEFAULT_RENDERER_URLS[kind]:
                    data[CONF_RENDERER_URL] = url
                if extra:
                    data[CONF_RENDERER_OPTIONS] = extra
                return self.async_create_entry(data=data)
            options = user_input
        kind = options.get(CONF_RENDERER, DEFAULT_RENDERER)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_UPLOAD_FOLDER,
                        default=options.get(CONF_UPLOAD_FOLDER, DEFAULT_UPLOAD_FOLDER),
                    ): str,
                    vol.Required(CONF_RENDERER, default=kind): SelectSelector(
                        SelectSelectorConfig(
                            options=RENDERERS,
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key="renderer",
                        )
                    ),
                    vol.Optional(
                        CONF_RENDERER_URL,
                        description={"suggested_value": options.get(CONF_RENDERER_URL, "")},
                    ): TextSelector(),
                    vol.Optional(
                        CONF_RENDERER_OPTIONS,
                        description={
                            "suggested_value": options.get(CONF_RENDERER_OPTIONS, "")
                        },
                    ): TextSelector(),
                }
            ),
            errors=errors,
            description_placeholders={
                "puppet_url": DEFAULT_RENDERER_URLS["puppet"],
                "kindle_url": DEFAULT_RENDERER_URLS["kindle"],
            },
        )
