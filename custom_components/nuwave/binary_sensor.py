"""Binary sensors: filter indicators."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NuWaveConfigEntry
from .dp_map import BINARY_SENSORS, DpSpec
from .entity import NuWaveEntity


async def async_setup_entry(hass: HomeAssistant, entry: NuWaveConfigEntry, add: AddEntitiesCallback) -> None:
    add(NuWaveBinarySensor(entry.runtime_data, entry, s) for s in BINARY_SENSORS)


class NuWaveBinarySensor(NuWaveEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry, spec: DpSpec) -> None:
        super().__init__(coordinator, entry, spec.key)
        self._dp_id = spec.dp
        self._attr_entity_registry_enabled_default = spec.enabled_default
        self._attr_extra_state_attributes = {"dp": spec.dp, "dp_verified": spec.verified}

    @property
    def is_on(self) -> bool | None:
        v = self._dp(self._dp_id)
        return None if v is None else bool(v)
