"""JeeLink LaCrosse Integration.

Setup/Teardown eines Config-Entries: startet den Coordinator (Serial-Reader +
State-Verwaltung), legt ihn als ``entry.runtime_data`` ab und meldet ihn bei
Options-Änderungen für einen sauberen Reload an.
"""
from __future__ import annotations

import logging

import serial

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import CONF_DEVICE, DOMAIN
from .coordinator import (
    JeeLinkConfigEntry,
    JeeLinkCoordinator,
    async_remove_store,
)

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

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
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
