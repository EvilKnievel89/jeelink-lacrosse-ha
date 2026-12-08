"""Batterie-Status-Entities.

- Batterie schwach: aus HUM-Bit 7 (echte Schwachbatterie-Warnung).
- Neue Batterie: aus STATUS-Bit 7 (kurz nach Batteriewechsel) – als Diagnose.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import EntityCategory

from .coordinator import JeeLinkConfigEntry, JeeLinkCoordinator
from .entity import JeeLinkEntity

try:
    from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass
except ImportError:  # pragma: no cover - ältere HA: Klasse im Paket selbst
    from homeassistant.components.binary_sensor import (  # type: ignore[attr-defined]
        BinarySensorDeviceClass,
    )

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
    """Je konfiguriertem Sensor eine Schwachbatterie- und eine Neu-Batterie-Entity."""
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = []
    for slug in coordinator.sensors:
        entities.append(JeeLinkLowBatterySensor(coordinator, entry, slug))
        entities.append(JeeLinkNewBatterySensor(coordinator, entry, slug))
    async_add_entities(entities)


class JeeLinkLowBatterySensor(JeeLinkEntity, BinarySensorEntity):
    """Batterie schwach (device_class BATTERY: on = schwach)."""

    _attr_device_class = BinarySensorDeviceClass.BATTERY

    def __init__(
        self, coordinator: JeeLinkCoordinator, entry: JeeLinkConfigEntry, slug: str
    ) -> None:
        super().__init__(coordinator, entry, slug)
        self._attr_unique_id = f"{entry.entry_id}_{slug}_low_battery"

    @property
    def is_on(self) -> bool:
        return self._coordinator.sensors[self._slug].low_battery


class JeeLinkNewBatterySensor(JeeLinkEntity, BinarySensorEntity):
    """Frisch eingelegte Batterie (Diagnose) – kurz nach Batteriewechsel gesetzt."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    # Nur für die Fehlersuche nach einem Batteriewechsel interessant; die
    # ID-Neuzuweisung läuft über Repairs. Bei Bedarf in der UI aktivieren.
    _attr_entity_registry_enabled_default = False
    _attr_translation_key = "new_battery"

    def __init__(
        self, coordinator: JeeLinkCoordinator, entry: JeeLinkConfigEntry, slug: str
    ) -> None:
        super().__init__(coordinator, entry, slug)
        self._attr_unique_id = f"{entry.entry_id}_{slug}_new_battery"

    @property
    def is_on(self) -> bool:
        return self._coordinator.sensors[self._slug].new_battery
