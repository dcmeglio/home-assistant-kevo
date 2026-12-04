"""Config flow for the Kevo Plus integration."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any
import uuid

from aiohttp import ClientSession
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import probatio

from . import KevoConfigEntry, selected_lock_ids
from .api import KevoApi, KevoAuthError, KevoError
from .const import CONF_DEVICE_ID, CONF_LOCKS, DOMAIN

_LOGGER = logging.getLogger(__name__)

USERNAME_SELECTOR = TextSelector(
    TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
)
PASSWORD_SELECTOR = TextSelector(
    TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
)


def _locks_schema(locks: dict[str, str], default: list[str]) -> probatio.Schema:
    return probatio.Schema(
        {
            probatio.Required(CONF_LOCKS, default=default): SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(value=lock_id, label=name)
                        for lock_id, name in locks.items()
                    ],
                    multiple=True,
                )
            )
        }
    )


class KevoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Kevo Plus."""

    VERSION = 1
    MINOR_VERSION = 2

    def __init__(self) -> None:
        """Initialise the flow."""
        self._data: dict[str, Any] = {}
        self._locks: dict[str, str] = {}
        self._session: ClientSession | None = None

    async def _try_login(
        self, username: str, password: str, device_id: str
    ) -> tuple[KevoApi | None, dict[str, str]]:
        """Log in; return the API client or an errors dict."""
        self._release_session()
        self._session = async_create_clientsession(self.hass, auto_cleanup=False)
        api = KevoApi(self._session, uuid.UUID(device_id))
        try:
            await api.login(username, password)
        except KevoAuthError:
            return None, {"base": "invalid_auth"}
        except KevoError:
            return None, {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Unexpected error logging in to Kevo")
            return None, {"base": "unknown"}
        return api, {}

    def _release_session(self) -> None:
        """Detach the flow's temporary session (it shares HA's connector)."""
        if self._session is not None:
            self._session.detach()
            self._session = None

    @callback
    def async_remove(self) -> None:
        """Clean up when the flow ends or is aborted."""
        self._release_session()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for Kevo credentials."""
        errors: dict[str, str] = {}
        if user_input is not None:
            device_id = str(uuid.uuid4())
            api, errors = await self._try_login(
                user_input[CONF_USERNAME], user_input[CONF_PASSWORD], device_id
            )
            if api is not None:
                await self.async_set_unique_id(api.user_id)
                self._abort_if_unique_id_configured()
                try:
                    locks = await api.get_locks()
                except KevoError:
                    errors["base"] = "cannot_connect"
                else:
                    if not locks:
                        return self.async_abort(reason="no_locks")
                    self._locks = {lock.lock_id: lock.name for lock in locks}
                    self._data = {**user_input, CONF_DEVICE_ID: device_id}
                    return await self.async_step_locks()

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(
                    {
                        probatio.Required(CONF_USERNAME): USERNAME_SELECTOR,
                        probatio.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
                    }
                ),
                # Re-fill only the email after an error, never the password.
                {CONF_USERNAME: user_input[CONF_USERNAME]} if user_input else None,
            ),
            errors=errors,
        )

    async def async_step_locks(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user choose which locks to add."""
        if user_input is not None:
            return self.async_create_entry(
                title=self._data[CONF_USERNAME],
                data={**self._data, **user_input},
                options=user_input,
            )
        return self.async_show_form(
            step_id="locks", data_schema=_locks_schema(self._locks, list(self._locks))
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start reauthentication."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the password again."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            api, errors = await self._try_login(
                entry.data[CONF_USERNAME],
                user_input[CONF_PASSWORD],
                entry.data[CONF_DEVICE_ID],
            )
            if api is not None:
                await self.async_set_unique_id(api.user_id)
                if entry.unique_id is not None:
                    self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=api.user_id,
                    data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]},
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=probatio.Schema(
                {probatio.Required(CONF_PASSWORD): PASSWORD_SELECTOR}
            ),
            description_placeholders={"username": entry.data[CONF_USERNAME]},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the email address or password of the Kevo account."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if (
            user_input is not None
            and entry.unique_id is None
            and user_input[CONF_USERNAME].casefold()
            != entry.data[CONF_USERNAME].casefold()
        ):
            # Entries from 1.x have no account id to compare against until
            # they've signed in once, so a new email could bind a different
            # account. Same email means same account, so allow only that.
            errors["base"] = "legacy_email_change"
        elif user_input is not None:
            api, errors = await self._try_login(
                user_input[CONF_USERNAME],
                user_input[CONF_PASSWORD],
                entry.data[CONF_DEVICE_ID],
            )
            if api is not None:
                # Same Kevo account only: switching accounts would orphan the
                # locks, devices and entities this entry owns.
                await self.async_set_unique_id(api.user_id)
                if entry.unique_id is not None:
                    self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    entry,
                    title=user_input[CONF_USERNAME],
                    unique_id=api.user_id,
                    data_updates={
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(
                    {
                        probatio.Required(CONF_USERNAME): USERNAME_SELECTOR,
                        probatio.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
                    }
                ),
                # Re-fill only the email after an error, never the password.
                {
                    CONF_USERNAME: (user_input or entry.data)[CONF_USERNAME],
                },
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: KevoConfigEntry) -> KevoOptionsFlow:
        """Return the options flow."""
        return KevoOptionsFlow()


class KevoOptionsFlow(OptionsFlowWithReload):
    """Choose which locks are added."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the lock picker."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        entry: KevoConfigEntry = self.config_entry
        try:
            locks = await entry.runtime_data.api.get_locks()
        except KevoAuthError:
            return self.async_abort(reason="invalid_auth")
        except KevoError:
            return self.async_abort(reason="cannot_connect")

        return self.async_show_form(
            step_id="init",
            data_schema=_locks_schema(
                {lock.lock_id: lock.name for lock in locks}, selected_lock_ids(entry)
            ),
        )
