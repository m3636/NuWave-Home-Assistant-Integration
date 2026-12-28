"""Targeted Tuya UDP discovery used to confirm a DHCP-discovered device.

The Tuya module OUI (3C:0B:59) is shared by many unrelated devices, so a DHCP
match alone proves nothing. We therefore ask the host directly (Tuya "app"
discovery request on UDP 7000, protocol v3.5 6699 framing, fixed public UDP key
built into tinytuya) and only accept it when the reply carries the NuWave
purifier's Tuya product key.

UNVERIFIED on real hardware: the packet formats are taken from tinytuya 1.20.0
and are exercised in tests only against a fake device.
"""

from __future__ import annotations

import json
import logging
import socket
import time
from typing import Any, TypedDict

import tinytuya
from tinytuya.core import message_helper

from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

NUWAVE_PRODUCT_KEY = "9oeeyjxwjgp882il"
DISCOVERY_PORT = 7000  # v3.5 devices (older versions use 6666/6667)
DISCOVERY_TIMEOUT = 3.0  # seconds
_REQ_DEVINFO = 0x25


class DiscoveredDevice(TypedDict):
    device_id: str
    ip: str
    version: str
    product_key: str


def is_nuwave_product_key(product_key: object) -> bool:
    """Return True if the Tuya product key is the NuWave OxyPure's."""
    return isinstance(product_key, str) and product_key == NUWAVE_PRODUCT_KEY


def _build_request() -> bytes:
    msg = tinytuya.TuyaMessage(
        0, _REQ_DEVINFO, None, json.dumps({"from": "app", "ip": "0.0.0.0"}).encode(),
        0, True, tinytuya.PREFIX_6699_VALUE, True,
    )
    return message_helper.pack_message(msg, hmac_key=tinytuya.udpkey)


def parse_response(data: bytes, ip: str) -> DiscoveredDevice | None:
    """Decode one UDP datagram; None unless it is a device announcement."""
    try:
        result: Any = json.loads(tinytuya.decrypt_udp(data))
        if not isinstance(result, dict) or not result.get("gwId"):
            return None
        return DiscoveredDevice(
            device_id=str(result["gwId"]),
            ip=ip,
            version=str(result.get("version", "")),
            product_key=str(result.get("productKey", "")),
        )
    except Exception:  # noqa: BLE001 - arbitrary network input
        return None


def probe_device(
    ip: str,
    timeout: float = DISCOVERY_TIMEOUT,
    port: int = DISCOVERY_PORT,
    listen_port: int = DISCOVERY_PORT,
) -> DiscoveredDevice | None:
    """Blocking discovery of the device at ``ip``. Never raises."""
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        try:
            sock.bind(("", listen_port))
        except OSError:  # port 7000 taken: fall back to an ephemeral port
            sock.bind(("", 0))
        try:
            sock.sendto(_build_request(), (ip, port))
        except OSError:
            _LOGGER.debug("Could not send discovery request to %s", ip)
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            try:
                data, addr = sock.recvfrom(4096)
            except (socket.timeout, OSError):
                break
            if addr[0] != ip:
                continue
            if (found := parse_response(data, ip)) is not None:
                return found
    except Exception:  # noqa: BLE001 - discovery is best effort
        _LOGGER.debug("Discovery of %s failed", ip, exc_info=True)
    finally:
        if sock is not None:
            sock.close()
    return None


async def async_probe_device(hass: HomeAssistant, ip: str) -> DiscoveredDevice | None:
    """Run :func:`probe_device` in the executor."""
    return await hass.async_add_executor_job(probe_device, ip)
