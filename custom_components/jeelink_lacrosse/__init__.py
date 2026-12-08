"""JeeLink LaCrosse Integration.

Setup/Teardown eines Config-Entries: startet den Coordinator (Serial-Reader +
State-Verwaltung), legt ihn als ``entry.runtime_data`` ab und meldet ihn bei
Options-Änderungen für einen sauberen Reload an.
"""
from __future__ import annotations

import logging

import serial

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr

from ._sensor_config import remove_sensor
from .const import CONF_DEVICE, CONF_SENSORS, DOMAIN
from .coordinator import (
    JeeLinkConfigEntry,
    JeeLinkCoordinator,
    async_remove_store,
)
from .entity import device_identifier

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: JeeLinkConfigEntry) -> bool:
    """Config-Entry einrichten: Coordinator erstellen und starten.

    Lässt sich der Port nicht öffnen (Stick fehlt, belegt, falscher Pfad), wird
    ``ConfigEntryNotReady`` ausgelöst – HA versucht das Setup dann selbst erneut.
    """
    coordinator = JeeLinkCoordinator(hass, entry)
    try:
        await coordinator.async_start()
    except (OSError, TimeoutError, serial.SerialException) as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={
                "device": entry.data[CONF_DEVICE],
                "error": str(err),
            },
        ) from err

    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_reload_on_update))

    _async_remove_stale_devices(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def _configured_identifiers(entry: JeeLinkConfigEntry) -> set[tuple[str, str]]:
    return {
        device_identifier(entry.entry_id, slug)
        for slug in entry.options.get(CONF_SENSORS, {})
    }


@callback
def _async_remove_stale_devices(
    hass: HomeAssistant, entry: JeeLinkConfigEntry
) -> None:
    """Geräte nicht (mehr) konfigurierter Sensoren entfernen (stale-devices).

    Läuft bei jedem Setup, also auch nach dem Reload, den „Sensor entfernen“ im
    Options-Flow auslöst. Mit dem Gerät entfernt HA auch dessen Entities.
    """
    configured = _configured_identifiers(entry)
    device_registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        if not device.identifiers & configured:
            _LOGGER.debug("Entferne verwaistes Gerät %s", device.name)
            device_registry.async_remove_device(device.id)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: JeeLinkConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """„Gerät löschen“ auf der Geräteseite erlauben.

    Ist der Sensor noch konfiguriert, wird er wie über „Sensor entfernen“ aus
    den Optionen gelöscht (der Eintrag lädt danach neu); sonst ist das Gerät
    ohnehin verwaist und darf direkt weg.
    """
    for slug in entry.options.get(CONF_SENSORS, {}):
        if device_identifier(entry.entry_id, slug) in device_entry.identifiers:
            hass.config_entries.async_update_entry(
                entry, options=remove_sensor(entry.options, slug)
            )
            break
    return True


async def async_unload_entry(hass: HomeAssistant, entry: JeeLinkConfigEntry) -> bool:
    """Config-Entry entladen: Plattformen entladen und Coordinator stoppen."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.async_stop()
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: JeeLinkConfigEntry) -> None:
    """Eintrag gelöscht: gespeicherten Laufzeit-State (last_seen, unbekannte IDs)
    mit entfernen, damit nichts in .storage zurückbleibt."""
    await async_remove_store(hass, entry.entry_id)


async def _async_reload_on_update(
    hass: HomeAssistant, entry: JeeLinkConfigEntry
) -> None:
    """Bei Options-Änderung den Eintrag sauber neu laden (frischer Coordinator)."""
    await hass.config_entries.async_reload(entry.entry_id)
