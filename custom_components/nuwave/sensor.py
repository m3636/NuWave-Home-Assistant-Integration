"""Sensors: air quality, odor, filter life."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NuWaveConfigEntry
from .dp_map import SENSORS, DpSpec
from .entity import NuWaveEntity

_PERCENT: set[str] = set()


async def async_setup_entry(hass: HomeAssistant, entry: NuWaveConfigEntry, add: AddEntitiesCallback) -> None:
    add(NuWaveSensor(entry.runtime_data, entry, s) for s in SENSORS)


class NuWaveSensor(NuWaveEntity, SensorEntity):
    def __init__(self, coordinator, entry, spec: DpSpec) -> None:
        super().__init__(coordinator, entry, spec.key)
        self._dp_id = spec.dp
        self._attr_entity_registry_enabled_default = spec.enabled_default
        if spec.key in _PERCENT:
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_state_class = SensorStateClass.MEASUREMENT
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        self._attr_extra_state_attributes = {"dp": spec.dp, "dp_verified": spec.verified}

    @property
    def native_value(self):
        return self._dp(self._dp_id)
