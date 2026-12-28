"""Config flow tests: menu, guided (cloud) setup and the unchanged manual path."""

from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.nuwave.api import NuWaveAuthError
from custom_components.nuwave.cloud import (
    CloudAuthError, CloudDevice, CloudNoDevicesError,
)
from custom_components.nuwave.const import DOMAIN

DEV = CloudDevice(
    device_id="test0000000000device", name="Purifier", local_key="fakekey0000000ab",
    ip="203.0.113.5", product_name="OxyPure", product_id="9oeeyjxwjgp882il",
)
CREDS = {"region": "us", "access_id": "fakeid", "access_secret": "fakesecret"}
CLOUD = "custom_components.nuwave.config_flow.TuyaCloudClient.async_list_devices"
SCAN = "custom_components.nuwave.config_flow.scan_lan"
DEVICE = "custom_components.nuwave.config_flow.NuWaveDevice"


def _device_mock(status_exc=None):
    m = AsyncMock()
    m.async_status.side_effect = status_exc
    return m


async def _start(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    assert set(result["menu_options"]) == {"guided", "local"}
    return result


async def test_guided_creates_entry(hass):
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "guided"})
    assert result["step_id"] == "guided"
    with patch(CLOUD, AsyncMock(return_value=[DEV])):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["step_id"] == "pick_device"
    with patch(SCAN, return_value=[{"host": "192.0.2.10", "device_id": DEV.device_id, "version": "3.5"}]):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"device": DEV.device_id})
    assert result["step_id"] == "guided_connect"
    with patch(DEVICE, return_value=_device_mock()):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"host": "192.0.2.10", "protocol_version": "3.5"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        "host": "192.0.2.10", "device_id": DEV.device_id, "local_key": DEV.local_key,
        "protocol_version": "3.5"}
    assert "fakesecret" not in str(result["data"]) and "fakeid" not in str(result["data"])


async def test_guided_wrong_credentials(hass):
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "guided"})
    with patch(CLOUD, AsyncMock(side_effect=CloudAuthError("bad"))):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "guided"
    assert result["errors"] == {"base": "cloud_invalid_auth"}


async def test_guided_no_devices_falls_back_to_menu(hass):
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "guided"})
    with patch(CLOUD, AsyncMock(side_effect=CloudNoDevicesError("none"))):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "cloud_no_devices"
    assert "local" in result["menu_options"]


async def test_guided_local_connect_failure(hass):
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "guided"})
    with patch(CLOUD, AsyncMock(return_value=[DEV])):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    with patch(SCAN, return_value=[]):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"device": DEV.device_id})
    with patch(DEVICE, return_value=_device_mock(NuWaveAuthError("x"))):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"host": "192.0.2.10", "protocol_version": "3.5"})
    assert result["errors"] == {"base": "invalid_auth"}


async def test_manual_path_unchanged(hass):
    result = await _start(hass)
    with patch(SCAN, return_value=[]):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "local"})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "manual"
    with patch(DEVICE, return_value=_device_mock()):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {
            "host": "192.0.2.11", "device_id": "test0000000000device",
            "local_key": "fakekey0000000ab", "protocol_version": "3.5"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["local_key"] == "fakekey0000000ab"
