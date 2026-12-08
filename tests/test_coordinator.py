"""Verhaltens-Tests für den Coordinator.

Der Import des Pakets gelingt dank der HA-Import-Stubs aus conftest.py (bzw. dem
echten HA-Core). Das konkrete Laufzeitverhalten wird hier pro Test auf
Coordinator-Modulebene gepatcht (Store, Timer, Serial-Reader) – damit laufen die
Tests sowohl in der Stub-Umgebung als auch in einem echten HA-Dev-Setup gleich.

Geprüft werden u. a. die ggü. v2 korrigierten Fehler: unregister_listener-Crash,
gemerktes Timer-Unsub-Handle, Store statt entry.options, neue/schwache Batterie.
"""
import contextlib
import copy
import logging
import time
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.jeelink_lacrosse.coordinator import (
    JeeLinkCoordinator,
    SensorState,
)
from custom_components.jeelink_lacrosse.const import (
    CONF_DEVICE, CONF_BAUD, CONF_SENSORS, CONF_LACROSSE_ID,
    CONF_OFFLINE_THRESHOLD, DEFAULT_OFFLINE_THRESHOLD_MINUTES,
)
from custom_components.jeelink_lacrosse.protocol import parse_line

COORD = "custom_components.jeelink_lacrosse.coordinator"
_INTERVAL = {}   # zeichnet async_track_time_interval-Aufrufe auf


class _FakeStore:
    """Ersatz für homeassistant.helpers.storage.Store."""

    def __init__(self, hass, version, key):
        self.version = version
        self.key = key
        self.preset = None          # von Tests vorab setzbar (gespeicherte Daten)
        self.saved = []             # async_save-Aufrufe
        self.delay_saved = []       # async_delay_save-Aufrufe

    async def async_load(self):
        return self.preset

    async def async_save(self, data):
        self.saved.append(data)

    def async_delay_save(self, data_func, delay):
        self.delay_saved.append((data_func(), delay))


def _fake_interval(hass, action, interval, **kwargs):
    unsub = MagicMock(name="unsub_interval")
    _INTERVAL["action"] = action
    _INTERVAL["interval"] = interval
    _INTERVAL["unsub"] = unsub
    return unsub


@contextlib.contextmanager
def _env():
    """Patcht Store, Timer und Serial-Reader auf Coordinator-Modulebene."""
    with patch(f"{COORD}.Store", _FakeStore), \
         patch(f"{COORD}.async_track_time_interval", _fake_interval), \
         patch(f"{COORD}.JeeLinkSerialReader") as MockReader:
        MockReader.return_value.async_start = AsyncMock()
        MockReader.return_value.async_stop = AsyncMock()
        yield MockReader


def _make_entry():
    entry = MagicMock(name="config_entry")
    entry.entry_id = "abc123"
    entry.data = {CONF_DEVICE: "/dev/ttyUSB0", CONF_BAUD: 57600}
    entry.options = {
        CONF_SENSORS: {
            "bad": {CONF_LACROSSE_ID: 56, "friendly_name": "Badezimmer"},
        },
    }
    return entry


def _make_hass():
    hass = MagicMock(name="hass")
    hass.config_entries.async_update_entry = MagicMock()
    return hass


# --- Tests -------------------------------------------------------------------

async def test_async_start_loads_state_and_stores_unsub():
    with _env() as MockReader:
        coord = JeeLinkCoordinator(_make_hass(), _make_entry())
        coord._store.preset = {"last_seen": {"bad": 111.0}, "unknown_ids": [7]}
        await coord.async_start()

    assert "bad" in coord.sensors
    assert coord.sensors["bad"].lacrosse_id == 56
    assert coord.sensors["bad"].last_seen == 111.0     # aus dem Store geladen
    assert set(coord.unknown_ids) == {7}
    # Reader wurde mit den Verbindungsdaten aus entry.data erzeugt
    _, kwargs = MockReader.call_args
    assert kwargs["device"] == "/dev/ttyUSB0"
    assert kwargs["baud"] == 57600
    coord._reader.async_start.assert_awaited_once()
    # Unsub-Handle wurde gespeichert (Fix ggü. v2)
    assert coord._unsub_interval is _INTERVAL["unsub"]


async def test_async_start_prunes_configured_ids_from_unknown():
    """Live-Fund: nach Anlegen via Options-Flow darf die ID nicht in unknown_ids bleiben."""
    with _env():
        coord = JeeLinkCoordinator(_make_hass(), _make_entry())
        # 56 ist konfiguriert (Sensor "bad"), 7 ist echt unbekannt
        coord._store.preset = {"last_seen": {}, "unknown_ids": [56, 7]}
        await coord.async_start()

    assert set(coord.unknown_ids) == {7}            # 56 wurde entfernt
    assert 56 not in coord.unknown_ids


def _rec(first_seen, count=3, temperature=22.0, last_seen=None, humidity=None):
    return {
        "first_seen": first_seen,
        "last_seen": first_seen if last_seen is None else last_seen,
        "count": count,
        "temperature": temperature,
        "humidity": humidity,
    }


async def test_replacement_candidates_only_established_ids_after_offline():
    """Verfeinerung: nur IDs, die NACH dem Offline-Gehen auftauchten UND mehrfach
    empfangen wurden (kein Einmal-Burst)."""
    coord = JeeLinkCoordinator(_make_hass(), _make_entry())
    state = SensorState(56, "Badezimmer")
    state.last_seen = time.time() - (DEFAULT_OFFLINE_THRESHOLD_MINUTES * 60 + 100)  # offline
    coord.sensors = {"bad": state}
    now = time.time()
    coord.unknown_ids = {
        7: _rec(state.last_seen - 50),          # vor Offline-Gehen bekannt -> raus
        40: _rec(now, count=1),                 # nur einmal gesehen (Burst) -> raus
        88: _rec(now, count=4),                 # neu + etabliert -> Kandidat
    }

    assert coord.replacement_candidates() == [88]


async def test_replacement_candidates_empty_without_offline():
    coord = JeeLinkCoordinator(_make_hass(), _make_entry())
    online = SensorState(56, "Badezimmer")
    online.last_seen = time.time()                 # gerade gesehen -> nicht offline
    coord.sensors = {"bad": online}
    coord.unknown_ids = {88: _rec(time.time(), count=5)}
    assert coord.replacement_candidates() == []


def test_load_unknown_ids_accepts_all_formats():
    # altes Listenformat
    assert JeeLinkCoordinator._load_unknown_ids([1, 2]) == {
        1: {"first_seen": 0.0, "last_seen": 0.0, "count": 0, "temperature": None, "humidity": None},
        2: {"first_seen": 0.0, "last_seen": 0.0, "count": 0, "temperature": None, "humidity": None},
    }
    # zwischenzeitliches {id: first_seen}
    assert JeeLinkCoordinator._load_unknown_ids({"1": 10.0}) == {
        1: {"first_seen": 10.0, "last_seen": 10.0, "count": 0, "temperature": None, "humidity": None},
    }
    # Record-Format VOR dieser Änderung (ohne humidity) -> humidity wird ergänzt
    old = {"first_seen": 1.0, "last_seen": 2.0, "count": 2, "temperature": 19.0}
    assert JeeLinkCoordinator._load_unknown_ids({"5": old}) == {5: {**old, "humidity": None}}
    # aktuelles Record-Format inkl. humidity
    rec = {"first_seen": 5.0, "last_seen": 9.0, "count": 4, "temperature": 21.0, "humidity": 48}
    assert JeeLinkCoordinator._load_unknown_ids({"7": rec}) == {7: rec}
    assert JeeLinkCoordinator._load_unknown_ids(None) == {}


def test_candidate_label_without_record_is_plain_id():
    """Eine (nicht mehr) aufgezeichnete ID wird ohne Messwerte beschriftet."""
    with _env():
        coord = JeeLinkCoordinator(_make_hass(), _make_entry())
    assert coord.candidate_label(42) == "42"


async def test_on_measurement_updates_state_and_battery_fields():
    with _env():
        coord = JeeLinkCoordinator(_make_hass(), _make_entry())
        await coord.async_start()
        # HUM=165 -> low_battery True, humidity 37 (maskiert); STATUS=1 -> new_battery False
        m = parse_line("OK 9 56 1 4 156 165")
        assert m is not None
        await coord._on_measurement(m)

    state = coord.sensors["bad"]
    assert state.temperature == 18.0
    assert state.humidity == 37
    assert state.low_battery is True
    assert state.new_battery is False
    assert state.available is True
    assert state.last_seen > 0
    # State als "dirty" markiert (periodischer Flush schreibt; kein entry.options!)
    assert coord._dirty is True
    coord.hass.config_entries.async_update_entry.assert_not_called()


async def test_unknown_id_is_tracked():
    with _env():
        coord = JeeLinkCoordinator(_make_hass(), _make_entry())
        await coord.async_start()
        await coord._on_measurement(parse_line("OK 9 99 1 4 156 37"))  # ID 99 unkonfiguriert

    assert 99 in coord.unknown_ids
    rec = coord.unknown_ids[99]
    assert rec["count"] == 1
    assert rec["temperature"] == 18.0      # letzte Messwerte mitgeschrieben
    assert rec["humidity"] == 37


async def test_unknown_id_options_lists_seen_ids_with_last_values():
    """Hinzufügen-Dropdown: kürzlich gesehene IDs nach ID sortiert, Label mit letzten Werten."""
    coord = JeeLinkCoordinator(_make_hass(), _make_entry())
    now = time.time()
    coord.unknown_ids = {
        40: _rec(now, temperature=21.5, humidity=48),
        7: _rec(now, temperature=None, humidity=None),
        18: _rec(now, temperature=5.0, humidity=None),
    }
    opts = coord.unknown_id_options()

    assert list(opts.keys()) == ["7", "18", "40"]   # nach ID sortiert, Keys als str
    assert opts["40"] == "40 (21.5 °C, 48 %)"        # Temperatur + Feuchte
    assert opts["18"] == "18 (5.0 °C)"               # nur Temperatur
    assert opts["7"] == "7"                          # noch keine Werte


async def test_unknown_id_options_hides_ids_silent_longer_than_threshold():
    """Entprellung: nur IDs, die innerhalb der Offline-Schwelle zuletzt sendeten,
    erscheinen – länger stille (durchziehende Fremd-/Alt-Signale) fallen heraus."""
    coord = JeeLinkCoordinator(_make_hass(), _make_entry())
    now = time.time()
    fresh = now - 60                                              # vor 1 min -> drin
    stale = now - (DEFAULT_OFFLINE_THRESHOLD_MINUTES * 60 + 60)   # über Schwelle -> raus
    coord.unknown_ids = {
        7: _rec(stale, last_seen=fresh),     # zuerst alt, aber gerade noch gehört -> drin
        18: _rec(stale, last_seen=stale),    # lange still -> raus
        40: _rec(fresh, last_seen=fresh),    # frisch -> drin
    }
    opts = coord.unknown_id_options()

    assert list(opts.keys()) == ["7", "40"]          # 18 ist ausgeblendet
    assert "18" not in opts


async def test_unknown_id_options_window_follows_configured_threshold():
    """Das Entprell-Fenster folgt der je Eintrag konfigurierten Offline-Schwelle."""
    entry = _make_entry()
    entry.options = {**entry.options, CONF_OFFLINE_THRESHOLD: 10}
    coord = JeeLinkCoordinator(_make_hass(), entry)
    now = time.time()
    coord.unknown_ids = {
        5: _rec(now, last_seen=now - (5 * 60)),     # 5 min < 10 min -> drin
        9: _rec(now, last_seen=now - (15 * 60)),    # 15 min > 10 min -> raus
    }

    assert list(coord.unknown_id_options().keys()) == ["5"]


async def test_register_and_unregister_listener_no_crash():
    """v2-Bug: unregister_listener rief list.discard() auf -> AttributeError."""
    coord = JeeLinkCoordinator(_make_hass(), _make_entry())

    calls = []
    cb = lambda: calls.append(1)

    coord.register_listener("bad", cb)
    assert coord._listeners["bad"] == [cb]

    coord.unregister_listener("bad", cb)         # darf NICHT werfen
    assert coord._listeners["bad"] == []

    # Doppeltes/unbekanntes Unregister ist ebenfalls harmlos
    coord.unregister_listener("bad", cb)
    coord.unregister_listener("unbekannt", cb)


async def test_listener_fires_on_measurement():
    fired = []
    with _env():
        coord = JeeLinkCoordinator(_make_hass(), _make_entry())
        await coord.async_start()
        coord.register_listener("bad", lambda: fired.append(1))
        await coord._on_measurement(parse_line("OK 9 56 1 4 156 37"))
    assert fired == [1]


async def test_has_recent_data_uses_offline_threshold():
    coord = JeeLinkCoordinator(_make_hass(), _make_entry())
    coord.sensors["bad"] = SensorState(56, "Badezimmer")

    assert coord.has_recent_data("bad") is False     # nie gesehen

    coord.sensors["bad"].last_seen = time.time()
    assert coord.has_recent_data("bad") is True      # gerade gesehen

    coord.sensors["bad"].last_seen = time.time() - (DEFAULT_OFFLINE_THRESHOLD_MINUTES * 60 + 10)
    assert coord.has_recent_data("bad") is False     # älter als Schwelle


async def test_is_available_needs_connection_and_recent_data():
    """Entity-Verfügbarkeit = Stick verbunden UND Sensor sendet noch."""
    coord = JeeLinkCoordinator(_make_hass(), _make_entry())
    coord.sensors["bad"] = SensorState(56, "Badezimmer")
    coord.sensors["bad"].last_seen = time.time()

    coord.connected = False
    assert coord.is_available("bad") is False        # Stick weg -> sofort aus
    coord.connected = True
    assert coord.is_available("bad") is True
    coord.sensors["bad"].last_seen = 0.0
    assert coord.is_available("bad") is False        # verbunden, aber nie gesehen


async def test_async_start_marks_connected_and_wires_connection_callback():
    with _env() as MockReader:
        coord = JeeLinkCoordinator(_make_hass(), _make_entry())
        assert coord.connected is False
        await coord.async_start()

    assert coord.connected is True
    kwargs = MockReader.call_args.kwargs
    assert kwargs["on_connection_change"] == coord._on_connection_change


async def test_connection_loss_makes_all_entities_unavailable_at_once():
    """Stick getrennt -> alle Listener feuern, Verfügbarkeit sofort aus;
    wieder verbunden -> erneut alle Listener, Verfügbarkeit zurück."""
    with _env():
        coord = JeeLinkCoordinator(_make_hass(), _make_entry())
        await coord.async_start()
    coord.sensors["bad"].last_seen = time.time()
    fired = []
    coord.register_listener("bad", lambda: fired.append(coord.is_available("bad")))

    coord._on_connection_change(False)
    assert fired == [False]
    assert coord.has_recent_data("bad") is True      # Daten selbst noch frisch

    coord._on_connection_change(True)
    assert fired == [False, True]


async def test_offline_threshold_defaults_to_30():
    coord = JeeLinkCoordinator(_make_hass(), _make_entry())
    assert DEFAULT_OFFLINE_THRESHOLD_MINUTES == 30
    assert coord.offline_threshold_minutes == 30


async def test_offline_threshold_is_configurable_via_options():
    """entry.options[CONF_OFFLINE_THRESHOLD] überschreibt den Default."""
    entry = _make_entry()
    entry.options = {**entry.options, CONF_OFFLINE_THRESHOLD: 10}
    coord = JeeLinkCoordinator(_make_hass(), entry)
    assert coord.offline_threshold_minutes == 10

    coord.sensors["bad"] = SensorState(56, "Badezimmer")
    coord.sensors["bad"].last_seen = time.time() - (5 * 60)        # 5 min < 10 min
    assert coord.has_recent_data("bad") is True
    coord.sensors["bad"].last_seen = time.time() - (10 * 60 + 5)   # älter als 10 min
    assert coord.has_recent_data("bad") is False


async def test_async_stop_cancels_timer_and_flushes_store():
    with _env():
        coord = JeeLinkCoordinator(_make_hass(), _make_entry())
        await coord.async_start()
        unsub = coord._unsub_interval
        reader = coord._reader
        await coord.async_stop()

    unsub.assert_called_once()                 # Timer abgemeldet (kein Leak/Stacking)
    assert coord._unsub_interval is None
    reader.async_stop.assert_awaited_once()
    assert coord._store.saved, "async_stop sollte den State final flushen (async_save)"


@contextlib.contextmanager
def _no_issues():
    """Repairs-Aufrufe der Offline-Prüfung neutralisieren (hier nicht im Fokus)."""
    from custom_components.jeelink_lacrosse import repairs

    with patch.object(repairs, "async_create_id_replacement_issue", new=AsyncMock()), \
         patch.object(repairs, "async_delete_id_replacement_issue"), \
         patch.object(repairs, "async_create_new_sensor_issue", new=AsyncMock()), \
         patch.object(repairs, "async_delete_new_sensor_issue"):
        yield


async def test_offline_and_back_online_are_logged_once(caplog):
    """log-when-unavailable: "offline" und "wieder online" je genau EINMAL,
    auch über mehrere Prüfläufe bzw. Messungen hinweg."""
    caplog.set_level(logging.INFO, logger=COORD)
    with _env():
        coord = JeeLinkCoordinator(_make_hass(), _make_entry())
        await coord.async_start()
    fired = []
    coord.register_listener("bad", lambda: fired.append(1))

    await coord._on_measurement(parse_line("OK 9 56 1 4 156 37"))
    coord.sensors["bad"].last_seen = time.time() - (
        DEFAULT_OFFLINE_THRESHOLD_MINUTES * 60 + 10
    )
    with _no_issues():
        await coord._async_check_offline_sensors()
        await coord._async_check_offline_sensors()   # zweiter Lauf: kein neues Log

    assert coord.sensors["bad"].available is False
    assert len(fired) == 2                           # Messung + Offline-Wechsel

    await coord._on_measurement(parse_line("OK 9 56 1 4 156 37"))
    await coord._on_measurement(parse_line("OK 9 56 1 4 156 37"))

    messages = [r.getMessage() for r in caplog.records]
    assert sum("ist offline" in m for m in messages) == 1
    assert sum("wieder online" in m for m in messages) == 1


async def test_first_reading_after_start_is_not_logged_as_back_online(caplog):
    """Ohne vorheriges "offline"-Log gibt es auch kein "wieder online"."""
    caplog.set_level(logging.INFO, logger=COORD)
    with _env():
        coord = JeeLinkCoordinator(_make_hass(), _make_entry())
        await coord.async_start()
    await coord._on_measurement(parse_line("OK 9 56 1 4 156 37"))

    assert not any("wieder online" in r.getMessage() for r in caplog.records)


async def test_repeated_unknown_id_updates_its_record():
    """Zweiter Empfang derselben unbekannten ID: Zähler/Zeit/Werte aktualisieren."""
    coord = JeeLinkCoordinator(_make_hass(), _make_entry())
    await coord._on_measurement(parse_line("OK 9 23 1 4 156 37"))
    first_seen = coord.unknown_ids[23]["first_seen"]
    await coord._on_measurement(parse_line("OK 9 23 1 4 200 55"))

    rec = coord.unknown_ids[23]
    assert rec["count"] == 2
    assert rec["first_seen"] == first_seen
    assert rec["temperature"] == parse_line("OK 9 23 1 4 200 55").temperature
    assert rec["humidity"] == 55


async def test_reassign_id_updates_options_and_forgets_unknown_id():
    with _env():
        hass = _make_hass()
        entry = _make_entry()
        original_options = copy.deepcopy(entry.options)
        coord = JeeLinkCoordinator(hass, entry)
        await coord.async_start()
    coord.sensors["bad"].last_seen = time.time()
    coord.unknown_ids = {77: {"first_seen": 1.0, "last_seen": 2.0, "count": 5,
                              "temperature": 20.0, "humidity": 40}}

    await coord.reassign_id("bad", 77)

    state = coord.sensors["bad"]
    assert (state.lacrosse_id, state.last_seen, state.available) == (77, 0.0, False)
    assert 77 not in coord.unknown_ids
    assert coord._store.saved                         # State sofort persistiert
    hass.config_entries.async_update_entry.assert_called_once()
    new_options = hass.config_entries.async_update_entry.call_args.kwargs["options"]
    assert new_options[CONF_SENSORS]["bad"][CONF_LACROSSE_ID] == 77
    assert entry.options == original_options          # Original nicht mutiert


async def test_add_sensor_writes_options_and_forgets_unknown_id():
    with _env():
        hass = _make_hass()
        coord = JeeLinkCoordinator(hass, _make_entry())
        await coord.async_start()
    coord.unknown_ids = {77: {"first_seen": 1.0, "last_seen": 2.0, "count": 5,
                              "temperature": 20.0, "humidity": 40}}

    await coord.add_sensor(77, "Keller")

    assert 77 not in coord.unknown_ids
    new_options = hass.config_entries.async_update_entry.call_args.kwargs["options"]
    assert new_options[CONF_SENSORS]["keller"] == {
        CONF_LACROSSE_ID: 77, "friendly_name": "Keller",
    }


async def test_add_sensor_rejects_used_id_without_side_effects():
    """Belegte ID -> SensorConfigError, BEVOR State oder Optionen geändert werden."""
    from custom_components.jeelink_lacrosse import _sensor_config as sc

    with _env():
        hass = _make_hass()
        coord = JeeLinkCoordinator(hass, _make_entry())
        await coord.async_start()
    saved_before = len(coord._store.saved)

    try:
        await coord.add_sensor(56, "Doppelt")            # 56 gehört "bad"
    except sc.SensorConfigError as err:
        assert err.error_key == "id_in_use"
    else:
        raise AssertionError("SensorConfigError erwartet")

    hass.config_entries.async_update_entry.assert_not_called()
    assert len(coord._store.saved) == saved_before


def test_get_loaded_coordinator_without_entry_id():
    from custom_components.jeelink_lacrosse.coordinator import (
        async_get_loaded_coordinator,
    )

    assert async_get_loaded_coordinator(MagicMock(), None) is None
