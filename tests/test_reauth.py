"""Auth classification (fake tinytuya replies) and the reauth flow."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState, SOURCE_REAUTH
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nuwave.api import NuWaveAuthError, NuWaveDevice, NuWaveError
from custom_components.nuwave.const import (
    CONF_DEVICE_ID, CONF_LOCAL_KEY, CONF_PROTOCOL_VERSION, DOMAIN,
)

OLD_KEY = "oldkey0000000test"
NEW_KEY = "newkey0000000test"


def _err(code: int, text: str) -> dict:
    # Shape of tinytuya.core.error_helper.error_json()
    return {"Error": text, "Err": str(code), "Payload": None}


@pytest.mark.parametrize(
    ("reply", "auth"),
    [
        (_err(914, "Check device key or version"), True),   # 3.4/3.5 negotiation failed, bad key length
        (_err(904, "Unexpected Payload from Device"), True),  # 3.3 wrong key: decrypt fails
        (_err(901, "Network Error: Unable to Connect"), False),
        (_err(902, "Timeout Waiting for Device"), False),
        (_err(905, "Network Error: Device Unreachable"), False),
        (_err(900, "Invalid JSON Response from Device"), False),
        (None, False),
    ],
)
def test_check_classification(reply, auth):
    expected = NuWaveAuthError if auth else NuWaveError
    with pytest.raises(expected) as exc:
        NuWaveDevice._check(reply)
    assert isinstance(exc.value, NuWaveAuthError) is auth


def test_check_ok():
    assert NuWaveDevice._check({"dps": {"1": True}}) == {"dps": {"1": True}}


class FakeDevice:
    """Stand-in for NuWaveDevice; behaviour is set per test."""

    raises: Exception | None = None
    keys_seen: list[str] = []
    good_key: str | None = None

    def __init__(self, host, device_id, local_key, version):
        self.local_key = local_key
        FakeDevice.keys_seen.append(local_key)

    async def async_status(self):
        if FakeDevice.raises is not None:
            raise FakeDevice.raises
        if FakeDevice.good_key is not None and self.local_key != FakeDevice.good_key:
            raise NuWaveAuthError("Check device key or version")
        return {"1": True}

    async def async_set(self, dps):
        return None

    async def async_close(self):
        return None

    connected = True

    @property
    def auth_failed(self):
        if FakeDevice.raises is not None:
            return isinstance(FakeDevice.raises, NuWaveAuthError)
        return FakeDevice.good_key is not None and self.local_key != FakeDevice.good_key

    down_since = None

    # Push API used by the coordinator (no push in these tests).
    def async_add_listener(self, cb):
        return lambda: None

    def async_add_state_listener(self, cb):
        return lambda: None


@pytest.fixture(autouse=True)
def fake_device():
    FakeDevice.raises = None
    FakeDevice.good_key = None
    FakeDevice.keys_seen = []
    with patch("custom_components.nuwave.NuWaveDevice", FakeDevice), \
         patch("custom_components.nuwave.config_flow.NuWaveDevice", FakeDevice), \
         patch("custom_components.nuwave.PLATFORMS", []):
        yield FakeDevice


def _entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id="test0000000000device",
        data={
            CONF_HOST: "192.0.2.10",
            CONF_DEVICE_ID: "test0000000000device",
            CONF_LOCAL_KEY: OLD_KEY,
            CONF_PROTOCOL_VERSION: "3.5",
        },
    )


def _reauth_flows(hass):
    return [f for f in hass.config_entries.flow.async_progress() if f["context"]["source"] == SOURCE_REAUTH]


async def test_first_refresh_auth_failure_starts_reauth(hass: HomeAssistant, fake_device):
    fake_device.raises = NuWaveAuthError("Check device key or version")
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert len(_reauth_flows(hass)) == 1


async def test_later_auth_failure_starts_reauth(hass: HomeAssistant, fake_device):
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert not _reauth_flows(hass)

    fake_device.raises = NuWaveAuthError("Check device key or version")
    # No entities are loaded (PLATFORMS patched out), so the poll timer is idle; refresh directly.
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert len(_reauth_flows(hass)) == 1


async def test_transient_failure_first_refresh_is_not_ready(hass: HomeAssistant, fake_device):
    fake_device.raises = NuWaveError("Timeout Waiting for Device")
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not _reauth_flows(hass)


async def test_transient_failure_later_does_not_start_reauth(hass: HomeAssistant, fake_device):
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    fake_device.raises = NuWaveError("Timeout Waiting for Device")
    # No entities are loaded (PLATFORMS patched out), so the poll timer is idle; refresh directly.
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert not entry.runtime_data.last_update_success
    assert not _reauth_flows(hass)


async def test_reauth_flow_success_updates_key_and_reloads(hass: HomeAssistant, fake_device):
    entry = _entry()
    entry.add_to_hass(hass)
    fake_device.good_key = OLD_KEY
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    fake_device.good_key = NEW_KEY  # device re-paired: old key now rejected

    result = await entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"] == {"name": "Mock Title", "device_id": "test0000000000device", "host": "192.0.2.10"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LOCAL_KEY: NEW_KEY, CONF_PROTOCOL_VERSION: "3.4"})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_LOCAL_KEY] == NEW_KEY
    assert entry.data[CONF_PROTOCOL_VERSION] == "3.4"
    assert entry.data[CONF_HOST] == "192.0.2.10"
    assert entry.state is ConfigEntryState.LOADED
    assert NEW_KEY in fake_device.keys_seen[2:]  # reload rebuilt the device with the new key


async def test_reauth_wrong_key_shows_invalid_auth(hass: HomeAssistant, fake_device):
    entry = _entry()
    entry.add_to_hass(hass)
    fake_device.good_key = NEW_KEY
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LOCAL_KEY: "wrongkey00000test", CONF_PROTOCOL_VERSION: "3.5"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    assert entry.data[CONF_LOCAL_KEY] == OLD_KEY


async def test_reauth_unreachable_shows_cannot_connect(hass: HomeAssistant, fake_device):
    entry = _entry()
    entry.add_to_hass(hass)
    fake_device.raises = NuWaveError("Network Error: Device Unreachable")
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LOCAL_KEY: NEW_KEY, CONF_PROTOCOL_VERSION: "3.5"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert entry.data[CONF_LOCAL_KEY] == OLD_KEY
