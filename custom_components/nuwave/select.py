"""Selects: shut-off timer and Turbo."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NuWaveConfigEntry
from .dp_map import SELECTS, DpSpec
from .entity import NuWaveEntity


async def async_setup_entry(hass: HomeAssistant, entry: NuWaveConfigEntry, add: AddEntitiesCallback) -> None:
    add(NuWaveSelect(entry.runtime_data, entry, s) for s in SELECTS)


class NuWaveSelect(NuWaveEntity, SelectEntity):
    def __init__(self, coordinator, entry, spec: DpSpec) -> None:
        super().__init__(coordinator, entry, spec.key)
        self._dp_id = spec.dp
        self._attr_entity_registry_enabled_default = spec.enabled_default
        self._to_device = spec.options
        self._from_device = {v: k for k, v in spec.options.items()}
        self._attr_options = list(spec.options)

    @property
    def current_option(self) -> str | None:
        return self._from_device.get(self._dp(self._dp_id))

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_dps({self._dp_id: self._to_device[option]})
