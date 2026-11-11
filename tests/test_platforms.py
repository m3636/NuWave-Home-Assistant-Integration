"""Entity tests against a mocked device (need pytest-homeassistant-custom-component)."""
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nuwave.const import DOMAIN
from custom_components.nuwave import dp_map as dp

DATA = {"host": "192.0.2.10", "device_id": "testdevice", "local_key": "x" * 16, "protocol_version": "3.5"}
STATUS = {dp.DP_POWER: True, dp.DP_MODE: "auto", dp.DP_FAN_SPEED: "medium", dp.DP_AIR_QUALITY: 12,
          dp.DP_ODOR: 3, dp.DP_TURBO: False, dp.DP_FILTER_CLEAN: 80}


@pytest.fixture
def device():
    with patch("custom_components.nuwave.NuWaveDevice") as cls:
        inst = cls.return_value
        inst.async_status = AsyncMock(return_value=dict(STATUS))
        inst.async_set = AsyncMock()
        inst.async_close = AsyncMock()
        yield inst


async def _setup(hass):
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id="testdevice")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_states(hass, device):
    await _setup(hass)
    fan = hass.states.get("fan.nuwave_oxypure")
    assert fan.state == "on"
    assert fan.attributes["preset_mode"] == "auto"
    assert fan.attributes["percentage"] == 66
    assert hass.states.get("sensor.nuwave_oxypure_air_quality").state == "12"


async def test_turn_off_and_switch(hass, device):
    await _setup(hass)
    await hass.services.async_call("fan", "turn_off", {"entity_id": "fan.nuwave_oxypure"}, blocking=True)
    device.async_set.assert_awaited_with({dp.DP_POWER: False})
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.nuwave_oxypure_turbo"}, blocking=True)
    device.async_set.assert_awaited_with({dp.DP_TURBO: True})
