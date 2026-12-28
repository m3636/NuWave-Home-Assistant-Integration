"""Config flow: LAN discovery to prefill, then manual entry and validation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers import selector

from .api import NuWaveAuthError, NuWaveDevice, NuWaveError, scan_lan
from .const import (
    CONF_DEVICE_ID, CONF_LOCAL_KEY, CONF_PROTOCOL_VERSION, DEFAULT_PROTOCOL_VERSION,
    DOMAIN, SUPPORTED_PROTOCOL_VERSIONS,
)

MANUAL = "__manual__"


class NuWaveConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._found: dict[str, dict[str, str]] = {}
        self._prefill: dict[str, str] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Scan the LAN; let the user pick a device or go manual."""
        if user_input is not None:
            choice = user_input["device"]
            self._prefill = self._found.get(choice, {})
            return await self.async_step_manual()
        try:
            found = await self.hass.async_add_executor_job(scan_lan)
        except Exception:  # noqa: BLE001 - discovery is best effort
            found = []
        self._found = {d["host"]: d for d in found}
        if not self._found:
            return await self.async_step_manual()
        options = [
            selector.SelectOptionDict(value=h, label=f"{h} ({d['device_id']})")
            for h, d in self._found.items()
        ] + [selector.SelectOptionDict(value=MANUAL, label="Enter manually")]
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required("device"): selector.SelectSelector(
                selector.SelectSelectorConfig(options=options))}),
        )

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_DEVICE_ID])
            self._abort_if_unique_id_configured()
            device = NuWaveDevice(
                user_input[CONF_HOST], user_input[CONF_DEVICE_ID],
                user_input[CONF_LOCAL_KEY], user_input[CONF_PROTOCOL_VERSION],
            )
            try:
                await device.async_status()
            except NuWaveAuthError:
                errors["base"] = "invalid_auth"
            except NuWaveError:
                errors["base"] = "cannot_connect"
            finally:
                await device.async_close()
            if not errors:
                return self.async_create_entry(title="NuWave OxyPure", data=user_input)
        p = user_input or self._prefill
        schema = vol.Schema({
            vol.Required(CONF_HOST, default=p.get("host", "")): str,
            vol.Required(CONF_DEVICE_ID, default=p.get("device_id", "")): str,
            vol.Required(CONF_LOCAL_KEY, default=p.get(CONF_LOCAL_KEY, "")): str,
            vol.Required(CONF_PROTOCOL_VERSION, default=p.get("version") or p.get(CONF_PROTOCOL_VERSION)
                         or DEFAULT_PROTOCOL_VERSION): vol.In(SUPPORTED_PROTOCOL_VERSIONS),
        })
        return self.async_show_form(step_id="manual", data_schema=schema, errors=errors)

    # --- re-authentication (appended last on purpose; see docs/reauth.md) ---

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start reauth when the coordinator reports the stored key was rejected."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new local key / protocol version and validate it live."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            device = NuWaveDevice(
                entry.data[CONF_HOST], entry.data[CONF_DEVICE_ID],
                user_input[CONF_LOCAL_KEY], user_input[CONF_PROTOCOL_VERSION],
            )
            try:
                await device.async_status()
            except NuWaveAuthError:
                errors["base"] = "invalid_auth"
            except NuWaveError:
                errors["base"] = "cannot_connect"
            finally:
                await device.async_close()
            if not errors:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_LOCAL_KEY: user_input[CONF_LOCAL_KEY],
                        CONF_PROTOCOL_VERSION: user_input[CONF_PROTOCOL_VERSION],
                    },
                    reason="reauth_successful",
                )
        version = (user_input or {}).get(CONF_PROTOCOL_VERSION) or entry.data.get(
            CONF_PROTOCOL_VERSION, DEFAULT_PROTOCOL_VERSION
        )
        schema = vol.Schema({
            vol.Required(CONF_LOCAL_KEY, default=(user_input or {}).get(CONF_LOCAL_KEY, "")): str,
            vol.Required(CONF_PROTOCOL_VERSION, default=version): vol.In(SUPPORTED_PROTOCOL_VERSIONS),
        })
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "device_id": entry.data[CONF_DEVICE_ID],
                "host": entry.data[CONF_HOST],
            },
        )
