"""Base entity for Kevo Plus."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .api import KevoApi, KevoLock
from .const import DOMAIN, MODEL


class KevoEntity(Entity):
    """Common behaviour for entities fed by the Kevo push websocket."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, api: KevoApi, lock: KevoLock, key: str) -> None:
        """Initialise the entity."""
        self._api = api
        self._lock = lock
        self._attr_unique_id = f"{lock.lock_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, lock.lock_id)},
            manufacturer=lock.brand,
            model=MODEL,
            name=lock.name,
            sw_version=lock.firmware,
        )

    @property
    def available(self) -> bool:
        """Available while the push connection is up and the lock is listed."""
        return self._api.connected and self._lock.available

    async def async_added_to_hass(self) -> None:
        """Subscribe to push updates."""
        self.async_on_remove(self._api.register_lock_callback(self._handle_lock))
        self.async_on_remove(
            self._api.register_connection_callback(self._handle_connection)
        )

    @callback
    def _handle_lock(self, lock: KevoLock) -> None:
        if lock.lock_id == self._lock.lock_id:
            self.async_write_ha_state()

    @callback
    def _handle_connection(self, _connected: bool) -> None:
        self.async_write_ha_state()
