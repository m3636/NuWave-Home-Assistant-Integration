"""Minimal async Tuya IoT OpenAPI client used only by the guided setup.

The user supplies the Access ID / Access Secret of their OWN Tuya IoT cloud
project. Nothing here is stored; the credentials live only for the duration of
the config flow. The client signs requests itself (HMAC-SHA256, "new" signature
scheme) so no extra pip dependency is needed.

UNVERIFIED against a live Tuya cloud: the signing function is checked against
the worked example in Tuya's documentation, and the response parsing follows
the field names tinytuya's wizard relies on, but no real request was made.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass
from typing import Any

import aiohttp

REGION_HOSTS: dict[str, str] = {
    "us": "openapi.tuyaus.com",  # Western America
    "us-e": "openapi-ueaz.tuyaus.com",  # Eastern America
    "eu": "openapi.tuyaeu.com",  # Central Europe
    "eu-w": "openapi-weaz.tuyaeu.com",  # Western Europe
    "cn": "openapi.tuyacn.com",  # China
    "in": "openapi.tuyain.com",  # India
}

TOKEN_PATH = "/v1.0/token"
TOKEN_QUERY = {"grant_type": "1"}
DEVICES_PATH = "/v1.0/iot-01/associated-users/devices"
PAGE_SIZE = 50
MAX_PAGES = 20
REQUEST_TIMEOUT = 15  # seconds

# Tuya error codes worth distinguishing (see Tuya "Error Codes" docs).
_PERMISSION_CODES = {1106}  # permission deny: API not subscribed / project not authorised
_AUTH_CODES = {1001, 1002, 1004, 1005, 1006, 1007, 2406}  # bad client id / secret / sign / time


class CloudError(Exception):
    """Base error for the Tuya cloud client."""


class CloudAuthError(CloudError):
    """Access ID / Secret (or region) rejected."""


class CloudPermissionError(CloudError):
    """Credentials are valid but the project lacks API authorisation."""


class CloudConnectionError(CloudError):
    """The Tuya cloud could not be reached or answered unexpectedly."""


class CloudNoDevicesError(CloudError):
    """The project has no devices linked (e.g. app account not linked)."""


@dataclass(frozen=True)
class CloudDevice:
    """A device as reported by the Tuya cloud. ``local_key`` is a secret."""

    device_id: str
    name: str
    local_key: str
    ip: str
    product_name: str
    product_id: str

    @property
    def label(self) -> str:
        return f"{self.name or self.product_name or 'Device'} ({self.device_id})"


def sign_request(
    client_id: str,
    secret: str,
    t: str,
    method: str,
    path_with_query: str,
    body: str = "",
    access_token: str = "",
    nonce: str = "",
    signed_headers: dict[str, str] | None = None,
) -> str:
    """Return the upper-case HMAC-SHA256 signature for a Tuya OpenAPI request.

    ``str = client_id [+ access_token] + t + nonce + stringToSign`` where
    ``stringToSign = METHOD \\n sha256(body) \\n signed-headers \\n url``.
    ``path_with_query`` must have its query parameters sorted by key.
    """
    content_sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
    headers_part = "".join(f"{k}:{v}\n" for k, v in (signed_headers or {}).items())
    string_to_sign = f"{method}\n{content_sha}\n{headers_part}\n{path_with_query}"
    message = f"{client_id}{access_token}{t}{nonce}{string_to_sign}"
    return hmac.new(
        secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256
    ).hexdigest().upper()


def _path_with_query(path: str, query: dict[str, str] | None) -> str:
    if not query:
        return path
    return path + "?" + "&".join(f"{k}={query[k]}" for k in sorted(query))


def parse_devices(payload: dict[str, Any]) -> list[CloudDevice]:
    """Extract devices from one ``associated-users/devices`` response page."""
    result = payload.get("result") or {}
    raw = result.get("devices") or result.get("list") or []
    devices: list[CloudDevice] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        devices.append(CloudDevice(
            device_id=str(item["id"]),
            name=str(item.get("name") or ""),
            local_key=str(item.get("local_key") or item.get("key") or ""),
            ip=str(item.get("ip") or ""),
            product_name=str(item.get("product_name") or ""),
            product_id=str(item.get("product_id") or ""),
        ))
    return devices


class TuyaCloudClient:
    """Async client for the few Tuya OpenAPI calls the guided setup needs."""

    def __init__(
        self, session: aiohttp.ClientSession, region: str, access_id: str, access_secret: str
    ) -> None:
        if region not in REGION_HOSTS:
            raise ValueError(f"unknown region {region!r}")
        self._session = session
        self._base = f"https://{REGION_HOSTS[region]}"
        self._id = access_id.strip()
        self._secret = access_secret.strip()
        self._token = ""

    async def _request(
        self, path: str, query: dict[str, str] | None = None, token: bool = True
    ) -> dict[str, Any]:
        t = str(int(time.time() * 1000))
        full = _path_with_query(path, query)
        sign = sign_request(
            self._id, self._secret, t, "GET", full,
            access_token=self._token if token else "",
        )
        headers = {"client_id": self._id, "sign": sign, "t": t, "sign_method": "HMAC-SHA256"}
        if token:
            headers["access_token"] = self._token
        try:
            async with self._session.get(
                self._base + full, headers=headers,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            ) as resp:
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            # Never include headers/URL: they carry the credentials.
            raise CloudConnectionError(type(err).__name__) from None
        if not isinstance(data, dict):
            raise CloudConnectionError("unexpected response")
        return data

    @staticmethod
    def _raise_for(data: dict[str, Any], *, during_token: bool) -> None:
        if data.get("success"):
            return
        code = data.get("code")
        if code in _PERMISSION_CODES:
            raise CloudPermissionError(str(data.get("msg", "permission deny")))
        if during_token or code in _AUTH_CODES:
            raise CloudAuthError(str(data.get("msg", "authentication failed")))
        raise CloudConnectionError(f"cloud error {code}")

    async def async_get_token(self) -> None:
        """Fetch and keep an access token; raises CloudAuthError on bad credentials."""
        data = await self._request(TOKEN_PATH, TOKEN_QUERY, token=False)
        self._raise_for(data, during_token=True)
        token = (data.get("result") or {}).get("access_token")
        if not token:
            raise CloudAuthError("no token in response")
        self._token = token

    async def async_list_devices(self) -> list[CloudDevice]:
        """Return all devices of app accounts linked to the project."""
        if not self._token:
            await self.async_get_token()
        devices: list[CloudDevice] = []
        query: dict[str, str] = {"size": str(PAGE_SIZE)}
        for _ in range(MAX_PAGES):
            data = await self._request(DEVICES_PATH, query)
            self._raise_for(data, during_token=False)
            devices.extend(parse_devices(data))
            result = data.get("result") or {}
            if not result.get("has_more") or not result.get("last_row_key"):
                break
            query["last_row_key"] = str(result["last_row_key"])
        if not devices:
            raise CloudNoDevicesError("no devices linked to the project")
        return devices
