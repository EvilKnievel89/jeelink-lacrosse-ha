"""Diagnose-Download (Einstellungen → Geräte & Dienste → ⋮ → Diagnose herunterladen).

Liefert den Laufzeitzustand, der bei Fehlerberichten sonst mühsam aus dem Log
gesucht werden muss: Verbindungsstatus, letzte Messwerte und Empfangszeitpunkte
je Sensor sowie die unbekannten IDs samt Batteriewechsel-/Neu-Kandidaten.

Nichts davon ist geheim (keine Zugangsdaten, kein Netzwerk); daher wird nichts
geschwärzt. Der Gerätepfad bleibt bewusst sichtbar, weil ein ``/dev/ttyUSB*``-
statt ``/dev/serial/by-id/…``-Pfad eine häufige Fehlerursache ist.
"""
from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.device_registry import DeviceEntry

    from .coordinator import JeeLinkConfigEntry, JeeLinkCoordinator


def _iso(timestamp: float) -> str | None:
    """Unix-Zeit als ISO-8601 (UTC); 0 = nie empfangen -> None."""
    return datetime.fromtimestamp(timestamp, UTC).isoformat() if timestamp else None


def _age(timestamp: float, now: float) -> int | None:
    """Sekunden seit dem Zeitpunkt (None, wenn nie empfangen)."""
    return round(now - timestamp) if timestamp else None


def _sensor_diagnostics(
    coordinator: JeeLinkCoordinator, slug: str, now: float
) -> dict[str, Any]:
    state = coordinator.sensors[slug]
    return {
        "friendly_name": state.friendly_name,
        "lacrosse_id": state.lacrosse_id,
        "temperature": state.temperature,
        "humidity": state.humidity,
        "low_battery": state.low_battery,
        "new_battery": state.new_battery,
        "last_seen": _iso(state.last_seen),
        "seconds_since_last_seen": _age(state.last_seen, now),
        "has_recent_data": coordinator.has_recent_data(slug),
        "available": coordinator.is_available(slug),
    }


def _connection_diagnostics(coordinator: JeeLinkCoordinator) -> dict[str, Any]:
    return {
        "connected": coordinator.connected,
        "offline_threshold_minutes": coordinator.offline_threshold_minutes,
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: JeeLinkConfigEntry
) -> dict[str, Any]:
    """Diagnose des ganzen Eintrags (ein JeeLink-Stick)."""
    coordinator = entry.runtime_data
    now = time.time()
    return {
        "entry": {
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
        "connection": _connection_diagnostics(coordinator),
        "sensors": {
            slug: _sensor_diagnostics(coordinator, slug, now)
            for slug in coordinator.sensors
        },
        "unknown_ids": {
            str(uid): {
                "first_seen": _iso(rec["first_seen"]),
                "last_seen": _iso(rec["last_seen"]),
                "seconds_since_last_seen": _age(rec["last_seen"], now),
                "count": rec["count"],
                "temperature": rec["temperature"],
                "humidity": rec["humidity"],
            }
            for uid, rec in sorted(coordinator.unknown_ids.items())
        },
        "replacement_candidates": coordinator.replacement_candidates(),
        "new_sensor_candidates": coordinator.new_sensor_candidates(),
    }


async def async_get_device_diagnostics(
    hass: HomeAssistant, entry: JeeLinkConfigEntry, device: DeviceEntry
) -> dict[str, Any]:
    """Diagnose eines einzelnen LaCrosse-Sensors (Geräteseite)."""
    coordinator = entry.runtime_data
    prefix = f"{entry.entry_id}_"
    slug = next(
        (
            identifier.removeprefix(prefix)
            for domain, identifier in device.identifiers
            if domain == DOMAIN and identifier.startswith(prefix)
        ),
        None,
    )
    return {
        "connection": _connection_diagnostics(coordinator),
        "sensor": (
            _sensor_diagnostics(coordinator, slug, time.time())
            if slug in coordinator.sensors
            else None
        ),
    }
