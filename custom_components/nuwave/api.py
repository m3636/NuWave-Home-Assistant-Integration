"""Thin async wrapper around tinytuya's blocking local-protocol client."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import tinytuya

from .const import CONNECT_TIMEOUT

_LOGGER = logging.getLogger(__name__)


_AUTH_ERR_CODES = frozenset({"914", "904"})


class NuWaveError(Exception):
    """Communication with the purifier failed."""


class NuWaveAuthError(NuWaveError):
    """The local key / protocol version was rejected."""


class NuWaveDevice:
    """Local Tuya connection to one purifier (serialised, run in executor)."""

    def __init__(self, host: str, device_id: str, local_key: str, version: str) -> None:
        self._lock = asyncio.Lock()
        self._dev = tinytuya.Device(
            dev_id=device_id,
            address=host,
            local_key=local_key,
            version=float(version),
            persist=True,
            connection_timeout=CONNECT_TIMEOUT,
        )
        self._dev.set_socketTimeout(CONNECT_TIMEOUT)
        self._dev.set_socketRetryLimit(1)

    @staticmethod
    def _check(result: Any) -> dict[str, Any]:
        if not isinstance(result, dict):
            raise NuWaveError("No response from device")
        if "Error" in result:
            err = str(result.get("Error"))
            code = str(result.get("Err", ""))
            # Verified against tinytuya 1.20.0 source (not a real device):
            # 914 ERR_KEY_OR_VER: key missing/wrong length, or 3.4/3.5 session-key
            #     negotiation failed (wrong key or wrong protocol version).
            # 904 ERR_PAYLOAD: reply could not be decoded/decrypted, which is how
            #     a wrong key or version shows up on 3.3.
            # 901/902/905 (connect/timeout/offline) are plain network failures.
            if code in _AUTH_ERR_CODES:
                raise NuWaveAuthError(err)
            raise NuWaveError(err)
        return result

    def _status_blocking(self) -> dict[str, Any]:
        result = self._check(self._dev.status())
        dps = result.get("dps")
        if not isinstance(dps, dict):
            raise NuWaveError("Malformed status response")
        return {str(k): v for k, v in dps.items()}

    def _set_blocking(self, dps: dict[str, Any]) -> None:
        self._check(self._dev.set_multiple_values(dps, nowait=False))

    async def async_status(self) -> dict[str, Any]:
        """Return all data points as ``{dp_id: value}``."""
        async with self._lock:
            return await asyncio.to_thread(self._status_blocking)

    async def async_set(self, dps: dict[str, Any]) -> None:
        """Write one or more data points."""
        async with self._lock:
            await asyncio.to_thread(self._set_blocking, dps)

    async def async_close(self) -> None:
        await asyncio.to_thread(self._dev.close)


def scan_lan(timeout: int = 8) -> list[dict[str, str]]:
    """Blocking UDP LAN scan; returns ``[{host, device_id, version}]``."""
    found = tinytuya.deviceScan(False, timeout, False) or {}
    return [
        {
            "host": ip,
            "device_id": info.get("gwId") or info.get("id", ""),
            "version": str(info.get("version", "")),
        }
        for ip, info in found.items()
        if info.get("gwId") or info.get("id")
    ]
