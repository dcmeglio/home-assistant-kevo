"""Tests for the Kevo Plus config and options flows."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.kevo_plus.api import KevoAuthError, KevoConnectionError
from custom_components.kevo_plus.const import CONF_DEVICE_ID, CONF_LOCKS, DOMAIN

from .conftest import FRONT, USER_ID, ApiMocks

CREDS = {CONF_USERNAME: "me@example.com", CONF_PASSWORD: "secret"}


@pytest.fixture(autouse=True)
def no_setup() -> object:
    """Do not set the entry up when a flow creates it."""
    with patch("custom_components.kevo_plus.async_setup_entry", return_value=True):
        yield


async def test_user_flow_happy_path(hass: HomeAssistant, mock_api: ApiMocks) -> None:
    """Credentials then lock choice creates an entry keyed by user id."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "locks"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LOCKS: [FRONT]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "me@example.com"
    entry = result["result"]
    assert entry.unique_id == USER_ID
    assert entry.minor_version == 2
    assert entry.data[CONF_LOCKS] == [FRONT]
    assert entry.options == {CONF_LOCKS: [FRONT]}
    assert len(entry.data[CONF_DEVICE_ID]) == 36


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (KevoAuthError, "invalid_auth"),
        (KevoConnectionError, "cannot_connect"),
        (RuntimeError, "unknown"),
    ],
)
async def test_user_flow_errors_recover(
    hass: HomeAssistant, mock_api: ApiMocks, error: type[Exception], expected: str
) -> None:
    """Login errors show on the form and the user can retry."""
    mock_api.login.side_effect = error
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": expected}

    mock_api.login.side_effect = mock_api.side_effects["login"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["step_id"] == "locks"


async def test_user_flow_get_locks_fails(
    hass: HomeAssistant, mock_api: ApiMocks
) -> None:
    """A failure fetching locks after login is reported as cannot_connect."""
    mock_api.get_locks.side_effect = KevoConnectionError
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_no_locks(hass: HomeAssistant, mock_api: ApiMocks) -> None:
    """An account with no locks aborts."""
    mock_api.locks = []
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_locks"


async def test_user_flow_already_configured(
    hass: HomeAssistant, mock_api: ApiMocks, mock_config_entry: MockConfigEntry
) -> None:
    """The same Kevo account cannot be added twice."""
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_success(
    hass: HomeAssistant, mock_api: ApiMocks, mock_config_entry: MockConfigEntry
) -> None:
    """Reauth stores the new password and keeps the device id."""
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"]["username"] == "me@example.com"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data[CONF_PASSWORD] == "new"
    assert mock_config_entry.data[CONF_DEVICE_ID] == str(mock_api.api._device_id)


async def test_reauth_invalid_then_success(
    hass: HomeAssistant, mock_api: ApiMocks, mock_config_entry: MockConfigEntry
) -> None:
    """A wrong password re-shows the reauth form."""
    mock_config_entry.add_to_hass(hass)
    mock_api.login.side_effect = KevoAuthError
    result = await mock_config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "bad"}
    )
    assert result["errors"] == {"base": "invalid_auth"}


async def test_reauth_wrong_account(
    hass: HomeAssistant, mock_api: ApiMocks, mock_config_entry: MockConfigEntry
) -> None:
    """Reauth into a different Kevo account is refused."""
    mock_config_entry.add_to_hass(hass)

    async def other_login(api, username, password):  # type: ignore[no-untyped-def]
        mock_api.instances.append(api)
        api._user_id = "someone-else"

    mock_api.login.side_effect = other_login
    result = await mock_config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "x"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"


async def test_reauth_legacy_entry_without_unique_id(
    hass: HomeAssistant, mock_api: ApiMocks, mock_config_entry: MockConfigEntry
) -> None:
    """A 1.x entry (no unique id) adopts the account id on reauth."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(mock_config_entry, unique_id=None)
    result = await mock_config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new"}
    )
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.unique_id == USER_ID
