"""Downloadable diagnostics, with the key and identifiers redacted."""

from __future__ import annotations

from typing import Any

import tinytuya

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import CONF_DEVICE_ID, CONF_LOCAL_KEY, DOMAIN

TO_REDACT = {CONF_HOST, CONF_DEVICE_ID, CONF_LOCAL_KEY}
REDACTED = "**REDACTED**"


def _scrub(text: str | None, entry: ConfigEntry) -> str | None:
    """Remove the secrets if a library error message happens to quote them."""
    if text is None:
        return None
    for key in TO_REDACT:
        if value := entry.data.get(key):
            text = text.replace(value, REDACTED)
    return text


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    integration = await async_get_integration(hass, DOMAIN)
    report: dict[str, Any] = {
        "integration_version": str(integration.version),
        "tinytuya_version": tinytuya.__version__,
        "entry_data": async_redact_data(dict(entry.data), TO_REDACT),
        "entry_state": entry.state.value,
        "setup_error": _scrub(entry.reason, entry),
    }
    # Absent when setup failed; the fields above are then all there is.
    if (coordinator := getattr(entry, "runtime_data", None)) is not None:
        connection = coordinator.device.diagnostics()
        connection["last_error"] = _scrub(connection["last_error"], entry)
        report["connection"] = connection
        report["last_update_success"] = coordinator.last_update_success
        report["dps"] = coordinator.data
    return report
