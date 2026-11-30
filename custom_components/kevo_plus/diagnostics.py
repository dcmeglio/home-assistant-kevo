"""Diagnostics for Kevo Plus."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from . import KevoConfigEntry
from .const import CONF_DEVICE_ID

TO_REDACT = {CONF_USERNAME, CONF_PASSWORD, CONF_DEVICE_ID, "unique_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: KevoConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    data = entry.runtime_data
    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "websocket_connected": data.api.connected,
        "locks": [asdict(lock) for lock in data.locks],
    }
