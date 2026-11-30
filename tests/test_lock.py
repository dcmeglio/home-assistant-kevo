"""Tests for the Kevo Plus lock and battery entities."""

from __future__ import annotations

from homeassistant.components.diagnostics import REDACTED
from homeassistant.components.lock import LockState
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.kevo_plus.api import (
    BOLT_JAMMED,
    BOLT_LOCKED,
    COMMAND_PROCESSING,
    KevoAuthError,
    KevoConnectionError,
    KevoLock,
)
from custom_components.kevo_plus.const import DOMAIN

from .conftest import BACK, FRONT, ApiMocks

FRONT_LOCK = "lock.front_door"
BACK_LOCK = "lock.back_door"
FRONT_BATTERY = "sensor.front_door_battery"


@pytest.fixture
async def loaded(
    hass: HomeAssistant, mock_api: ApiMocks, mock_config_entry: MockConfigEntry
) -> ApiMocks:
    """Set up the integration."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    return mock_api


def _push(api: ApiMocks, lock_id: str, **data: object) -> None:
    import json  # noqa: PLC0415

    api.api.process_message(
        json.dumps(
            {"messageType": "LockStatus", "messageData": {"lockId": lock_id, **data}}
        )
    )


async def test_entities_and_device(
    hass: HomeAssistant,
    loaded: ApiMocks,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Locks and battery sensors are created on one device per lock."""
    assert hass.states.get(FRONT_LOCK).state == LockState.LOCKED
    assert hass.states.get(BACK_LOCK).state == LockState.UNLOCKED
    battery = hass.states.get(FRONT_BATTERY)
    assert battery.state == "90"
    assert battery.attributes["unit_of_measurement"] == "%"
    assert battery.attributes["device_class"] == "battery"

    entry = entity_registry.async_get(FRONT_LOCK)
    assert entry.unique_id == f"{FRONT}_lock"
    assert (
        entity_registry.async_get(FRONT_BATTERY).unique_id == f"{FRONT}_battery_level"
    )
    device = device_registry.async_get(entry.device_id)
    assert device.identifiers == {(DOMAIN, FRONT)}
    assert (device.name, device.manufacturer, device.model) == (
        "Front Door",
        "Kwikset",
        "Kevo",
    )


@pytest.mark.parametrize(
    ("service", "method"), [("lock", "lock"), ("unlock", "unlock")]
)
async def test_commands(
    hass: HomeAssistant, loaded: ApiMocks, service: str, method: str
) -> None:
    """Services call the API with the lock id."""
    await hass.services.async_call(
        "lock", service, {ATTR_ENTITY_ID: BACK_LOCK}, blocking=True
    )
    getattr(loaded, method).assert_awaited_once()
    assert getattr(loaded, method).await_args.args[1] == BACK


async def test_command_error(hass: HomeAssistant, loaded: ApiMocks) -> None:
    """Cloud failures surface as a translated HomeAssistantError."""
    loaded.unlock.side_effect = KevoConnectionError
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "lock", "unlock", {ATTR_ENTITY_ID: FRONT_LOCK}, blocking=True
        )
    assert err.value.translation_key == "unlock_failed"
    assert err.value.translation_placeholders == {"name": "Front Door"}


async def test_command_auth_error_starts_reauth(
    hass: HomeAssistant, loaded: ApiMocks
) -> None:
    """Rejected credentials during a command start reauth."""
    loaded.lock.side_effect = KevoAuthError
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "lock", "lock", {ATTR_ENTITY_ID: BACK_LOCK}, blocking=True
        )
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]


async def test_push_updates(hass: HomeAssistant, loaded: ApiMocks) -> None:
    """Websocket pushes update state, progress, jam and battery."""
    _push(
        loaded,
        BACK,
        boltState=2,
        batteryLevel=55,
        command={"status": COMMAND_PROCESSING, "type": BOLT_LOCKED},
    )
    await hass.async_block_till_done()
    assert hass.states.get(BACK_LOCK).state == LockState.LOCKING
    assert hass.states.get("sensor.back_door_battery").state == "55"

    _push(loaded, BACK, boltState=BOLT_LOCKED, command={"status": 5, "type": 1})
    await hass.async_block_till_done()
    assert hass.states.get(BACK_LOCK).state == LockState.LOCKED

    _push(loaded, BACK, boltState=BOLT_JAMMED)
    await hass.async_block_till_done()
    assert hass.states.get(BACK_LOCK).state == LockState.JAMMED
    # Other lock untouched.
    assert hass.states.get(FRONT_LOCK).state == LockState.LOCKED


async def test_availability_follows_websocket(
    hass: HomeAssistant, loaded: ApiMocks
) -> None:
    """Entities go unavailable when the push connection drops, and recover."""
    loaded.api._set_connected(False)
    await hass.async_block_till_done()
    assert hass.states.get(FRONT_LOCK).state == STATE_UNAVAILABLE
    assert hass.states.get(FRONT_BATTERY).state == STATE_UNAVAILABLE

    loaded.api._set_connected(True)
    await hass.async_block_till_done()
    assert hass.states.get(FRONT_LOCK).state == LockState.LOCKED


async def test_lock_dropped_by_cloud_is_unavailable(
    hass: HomeAssistant, loaded: ApiMocks
) -> None:
    """A lock missing from a refresh goes unavailable; others are unaffected."""
    loaded.locks = [lk for lk in loaded.locks if lk.lock_id != BACK]
    await loaded.api.get_locks()
    await hass.async_block_till_done()
    assert hass.states.get(BACK_LOCK).state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.back_door_battery").state == STATE_UNAVAILABLE
    assert hass.states.get(FRONT_LOCK).state == LockState.LOCKED


async def test_diagnostics_redacts_credentials(
    hass: HomeAssistant, loaded: ApiMocks, mock_config_entry: MockConfigEntry
) -> None:
    """Diagnostics include lock state but never credentials."""
    from custom_components.kevo_plus.diagnostics import (  # noqa: PLC0415
        async_get_config_entry_diagnostics,
    )

    diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
    data = diag["entry"]["data"]
    assert data["username"] == REDACTED
    assert data["password"] == REDACTED
    assert data["device_id"] == REDACTED
    assert diag["websocket_connected"] is True
    assert {lock["is_locked"] for lock in diag["locks"]} == {True, False}
    assert {lock["lock_id"] for lock in diag["locks"]} == {REDACTED}
    assert {lock["name"] for lock in diag["locks"]} == {REDACTED}
    for secret in ("secret", FRONT, BACK, "Front Door", "me@example.com"):
        assert secret not in str(diag)


async def test_selected_lock_missing_at_setup_appears_later(
    hass: HomeAssistant,
    mock_api: ApiMocks,
    mock_config_entry: MockConfigEntry,
) -> None:
    """A selected lock absent at setup gets entities when it is listed again.

    An account lock that was never selected is not added.
    """
    full = mock_api.locks
    extra = KevoLock("lock-garage", "Garage", "1.2", "Kwikset", 60, True, False)
    mock_api.locks = [lk for lk in full if lk.lock_id != BACK]
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(BACK_LOCK) is None

    mock_api.locks = [*full, extra]
    await mock_api.api.get_locks()
    await hass.async_block_till_done()
    assert hass.states.get(BACK_LOCK).state == LockState.UNLOCKED
    assert hass.states.get("sensor.back_door_battery").state == "80"
    assert hass.states.get("lock.garage") is None
    assert BACK in {lk.lock_id for lk in mock_config_entry.runtime_data.locks}

    # A further refresh doesn't duplicate anything.
    await mock_api.api.get_locks()
    await hass.async_block_till_done()
    assert len(hass.states.async_entity_ids("lock")) == 2
