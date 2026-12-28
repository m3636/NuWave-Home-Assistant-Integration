"""Config flow: LAN discovery to prefill, then manual entry and validation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH, ConfigEntry, ConfigEntryState, ConfigFlow, ConfigFlowResult,
)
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
UPDATE_MENU = ["update_cloud", "update_manual"]


async def _async_connect_error(host: str, device_id: str, local_key: str, version: str) -> str | None:
    """Try the connection once; return a form error key, or None on success."""
    try:
        device = NuWaveDevice(host, device_id, local_key, version)
    except ValueError:  # e.g. characters pasted into the key that no key contains
        return "invalid_auth"
    try:
        await device.async_status()
    except NuWaveAuthError:
        return "invalid_auth"
    except NuWaveError:
        return "cannot_connect"
    finally:
        await device.async_close()
    return None


def _cloud_schema(user_input: dict[str, Any] | None) -> vol.Schema:
    """Region + Access ID/Secret of the user's own Tuya IoT project."""
    region = (user_input or {}).get(CLOUD_REGION, "us")
    return vol.Schema({
        vol.Required(CLOUD_REGION, default=region): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=list(REGION_HOSTS), translation_key="cloud_region",
                mode=selector.SelectSelectorMode.DROPDOWN)),
        vol.Required(CLOUD_ACCESS_ID): str,
        vol.Required(CLOUD_SECRET_FIELD): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
    })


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
        # Key fetched from the cloud during reauth/reconfigure.
        self._fetched_key: str | None = None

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
            user_input = {k: v.strip() for k, v in user_input.items()}  # pasted values
            await self.async_set_unique_id(user_input[CONF_DEVICE_ID])
            self._abort_if_unique_id_configured()
            if error := await _async_connect_error(
                user_input[CONF_HOST], user_input[CONF_DEVICE_ID],
                user_input[CONF_LOCAL_KEY], user_input[CONF_PROTOCOL_VERSION],
            ):
                errors["base"] = error
            else:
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

    async def _async_fetch_cloud(self, user_input: dict[str, Any]) -> tuple[list[CloudDevice], str | None]:
        """List the devices in the user's project; return ``(devices, error_key)``."""
        client = TuyaCloudClient(
            async_get_clientsession(self.hass), user_input[CLOUD_REGION],
            user_input[CLOUD_ACCESS_ID].strip(), user_input[CLOUD_SECRET_FIELD].strip(),
        )
        try:
            return await client.async_list_devices(), None
        except CloudAuthError:
            return [], "cloud_invalid_auth"
        except CloudPermissionError:
            return [], "cloud_permission"
        except CloudNoDevicesError:
            return [], "cloud_no_devices"
        except Exception:  # noqa: BLE001 - network/unknown; message never includes secrets
            return [], "cloud_cannot_connect"

    async def async_step_guided(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Collect region + Access ID/Secret of the user's own Tuya IoT project."""
        errors: dict[str, str] = {}
        if user_input is not None:
            devices, error = await self._async_fetch_cloud(user_input)
            if error == "cloud_no_devices":
                # Typical for white-label (OEM) app accounts: fail soft to a menu.
                return await self.async_step_cloud_no_devices()
            if error:
                errors["base"] = error
            else:
                self._cloud_devices = {d.device_id: d for d in devices}
                return await self.async_step_pick_device()
        return self.async_show_form(step_id="guided", data_schema=_cloud_schema(user_input), errors=errors)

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
            if error := await _async_connect_error(
                data[CONF_HOST], data[CONF_DEVICE_ID], data[CONF_LOCAL_KEY],
                data[CONF_PROTOCOL_VERSION],
            ):
                errors["base"] = error
            else:
                return self.async_create_entry(title="NuWave OxyPure", data=data)
        p = user_input or self._prefill
        schema = vol.Schema({
            vol.Required(CONF_HOST, default=p.get("host", "")): str,
            vol.Required(CONF_PROTOCOL_VERSION, default=p.get("version") or p.get(CONF_PROTOCOL_VERSION)
                         or DEFAULT_PROTOCOL_VERSION): vol.In(SUPPORTED_PROTOCOL_VERSIONS),
        })
        return self.async_show_form(step_id="guided_connect", data_schema=schema, errors=errors)

    # --- re-authentication and reconfigure (see docs/reauth.md) ---

    def _existing_entry(self) -> ConfigEntry:
        if self.source == SOURCE_REAUTH:
            return self._get_reauth_entry()
        return self._get_reconfigure_entry()

    def _existing_placeholders(self) -> dict[str, str]:
        data = self._existing_entry().data
        return {"device_id": data[CONF_DEVICE_ID], "host": data[CONF_HOST]}

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start reauth when the coordinator reports the stored key was rejected."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose how to provide the new local key."""
        return self.async_show_menu(
            step_id="reauth_confirm", menu_options=UPDATE_MENU,
            description_placeholders=self._existing_placeholders(),
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address, key or protocol version of a configured purifier."""
        return self.async_show_menu(
            step_id="reconfigure", menu_options=UPDATE_MENU,
            description_placeholders=self._existing_placeholders(),
        )

    async def async_step_update_cloud(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Fetch the current local key from the user's Tuya IoT project."""
        errors: dict[str, str] = {}
        if user_input is not None:
            entry = self._existing_entry()
            devices, error = await self._async_fetch_cloud(user_input)
            match = next((d for d in devices if d.device_id == entry.data[CONF_DEVICE_ID]), None)
            if error and error != "cloud_no_devices":
                errors["base"] = error
            elif match is None:
                errors["base"] = "cloud_device_not_found"
            else:
                self._fetched_key = match.local_key
                return await self._async_apply_update(
                    entry.data[CONF_HOST], entry.data[CONF_PROTOCOL_VERSION])
        return self.async_show_form(
            step_id="update_cloud", data_schema=_cloud_schema(user_input), errors=errors)

    async def async_step_update_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Type the address / key / version. A blank key keeps the known one."""
        if user_input is not None:
            return await self._async_apply_update(
                user_input[CONF_HOST].strip(), user_input[CONF_PROTOCOL_VERSION],
                user_input.get(CONF_LOCAL_KEY, "").strip(),
            )
        data = self._existing_entry().data
        return self._update_manual_form(data[CONF_HOST], data[CONF_PROTOCOL_VERSION])

    def _update_manual_form(
        self, host: str, version: str, key: str = "", error: str | None = None
    ) -> ConfigFlowResult:
        schema = vol.Schema({
            vol.Required(CONF_HOST, default=host): str,
            vol.Optional(CONF_LOCAL_KEY, description={"suggested_value": key}): str,
            vol.Required(CONF_PROTOCOL_VERSION, default=version): vol.In(SUPPORTED_PROTOCOL_VERSIONS),
        })
        return self.async_show_form(
            step_id="update_manual", data_schema=schema,
            errors={"base": error} if error else {},
            description_placeholders=self._existing_placeholders(),
        )

    async def _async_apply_update(self, host: str, version: str, typed_key: str = "") -> ConfigFlowResult:
        """Validate against the purifier, then store and reload."""
        entry = self._existing_entry()
        key = typed_key or self._fetched_key or entry.data[CONF_LOCAL_KEY]
        # The purifier may serve only one local client, so release ours first.
        was_running = entry.state in (ConfigEntryState.LOADED, ConfigEntryState.SETUP_RETRY)
        if was_running:
            await self.hass.config_entries.async_unload(entry.entry_id)
        error: str | None = "cannot_connect"
        try:
            error = await _async_connect_error(host, entry.data[CONF_DEVICE_ID], key, version)
        finally:
            if error and was_running:  # also if the flow is cancelled mid-check
                await self.hass.config_entries.async_setup(entry.entry_id)
        if error:
            return self._update_manual_form(host, version, typed_key, error)
        return self.async_update_reload_and_abort(
            entry,
            data_updates={CONF_HOST: host, CONF_LOCAL_KEY: key, CONF_PROTOCOL_VERSION: version},
            reason="reauth_successful" if self.source == SOURCE_REAUTH else "reconfigure_successful",
        )
