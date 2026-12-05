"""Tests for Kevo Plus setup, unload and migration."""

from __future__ import annotations

import hashlib
import logging
import uuid

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.kevo_plus.api import KevoAuthError, KevoConnectionError
from custom_components.kevo_plus.const import CONF_DEVICE_ID, CONF_LOCKS, DOMAIN

from .conftest import BACK, FRONT, USER_ID, ApiMocks


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_setup_and_unload(
    hass: HomeAssistant, mock_api: ApiMocks, mock_config_entry: MockConfigEntry
) -> None:
    """The entry loads, starts the websocket, and unloads cleanly."""
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_api.run_websocket.await_count == 1
    assert {lk.lock_id for lk in mock_config_entry.runtime_data.locks} == {
        FRONT,
        BACK,
    }

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED
    assert mock_api.api.connected is False


async def test_setup_logs_no_warnings(
    hass: HomeAssistant,
    mock_api: ApiMocks,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Setup, a lock command and unload log nothing at WARNING or above.

    This catches Home Assistant deprecation reports (report_usage), blocking
    I/O detection and frame helper warnings about this integration.
    """
    caplog.set_level(logging.DEBUG)
    await _setup(hass, mock_config_entry)
    await hass.services.async_call(
        "lock", "lock", {"entity_id": "lock.back_door"}, blocking=True
    )
    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    problems = [
        r
        for r in caplog.records
        if r.levelno >= logging.WARNING
        # HA always warns once that any custom integration is untested.
        and "has not been tested by Home Assistant" not in r.getMessage()
    ]
    assert problems == []


@pytest.mark.parametrize(
    ("error", "state"),
    [
        (KevoAuthError, ConfigEntryState.SETUP_ERROR),
        (KevoConnectionError, ConfigEntryState.SETUP_RETRY),
    ],
)
async def test_setup_failures(
    hass: HomeAssistant,
    mock_api: ApiMocks,
    mock_config_entry: MockConfigEntry,
    error: type[Exception],
    state: ConfigEntryState,
) -> None:
    """Auth failure starts reauth; connection failure retries later."""
    mock_api.login.side_effect = error
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.state is state
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == SOURCE_REAUTH for f in flows) is (
        error is KevoAuthError
    )


async def test_get_locks_failure_retries(
    hass: HomeAssistant, mock_api: ApiMocks, mock_config_entry: MockConfigEntry
) -> None:
    """A failure listing locks puts the entry in setup retry."""
    mock_api.get_locks.side_effect = KevoConnectionError
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_websocket_auth_failure_starts_reauth(
    hass: HomeAssistant, mock_api: ApiMocks, mock_config_entry: MockConfigEntry
) -> None:
    """If credentials die while running, a reauth flow is started."""

    async def ws(api, on_auth_failed=None):  # type: ignore[no-untyped-def]
        on_auth_failed()

    mock_api.run_websocket.side_effect = ws
    await _setup(hass, mock_config_entry)
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]


async def test_legacy_entry_is_migrated(
    hass: HomeAssistant, mock_api: ApiMocks
) -> None:
    """A 1.x entry gets a persisted device id (same as 1.x derived) and unique id."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="me@example.com",
        version=1,
        minor_version=1,
        data={
            CONF_USERNAME: "me@example.com",
            CONF_PASSWORD: "secret",
            CONF_LOCKS: [FRONT],
        },
    )
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.minor_version == 2
    expected = uuid.UUID(bytes=hashlib.md5(b"secret").digest())
    assert entry.data[CONF_DEVICE_ID] == str(expected)
    assert mock_api.api._device_id == expected
    assert entry.unique_id == USER_ID
    # 1.x stored the lock choice in data only.
    assert [lk.lock_id for lk in entry.runtime_data.locks] == [FRONT]


async def test_future_version_is_rejected(
    hass: HomeAssistant, mock_api: ApiMocks
) -> None:
    """A newer major version (downgrade) is rejected before setup runs."""
    entry = MockConfigEntry(domain=DOMAIN, version=2, data={})
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR
    mock_api.login.assert_not_called()


async def test_unique_ids_are_kept_from_1x(
    hass: HomeAssistant,
    mock_api: ApiMocks,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Entity unique ids match 1.x so existing entities are reused."""
    mock_config_entry.add_to_hass(hass)
    entity_registry.async_get_or_create(
        "lock",
        DOMAIN,
        f"{BACK}_lock",
        suggested_object_id="back_door_lock",
        config_entry=mock_config_entry,
    )
    entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{BACK}_battery_level",
        suggested_object_id="back_door_battery_level",
        config_entry=mock_config_entry,
    )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("lock.back_door_lock") is not None
    assert hass.states.get("sensor.back_door_battery_level") is not None


async def test_stale_devices_removed(
    hass: HomeAssistant,
    mock_api: ApiMocks,
    mock_config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Devices of deselected locks are removed at setup."""
    mock_config_entry.add_to_hass(hass)
    stale = device_registry.async_get_or_create(
        config_entry_id=mock_config_entry.entry_id, identifiers={(DOMAIN, "gone")}
    )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert device_registry.async_get(stale.id) is None
    assert (
        device_registry.async_get_device_by_identifier(
            (DOMAIN, FRONT), mock_config_entry.entry_id
        )
        is not None
    )


async def test_remove_device_rules(
    hass: HomeAssistant,
    hass_ws_client,  # type: ignore[no-untyped-def]
    mock_api: ApiMocks,
    mock_config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Active locks cannot be removed from the UI; orphans can."""
    assert await async_setup_component(hass, "config", {})
    await _setup(hass, mock_config_entry)
    client = await hass_ws_client(hass)

    active = device_registry.async_get_device_by_identifier(
        (DOMAIN, FRONT), mock_config_entry.entry_id
    )
    assert active is not None
    await client.send_json_auto_id(
        {
            "type": "config/device_registry/remove_config_entry",
            "config_entry_id": mock_config_entry.entry_id,
            "device_id": active.id,
        }
    )
    assert not (await client.receive_json())["success"]

    orphan = device_registry.async_get_or_create(
        config_entry_id=mock_config_entry.entry_id, identifiers={(DOMAIN, "orphan")}
    )
    await client.send_json_auto_id(
        {
            "type": "config/device_registry/remove_config_entry",
            "config_entry_id": mock_config_entry.entry_id,
            "device_id": orphan.id,
        }
    )
    assert (await client.receive_json())["success"]


async def test_lock_missing_from_cloud_keeps_its_device(
    hass: HomeAssistant,
    mock_api: ApiMocks,
    mock_config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """A selected lock absent from one cloud response is not deleted."""
    await _setup(hass, mock_config_entry)
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)

    mock_api.locks = [lk for lk in mock_api.locks if lk.lock_id != BACK]
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert (
        device_registry.async_get_device_by_identifier(
            (DOMAIN, BACK), mock_config_entry.entry_id
        )
        is not None
    )


async def test_diagnostics_when_setup_failed(
    hass: HomeAssistant, mock_api: ApiMocks, mock_config_entry: MockConfigEntry
) -> None:
    """Diagnostics still download (redacted) if setup never completed."""
    from custom_components.kevo_plus.diagnostics import (  # noqa: PLC0415
        async_get_config_entry_diagnostics,
    )

    mock_api.login.side_effect = KevoConnectionError
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
    assert diag["entry"]["data"]["password"] == "**REDACTED**"
    assert "locks" not in diag


async def test_setup_for_a_different_account_starts_reauth(
    hass: HomeAssistant, mock_api: ApiMocks, mock_config_entry: MockConfigEntry
) -> None:
    """Saved credentials that now sign in to another account need reauth."""

    async def other_login(api, username, password):  # type: ignore[no-untyped-def]
        mock_api.instances.append(api)
        api._user_id = "someone-else"

    mock_api.login.side_effect = other_login
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]
