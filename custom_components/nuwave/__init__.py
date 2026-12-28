"""NuWave Air Purifier (Tuya local) integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant

from .api import NuWaveDevice
from .const import CONF_DEVICE_ID, CONF_LOCAL_KEY, CONF_PROTOCOL_VERSION
from .coordinator import NuWaveCoordinator

PLATFORMS = [Platform.BINARY_SENSOR, Platform.FAN, Platform.SENSOR, Platform.SWITCH, Platform.SELECT, Platform.BUTTON]

type NuWaveConfigEntry = ConfigEntry[NuWaveCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: NuWaveConfigEntry) -> bool:
    device = NuWaveDevice(
        entry.data[CONF_HOST],
        entry.data[CONF_DEVICE_ID],
        entry.data[CONF_LOCAL_KEY],
        entry.data[CONF_PROTOCOL_VERSION],
    )
    coordinator = NuWaveCoordinator(hass, entry, device)
    try:
        await coordinator.async_config_entry_first_refresh()
    except BaseException:
        await device.async_close()  # do not leak the worker thread
        raise
    coordinator.async_start_push()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NuWaveConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        entry.runtime_data.async_stop_push()
        await entry.runtime_data.device.async_close()
    return unloaded
