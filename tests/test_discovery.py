"""Tests for DHCP discovery (fake UDP device; real hardware behaviour UNVERIFIED)."""

from __future__ import annotations

import json
import socket
import threading
from unittest.mock import patch

import tinytuya
from tinytuya.core import message_helper

from homeassistant.config_entries import SOURCE_DHCP, ConfigEntryState, SOURCE_USER
from homeassistant.const import CONF_HOST
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nuwave import discovery
from custom_components.nuwave.const import DOMAIN

DEVICE_ID = "test0000000000device"
PRODUCT_KEY = discovery.NUWAVE_PRODUCT_KEY
INFO = DhcpServiceInfo(ip="192.0.2.10", hostname="test-host", macaddress="3c0b59000000")


def _announcement(product_key: str = PRODUCT_KEY, version: str = "3.5") -> bytes:
    payload = json.dumps({"ip": "192.0.2.10", "gwId": DEVICE_ID, "version": version,
                          "productKey": product_key, "encrypt": True}).encode()
    msg = tinytuya.TuyaMessage(0, 0x13, None, payload, 0, True, tinytuya.PREFIX_6699_VALUE, True)
    return message_helper.pack_message(msg, hmac_key=tinytuya.udpkey)


def _found(product_key: str = PRODUCT_KEY, version: str = "3.5"):
    return {"device_id": DEVICE_ID, "ip": "192.0.2.10", "version": version, "product_key": product_key}


def test_product_key_helper():
    assert discovery.is_nuwave_product_key(PRODUCT_KEY)
    assert not discovery.is_nuwave_product_key("other")
    assert not discovery.is_nuwave_product_key(None)


def test_parse_response():
    assert discovery.parse_response(_announcement(), "192.0.2.10") == _found()
    assert discovery.parse_response(b"garbage", "192.0.2.10") is None


def test_probe_device_against_fake_udp_device(socket_enabled):
    dev = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    dev.bind(("127.0.0.1", 0))
    port = dev.getsockname()[1]

    def serve():
        data, addr = dev.recvfrom(4096)
        assert tinytuya.decrypt_udp(data)  # our request is decodable
        dev.sendto(_announcement(), addr)

    t = threading.Thread(target=serve)
    t.start()
    try:
        result = discovery.probe_device("127.0.0.1", timeout=2, port=port, listen_port=0)
    finally:
        t.join()
        dev.close()
    assert result["device_id"] == DEVICE_ID and result["product_key"] == PRODUCT_KEY


def test_probe_device_timeout_returns_none(socket_enabled):
    assert discovery.probe_device("127.0.0.1", timeout=0.2, port=9, listen_port=0) is None


async def test_dhcp_new_device_flow(hass):
    with patch("custom_components.nuwave.config_flow.async_probe_device", return_value=_found()):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=INFO)
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "discovery_confirm"
    assert result["menu_options"] == ["guided", "manual"]
    assert result["description_placeholders"]["host"] == "192.0.2.10"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "manual"})
    assert result["step_id"] == "manual"
    schema = {str(k): k.default() for k in result["data_schema"].schema}
    assert schema["host"] == "192.0.2.10" and schema["device_id"] == DEVICE_ID
    assert schema["protocol_version"] == "3.5" and schema["local_key"] == ""


async def test_dhcp_wrong_product_key_aborts(hass):
    with patch("custom_components.nuwave.config_flow.async_probe_device", return_value=_found("otherkey")):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=INFO)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "not_nuwave_device"


async def test_dhcp_no_response_aborts(hass):
    with patch("custom_components.nuwave.config_flow.async_probe_device", return_value=None):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=INFO)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "not_nuwave_device"


async def test_dhcp_configured_device_updates_host(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DEVICE_ID, data={
        CONF_HOST: "192.0.2.99", "device_id": DEVICE_ID, "local_key": "test-fake-key", "protocol_version": "3.5"})
    entry.add_to_hass(hass)
    entry.mock_state(hass, ConfigEntryState.LOADED)
    with patch("custom_components.nuwave.config_flow.async_probe_device", return_value=_found()), \
         patch("homeassistant.config_entries.ConfigEntries.async_schedule_reload") as reload:
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_DHCP}, data=INFO)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == "192.0.2.10"
    reload.assert_called_once()


async def test_user_flow_unchanged(hass):
    with patch("custom_components.nuwave.config_flow.scan_lan", return_value=[]):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        assert result["type"] is FlowResultType.MENU
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": "local"}
        )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "manual"
