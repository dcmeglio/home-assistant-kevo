"""Sensor platform for Kevo Plus."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import KevoConfigEntry
from .api import KevoApi, KevoLock
from .entity import KevoEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KevoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Kevo sensors."""
    data = entry.runtime_data
    async_add_entities(KevoBatterySensor(data.api, lock) for lock in data.locks)
    entry.async_on_unload(
        data.track_new_locks(
            lambda lock: async_add_entities([KevoBatterySensor(data.api, lock)])
        )
    )


class KevoBatterySensor(KevoEntity, SensorEntity):
    """Battery level of a Kevo lock."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, api: KevoApi, lock: KevoLock) -> None:
        """Initialise the sensor (unique id kept from 1.x)."""
        super().__init__(api, lock, "battery_level")

    @property
    def native_value(self) -> int | None:
        """Return the battery level in percent."""
        return self._lock.battery_level
