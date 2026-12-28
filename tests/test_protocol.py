"""The real tinytuya client against a loopback 3.5 purifier (no mocked library)."""

from __future__ import annotations

import asyncio
import functools
import logging
import time
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nuwave import api, coordinator
from custom_components.nuwave.api import NuWaveAuthError, NuWaveDevice, NuWaveError
from custom_components.nuwave.config_flow import _async_connect_error
from custom_components.nuwave.const import (
    CONF_DEVICE_ID, CONF_LOCAL_KEY, CONF_PROTOCOL_VERSION, DOMAIN,
)
from custom_components.nuwave.diagnostics import async_get_config_entry_diagnostics

from .fake_purifier import FakePurifier

KEY = "testkey000000000"  # fake
WRONG_KEY = "testwrong0000000"  # fake
FULL = {"1": True, "3": "Auto", "4": "3"}


@pytest.fixture
def purifier(socket_enabled, monkeypatch):
    monkeypatch.setattr(api, "RECV_POLL", 0.05)
    monkeypatch.setattr(api, "HEARTBEAT_INTERVAL", 0.2)
    monkeypatch.setattr(api, "BACKOFF_MIN", 0.05)
    monkeypatch.setattr(api, "BACKOFF_MAX", 0.2)
    monkeypatch.setattr(api, "AUTH_RETRY_DELAY", 0.05)
    server = FakePurifier(KEY, FULL)
    real = api.tinytuya.Device
    with patch.object(api.tinytuya, "Device", functools.partial(real, port=server.port)):
        yield server
    server.close()


DEVICE_ID = "testdevice0000000000"  # fake


def _device(key: str = KEY) -> NuWaveDevice:
    return NuWaveDevice("127.0.0.1", DEVICE_ID, key, "3.5")


async def _until(cond, timeout: float = 5.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        await asyncio.sleep(0.01)
    return False


async def test_status_write_and_push(purifier, caplog):
    caplog.set_level(logging.DEBUG, logger="custom_components.nuwave")
    dev = _device()
    pushed: list[dict] = []
    dev.async_add_listener(pushed.append)
    assert await dev.async_status() == FULL

    await dev.async_set({"1": False})
    assert purifier.writes == [{"1": False}]

    purifier.press(dp4="6")
    assert await _until(lambda: {"4": "6"} in pushed)
    # The log lines that tell a pushed frame from a poll (docs/troubleshooting.md).
    assert "Pushed update from purifier: {'4': '6'}" in caplog.text
    assert "status reply: {" in caplog.text
    assert "Wrote: {'1': False}" in caplog.text
    ours = [r for r in caplog.records if r.name.startswith("custom_components.nuwave")]
    assert not any(KEY in r.getMessage() or DEVICE_ID in r.getMessage() for r in ours)
    await dev.async_close()


async def test_the_reply_to_a_write_is_not_thrown_away(purifier):
    """tinytuya consumes the unit's next report as the write's reply."""
    purifier.side_effects = {"4": "6"}  # e.g. Turbo also raising the fan
    dev = _device()
    pushed: list[dict] = []
    await dev.async_status()
    dev.async_add_listener(pushed.append)
    await dev.async_set({"103": "1"})
    assert await _until(lambda: any(u.get("4") == "6" for u in pushed), timeout=1)
    await dev.async_close()


async def test_interim_value_of_a_written_dp_is_not_published(purifier):
    """Seen on the unit: writing speed 3 is first answered with speed 1."""
    dev = _device()
    await dev.async_status()
    pushed: list[dict] = []
    dev.async_add_listener(pushed.append)
    purifier.interim = {"4": "1", "20": 5}
    await dev.async_set({"4": "5"})
    assert await _until(lambda: {"4": "5"} in pushed)
    assert any(u.get("20") == 5 for u in pushed)  # other DPs in that reply still count
    assert not any(u.get("4") == "1" for u in pushed)
    await dev.async_close()


async def test_an_ignored_write_does_not_stall_the_connection(purifier, monkeypatch):
    """The unit sends no report for e.g. Ultimate Clean while it is off."""
    monkeypatch.setattr(api, "WRITE_REPLY_TIMEOUT", 0.2, raising=False)
    dev = _device()
    await dev.async_status()
    purifier.ignored = {"104"}
    started = time.monotonic()
    await dev.async_set({"104": True})
    assert time.monotonic() - started < 2
    assert await dev.async_status() == FULL
    assert purifier.connections == 1
    await dev.async_close()


async def test_connection_survives_heartbeats(purifier):
    dev = _device()
    await dev.async_status()
    assert await _until(lambda: purifier.heartbeats >= 5)
    assert dev.connected and purifier.connections == 1
    # still receiving after all those acknowledgements
    pushed: list[dict] = []
    dev.async_add_listener(pushed.append)
    purifier.press(dp1=False)
    assert await _until(lambda: {"1": False} in pushed)
    await dev.async_close()


async def test_reconnects_after_the_device_hangs_up(purifier):
    dev = _device()
    await dev.async_status()
    purifier.drop()
    assert await _until(lambda: purifier.connections >= 2 and dev.connected)
    assert not dev.auth_failed
    assert await dev.async_status() == FULL
    await dev.async_close()


async def test_wrong_key_is_an_auth_error(purifier):
    dev = _device(WRONG_KEY)
    with pytest.raises(NuWaveAuthError):
        await dev.async_status()
    assert dev.auth_failed
    await dev.async_close()


async def test_busy_device_recovers(purifier):
    """A refused negotiation looks like a bad key; it must not stick."""
    dev = _device()
    await dev.async_status()
    purifier.refuse = True
    purifier.drop()
    assert await _until(lambda: not dev.connected)
    await asyncio.sleep(0.1)
    purifier.refuse = False
    assert await _until(lambda: dev.connected, timeout=8)
    assert not dev.auth_failed
    await dev.async_close()


async def test_silent_death_is_noticed_by_a_status_request(purifier, monkeypatch):
    """Heartbeats alone do not notice a peer that vanished; the fallback poll does."""
    monkeypatch.setattr(api, "CONNECT_TIMEOUT", 0.3)
    dev = _device()
    await dev.async_status()
    purifier.mute = True
    beats = purifier.heartbeats
    assert await _until(lambda: purifier.heartbeats >= beats + 3)
    assert dev.connected  # unanswered heartbeats go unnoticed
    with pytest.raises(NuWaveError):
        await dev.async_status()
    assert not dev.connected and not dev.auth_failed
    await dev.async_close()


async def test_key_with_impossible_characters_is_rejected(purifier):
    """tinytuya raises from its constructor; the flow must report a bad key."""
    assert await _async_connect_error("127.0.0.1", DEVICE_ID, "\u201ctestkey\u201d", "3.5") == "invalid_auth"


async def test_unreachable_is_not_an_auth_error(purifier):
    purifier.close()
    dev = _device()
    with pytest.raises(NuWaveError) as err:
        await dev.async_status()
    assert not isinstance(err.value, NuWaveAuthError)
    await dev.async_close()


async def _setup_entry(hass: HomeAssistant, host: str = "127.0.0.1") -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DEVICE_ID, data={
        CONF_HOST: host, CONF_DEVICE_ID: DEVICE_ID, CONF_LOCAL_KEY: KEY,
        CONF_PROTOCOL_VERSION: "3.5"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _state(hass: HomeAssistant, platform: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{DEVICE_ID}_{key}")
    return hass.states.get(entity_id).state


async def test_home_assistant_follows_pushed_changes(hass: HomeAssistant, purifier):
    entry = await _setup_entry(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert _state(hass, "switch", "sleep") != "on"

    purifier.press(dp106=True)
    assert await _until(lambda: _state(hass, "switch", "sleep") == "on")

    report = await async_get_config_entry_diagnostics(hass, entry)
    assert report["connection"]["pushed_updates"] == 1
    assert report["connection"]["seconds_since_last_push"] is not None
    assert report["dps"]["106"] is True
    for secret in (KEY, DEVICE_ID, "127.0.0.1"):
        assert secret not in str(report)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_reconfigure_releases_the_single_connection(hass: HomeAssistant, purifier):
    """The fake serves one client at a time, so validation needs ours closed."""
    entry = await _setup_entry(hass)
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "update_manual"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PROTOCOL_VERSION: "3.5"})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data[CONF_LOCAL_KEY] == KEY  # left blank: kept
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_diagnostics_when_setup_failed(hass: HomeAssistant, purifier):
    purifier.close()
    entry = await _setup_entry(hass)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    report = await async_get_config_entry_diagnostics(hass, entry)
    assert "connection" not in report and report["setup_error"]
    for secret in (KEY, DEVICE_ID, "127.0.0.1"):
        assert secret not in str(report)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_stale_read_back_does_not_revert_a_command(hass: HomeAssistant, purifier, monkeypatch):
    monkeypatch.setattr(coordinator, "CONFIRM_DELAY", 0.4, raising=False)
    purifier.query_lag = 0.2
    purifier.dps["106"] = False
    entry = await _setup_entry(hass)
    entity_id = er.async_get(hass).async_get_entity_id("switch", DOMAIN, f"{DEVICE_ID}_sleep")

    await hass.services.async_call("switch", "turn_on", {"entity_id": entity_id}, blocking=True)
    await hass.async_block_till_done()
    assert _state(hass, "switch", "sleep") == "on"
    await asyncio.sleep(0.7)  # past the confirmation read
    await hass.async_block_till_done()
    assert _state(hass, "switch", "sleep") == "on"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_old_speed_restored_at_power_on_is_not_shown(hass: HomeAssistant, purifier):
    entry = await _setup_entry(hass)
    entity_id = er.async_get(hass).async_get_entity_id("fan", DOMAIN, f"{DEVICE_ID}_purifier")
    seen: list[int | None] = []
    hass.bus.async_listen(
        "state_changed",
        lambda e: e.data["entity_id"] == entity_id
        and seen.append(e.data["new_state"].attributes.get("percentage")))
    purifier.interim = {"1": True}  # taken as the reply to the write
    purifier.flicker = {"4": "4"}  # the speed it had before, then the new one

    await hass.services.async_call(
        "fan", "set_percentage", {"entity_id": entity_id, "percentage": 16}, blocking=True)
    await asyncio.sleep(0.5)
    await hass.async_block_till_done()
    assert seen and seen[-1] == 16
    assert 66 not in seen
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_an_earlier_read_back_does_not_unsettle_a_later_write(
    hass: HomeAssistant, purifier, monkeypatch
):
    monkeypatch.setattr(coordinator, "CONFIRM_DELAY", 0.3)
    entry = await _setup_entry(hass)
    coord = entry.runtime_data

    async def slow_set(dps):
        await asyncio.sleep(0.6)  # outlasts the first write's read-back timer
        coord._handle_push({"4": "1"})  # the value from before this write

    await coord.async_set_dps({"1": True})
    seen: list[str] = []
    coord.async_add_listener(lambda: seen.append(coord.data["4"]))
    monkeypatch.setattr(coord.device, "async_set", slow_set)
    before = coord.data["4"]
    await coord.async_set_dps({"4": "3"})
    assert before != "1" and "1" not in seen
    assert await hass.config_entries.async_unload(entry.entry_id)
