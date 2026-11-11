"""Base entity."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DEVICE_ID, DOMAIN
from .coordinator import NuWaveCoordinator


class NuWaveEntity(CoordinatorEntity[NuWaveCoordinator]):
    """Entity bound to one data point of the purifier."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: NuWaveCoordinator, entry: ConfigEntry, key: str) -> None:
        super().__init__(coordinator)
        device_id = entry.data[CONF_DEVICE_ID]
        self._attr_unique_id = f"{device_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            manufacturer="NuWave",
            model="OxyPure 47010",
            name="NuWave OxyPure",
        )

    def _dp(self, dp: str):
        return (self.coordinator.data or {}).get(dp)
