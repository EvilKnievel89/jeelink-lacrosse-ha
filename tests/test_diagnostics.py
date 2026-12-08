"""Tests für den Diagnose-Download (Eintrag und einzelnes Gerät).

Läuft in der Stub- und der echten HA-Umgebung: der Coordinator wird mit
gepatchtem Store/Timer/Reader gestartet und mit echten Protokollzeilen gefüttert.
"""
import contextlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.jeelink_lacrosse.const import (
    CONF_BAUD, CONF_DEVICE, CONF_LACROSSE_ID, CONF_SENSORS, DOMAIN,
)
from custom_components.jeelink_lacrosse.coordinator import JeeLinkCoordinator
from custom_components.jeelink_lacrosse.diagnostics import (
    async_get_config_entry_diagnostics,
    async_get_device_diagnostics,
)
from custom_components.jeelink_lacrosse.protocol import parse_line

COORD = "custom_components.jeelink_lacrosse.coordinator"


class _FakeStore:
    def __init__(self, *args, **kwargs):
        ...

    async def async_load(self):
        return None

    async def async_save(self, data):
        ...


@contextlib.contextmanager
def _env():
    with patch(f"{COORD}.Store", _FakeStore), \
         patch(f"{COORD}.async_track_time_interval", MagicMock()), \
         patch(f"{COORD}.JeeLinkSerialReader") as reader:
        reader.return_value.async_start = AsyncMock()
        reader.return_value.async_stop = AsyncMock()
        yield


def _entry():
    return SimpleNamespace(
        entry_id="e1",
        data={CONF_DEVICE: "/dev/serial/by-id/usb-FTDI-if00", CONF_BAUD: 57600},
        options={
            CONF_SENSORS: {
                "bad": {CONF_LACROSSE_ID: 56, "friendly_name": "Badezimmer"},
                "keller": {CONF_LACROSSE_ID: 23, "friendly_name": "Keller"},
            }
        },
    )


async def _loaded_entry():
    entry = _entry()
    coordinator = JeeLinkCoordinator(MagicMock(name="hass"), entry)
    await coordinator.async_start()
    entry.runtime_data = coordinator
    # Badezimmer sendet, Keller nie; ID 99 ist unbekannt (dreimal empfangen).
    await coordinator._on_measurement(parse_line("OK 9 56 1 4 156 165"))
    for _ in range(3):
        await coordinator._on_measurement(parse_line("OK 9 99 1 4 200 55"))
    return entry


async def test_config_entry_diagnostics():
    with _env():
        entry = await _loaded_entry()
        diag = await async_get_config_entry_diagnostics(MagicMock(), entry)

    json.dumps(diag)   # muss als JSON herunterladbar sein

    assert diag["entry"]["data"][CONF_DEVICE] == "/dev/serial/by-id/usb-FTDI-if00"
    assert set(diag["entry"]["options"][CONF_SENSORS]) == {"bad", "keller"}
    assert diag["connection"] == {"connected": True, "offline_threshold_minutes": 30}

    bad = diag["sensors"]["bad"]
    assert bad["lacrosse_id"] == 56
    assert bad["temperature"] == 18.0
    assert bad["humidity"] == 37
    assert bad["low_battery"] is True
    assert bad["available"] is True
    assert bad["last_seen"] is not None
    assert bad["seconds_since_last_seen"] == 0

    keller = diag["sensors"]["keller"]
    assert keller["last_seen"] is None
    assert keller["seconds_since_last_seen"] is None
    assert keller["available"] is False

    unknown = diag["unknown_ids"]["99"]
    assert unknown["count"] == 3
    assert unknown["temperature"] == 22.4
    assert diag["new_sensor_candidates"] == [99]
    assert diag["replacement_candidates"] == []


async def test_device_diagnostics():
    with _env():
        entry = await _loaded_entry()
        device = SimpleNamespace(identifiers={(DOMAIN, "e1_bad")})
        diag = await async_get_device_diagnostics(MagicMock(), entry, device)

    json.dumps(diag)
    assert diag["connection"]["connected"] is True
    assert diag["sensor"]["friendly_name"] == "Badezimmer"
    assert diag["sensor"]["temperature"] == 18.0


async def test_device_diagnostics_unknown_device():
    """Gerät ohne (noch) konfigurierten Sensor: kein Absturz, sensor = None."""
    with _env():
        entry = await _loaded_entry()
        device = SimpleNamespace(identifiers={(DOMAIN, "e1_alt"), ("other", "x")})
        diag = await async_get_device_diagnostics(MagicMock(), entry, device)

    assert diag["sensor"] is None
