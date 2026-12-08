"""Setup-/Unload-Tests mit echtem Home-Assistant-Core.

Geprüft werden die Quality-Scale-Regeln rund ums Setup:
- runtime-data: der Coordinator liegt in ``entry.runtime_data``,
- test-before-setup: ein nicht zu öffnender Port -> ConfigEntryNotReady
  (Eintrag im Zustand SETUP_RETRY), statt "erfolgreich" ohne Verbindung,
- config-entry-unloading: Entladen stoppt Reader/Timer,
- Reload bei Options-Änderung.

Der Serial-Reader wird auf Coordinator-Modulebene gepatcht; Store und Timer
sind die echten HA-Implementierungen.
"""
import pytest

ce = pytest.importorskip("homeassistant.config_entries")
if not hasattr(ce, "ConfigEntryState") or not hasattr(ce, "ConfigFlow"):
    pytest.skip(
        "Echter Home-Assistant-Core nötig (hier nur Import-Stubs vorhanden).",
        allow_module_level=True,
    )

from unittest.mock import AsyncMock, patch  # noqa: E402

import serial  # noqa: E402

from homeassistant.config_entries import ConfigEntryState  # noqa: E402

from custom_components.jeelink_lacrosse.const import (  # noqa: E402
    CONF_BAUD, CONF_DEVICE, CONF_LACROSSE_ID, CONF_SENSORS, DOMAIN,
)
from custom_components.jeelink_lacrosse.coordinator import (  # noqa: E402
    JeeLinkCoordinator,
)

_READER = "custom_components.jeelink_lacrosse.coordinator.JeeLinkSerialReader"


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """custom_components/ für den Loader freischalten."""
    yield


@pytest.fixture
def mock_reader():
    with patch(_READER) as reader_cls:
        reader_cls.return_value.async_start = AsyncMock()
        reader_cls.return_value.async_stop = AsyncMock()
        yield reader_cls


def _entry(hass):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="/dev/ttyUSB0",
        data={CONF_DEVICE: "/dev/ttyUSB0", CONF_BAUD: 57600},
        options={
            CONF_SENSORS: {
                "bad": {CONF_LACROSSE_ID: 56, "friendly_name": "Badezimmer"},
            }
        },
    )
    entry.add_to_hass(hass)
    return entry


async def test_setup_and_unload(hass, mock_reader):
    entry = _entry(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert isinstance(entry.runtime_data, JeeLinkCoordinator)
    mock_reader.return_value.async_start.assert_awaited_once()
    # Temperatur, Feuchte, Batterie schwach, Neue Batterie
    assert len(hass.states.async_entity_ids()) == 4

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    mock_reader.return_value.async_stop.assert_awaited_once()


@pytest.mark.parametrize(
    "error",
    [
        OSError("no such device"),
        serial.SerialException("could not open port"),
        TimeoutError(),
    ],
)
async def test_setup_retries_when_port_cannot_be_opened(hass, mock_reader, error):
    mock_reader.return_value.async_start.side_effect = error
    entry = _entry(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY
    # Übersetzbare Meldung (exception-translations) mit dem Gerätepfad
    assert entry.error_reason_translation_domain == DOMAIN
    assert entry.error_reason_translation_key == "cannot_connect"
    assert entry.error_reason_translation_placeholders["device"] == "/dev/ttyUSB0"
    assert not hass.states.async_entity_ids()

    # Geplanten Setup-Retry abräumen (kein hängender Timer nach dem Test)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_options_change_reloads_entry(hass, mock_reader):
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    first = entry.runtime_data

    new_options = {
        CONF_SENSORS: {
            **entry.options[CONF_SENSORS],
            "kueche": {CONF_LACROSSE_ID: 23, "friendly_name": "Küche"},
        }
    }
    hass.config_entries.async_update_entry(entry, options=new_options)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not first          # frischer Coordinator
    assert set(entry.runtime_data.sensors) == {"bad", "kueche"}
    assert len(hass.states.async_entity_ids()) == 8

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_remove_entry_deletes_store(hass, hass_storage, mock_reader):
    """Löschen des Eintrags entfernt auch den gespeicherten Laufzeit-State."""
    entry = _entry(hass)
    key = f"{DOMAIN}.{entry.entry_id}"
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Entladen persistiert den State (Coordinator.async_stop)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert key in hass_storage

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage
