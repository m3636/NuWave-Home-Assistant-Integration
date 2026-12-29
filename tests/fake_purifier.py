"""A loopback stand-in for the purifier that speaks Tuya LAN protocol 3.5.

Unlike the scripted fake ``tinytuya.Device`` used elsewhere, this lets the real
tinytuya client run its session-key negotiation, framing and encryption, so
library behaviour (error codes, ``None`` returns, pushed frames) is exercised.
It is built on tinytuya's own pack/unpack helpers, so it cannot prove that the
real firmware behaves the same way.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
import struct
import threading
import time

import tinytuya
from tinytuya.core import command_types as CT
from tinytuya.core import header as H
from tinytuya.core import message_helper
from tinytuya.core.crypto_helper import AESCipher

VERSION_HEADER = b"3.5" + 12 * b"\x00"


class FakePurifier:
    """Single-client TCP server on 127.0.0.1 with an ephemeral port."""

    def __init__(self, local_key: str, dps: dict) -> None:
        self.local_key = local_key.encode()
        self.dps = dict(dps)
        self.writes: list[dict] = []
        self.heartbeats = 0
        self.connections = 0
        self.refuse = False  # accept and immediately close (busy / other client)
        self.mute = False  # read but never answer (power cut: no FIN from the peer)
        # Like the real unit, queries just after a write can answer with old values.
        self.query_lag = 0.0  # seconds
        self._stale: tuple[float, dict] = (0.0, {})
        self.side_effects: dict = {}  # extra DPs the unit changes on the next write
        self.interim: dict = {}  # reported once before the next write takes effect
        self.flicker: dict = {}  # then this, e.g. the speed restored at power-on
        self.ignored: set[str] = set()  # writes to these are acknowledged only
        self._client: socket.socket | None = None
        self._workers: list[threading.Thread] = []
        self._key = self.local_key
        self._seq = 1
        self._send_lock = threading.Lock()
        self._stop = threading.Event()
        self._server = socket.socket()
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind(("127.0.0.1", 0))
        self._server.listen(4)
        self._server.settimeout(0.05)
        self.port = self._server.getsockname()[1]
        self._thread = threading.Thread(target=self._accept, name="fake-purifier", daemon=True)
        self._thread.start()

    # -- control used by tests -------------------------------------------------

    def press(self, **changes) -> None:
        """Change DPs as the buttons on the unit would, and push the change.

        Keyword names are ``dp<id>``, e.g. ``press(dp1=False)``.
        """
        dps = {key[2:]: value for key, value in changes.items()}
        self.dps.update(dps)
        self._push(dps)

    def drop(self) -> None:
        """Close the current connection from the device side."""
        client, self._client = self._client, None
        if client is not None:
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            client.close()

    def close(self) -> None:
        self._stop.set()
        self.drop()
        self._thread.join(2)
        for worker in self._workers:
            worker.join(2)
        self._server.close()

    # -- protocol --------------------------------------------------------------

    def _send(self, cmd: int, payload: bytes) -> None:
        with self._send_lock:
            client = self._client
            if client is None or self.mute:
                return
            msg = tinytuya.TuyaMessage(
                self._seq, cmd, 0, payload, 0, True, H.PREFIX_6699_VALUE, True
            )
            self._seq += 1
            try:
                client.sendall(message_helper.pack_message(msg, hmac_key=self._key))
            except OSError:
                pass

    def _push(self, dps: dict) -> None:
        body = {"protocol": 4, "t": int(time.time()), "data": {"dps": dps}}
        self._send(CT.STATUS, VERSION_HEADER + json.dumps(body).encode())

    def _read_exact(self, client: socket.socket, length: int) -> bytes:
        data = b""
        while len(data) < length:
            chunk = client.recv(length - len(data))
            if not chunk:
                raise ConnectionError
            data += chunk
        return data

    def _accept(self) -> None:
        while not self._stop.is_set():
            try:
                client, _ = self._server.accept()
            except (TimeoutError, OSError):
                continue
            self.connections += 1
            if self.refuse or self._client is not None:
                client.close()
                continue
            client.settimeout(None)
            self._client, self._key = client, self.local_key
            worker = threading.Thread(target=self._serve, args=(client,), daemon=True)
            self._workers.append(worker)
            worker.start()

    def _serve(self, client: socket.socket) -> None:
        local_nonce = remote_nonce = b""
        header_len = struct.calcsize(H.MESSAGE_HEADER_FMT_6699)
        try:
            while not self._stop.is_set():
                data = self._read_exact(client, header_len)
                header = message_helper.parse_header(data)
                data += self._read_exact(client, header.total_length - header_len)
                msg = message_helper.unpack_message(
                    data, header=header, hmac_key=self._key, no_retcode=True
                )
                if not msg.crc_good:
                    return  # wrong key: hang up
                payload = msg.payload
                if msg.cmd == CT.SESS_KEY_NEG_START:
                    local_nonce, remote_nonce = payload[:16], os.urandom(16)
                    proof = hmac.new(self.local_key, local_nonce, hashlib.sha256).digest()
                    self._send(CT.SESS_KEY_NEG_RESP, remote_nonce + proof)
                elif msg.cmd == CT.SESS_KEY_NEG_FINISH:
                    mixed = bytes(a ^ b for a, b in zip(local_nonce, remote_nonce))
                    self._key = AESCipher(self.local_key).encrypt(
                        mixed, use_base64=False, pad=False, iv=local_nonce[:12]
                    )[12:28]
                elif msg.cmd == CT.DP_QUERY_NEW:
                    until, before = self._stale
                    dps = before if time.monotonic() < until else self.dps
                    self._send(msg.cmd, json.dumps({"dps": dps}).encode())
                elif msg.cmd == CT.CONTROL_NEW:
                    body = json.loads(payload.removeprefix(VERSION_HEADER))
                    changes = body["data"]["dps"]
                    self.writes.append(changes)
                    if self.ignored & set(changes):
                        self._send(msg.cmd, b"")
                        continue
                    self._stale = (time.monotonic() + self.query_lag, dict(self.dps))
                    changes = {**changes, **self.side_effects}
                    self.side_effects = {}
                    self.dps.update(changes)
                    self._send(msg.cmd, b"")  # bare acknowledgement ...
                    if self.interim:  # e.g. speed 1 on the way to the asked speed
                        self._push(self.interim)
                        self.interim = {}
                    if self.flicker:
                        self._push(self.flicker)
                        self.flicker = {}
                    self._push(changes)  # ... then the state report
                elif msg.cmd == CT.HEART_BEAT:
                    self.heartbeats += 1
                    self._send(msg.cmd, b"")
        except (OSError, ConnectionError, ValueError):
            pass
        finally:
            if self._client is client:
                self._client = None
            client.close()
