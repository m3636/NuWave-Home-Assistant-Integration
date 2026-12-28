"""Config flow: LAN discovery to prefill, then manual entry and validation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .api import NuWaveAuthError, NuWaveDevice, NuWaveError, scan_lan
from .cloud import (
    REGION_HOSTS, CloudAuthError, CloudDevice, CloudNoDevicesError, CloudPermissionError,
    TuyaCloudClient,
)
from .discovery import DiscoveredDevice, async_probe_device, is_nuwave_product_key
from .const import (
    CONF_DEVICE_ID, CONF_LOCAL_KEY, CONF_PROTOCOL_VERSION, DEFAULT_PROTOCOL_VERSION,
    DOMAIN, SUPPORTED_PROTOCOL_VERSIONS,
)

MANUAL = "__manual__"
CLOUD_REGION = "region"
CLOUD_ACCESS_ID = "access_id"
CLOUD_SECRET_FIELD = "access_secret"


class NuWaveConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._found: dict[str, dict[str, str]] = {}
        self._prefill: dict[str, str] = {}
        # Guided setup state. Held in memory only; the Tuya IoT credentials are
        # never put in the config entry. The fetched local key is (it is needed).
        self._cloud_devices: dict[str, CloudDevice] = {}
        self._cloud_choice: CloudDevice | None = None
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
        """Show the discovered device and offer guided or manual key entry."""
        assert self._discovered is not None
        found = self._discovered
        self._prefill = {
            "host": found["ip"], "device_id": found["device_id"],
            "version": found["version"] if found["version"] in SUPPORTED_PROTOCOL_VERSIONS else "",
        }
        return self.async_show_menu(
            step_id="discovery_confirm",
            menu_options=["guided", "manual"],
            description_placeholders={
                "host": found["ip"], "device_id": found["device_id"], "version": found["version"] or "?",
            },
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """First step: guided setup via the user's Tuya IoT project, or manual entry."""
        return self.async_show_menu(step_id="user", menu_options=["guided", "local"])

    async def async_step_local(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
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
            step_id="local",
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

    # ---- Guided setup (Tuya IoT developer project) -------------------------------------

    async def async_step_guided(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Collect region + Access ID/Secret of the user's own Tuya IoT project."""
        errors: dict[str, str] = {}
        if user_input is not None:
            client = TuyaCloudClient(
                async_get_clientsession(self.hass), user_input[CLOUD_REGION],
                user_input[CLOUD_ACCESS_ID], user_input[CLOUD_SECRET_FIELD],
            )
            try:
                devices = await client.async_list_devices()
            except CloudAuthError:
                errors["base"] = "cloud_invalid_auth"
            except CloudPermissionError:
                errors["base"] = "cloud_permission"
            except CloudNoDevicesError:
                # Typical for white-label (OEM) app accounts: fail soft to a menu.
                return await self.async_step_cloud_no_devices()
            except Exception:  # noqa: BLE001 - network/unknown; message never includes secrets
                errors["base"] = "cloud_cannot_connect"
            else:
                self._cloud_devices = {d.device_id: d for d in devices}
                return await self.async_step_pick_device()
        region = (user_input or {}).get(CLOUD_REGION, "us")
        schema = vol.Schema({
            vol.Required(CLOUD_REGION, default=region): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=list(REGION_HOSTS), translation_key="cloud_region",
                    mode=selector.SelectSelectorMode.DROPDOWN)),
            vol.Required(CLOUD_ACCESS_ID): str,
            vol.Required(CLOUD_SECRET_FIELD): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
        })
        return self.async_show_form(step_id="guided", data_schema=schema, errors=errors)

    async def async_step_cloud_no_devices(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Nothing linked to the project: offer retry or manual entry."""
        return self.async_show_menu(step_id="cloud_no_devices", menu_options=["guided", "local"])

    async def async_step_pick_device(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose which cloud device is the purifier, then look for its LAN address."""
        if user_input is not None:
            self._cloud_choice = self._cloud_devices[user_input["device"]]
            # Keep what DHCP discovery learned if it is this same device.
            if self._prefill.get("device_id") != self._cloud_choice.device_id:
                self._prefill = {}
            try:
                found = await self.hass.async_add_executor_job(scan_lan)
            except Exception:  # noqa: BLE001 - discovery is best effort
                found = []
            for d in found:
                if d["device_id"] == self._cloud_choice.device_id:
                    self._prefill = d
            return await self.async_step_guided_connect()
        options = [
            selector.SelectOptionDict(value=d.device_id, label=d.label)
            for d in self._cloud_devices.values()
        ]
        return self.async_show_form(
            step_id="pick_device",
            data_schema=vol.Schema({vol.Required("device"): selector.SelectSelector(
                selector.SelectSelectorConfig(options=options))}),
        )

    async def async_step_guided_connect(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the LAN address (the cloud only knows the public IP) and verify locally."""
        assert self._cloud_choice is not None
        choice = self._cloud_choice
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(choice.device_id)
            self._abort_if_unique_id_configured()
            data = {
                CONF_HOST: user_input[CONF_HOST], CONF_DEVICE_ID: choice.device_id,
                CONF_LOCAL_KEY: choice.local_key,
                CONF_PROTOCOL_VERSION: user_input[CONF_PROTOCOL_VERSION],
            }
            device = NuWaveDevice(
                data[CONF_HOST], data[CONF_DEVICE_ID], data[CONF_LOCAL_KEY],
                data[CONF_PROTOCOL_VERSION],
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
                return self.async_create_entry(title="NuWave OxyPure", data=data)
        p = user_input or self._prefill
        schema = vol.Schema({
            vol.Required(CONF_HOST, default=p.get("host", "")): str,
            vol.Required(CONF_PROTOCOL_VERSION, default=p.get("version") or p.get(CONF_PROTOCOL_VERSION)
                         or DEFAULT_PROTOCOL_VERSION): vol.In(SUPPORTED_PROTOCOL_VERSIONS),
        })
        return self.async_show_form(step_id="guided_connect", data_schema=schema, errors=errors)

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
