"""Sensors: air quality, odor level, timer remaining."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NuWaveConfigEntry
from .dp_map import SENSORS, DpSpec
from .entity import NuWaveEntity

_MINUTES = {"timer_remaining"}


async def async_setup_entry(hass: HomeAssistant, entry: NuWaveConfigEntry, add: AddEntitiesCallback) -> None:
    add(NuWaveSensor(entry.runtime_data, entry, s) for s in SENSORS)


class NuWaveSensor(NuWaveEntity, SensorEntity):
    def __init__(self, coordinator, entry, spec: DpSpec) -> None:
        super().__init__(coordinator, entry, spec.key)
        self._dp_id = spec.dp
        self._attr_entity_registry_enabled_default = spec.enabled_default
        if spec.key in _MINUTES:
            self._attr_native_unit_of_measurement = UnitOfTime.MINUTES
            self._attr_device_class = SensorDeviceClass.DURATION
        elif spec.key in {"air_quality", "odor"}:
            self._attr_state_class = SensorStateClass.MEASUREMENT
        else:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        self._attr_extra_state_attributes = {"dp": spec.dp, "dp_verified": spec.verified}

    @property
    def native_value(self):
        v = self._dp(self._dp_id)
        if self._attr_translation_key == "air_quality" and v == 0:
            return None  # reported while powered off; recording it would skew history
        if self._attr_translation_key == "odor":  # enum string "1".."3" -> level
            try:
                return int(v)
            except (TypeError, ValueError):
                return None
        return v
