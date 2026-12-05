"""The Kevo Plus integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import logging
import uuid

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import KevoApi, KevoAuthError, KevoError, KevoLock
from .const import CONF_DEVICE_ID, CONF_LOCKS, DOMAIN

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.LOCK, Platform.SENSOR]


@dataclass
class KevoData:
    """Runtime data for a Kevo config entry."""

    api: KevoApi
    locks: list[KevoLock]
    selected: frozenset[str]

    def track_new_locks(self, add: Callable[[KevoLock], None]) -> Callable[[], None]:
        """Call ``add`` for each selected lock that first appears after setup.

        A selected lock the cloud omitted at setup gets its entities as soon
        as a later refresh lists it, without a reload.
        """

        @callback
        def _added(lock: KevoLock) -> None:
            if lock.lock_id in self.selected:
                add(lock)

        return self.api.register_lock_added_callback(_added)


type KevoConfigEntry = ConfigEntry[KevoData]


def selected_lock_ids(entry: ConfigEntry) -> list[str]:
    """Return the lock ids the user chose to add."""
    return list(entry.options.get(CONF_LOCKS, entry.data.get(CONF_LOCKS, [])))


async def async_setup_entry(hass: HomeAssistant, entry: KevoConfigEntry) -> None:
    """Set up Kevo Plus from a config entry."""
    # A dedicated session: the login flow relies on its own cookie jar.
    api = KevoApi(
        async_create_clientsession(hass), uuid.UUID(entry.data[CONF_DEVICE_ID])
    )

    try:
        await api.login(entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
        all_locks = await api.get_locks()
    except KevoAuthError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="invalid_auth"
        ) from err
    except KevoError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="cannot_connect"
        ) from err

    if entry.unique_id is None and api.user_id:
        hass.config_entries.async_update_entry(entry, unique_id=api.user_id)
    elif entry.unique_id is not None and api.user_id != entry.unique_id:
        # The saved credentials now sign in to a different Kevo account.
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="wrong_account"
        )

    wanted = selected_lock_ids(entry)
    locks = [lock for lock in all_locks if lock.lock_id in wanted]
    entry.runtime_data = data = KevoData(
        api=api, locks=locks, selected=frozenset(wanted)
    )
    entry.async_on_unload(data.track_new_locks(data.locks.append))
    # Only explicit deselection removes devices: a lock missing from one cloud
    # response must not take its entities (and their customisations) with it.
    _remove_stale_devices(hass, entry, set(wanted))

    @callback
    def _auth_failed() -> None:
        entry.async_start_reauth(hass)

    entry.async_on_unload(api.close)
    entry.async_create_background_task(
        hass, api.run_websocket(_auth_failed), f"{DOMAIN}_websocket_{entry.entry_id}"
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: KevoConfigEntry) -> None:
    """Unload a config entry; raises a translated error if a platform fails."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Migrate old config entries.

    Entries from a newer major version (a downgrade) never reach this
    function: Home Assistant rejects them itself (MIGRATION_ERROR).
    """

    if entry.minor_version < 2:
        # Persist the device id that 1.x derived from the password on every
        # start, so it stays stable across password changes from now on.
        password: str = entry.data[CONF_PASSWORD]
        device_id = uuid.UUID(bytes=hashlib.md5(password.encode()).digest())
        hass.config_entries.async_update_entry(
            entry,
            data={**entry.data, CONF_DEVICE_ID: str(device_id)},
            minor_version=2,
        )
        _LOGGER.debug("Migrated config entry to version 1.2")


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: KevoConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Allow removing a device only if it is no longer an active lock."""
    active = {lock.lock_id for lock in entry.runtime_data.locks}
    return not any(
        domain == DOMAIN and identifier in active
        for domain, identifier in device.identifiers
    )


def _remove_stale_devices(
    hass: HomeAssistant, entry: ConfigEntry, active: set[str]
) -> None:
    """Remove devices for locks the user deselected."""
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        ids = {i for d, i in device.identifiers if d == DOMAIN}
        if ids and not ids & active:
            registry.async_update_device(
                device.id, remove_config_entry_id=entry.entry_id
            )
