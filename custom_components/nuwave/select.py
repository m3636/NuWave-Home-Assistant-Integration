"""Select: shut-off timer."""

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
        self._attr_options = list(spec.options)

    @property
    def current_option(self) -> str | None:
        v = self._dp(self._dp_id)
        return v if v in self._attr_options else None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_dps({self._dp_id: option})
