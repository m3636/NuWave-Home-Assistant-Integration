"""Config flow: LAN discovery to prefill, then manual entry and validation."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers import selector
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .api import NuWaveAuthError, NuWaveDevice, NuWaveError, scan_lan
from .discovery import DiscoveredDevice, async_probe_device, is_nuwave_product_key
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
        self._discovered: DiscoveredDevice | None = None

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """Handle a DHCP hit; the generic Tuya OUI means we must confirm over UDP."""
        found = await async_probe_device(self.hass, discovery_info.ip)
        if found is None or not is_nuwave_product_key(found["product_key"]):
            return self.async_abort(reason="not_nuwave_device")
        await self.async_set_unique_id(found["device_id"])
        self._abort_if_unique_id_configured(updates={CONF_HOST: found["ip"]})
        self._discovered = found
        self.context["title_placeholders"] = {"host": found["ip"]}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the discovered device, then continue to the form asking for the local key."""
        assert self._discovered is not None
        found = self._discovered
        if user_input is not None:
            self._prefill = {
                "host": found["ip"], "device_id": found["device_id"],
                "version": found["version"] if found["version"] in SUPPORTED_PROTOCOL_VERSIONS else "",
            }
            return await self.async_step_manual()
        return self.async_show_form(
            step_id="discovery_confirm",
            description_placeholders={
                "host": found["ip"], "device_id": found["device_id"], "version": found["version"] or "?",
            },
        )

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
