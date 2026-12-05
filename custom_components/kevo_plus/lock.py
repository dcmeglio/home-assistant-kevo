"""Lock platform for Kevo Plus."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from homeassistant.components.lock import LockEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import KevoConfigEntry
from .api import KevoAuthError, KevoError, KevoLock
from .const import DOMAIN
from .entity import KevoEntity

# Commands go to the cloud and state comes back by push; no need to serialise.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KevoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Kevo locks."""
    data = entry.runtime_data
    async_add_entities(KevoLockEntity(entry, lock) for lock in data.locks)
    entry.async_on_unload(
        data.track_new_locks(
            lambda lock: async_add_entities([KevoLockEntity(entry, lock)])
        )
    )


class KevoLockEntity(KevoEntity, LockEntity):
    """A Kevo lock."""

    _attr_name = None  # The lock is the device's main feature.

    def __init__(self, entry: KevoConfigEntry, lock: KevoLock) -> None:
        """Initialise the lock."""
        super().__init__(entry.runtime_data.api, lock, "lock")
        self._entry = entry

    @property
    def is_locked(self) -> bool | None:
        """Return true if locked."""
        return self._lock.is_locked

    @property
    def is_jammed(self) -> bool | None:
        """Return true if jammed."""
        return self._lock.is_jammed

    @property
    def is_locking(self) -> bool:
        """Return true while locking."""
        return self._lock.is_locking

    @property
    def is_unlocking(self) -> bool:
        """Return true while unlocking."""
        return self._lock.is_unlocking

    async def async_lock(self, **kwargs: Any) -> None:
        """Lock the lock."""
        await self._command(self._api.lock, "lock_failed")

    async def async_unlock(self, **kwargs: Any) -> None:
        """Unlock the lock."""
        await self._command(self._api.unlock, "unlock_failed")

    async def _command(
        self, send: Callable[[str], Awaitable[None]], error_key: str
    ) -> None:
        try:
            await send(self._lock.lock_id)
        except KevoAuthError as err:
            self._entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except KevoError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key=error_key,
                translation_placeholders={"name": self._lock.name},
            ) from err
