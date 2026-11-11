"""Fan entity: power, speed and Auto / Ultimate Clean presets."""

from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import NuWaveConfigEntry
from .dp_map import (
    DP_FAN_SPEED, DP_MODE, DP_POWER, FAN_SPEEDS, MODE_VALUES, PRESET_MODES,
    percentage_to_speed, speed_to_percentage,
)
from .entity import NuWaveEntity


async def async_setup_entry(hass: HomeAssistant, entry: NuWaveConfigEntry, add: AddEntitiesCallback) -> None:
    add([NuWavePurifierFan(entry.runtime_data, entry)])


class NuWavePurifierFan(NuWaveEntity, FanEntity):
    _attr_name = None
    _attr_speed_count = len(FAN_SPEEDS)
    _attr_preset_modes = PRESET_MODES
    _attr_supported_features = (
        FanEntityFeature.TURN_ON | FanEntityFeature.TURN_OFF
        | FanEntityFeature.SET_SPEED | FanEntityFeature.PRESET_MODE
    )

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "purifier")
        self._attr_translation_key = None

    @property
    def is_on(self) -> bool | None:
        v = self._dp(DP_POWER)
        return None if v is None else bool(v)

    @property
    def percentage(self) -> int | None:
        return speed_to_percentage(self._dp(DP_FAN_SPEED))

    @property
    def preset_mode(self) -> str | None:
        for preset, value in MODE_VALUES.items():
            if value == self._dp(DP_MODE):
                return preset if preset in PRESET_MODES else None
        return None

    async def async_turn_on(self, percentage: int | None = None, preset_mode: str | None = None, **kwargs: Any) -> None:
        dps: dict[str, Any] = {DP_POWER: True}
        if preset_mode is not None:
            dps[DP_MODE] = MODE_VALUES[preset_mode]
        elif percentage is not None:
            dps.update({DP_MODE: MODE_VALUES["manual"], DP_FAN_SPEED: percentage_to_speed(percentage)})
        await self.coordinator.async_set_dps(dps)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_dps({DP_POWER: False})

    async def async_set_percentage(self, percentage: int) -> None:
        if percentage == 0:
            await self.async_turn_off()
            return
        await self.coordinator.async_set_dps(
            {DP_POWER: True, DP_MODE: MODE_VALUES["manual"], DP_FAN_SPEED: percentage_to_speed(percentage)}
        )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        await self.coordinator.async_set_dps({DP_POWER: True, DP_MODE: MODE_VALUES[preset_mode]})
