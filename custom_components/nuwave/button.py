"""Buttons: filter resets."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NuWaveConfigEntry
from .dp_map import BUTTONS, DpSpec
from .entity import NuWaveEntity


async def async_setup_entry(hass: HomeAssistant, entry: NuWaveConfigEntry, add: AddEntitiesCallback) -> None:
    add(NuWaveButton(entry.runtime_data, entry, s) for s in BUTTONS)


class NuWaveButton(NuWaveEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, entry, spec: DpSpec) -> None:
        super().__init__(coordinator, entry, spec.key)
        self._dp_id = spec.dp
        self._attr_entity_registry_enabled_default = spec.enabled_default

    async def async_press(self) -> None:
        await self.coordinator.async_set_dps({self._dp_id: True})
