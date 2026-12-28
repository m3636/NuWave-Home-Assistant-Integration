"""Tests for the Tuya IoT cloud client (no network)."""

import pytest

from custom_components.nuwave import cloud
from custom_components.nuwave.cloud import (
    CloudAuthError, CloudConnectionError, CloudNoDevicesError, CloudPermissionError,
    TuyaCloudClient, parse_devices, sign_request,
)


# Public sample values from Tuya's docs (fake, test-only).
DOC_NONCE = "5138cc3a9033d69856923fd07b491173"  # fake doc sample
DOC_AREA = "29a33e8796834b1efa6"  # fake doc sample
DOC_CALL = "8afdb70ab2ed11eb85290242ac130003"  # fake doc sample
DOC_SIGNATURE = "9E48A3E93B302EEECC803C7241985D0A34EB944F40FB573C7B5C2A82158AF13E"  # fake doc sample


def test_sign_matches_tuya_doc_vector():
    # Worked example from Tuya's "Signature (new)" documentation (public sample values).
    sig = sign_request(
        "1KAD46OrT9HafiKdsXeg", "4OHBOnWOqaEC1mWXOpVL3yV50s0qGSRC", "1588925778000",
        "GET", "/v1.0/token?grant_type=1",
        nonce=DOC_NONCE,
        signed_headers={"area_id": DOC_AREA, "call_id": DOC_CALL},
    )
    assert sig == DOC_SIGNATURE


def test_sign_with_token_changes_signature():
    a = sign_request("fakeid", "fakesecret", "1", "GET", "/x")
    b = sign_request("fakeid", "fakesecret", "1", "GET", "/x", access_token="faketoken")
    assert a != b and a == a.upper()


def test_parse_devices():
    payload = {"result": {"devices": [
        {"id": "test0000000000device", "name": "Purifier", "local_key": "fakekey0000000ab",
         "ip": "203.0.113.5", "product_name": "OxyPure", "product_id": "9oeeyjxwjgp882il"},
        {"name": "no id, skipped"},
    ]}}
    (dev,) = parse_devices(payload)
    assert dev.device_id == "test0000000000device"
    assert dev.local_key == "fakekey0000000ab"
    assert "Purifier" in dev.label
    assert parse_devices({}) == []


class FakeResp:
    def __init__(self, data):
        self._data = data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def json(self, content_type=None):
        if isinstance(self._data, Exception):
            raise self._data
        return self._data


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers))
        item = self.responses.pop(0)
        if isinstance(item, type) and issubclass(item, Exception):
            raise item("boom")
        return FakeResp(item)


TOKEN_OK = {"success": True, "result": {"access_token": "faketoken"}}


async def test_token_and_devices_paging():
    page1 = {"success": True, "result": {"devices": [{"id": "test0001"}], "has_more": True, "last_row_key": "k1"}}
    page2 = {"success": True, "result": {"devices": [{"id": "test0002"}], "has_more": False}}
    s = FakeSession([TOKEN_OK, page1, page2])
    c = TuyaCloudClient(s, "us", " fakeid ", "fakesecret")
    devs = await c.async_list_devices()
    assert [d.device_id for d in devs] == ["test0001", "test0002"]
    assert s.calls[0][0].startswith("https://openapi.tuyaus.com/v1.0/token?grant_type=1")
    assert "last_row_key=k1" in s.calls[2][0]
    assert s.calls[1][1]["access_token"] == "faketoken"
    assert s.calls[1][1]["client_id"] == "fakeid"


async def test_bad_credentials():
    s = FakeSession([{"success": False, "code": 1004, "msg": "sign invalid"}])
    with pytest.raises(CloudAuthError):
        await TuyaCloudClient(s, "eu", "fakeid", "fakesecret").async_get_token()


async def test_permission_denied():
    s = FakeSession([TOKEN_OK, {"success": False, "code": 1106, "msg": "permission deny"}])
    with pytest.raises(CloudPermissionError):
        await TuyaCloudClient(s, "us", "fakeid", "fakesecret").async_list_devices()


async def test_no_devices():
    s = FakeSession([TOKEN_OK, {"success": True, "result": {"devices": [], "has_more": False}}])
    with pytest.raises(CloudNoDevicesError):
        await TuyaCloudClient(s, "us", "fakeid", "fakesecret").async_list_devices()


async def test_network_error_has_no_secret():
    import aiohttp
    s = FakeSession([aiohttp.ClientConnectionError])
    with pytest.raises(CloudConnectionError) as ei:
        await TuyaCloudClient(s, "us", "fakeid", "fakesecret").async_get_token()
    assert "fakesecret" not in str(ei.value)


def test_unknown_region():
    with pytest.raises(ValueError):
        TuyaCloudClient(FakeSession([]), "mars", "a", "b")


def test_regions():
    assert set(cloud.REGION_HOSTS) == {"us", "us-e", "eu", "eu-w", "cn", "in"}
