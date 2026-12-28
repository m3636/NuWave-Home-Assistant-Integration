"""Thin async wrapper around tinytuya's blocking local-protocol client."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import concurrent.futures
import logging
import queue
import threading
import time
from typing import Any

import tinytuya

from .const import CONNECT_TIMEOUT

_LOGGER = logging.getLogger(__name__)


_AUTH_ERR_CODES = frozenset({"914", "904"})


class NuWaveError(Exception):
    """Communication with the purifier failed."""


class NuWaveAuthError(NuWaveError):
    """The local key / protocol version was rejected."""


# Tunables (module level so tests can shrink them).
RECV_POLL = 0.5  # seconds: receive() socket timeout, i.e. worst-case command latency
HEARTBEAT_INTERVAL = 10  # seconds between keep-alives (Tuya devices drop idle clients after ~30 s)
BACKOFF_MIN = 1.0  # seconds
BACKOFF_MAX = 60.0  # seconds
COMMAND_TIMEOUT = 30.0  # seconds an async caller waits for the worker thread
# The unit replies to a write in about 200 ms, but sends no report at all for one
# it ignores; do not hold up everything else for the full connect timeout.
WRITE_REPLY_TIMEOUT = 1.5  # seconds
JOIN_TIMEOUT = 10.0  # seconds async_close waits for the worker thread
# A 3.4/3.5 session negotiation also fails with the "bad key" code when the device
# is merely busy (e.g. another local client), so confirm before giving up.
AUTH_ATTEMPTS = 3
AUTH_RETRY_DELAY = 1.0  # seconds


class _Command:
    """A unit of work for the worker thread."""

    __slots__ = ("kind", "dps", "future")

    def __init__(self, kind: str, dps: dict[str, Any] | None = None) -> None:
        self.kind = kind
        self.dps = dps
        self.future: concurrent.futures.Future[Any] = concurrent.futures.Future()


class NuWaveDevice:
    """Persistent local Tuya connection to one purifier.

    A single worker thread owns the tinytuya ``Device`` (which is not
    thread-safe, and the purifier typically accepts only one local client).
    The thread loops on ``receive()`` for pushed updates, sends heartbeats and
    serves ``status``/``set`` commands from a queue, reconnecting with
    exponential backoff. Results reach the event loop via
    ``loop.call_soon_threadsafe``.

    Pushed updates are confirmed on an OxyPure 47010. UNVERIFIED on a real
    device: heartbeat cadence and the single-client behaviour, implemented from
    the tinytuya 1.20.0 source.
    """

    def __init__(self, host: str, device_id: str, local_key: str, version: str) -> None:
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

        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._queue: queue.Queue[_Command] = queue.Queue()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._closed = False
        self._listeners: list[Callable[[dict[str, Any]], None]] = []
        self._state_listeners: list[Callable[[bool, bool], None]] = []
        # Worker-thread state (read from the loop as plain bools/floats).
        self._connected = False
        self._auth_failed: NuWaveAuthError | None = None
        self._down_since: float | None = time.monotonic()
        self._backoff = 0.0
        self._next_connect = 0.0
        self._last_heartbeat = 0.0
        # Counters for diagnostics; written by the worker thread only.
        self._stats = {
            "connects": 0,
            "pushed_updates": 0,
            "status_replies": 0,
            "writes": 0,
            "connection_errors": 0,
        }
        self._last_push: float | None = None
        self._last_error: str | None = None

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

    def _set_blocking(self, dps: dict[str, Any]) -> dict[str, Any]:
        """Write DPs; return any DPs the purifier reported in reply.

        tinytuya takes the next report from the purifier as the write's reply, so
        it must be passed on or that change is lost.
        """
        result = self._dev.set_multiple_values(dps, nowait=False)
        if result is None:  # acknowledged with no payload
            return {}
        reply = self._check(result).get("dps")
        return {str(k): v for k, v in reply.items()} if isinstance(reply, dict) else {}

    # ------------------------------------------------------------------ public

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def auth_failed(self) -> bool:
        return self._auth_failed is not None

    @property
    def down_since(self) -> float | None:
        """``time.monotonic()`` at which the connection went down, or None."""
        return self._down_since

    def diagnostics(self) -> dict[str, Any]:
        """Connection state and counters. ``last_error`` is not yet redacted."""
        now = time.monotonic()
        return {
            "connected": self._connected,
            "auth_failed": self._auth_failed is not None,
            "seconds_since_last_push": None if self._last_push is None else round(now - self._last_push),
            "seconds_down": None if self._down_since is None else round(now - self._down_since),
            "last_error": self._last_error,
            **self._stats,
        }

    def async_add_listener(self, update_cb: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        """Register ``update_cb({dp_id: value})`` for pushed updates (runs in the event loop)."""
        self._listeners.append(update_cb)
        return lambda: self._listeners.remove(update_cb) if update_cb in self._listeners else None

    def async_add_state_listener(self, state_cb: Callable[[bool, bool], None]) -> Callable[[], None]:
        """Register ``state_cb(connected, auth_failed)`` for connection changes (runs in the event loop)."""
        self._state_listeners.append(state_cb)
        return lambda: self._state_listeners.remove(state_cb) if state_cb in self._state_listeners else None

    async def async_status(self) -> dict[str, Any]:
        """Return all data points as ``{dp_id: value}``."""
        return await self._submit(_Command("status"))

    async def async_set(self, dps: dict[str, Any]) -> None:
        """Write one or more data points."""
        await self._submit(_Command("set", dps))

    async def async_close(self) -> None:
        """Stop the worker thread and close the connection."""
        self._closed = True
        self._stop.set()
        self._wake.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            await asyncio.to_thread(thread.join, JOIN_TIMEOUT)
            if thread.is_alive():
                _LOGGER.warning("NuWave worker thread did not stop within %s s", JOIN_TIMEOUT)
        self._fail_pending(NuWaveError("Connection closed"))
        self._listeners.clear()
        self._state_listeners.clear()

    # ------------------------------------------------------------- loop side

    async def _submit(self, cmd: _Command) -> Any:
        if self._closed:
            raise NuWaveError("Connection closed")
        self._ensure_started()
        self._queue.put(cmd)
        self._wake.set()
        try:
            return await asyncio.wait_for(asyncio.wrap_future(cmd.future), COMMAND_TIMEOUT)
        except TimeoutError as err:
            raise NuWaveError("Timed out waiting for the device") from err

    def _ensure_started(self) -> None:
        if self._thread is None:
            self._loop = asyncio.get_running_loop()
            self._thread = threading.Thread(target=self._run, name="nuwave-tuya", daemon=True)
            self._thread.start()

    def _fail_pending(self, err: Exception) -> None:
        while True:
            try:
                cmd = self._queue.get_nowait()
            except queue.Empty:
                return
            if cmd.future.set_running_or_notify_cancel():
                cmd.future.set_exception(err)

    def _post(self, func: Callable[..., None], *args: Any) -> None:
        """Run ``func`` on the event loop from the worker thread."""
        loop = self._loop
        if loop is None or self._closed:
            return
        try:
            loop.call_soon_threadsafe(func, *args)
        except RuntimeError:  # loop already closed
            pass

    def _dispatch_update(self, dps: dict[str, Any]) -> None:
        for cb in list(self._listeners):
            try:
                cb(dps)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Error in NuWave update listener")

    def _dispatch_state(self, connected: bool, auth_failed: bool) -> None:
        for cb in list(self._state_listeners):
            try:
                cb(connected, auth_failed)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Error in NuWave state listener")

    # ----------------------------------------------------------- worker side

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                try:
                    self._step()
                except Exception:  # noqa: BLE001 - never let the worker die silently
                    _LOGGER.exception("Unexpected error in NuWave worker")
                    self._on_failure(NuWaveError("Unexpected worker error"))
        finally:
            self._fail_pending(NuWaveError("Connection closed"))
            self._dev.close()
            self._connected = False

    def _step(self) -> None:
        try:
            cmd = self._queue.get_nowait()
        except queue.Empty:
            cmd = None
        if cmd is not None:
            self._handle(cmd)
            return
        if self._auth_failed is not None:
            # Do not retry until the key changes (a new NuWaveDevice is built).
            self._wake.wait(0.2)
            self._wake.clear()
            return
        now = time.monotonic()
        if not self._connected:
            if now >= self._next_connect:
                try:
                    self._connect()
                except NuWaveError:
                    pass
            else:
                self._wake.wait(min(0.2, self._next_connect - now))
                self._wake.clear()
            return
        if now - self._last_heartbeat >= HEARTBEAT_INTERVAL:
            self._last_heartbeat = now
            try:
                result = self._dev.heartbeat(nowait=True)
                if result is not None:  # nowait returns None on success
                    self._check(result)
            except NuWaveError as err:  # auth errors are confirmed by reconnecting
                self._on_failure(err)
                return
        self._receive_once()

    def _set_socket_timeout(self, seconds: float) -> None:
        sock = getattr(self._dev, "socket", None)
        if sock is not None:
            sock.settimeout(seconds)

    def _connect(self) -> dict[str, Any]:
        """(Re)connect by querying the full status; publishes it as a push."""
        self._set_socket_timeout(CONNECT_TIMEOUT)
        try:
            for attempt in range(1, AUTH_ATTEMPTS + 1):
                try:
                    dps = self._status_blocking()
                    break
                except NuWaveAuthError:
                    if attempt == AUTH_ATTEMPTS or self._stop.wait(AUTH_RETRY_DELAY):
                        raise
                    self._dev.close()
        except NuWaveAuthError as err:
            self._on_auth_failure(err)
            raise
        except NuWaveError as err:
            self._on_failure(err)
            raise
        self._connected = True
        self._down_since = None
        self._backoff = 0.0
        self._last_heartbeat = time.monotonic()
        self._stats["connects"] += 1
        self._stats["status_replies"] += 1
        _LOGGER.debug("NuWave connected; status reply: %s", dps)
        self._post(self._dispatch_state, True, False)
        self._post(self._dispatch_update, dps)
        return dps

    def _handle(self, cmd: _Command) -> None:
        if not cmd.future.set_running_or_notify_cancel():
            return
        try:
            if self._auth_failed is not None:
                raise self._auth_failed
            dps: dict[str, Any] | None = None
            if not self._connected:
                wait = self._next_connect - time.monotonic()
                if wait > 0:
                    raise NuWaveError(f"Device unreachable, retrying in {wait:.0f} s")
                dps = self._connect()
            self._set_socket_timeout(CONNECT_TIMEOUT if cmd.kind == "status" else WRITE_REPLY_TIMEOUT)
            if cmd.kind == "status":
                if dps is None:
                    dps = self._status_blocking()
                    self._stats["status_replies"] += 1
                    _LOGGER.debug("Status reply (requested by Home Assistant): %s", dps)
                result = dps
            else:
                reply = self._set_blocking(cmd.dps or {})
                self._stats["writes"] += 1
                _LOGGER.debug("Wrote: %s", cmd.dps)
                if reply:
                    _LOGGER.debug("Reply to write: %s", reply)
                    # A written DP can be reported mid-change (speed 1 on the way
                    # to 3), so only the other DPs are applied from this reply.
                    others = {k: v for k, v in reply.items() if k not in (cmd.dps or {})}
                    if others:
                        self._post(self._dispatch_update, others)
                result = None
        except NuWaveAuthError as err:
            if self._auth_failed is None:  # not confirmed by _connect yet
                self._on_failure(err)
            cmd.future.set_exception(err)
        except NuWaveError as err:
            if self._connected:
                self._on_failure(err)
            cmd.future.set_exception(err)
        except Exception as err:  # noqa: BLE001
            self._on_failure(NuWaveError(str(err)))
            cmd.future.set_exception(NuWaveError(str(err)))
        else:
            cmd.future.set_result(result)

    def _receive_once(self) -> None:
        self._set_socket_timeout(RECV_POLL)
        try:
            result = self._dev.receive()
            if result is None:  # timeout or empty (heartbeat ack) frame
                return
            dps = self._check(result).get("dps")
        except NuWaveError as err:  # auth errors are confirmed by reconnecting
            self._on_failure(err)
            return
        except Exception as err:  # noqa: BLE001
            self._on_failure(NuWaveError(str(err)))
            return
        if isinstance(dps, dict) and dps:
            update = {str(k): v for k, v in dps.items()}
            self._stats["pushed_updates"] += 1
            self._last_push = time.monotonic()
            _LOGGER.debug("Pushed update from purifier: %s", update)
            self._post(self._dispatch_update, update)

    def _drop_connection(self) -> None:
        try:
            self._dev.close()
        except Exception:  # noqa: BLE001
            pass
        if self._connected:
            self._connected = False
            self._down_since = time.monotonic()
            self._post(self._dispatch_state, False, self._auth_failed is not None)

    def _on_failure(self, err: Exception) -> None:
        self._drop_connection()
        self._stats["connection_errors"] += 1
        self._last_error = str(err)
        self._backoff = min(BACKOFF_MAX, self._backoff * 2) if self._backoff else BACKOFF_MIN
        self._next_connect = time.monotonic() + self._backoff
        _LOGGER.debug("NuWave connection error (%s); retrying in %.0f s", err, self._backoff)

    def _on_auth_failure(self, err: NuWaveAuthError) -> None:
        self._auth_failed = err
        self._last_error = str(err)
        was_connected = self._connected
        self._drop_connection()
        if not was_connected:
            self._post(self._dispatch_state, False, True)
        _LOGGER.warning("NuWave local key or protocol version rejected; not retrying: %s", err)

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
