"""Switches: Turbo, Sleep, Eco, Quiet Alarm."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NuWaveConfigEntry
from .dp_map import SWITCHES, DpSpec
from .entity import NuWaveEntity


async def async_setup_entry(hass: HomeAssistant, entry: NuWaveConfigEntry, add: AddEntitiesCallback) -> None:
    add(NuWaveSwitch(entry.runtime_data, entry, s) for s in SWITCHES)


class NuWaveSwitch(NuWaveEntity, SwitchEntity):
    def __init__(self, coordinator, entry, spec: DpSpec) -> None:
        super().__init__(coordinator, entry, spec.key)
        self._dp_id = spec.dp
        self._attr_entity_registry_enabled_default = spec.enabled_default

    @property
    def is_on(self) -> bool | None:
        v = self._dp(self._dp_id)
        return None if v is None else bool(v)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_dps({self._dp_id: True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_dps({self._dp_id: False})
