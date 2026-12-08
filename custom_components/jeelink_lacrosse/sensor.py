"""Temperatur- und Feuchte-Entities."""
from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature

from .coordinator import JeeLinkConfigEntry, JeeLinkCoordinator
from .entity import JeeLinkEntity

# Reine Push-Entities ohne eigene Updates/Actions -> keine Parallelitätsgrenze.
PARALLEL_UPDATES = 0

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JeeLinkConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Je konfiguriertem Sensor eine Temperatur- und eine Feuchte-Entity anlegen."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = []
    for slug in coordinator.sensors:
        entities.append(JeeLinkTemperatureSensor(coordinator, entry, slug))
        entities.append(JeeLinkHumiditySensor(coordinator, entry, slug))
    async_add_entities(entities)


class JeeLinkTemperatureSensor(JeeLinkEntity, SensorEntity):
    """Temperatur eines LaCrosse-IT+-Sensors."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, coordinator: JeeLinkCoordinator, entry: JeeLinkConfigEntry, slug: str
    ) -> None:
        super().__init__(coordinator, entry, slug)
        self._attr_unique_id = f"{entry.entry_id}_{slug}_temperature"

    @property
    def native_value(self) -> float | None:
        return self._coordinator.sensors[self._slug].temperature


class JeeLinkHumiditySensor(JeeLinkEntity, SensorEntity):
    """Relative Luftfeuchte eines LaCrosse-IT+-Sensors (None ohne Feuchtesensor)."""

    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, coordinator: JeeLinkCoordinator, entry: JeeLinkConfigEntry, slug: str
    ) -> None:
        super().__init__(coordinator, entry, slug)
        self._attr_unique_id = f"{entry.entry_id}_{slug}_humidity"

    @property
    def native_value(self) -> int | None:
        return self._coordinator.sensors[self._slug].humidity
