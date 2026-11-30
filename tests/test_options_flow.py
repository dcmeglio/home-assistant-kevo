"""Tests for the Kevo Plus options flow."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.kevo_plus.api import KevoAuthError, KevoConnectionError
from custom_components.kevo_plus.const import CONF_LOCKS

from .conftest import BACK, FRONT, ApiMocks


async def test_options_flow_changes_locks(
    hass: HomeAssistant,
    mock_api: ApiMocks,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Options list the account's locks; saving reloads with the new set."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    options = result["data_schema"].schema[CONF_LOCKS].config["options"]
    assert {o["value"] for o in options} == {FRONT, BACK}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_LOCKS: [BACK]}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.options == {CONF_LOCKS: [BACK]}
    # Reloaded automatically (OptionsFlowWithReload): front lock is gone.
    assert hass.states.get("lock.front_door") is None
    assert hass.states.get("lock.back_door") is not None


@pytest.mark.parametrize(
    ("error", "reason"),
    [(KevoAuthError, "invalid_auth"), (KevoConnectionError, "cannot_connect")],
)
async def test_options_flow_errors(
    hass: HomeAssistant,
    mock_api: ApiMocks,
    mock_config_entry: MockConfigEntry,
    error: type[Exception],
    reason: str,
) -> None:
    """The options flow aborts cleanly if the cloud call fails."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    mock_api.get_locks.side_effect = error
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


async def test_cancelled_options_flow_keeps_push_updates(
    hass: HomeAssistant, mock_api: ApiMocks, mock_config_entry: MockConfigEntry
) -> None:
    """Opening then cancelling Configure must not freeze entity state.

    The options flow refetches locks; entities must keep seeing pushes.
    """
    import json  # noqa: PLC0415

    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("lock.back_door").state == "unlocked"

    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    hass.config_entries.options.async_abort(result["flow_id"])

    mock_api.api.process_message(
        json.dumps(
            {
                "messageType": "LockStatus",
                "messageData": {"lockId": BACK, "boltState": 1, "batteryLevel": 42},
            }
        )
    )
    await hass.async_block_till_done()
    assert hass.states.get("lock.back_door").state == "locked"
    assert hass.states.get("sensor.back_door_battery").state == "42"
