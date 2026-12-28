"""Push/persistent-connection tests against a scripted fake tinytuya Device (no real device)."""
import asyncio
import threading
import time
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nuwave import api
from custom_components.nuwave import dp_map as dp
from custom_components.nuwave.api import NuWaveAuthError, NuWaveDevice, NuWaveError
from custom_components.nuwave.const import DOMAIN

DATA = {"host": "192.0.2.10", "device_id": "testdevice", "local_key": "x" * 16, "protocol_version": "3.5"}
FULL = {dp.DP_POWER: True, dp.DP_MODE: "Auto", dp.DP_FAN_SPEED: "3", dp.DP_AIR_QUALITY: 12}
ERR_OFFLINE = {"Error": "Network Error: Device Unreachable", "Err": "905"}
ERR_KEY = {"Error": "Check device key or version", "Err": "914"}


class FakeSocket:
    def settimeout(self, _t):
        pass


class FakeTuyaDevice:
    """Scripted stand-in for ``tinytuya.Device``. Records the calling thread of every call."""

    instances: list["FakeTuyaDevice"] = []

    def __init__(self, **kwargs):
        self.socket = None
        self.script: list = []  # items returned by receive(): dict / None / Exception
        self.connect_results: list = []  # consumed by status(); empty -> success
        self.status_calls = 0
        self.threads: set[int] = set()
        self.in_call = 0
        self.overlap = False
        self.sets: list = []
        self.heartbeats = 0
        self.closed = 0
        FakeTuyaDevice.instances.append(self)

    def set_socketTimeout(self, _s):
        pass

    def set_socketRetryLimit(self, _n):
        pass

    def _enter(self):
        self.threads.add(threading.get_ident())
        if self.in_call:
            self.overlap = True
        self.in_call += 1

    def _exit(self):
        self.in_call -= 1

    def status(self, nowait=False):
        self._enter()
        try:
            self.status_calls += 1
            result = self.connect_results.pop(0) if self.connect_results else {"dps": dict(FULL)}
            if "dps" in result:
                self.socket = FakeSocket()
            return result
        finally:
            self._exit()

    def set_multiple_values(self, data, nowait=False):
        self._enter()
        try:
            time.sleep(0.05)  # widen the window for overlap detection
            self.sets.append(dict(data))
            return {"dps": dict(data)}
        finally:
            self._exit()

    def heartbeat(self, nowait=True):
        self._enter()
        self.heartbeats += 1
        self._exit()

    def receive(self):
        self._enter()
        try:
            if self.script:
                item = self.script.pop(0)
                if isinstance(item, Exception):
                    raise item
                return item
            time.sleep(0.02)
            return None
        finally:
            self._exit()

    def close(self):
        self.closed += 1
        self.socket = None


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    FakeTuyaDevice.instances = []
    monkeypatch.setattr(api, "RECV_POLL", 0.02)
    monkeypatch.setattr(api, "HEARTBEAT_INTERVAL", 0.05)
    monkeypatch.setattr(api, "BACKOFF_MIN", 0.05)
    monkeypatch.setattr(api, "BACKOFF_MAX", 0.2)
    monkeypatch.setattr(api, "AUTH_RETRY_DELAY", 0.01)
    with patch.object(api.tinytuya, "Device", FakeTuyaDevice):
        yield


def _worker_threads():
    return [t for t in threading.enumerate() if t.name == "nuwave-tuya"]


async def _until(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        await asyncio.sleep(0.01)
    return False


def _make():
    dev = NuWaveDevice("192.0.2.10", "testdevice", "x" * 16, "3.5")
    return dev, FakeTuyaDevice.instances[-1]


async def test_status_and_single_thread_owner():
    dev, fake = _make()
    assert await dev.async_status() == FULL
    await dev.async_set({dp.DP_POWER: False})
    assert fake.sets == [{dp.DP_POWER: False}]
    assert len(fake.threads) == 1 and threading.get_ident() not in fake.threads
    await dev.async_close()


async def test_pushed_dps_delivered_on_loop():
    dev, fake = _make()
    seen = []
    loop_thread = threading.get_ident()

    def cb(dps):
        assert threading.get_ident() == loop_thread
        seen.append(dps)

    dev.async_add_listener(cb)
    await dev.async_status()
    fake.script.append({"dps": {dp.DP_POWER: False}})
    assert await _until(lambda: {dp.DP_POWER: False} in seen)
    await dev.async_close()


async def test_reconnect_after_socket_error():
    dev, fake = _make()
    states = []
    dev.async_add_state_listener(lambda c, a: states.append((c, a)))
    await dev.async_status()
    fake.connect_results.append(ERR_OFFLINE)  # first reconnect attempt fails too
    fake.script.append(ERR_OFFLINE)  # receive() reports a dead socket
    assert await _until(lambda: fake.status_calls >= 3 and dev.connected)
    assert states[0] == (True, False)
    assert (False, False) in states and states[-1] == (True, False)
    assert dev.down_since is None
    await dev.async_close()


async def test_auth_error_stops_retries():
    dev, fake = _make()
    fake.connect_results.extend([ERR_KEY] * 3)
    with pytest.raises(NuWaveAuthError):
        await dev.async_status()
    calls = fake.status_calls
    await asyncio.sleep(0.4)  # many backoff periods
    assert fake.status_calls == calls and dev.auth_failed
    with pytest.raises(NuWaveAuthError):
        await dev.async_set({dp.DP_POWER: True})
    await dev.async_close()


async def test_auth_error_mid_session_stops_retries():
    dev, fake = _make()
    await dev.async_status()
    fake.connect_results.extend([ERR_KEY] * 3)
    fake.script.append(ERR_KEY)
    assert await _until(lambda: dev.auth_failed)
    calls = fake.status_calls
    await asyncio.sleep(0.3)
    assert fake.status_calls == calls and not dev.connected
    await dev.async_close()


async def test_backoff_is_capped_and_transient_errors_retry():
    dev, fake = _make()
    fake.connect_results.extend([ERR_OFFLINE] * 5)
    with pytest.raises(NuWaveError):
        await dev.async_status()
    assert await _until(lambda: dev.connected, timeout=5)
    assert dev._backoff == 0.0
    await dev.async_close()


async def test_commands_serialised_with_receive_loop():
    dev, fake = _make()
    await dev.async_status()
    fake.script.extend({"dps": {"2": i}} for i in range(20))
    await asyncio.gather(*(dev.async_set({dp.DP_FAN_SPEED: str(i)}) for i in range(5)), dev.async_status())
    assert not fake.overlap
    assert len(fake.sets) == 5
    await dev.async_close()


async def test_close_leaves_no_thread_and_fails_pending():
    before = len(_worker_threads())
    dev, _fake = _make()
    await dev.async_status()
    assert len(_worker_threads()) == before + 1
    await dev.async_close()
    assert len(_worker_threads()) == before
    with pytest.raises(NuWaveError):
        await dev.async_status()


async def test_heartbeats_sent():
    dev, fake = _make()
    await dev.async_status()
    assert await _until(lambda: fake.heartbeats >= 2)
    await dev.async_close()


async def test_coordinator_push_reaches_entity_and_unload_stops_thread(hass):
    before = len(_worker_threads())
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id="testdevice")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    fake = FakeTuyaDevice.instances[-1]
    assert hass.states.get("fan.nuwave_oxypure").state == "on"
    fake.script.append({"dps": {dp.DP_POWER: False}})
    for _ in range(100):
        await asyncio.sleep(0.02)
        if hass.states.get("fan.nuwave_oxypure").state == "off":
            break
    assert hass.states.get("fan.nuwave_oxypure").state == "off"
    # untouched DPs survive the merge
    assert hass.states.get("sensor.nuwave_oxypure_air_quality").state == "12"
    assert len(_worker_threads()) == before + 1
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(_worker_threads()) == before


async def test_failed_first_refresh_does_not_leak_thread(hass):
    before = len(_worker_threads())
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id="testdevice")
    entry.add_to_hass(hass)
    with patch.object(FakeTuyaDevice, "status", lambda self, nowait=False: ERR_OFFLINE):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert len(_worker_threads()) == before


async def test_entity_unavailable_only_after_grace_period(hass, monkeypatch):
    from custom_components.nuwave import coordinator as coord

    monkeypatch.setattr(coord, "UNAVAILABLE_AFTER", 0.3)
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id="testdevice")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    fake = FakeTuyaDevice.instances[-1]
    fake.connect_results.extend([ERR_OFFLINE] * 1000)
    fake.script.append(ERR_OFFLINE)
    await asyncio.sleep(0.1)
    assert hass.states.get("fan.nuwave_oxypure").state == "on"  # still within grace
    for _ in range(100):
        await asyncio.sleep(0.02)
        if hass.states.get("fan.nuwave_oxypure").state == "unavailable":
            break
    assert hass.states.get("fan.nuwave_oxypure").state == "unavailable"
    fake.connect_results.clear()  # device returns
    for _ in range(200):
        await asyncio.sleep(0.02)
        if hass.states.get("fan.nuwave_oxypure").state == "on":
            break
    assert hass.states.get("fan.nuwave_oxypure").state == "on"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_one_off_key_error_is_not_fatal():
    """A busy device can fail 3.5 negotiation with the bad-key code."""
    dev, fake = _make()
    fake.connect_results.append(ERR_KEY)
    assert await dev.async_status() == FULL
    assert not dev.auth_failed
    await dev.async_close()


async def test_heartbeats_do_not_drop_the_connection():
    """tinytuya's heartbeat(nowait=True) returns None on success."""
    dev, fake = _make()
    await dev.async_status()
    calls = fake.status_calls
    assert await _until(lambda: fake.heartbeats >= 3)
    assert dev.connected and fake.status_calls == calls and fake.closed == 0
    await dev.async_close()
