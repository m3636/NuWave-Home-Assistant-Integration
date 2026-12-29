"""DataUpdateCoordinator polling the purifier locally."""

from __future__ import annotations

from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import NuWaveAuthError, NuWaveDevice, NuWaveError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# The purifier pushes its changes. The poll is how a link that died silently (e.g.
# the unit lost power) gets noticed, because heartbeats alone do not reveal it.
FALLBACK_SCAN_INTERVAL = 30  # seconds
# Entities stay available (with stale data) this long after the link drops.
UNAVAILABLE_AFTER = 60  # seconds
# Delay before reading back after a write. Asked at once, the purifier can still
# answer with the old value.
CONFIRM_DELAY = 2  # seconds


class NuWaveCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Holds the latest ``{dp_id: value}`` snapshot."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, device: NuWaveDevice) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=FALLBACK_SCAN_INTERVAL),
        )
        self.device = device
        self._unsubs: list[CALLBACK_TYPE] = []
        self._down_timer: CALLBACK_TYPE | None = None
        self._confirm_timer: CALLBACK_TYPE | None = None
        # DPs written and not yet read back.
        self._settling: dict[str, Any] = {}

    @callback
    def async_start_push(self) -> None:
        """Subscribe to pushed DP updates and connection changes."""
        self._unsubs.append(self.device.async_add_listener(self._handle_push))
        self._unsubs.append(self.device.async_add_state_listener(self._handle_state))
        if not self.device.connected:
            self._handle_state(False, self.device.auth_failed)

    @callback
    def async_stop_push(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._cancel_down_timer()
        self._cancel_confirm_timer()

    @callback
    def _handle_push(self, dps: dict[str, Any]) -> None:
        # While a write settles, the unit can report the value it had before (at
        # power-on it restores the old speed first). The read-back has the last word.
        dps = {k: v for k, v in dps.items() if k not in self._settling or self._settling[k] == v}
        if dps:
            self.async_set_updated_data({**(self.data or {}), **dps})

    @callback
    def _handle_state(self, connected: bool, auth_failed: bool) -> None:
        if connected:
            self._cancel_down_timer()
        elif auth_failed:
            self._cancel_down_timer()
            # The next refresh raises ConfigEntryAuthFailed, which starts reauth.
            self.hass.async_create_task(self.async_request_refresh())
        elif self._down_timer is None:
            self._down_timer = async_call_later(self.hass, UNAVAILABLE_AFTER, self._mark_unavailable)

    @callback
    def _cancel_down_timer(self) -> None:
        if self._down_timer is not None:
            self._down_timer()
            self._down_timer = None

    @callback
    def _cancel_confirm_timer(self) -> None:
        if self._confirm_timer is not None:
            self._confirm_timer()
            self._confirm_timer = None

    async def _async_confirm(self, _now: Any) -> None:
        self._confirm_timer = None
        self._settling.clear()
        await self.async_refresh()

    @callback
    def _mark_unavailable(self, _now: Any) -> None:
        self._down_timer = None
        if not self.device.connected:
            self.last_update_success = False
            self.async_update_listeners()

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            # status() on a persistent socket may answer with a partial push frame.
            status = await self.device.async_status()
            return {**(self.data or {}), **status}
        except NuWaveAuthError as err:
            # After a successful start, only a confirmed rejection triggers reauth.
            if self.data is not None and not self.device.auth_failed:
                raise UpdateFailed(str(err)) from err
            raise ConfigEntryAuthFailed(str(err)) from err
        except NuWaveError as err:
            down = self.device.down_since
            if self.data is not None and down is not None and time.monotonic() - down < UNAVAILABLE_AFTER:
                # Brief outage: keep the last known state instead of flapping.
                return self.data
            raise UpdateFailed(str(err)) from err

    async def async_set_dps(self, dps: dict[str, Any]) -> None:
        """Write DPs, merge them optimistically, then confirm with a later read."""
        self._cancel_confirm_timer()  # an earlier write's read-back must not end this one's
        self._settling.update(dps)  # before sending: reports can beat the await
        try:
            await self.device.async_set(dps)
        except NuWaveError as err:
            self._settling.clear()
            raise UpdateFailed(str(err)) from err
        self.async_set_updated_data({**(self.data or {}), **dps})
        # Catches a command the purifier ignored. Pushes do not cancel this timer.
        self._cancel_confirm_timer()  # a concurrent write may have set one
        self._confirm_timer = async_call_later(self.hass, CONFIRM_DELAY, self._async_confirm)
