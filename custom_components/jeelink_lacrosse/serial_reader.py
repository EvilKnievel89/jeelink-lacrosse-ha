"""
Asynchroner JeeLink Serial-Reader.
Nutzt pyserial-asyncio-fast, kein Threading.
"""
from __future__ import annotations
import asyncio
import logging
from collections.abc import Callable
from typing import Any

import serial                          # pyserial – für SerialException
import serial_asyncio_fast as serial_asyncio

from .protocol import LaCrosseMeasurement, parse_line

_LOGGER = logging.getLogger(__name__)

RECONNECT_DELAY = 30  # Sekunden vor erneutem Verbindungsversuch
OPEN_TIMEOUT = 5.0   # Sekunden für das Öffnen des Ports


class JeeLinkSerialReader:
    """
    Öffnet den JeeLink-Port, liest Zeilen, parsed sie und ruft
    den `on_measurement`-Callback auf. Reconnectet bei Disconnect.

    Verbindungswechsel (getrennt / wieder verbunden) meldet der optionale
    `on_connection_change`-Callback; geloggt wird jeder Wechsel genau einmal.
    """

    def __init__(
        self,
        device: str,
        baud: int,
        on_measurement: Callable[[LaCrosseMeasurement], Any],
        on_connection_change: Callable[[bool], None] | None = None,
    ) -> None:
        self._device = device
        self._baud = baud
        self._on_measurement = on_measurement
        self._on_connection_change = on_connection_change
        self._connected = False
        self._running = False
        self._task: asyncio.Task[None] | None = None
        self._connection: (
            tuple[asyncio.StreamReader, asyncio.StreamWriter] | None
        ) = None

    async def async_start(self) -> None:
        """Port öffnen und den Lese-Loop als Hintergrund-Task starten.

        Der erste Verbindungsaufbau passiert hier (nicht erst im Loop), damit
        das Setup einen fehlenden/belegten Port sofort bemerkt: die Exception
        (``OSError``, ``serial.SerialException``, ``TimeoutError``) geht an den
        Aufrufer, der daraus ``ConfigEntryNotReady`` macht. Erst spätere
        Verbindungsabbrüche behandelt der Loop selbst per Reconnect.
        """
        self._connection = await self._async_open()
        self._connected = True
        _LOGGER.info("JeeLink auf %s verbunden – empfange Daten", self._device)
        self._running = True
        self._task = asyncio.create_task(
            self._read_loop(), name="jeelink_read_loop"
        )

    async def async_stop(self) -> None:
        """Beendet den Lese-Loop sauber."""
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        # Wurde die Task gecancelt, bevor sie überhaupt lief, hält niemand
        # sonst die beim Start geöffnete Verbindung -> hier schließen.
        if self._connection is not None:
            _, writer = self._connection
            self._connection = None
            writer.close()
        _LOGGER.debug("JeeLink Serial-Reader gestoppt")

    async def _async_open(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Serial-Port öffnen (mit Timeout, damit ein hängender Port nicht blockiert)."""
        _LOGGER.debug(
            "Verbinde mit JeeLink auf %s (Baud: %d)", self._device, self._baud
        )
        return await asyncio.wait_for(
            serial_asyncio.open_serial_connection(
                url=self._device, baudrate=self._baud
            ),
            timeout=OPEN_TIMEOUT,
        )

    def _set_connected(self, connected: bool, reason: object = None) -> None:
        """Verbindungsstatus setzen; nur ein WECHSEL wird geloggt und gemeldet.

        So erscheint ein Verbindungsverlust genau einmal im Log (nicht bei
        jedem Reconnect-Versuch) und die Rückkehr ebenfalls genau einmal.
        """
        if connected == self._connected:
            return
        self._connected = connected
        if connected:
            _LOGGER.info("JeeLink auf %s wieder verbunden", self._device)
        else:
            _LOGGER.info(
                "JeeLink auf %s nicht erreichbar (%s). Neuer Versuch alle %d s",
                self._device, reason, RECONNECT_DELAY,
            )
        if self._on_connection_change is not None:
            self._on_connection_change(connected)

    async def _read_loop(self) -> None:
        """Äußerer Loop: (neu) verbinden, lesen, bei Fehler reconnecten."""
        while self._running:
            try:
                if self._connection is None:
                    self._connection = await self._async_open()
                    self._set_connected(True)
                await self._read_lines()
            except asyncio.CancelledError:
                break
            except Exception as exc:  # noqa: BLE001 - bewusst breit für Reconnect
                if self._running:
                    self._set_connected(False, exc)
                    _LOGGER.debug(
                        "JeeLink-Verbindung fehlgeschlagen (%s), neuer Versuch in %d s",
                        exc, RECONNECT_DELAY,
                    )
                    await asyncio.sleep(RECONNECT_DELAY)

    async def _read_lines(self) -> None:
        """Liest Zeilen der offenen Verbindung bis zur Exception und schließt sie."""
        assert self._connection is not None
        reader, writer = self._connection

        try:
            while self._running:
                try:
                    raw_line = await reader.readline()
                except ValueError:
                    # readline() wirft ValueError, wenn in 64 KiB kein '\n' kommt
                    # (Müll/Partial). Überspringen, NICHT als Disconnect behandeln.
                    _LOGGER.debug("Überlange/ungültige Zeile verworfen")
                    continue

                if not raw_line:
                    raise ConnectionResetError("JeeLink hat Verbindung getrennt")

                line = raw_line.decode("ascii", errors="ignore")
                measurement = parse_line(line)
                if measurement is None:
                    continue

                _LOGGER.debug(
                    "Sensor %d: %.1f°C %s%% new_batt=%s low_batt=%s status=%d",
                    measurement.sensor_id,
                    measurement.temperature,
                    measurement.humidity if measurement.humidity is not None else "n/a",
                    measurement.new_battery,
                    measurement.low_battery,
                    measurement.raw_status,
                )
                result = self._on_measurement(measurement)
                if asyncio.iscoroutine(result):
                    await result
        finally:
            # Transport in jedem Fall schließen (Reconnect, Cancel, Fehler)
            self._connection = None
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:  # noqa: BLE001 - close() kann beim Disconnect selbst werfen
                pass

    @staticmethod
    async def test_connection(device: str, baud: int) -> bool:
        """
        Schneller Verbindungstest für den Config Flow.
        Öffnet den Port und wartet kurz auf irgendeinen Input.
        """
        writer = None
        try:
            reader, writer = await asyncio.wait_for(
                serial_asyncio.open_serial_connection(url=device, baudrate=baud),
                timeout=OPEN_TIMEOUT,
            )
            await asyncio.wait_for(reader.readline(), timeout=3.0)
            return True
        except (OSError, asyncio.TimeoutError, serial.SerialException) as exc:
            _LOGGER.debug("Verbindungstest fehlgeschlagen: %s", exc)
            return False
        finally:
            if writer is not None:
                writer.close()


def list_serial_ports() -> dict[str, str]:
    """
    Liefert {device_path: label} der aktuell verfügbaren seriellen Ports.

    Reiner Helfer für den Config Flow – kein HA-, kein asyncio-Bezug. Da
    serial.tools.list_ports synchron/blockierend ist, im Config Flow per
    hass.async_add_executor_job(...) aufrufen.
    """
    from serial.tools import list_ports

    result: dict[str, str] = {}
    for port in list_ports.comports():
        label = port.device
        if port.description and port.description not in ("n/a", ""):
            label = f"{port.device} - {port.description}"
        result[port.device] = label
    return result
