"""DataUpdateCoordinator polling the purifier locally."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import NuWaveAuthError, NuWaveDevice, NuWaveError
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class NuWaveCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Holds the latest ``{dp_id: value}`` snapshot."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, device: NuWaveDevice) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.device = device

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.device.async_status()
        except NuWaveAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except NuWaveError as err:
            raise UpdateFailed(str(err)) from err

    async def async_set_dps(self, dps: dict[str, Any]) -> None:
        """Write DPs, then optimistically merge them into the snapshot."""
        try:
            await self.device.async_set(dps)
        except NuWaveError as err:
            raise UpdateFailed(str(err)) from err
        self.async_set_updated_data({**(self.data or {}), **dps})
        await self.async_request_refresh()
