"""Config Flow für die JeeLink-LaCrosse-Integration (Phase 4).

Geführtes Setup: seriellen Port wählen (Dropdown erkannter Ports oder manuelle
Pfadeingabe), Baudrate festlegen, Verbindung testen und Eintrag anlegen.
Verbindungsdaten landen in entry.data; die Sensor-Zuordnung kommt später über
den Options Flow (Phase 7) in entry.options.
"""
from __future__ import annotations

import logging
from typing import Any

try:
    # Neuere HA-Versionen nutzen probatio (API-kompatibler voluptuous-Nachfolger)
    # und typisieren data_schema darauf; ältere bringen nur voluptuous mit.
    import probatio as vol
except ImportError:  # pragma: no cover - nur ältere HA-Versionen
    import voluptuous as vol  # type: ignore[no-redef]

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers import selector

from .const import DOMAIN, CONF_DEVICE, CONF_BAUD, DEFAULT_BAUD
from .options_flow import JeeLinkOptionsFlow
from .serial_reader import JeeLinkSerialReader, list_serial_ports

_LOGGER = logging.getLogger(__name__)

# Sentinel im Port-Dropdown für „Pfad manuell eingeben". Das Label kommt aus
# strings.json (selector.device.options.manual), damit es übersetzbar ist.
MANUAL_PATH = "manual"


class JeeLinkConfigFlow(ConfigFlow, domain=DOMAIN):
    """Setup-Wizard für einen JeeLink-Stick."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Options Flow (Sensoren verwalten) bereitstellen."""
        return JeeLinkOptionsFlow()

    def __init__(self) -> None:
        self._baud: int = DEFAULT_BAUD

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Erster Schritt: Port-Auswahl (Dropdown) + Baudrate."""
        if user_input is not None:
            device = user_input[CONF_DEVICE]
            self._baud = user_input[CONF_BAUD]
            if device == MANUAL_PATH:
                return await self.async_step_manual()
            return await self._async_validate_and_create(device, self._baud)

        # Verfügbare Ports im Executor ermitteln (blockierende I/O)
        ports = await self.hass.async_add_executor_job(list_serial_ports)
        options = [
            selector.SelectOptionDict(value=path, label=label)
            for path, label in ports.items()
        ]
        # Das Frontend ersetzt das Label über translation_key durch den Text aus
        # strings.json; MANUAL_PATH bleibt nur als Fallback stehen.
        options.append(selector.SelectOptionDict(value=MANUAL_PATH, label=MANUAL_PATH))

        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICE): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                        translation_key="device",
                    )
                ),
                vol.Required(CONF_BAUD, default=DEFAULT_BAUD): cv.positive_int,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manuelle Pfadeingabe (empfohlen: /dev/serial/by-id/...)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            return await self._async_validate_and_create(
                user_input[CONF_DEVICE], user_input[CONF_BAUD]
            )

        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICE): cv.string,
                vol.Required(CONF_BAUD, default=self._baud): cv.positive_int,
            }
        )
        return self.async_show_form(
            step_id="manual", data_schema=schema, errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Verbindungsdaten (Port/Baud) eines bestehenden Eintrags ändern.

        Wird über „Neu konfigurieren" im 3-Punkte-Menü der Integration aufgerufen
        (z. B. wenn sich /dev/ttyUSBx nach dem Umstecken geändert hat). Aktualisiert
        entry.data und lädt den Eintrag neu – Sensoren/Optionen und der Verlauf
        bleiben erhalten. Die unique_id (ursprünglicher Pfad) wird bewusst NICHT
        geändert: Sie dient nur der Duplikat-Erkennung beim Neu-Anlegen und hat
        keinen Einfluss auf die Verbindung (der Coordinator liest entry.data).
        """
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            device = user_input[CONF_DEVICE]
            baud = user_input[CONF_BAUD]
            if not await JeeLinkSerialReader.test_connection(device, baud):
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    title=f"JeeLink ({device})",
                    data={**entry.data, CONF_DEVICE: device, CONF_BAUD: baud},
                )

        ports = await self.hass.async_add_executor_job(list_serial_ports)
        current_device = (
            user_input[CONF_DEVICE] if user_input else entry.data[CONF_DEVICE]
        )
        current_baud = (
            user_input[CONF_BAUD]
            if user_input
            else entry.data.get(CONF_BAUD, DEFAULT_BAUD)
        )

        # Erkannte Ports zur Auswahl; custom_value lässt zusätzlich einen freien
        # Pfad zu (empfohlen: /dev/serial/by-id/…). Aktuellen Pfad mit aufnehmen,
        # falls der Stick gerade nicht (unter diesem Namen) erkannt wird.
        options = [
            selector.SelectOptionDict(value=path, label=label)
            for path, label in ports.items()
        ]
        if current_device not in ports:
            options.append(
                selector.SelectOptionDict(value=current_device, label=current_device)
            )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_DEVICE, default=current_device
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options,
                        custom_value=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(CONF_BAUD, default=current_baud): cv.positive_int,
            }
        )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=schema,
            errors=errors,
            description_placeholders={"current": entry.data[CONF_DEVICE]},
        )

    async def _async_validate_and_create(
        self, device: str, baud: int
    ) -> ConfigFlowResult:
        """Doppelte verhindern, Verbindung testen, Eintrag anlegen."""
        await self.async_set_unique_id(device)
        self._abort_if_unique_id_configured()

        if not await JeeLinkSerialReader.test_connection(device, baud):
            # Bei Fehler in den manuellen Schritt mit vorbelegtem Pfad zurück,
            # damit der Nutzer Pfad/Baud korrigieren kann.
            schema = vol.Schema(
                {
                    vol.Required(CONF_DEVICE, default=device): cv.string,
                    vol.Required(CONF_BAUD, default=baud): cv.positive_int,
                }
            )
            return self.async_show_form(
                step_id="manual",
                data_schema=schema,
                errors={"base": "cannot_connect"},
            )

        return self.async_create_entry(
            title=f"JeeLink ({device})",
            data={CONF_DEVICE: device, CONF_BAUD: baud},
        )
