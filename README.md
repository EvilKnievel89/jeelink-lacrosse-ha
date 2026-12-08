# JeeLink LaCrosse – Home Assistant Integration

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

Home-Assistant-Integration zum Empfang von **LaCrosse-IT+-Funksensoren** (Temperatur/Luftfeuchte, 868 MHz) über einen **JeeLink-USB-Stick** mit der [`LaCrosseITPlusReader`](https://github.com/rjedwards/LaCrosseITPlusReader)-Firmware.

Die Integration arbeitet rein **lokal** (kein Cloud-Zugriff) und **push-basiert**: Messwerte werden verarbeitet, sobald der Stick sie empfängt.

## Funktionen

- 🌡️ Temperatur- und Luftfeuchte-Sensoren je LaCrosse-Sensor
- 🔋 Binärsensor **„Batterie schwach"** (echte Schwachbatterie-Warnung aus dem HUM-Bit)
- 🛠️ Diagnose-Binärsensor **„Neue Batterie"** (kurz nach Batteriewechsel gesetzt, standardmäßig deaktiviert)
- 📴 **Offline-Erkennung**: Sensoren werden `unavailable`, wenn länger keine Daten kommen (Schwelle einstellbar); ist der Stick getrennt, werden alle Entities sofort `unavailable`
- 🔁 **Repairs-Dialog zur ID-Neuzuweisung**: LaCrosse-IT+-Sensoren würfeln ihre Sende-ID bei jedem Batteriewechsel neu – die Integration erkennt das und bietet an, die neue ID dem bestehenden Sensor zuzuweisen (Historie und Entities bleiben erhalten)
- 🆕 **Neue Sensoren erkennen**: Empfangene, noch nicht zugeordnete Sensoren werden unter Reparaturen zum Hinzufügen angeboten
- ⚙️ Geführtes Setup (Config Flow) und Sensor-Verwaltung (Options Flow), komplett über die UI
- 🩺 **Diagnose-Download** mit Verbindungsstatus, letzten Messwerten und empfangenen unbekannten IDs

## Unterstützte Geräte

**Empfänger:** ein **JeeLink-USB-Stick** (868 MHz) oder ein kompatibler Selbstbau-Empfänger (z. B. JeeNode oder Arduino mit RFM12B-/RFM69-Funkmodul) mit der **`LaCrosseITPlusReader`**-Firmware. Entscheidend ist, dass der Empfänger über die serielle Schnittstelle Zeilen im Format `OK 9 <ID> …` ausgibt.

**Sensoren:** LaCrosse-IT+-Funksensoren (868 MHz), die die Firmware als `OK 9` meldet, zum Beispiel:

| Sensor | Messwerte |
|---|---|
| TX29-IT, TX35-IT, Technoline 30.3143.IT | Temperatur |
| TX29DTH-IT, TX35DTH-IT, Technoline 30.3144.IT | Temperatur und Luftfeuchte |

TX35-Sensoren senden mit einer anderen Datenrate (9,579 kbit/s) als TX29-Sensoren (17,241 kbit/s). Sie kommen nur an, wenn die Firmware auf diese Datenrate oder auf wechselnden Empfang eingestellt ist. Die Integration schickt keine Befehle an den Stick, die Einstellung muss also in der Firmware passen.

Nicht unterstützt werden Wetterstationen (`OK WS …`: Wind, Regen, Luftdruck) und andere Funkprotokolle, die die Firmware ebenfalls ausgeben kann. Solche Zeilen werden ignoriert.

## Anwendungsfälle

- **Raumklima je Zimmer:** Temperatur und Luftfeuchte in Dashboards, Verlauf und Statistiken, auch mit vorhandenen, günstigen Funkthermometern.
- **Schimmelvorsorge und Lüften:** bei hoher Luftfeuchte in Bad, Keller oder Schlafzimmer eine Lüftungserinnerung schicken.
- **Frostwächter:** Garage, Gartenhaus, Gewächshaus oder Wasserleitungen überwachen und bei Frostgefahr warnen.
- **Kühl- und Gefriergeräte:** einen Sensor in Kühlschrank oder Truhe legen und bei Temperaturanstieg alarmieren.
- **Außentemperatur für Automationen:** Heizung, Rollläden oder Bewässerung abhängig von der Außentemperatur steuern.
- **Batteriewartung:** rechtzeitig erfahren, welcher Sensor eine neue Batterie braucht.

## Voraussetzungen

- **Home Assistant 2026.10 oder neuer** (ältere Versionen: v0.2.7 der Integration)
- Ein **JeeLink** (oder kompatibler RFM-Transceiver) mit aufgespielter **`LaCrosseITPlusReader`**-Firmware, die Zeilen im Format `OK 9 <ID> …` ausgibt
- Der Stick muss als serielles Gerät verfügbar sein (z. B. `/dev/ttyUSB0` bzw. stabil unter `/dev/serial/by-id/…`)

> **Hinweis für virtualisierte Installationen (Proxmox/ESXi/KVM):** Der USB-Stick muss an die HAOS-/HA-VM **durchgereicht** sein, sonst taucht kein serielles Gerät auf. Siehe [Fehlerbehebung](#fehlerbehebung).

## Installation

### Über HACS (empfohlen)

1. HACS → **Integrationen** → Drei-Punkte-Menü → **Benutzerdefinierte Repositories**.
2. Repository `https://github.com/EvilKnievel89/jeelink-lacrosse-ha` als Kategorie **Integration** hinzufügen.
3. „JeeLink LaCrosse" installieren und Home Assistant neu starten.

### Manuell

1. Den Ordner `custom_components/jeelink_lacrosse/` in das HA-Konfigurationsverzeichnis nach `config/custom_components/jeelink_lacrosse/` kopieren.
2. Home Assistant neu starten.

## Einrichtung

1. **Einstellungen → Geräte & Dienste → Integration hinzufügen** und nach **„JeeLink LaCrosse"** suchen.
2. Den seriellen Port wählen. Empfohlen wird **„Pfad manuell eingeben"** mit dem stabilen `by-id`-Pfad, z. B.:
   ```
   /dev/serial/by-id/usb-FTDI_FT232R_USB_UART_XXXXXXXX-if00-port0
   ```
3. **Baudrate** (Standard `57600`) bestätigen → die Verbindung wird getestet und der Eintrag angelegt.

Zunächst entstehen noch keine Entities – zuerst werden Sensoren hinzugefügt.

Port oder Baudrate lassen sich später ändern, ohne die Integration neu einzurichten: im Drei-Punkte-Menü des Eintrags **Neu konfigurieren** wählen. Sensoren, Entities und Verlauf bleiben dabei erhalten.

Jeder Stick lässt sich nur einmal einrichten. Das gilt auch, wenn er unter einem anderen Pfad angegeben wird, z. B. `/dev/ttyUSB0` statt des `by-id`-Pfads: Zwei Einträge auf demselben Port würden sich die empfangenen Daten teilen.

## Entfernen

1. **Einstellungen → Geräte & Dienste → JeeLink LaCrosse** öffnen.
2. Beim Eintrag des Sticks im Drei-Punkte-Menü **Löschen** wählen. Damit werden alle Geräte und Entities dieses Sticks sowie der gespeicherte Laufzeitzustand (zuletzt gesehen, unbekannte IDs) entfernt. Der Verlauf in der Datenbank bleibt bis zur regulären Bereinigung (Recorder `purge_keep_days`) erhalten.
3. Soll die Integration ganz verschwinden:
   - **HACS:** HACS → **JeeLink LaCrosse** → Drei-Punkte-Menü → **Entfernen**, danach Home Assistant neu starten.
   - **Manuell:** den Ordner `config/custom_components/jeelink_lacrosse/` löschen und Home Assistant neu starten.

Einzelne Sensoren entfernt man stattdessen über **Konfigurieren → Sensor entfernen** (siehe unten) oder auf der Geräteseite des Sensors über das Drei-Punkte-Menü → **Löschen**. In beiden Fällen verschwinden Gerät und Entities des Sensors.

## Sensoren verwalten (Options Flow)

Bei der Integration auf **„Konfigurieren"**:

- **Sensor hinzufügen** – LaCrosse-ID und Anzeigename angeben. Zuletzt empfangene, noch nicht zugeordnete IDs werden als Hilfestellung angezeigt.
- **Sensor bearbeiten** – Name und/oder ID ändern.
- **Sensor entfernen**.
- **Einstellungen** – **Offline-Schwelle (Minuten)**: Wie lange ein Sensor schweigen darf, bevor seine Entities `unavailable` werden. Standard `30`, erlaubt `1`–`1440`. LaCrosse-IT+-Sensoren senden etwa alle 4 Sekunden; ein zu kleiner Wert lässt Sensoren bei kurzen Funkstörungen flackern. Die Schwelle bestimmt außerdem, ab wann ein Sensor als „offline“ für die Batteriewechsel-Erkennung gilt und welche unbekannten IDs beim Hinzufügen als „kürzlich empfangen“ angeboten werden.

Jede Änderung im Options-Dialog lädt die Integration kurz neu.

Je konfiguriertem Sensor entstehen vier Entities:

| Entity | Typ | Bedeutung |
|---|---|---|
| Temperatur | `sensor` | °C, `device_class: temperature` |
| Luftfeuchtigkeit | `sensor` | %, `device_class: humidity` (bleibt „Unbekannt“ bei Sensoren ohne Feuchtefühler) |
| Batterie | `binary_sensor` | `device_class: battery` – *an* = schwach |
| Neue Batterie | `binary_sensor` | Diagnose – kurz nach Batteriewechsel *an*; **standardmäßig deaktiviert**, bei Bedarf in den Entity-Einstellungen aktivieren |

## Datenaktualisierung & Verfügbarkeit

- **Push statt Abfrage:** Die Firmware gibt jedes empfangene Funkpaket sofort als Zeile aus. Die Integration liest die serielle Schnittstelle dauerhaft mit und aktualisiert die Entities des Sensors direkt beim Empfang. Ein Abfrageintervall gibt es nicht.
- **Sendetakt:** LaCrosse-IT+-Sensoren senden etwa alle 4 Sekunden. So oft können sich die Werte ändern. Home Assistant schreibt einen neuen Verlaufseintrag nur, wenn sich der Wert tatsächlich ändert.
- **Hintergrundprüfung alle 5 Minuten:** Offline-Erkennung, Reparatur-Hinweise (Batteriewechsel, neue Sensoren) und das Speichern des Laufzeitzustands (zuletzt gesehen, unbekannte IDs) laufen in diesem Takt.
- **Sensor still:** Kommen von einem Sensor länger als die Offline-Schwelle keine Daten, werden seine Entities `unavailable`. Geprüft wird alle 5 Minuten; im Log steht einmal „Sensor '…' ist offline“ und beim nächsten Empfang einmal „ist wieder online“.
- **Stick getrennt:** Bricht die serielle Verbindung ab (Stick abgezogen, USB-Passthrough weg), werden **alle** Entities sofort `unavailable`. Die Integration versucht alle 30 Sekunden, die Verbindung wiederherzustellen, und loggt den Verlust und die Rückkehr jeweils nur einmal.
- **Stick beim Start nicht erreichbar:** Die Integration zeigt „Wird erneut versucht“ mit dem Grund an, und Home Assistant wiederholt das Setup automatisch.

## Batteriewechsel & ID-Neuzuweisung

LaCrosse-IT+-Sensoren vergeben ihre Sende-ID bei jedem Batteriewechsel **neu zufällig**. Fällt ein konfigurierter Sensor offline und taucht danach eine neue, unbekannte ID auf, erscheint unter **Einstellungen → Geräte & Dienste → Reparaturen** der Hinweis **„Mögliche Sensor-ID-Änderung"**. Dort kann die neue ID dem bestehenden Sensor zugewiesen werden – Verlauf und Entities bleiben erhalten.

Es werden bevorzugt nur IDs angeboten, die **nach** dem Offline-Gehen eines Sensors neu auftauchten, damit dauerhaft mithörende Fremd-Sensoren in der Nachbarschaft nicht fälschlich vorgeschlagen werden.

## Beispiele

Die Entity-IDs entstehen aus dem Sensornamen und der Sprache von Home Assistant, z. B. `sensor.badezimmer_temperatur` oder `binary_sensor.badezimmer_batterie`. In den Beispielen bitte die eigenen IDs einsetzen.

**Benachrichtigung bei schwacher Batterie:**

```yaml
automation:
  - alias: "LaCrosse: Batterie schwach"
    triggers:
      - trigger: state
        entity_id:
          - binary_sensor.badezimmer_batterie
          - binary_sensor.keller_batterie
        to: "on"
        for: "00:10:00"
    actions:
      - action: notify.notify
        data:
          message: "Batterie schwach: {{ state_attr(trigger.entity_id, 'friendly_name') }}"
```

**Frostwarnung:**

```yaml
automation:
  - alias: "Frostwarnung Garage"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.garage_temperatur
        below: 3
        for: "00:15:00"
    actions:
      - action: notify.notify
        data:
          message: "Garage nur noch {{ states('sensor.garage_temperatur') }} °C"
```

**Lüftungserinnerung bei hoher Luftfeuchte:**

```yaml
automation:
  - alias: "Bad lüften"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.badezimmer_luftfeuchtigkeit
        above: 65
        for: "00:20:00"
    actions:
      - action: notify.notify
        data:
          message: "Luftfeuchte im Bad {{ states('sensor.badezimmer_luftfeuchtigkeit') }} % – bitte lüften."
```

**Sensor meldet sich nicht mehr** (z. B. Batterie leer oder neue ID nach Batteriewechsel):

```yaml
automation:
  - alias: "LaCrosse-Sensor offline"
    triggers:
      - trigger: state
        entity_id: sensor.keller_temperatur
        to: unavailable
    actions:
      - action: notify.notify
        data:
          message: "Der Kellersensor sendet nichts mehr."
```

`unavailable` tritt auch auf, wenn der Stick getrennt ist. Dann sind allerdings alle Sensoren gleichzeitig betroffen.

## Bekannte Einschränkungen

- **Neue ID nach jedem Batteriewechsel:** Die Sensoren würfeln ihre Sende-ID neu. Die Integration erkennt den Wechsel, die Zuordnung zum bisherigen Sensor muss aber unter Reparaturen bestätigt werden.
- **Keine automatische Übernahme unbekannter Sensoren:** Oft hören Sensoren aus der Nachbarschaft mit. Neue IDs werden daher nur vorgeschlagen und erst angelegt, wenn man ihnen einen Namen gibt.
- **ID-Kollisionen:** Es gibt nur wenige mögliche IDs. Sendet ein fremder Sensor mit derselben ID, mischen sich die Werte. Abhilfe: beim eigenen Sensor die Batterie kurz herausnehmen, damit er eine neue ID wählt, und diese zuweisen.
- **Nur Empfang:** Die Integration konfiguriert den Stick nicht (Datenrate, Empfangsmodus) und sendet nichts.
- **Batterie nur als Warnung:** Die Sensoren melden nur „schwach“, keinen Ladestand in Prozent.
- **Ungefilterte Messwerte:** Werte außerhalb von −40 bis 60 °C werden verworfen. Darüber hinaus wird nicht geglättet, ein gestörtes Funkpaket kann als Ausreißer im Verlauf erscheinen.
- **Verzögerte Offline-Erkennung:** Da alle 5 Minuten geprüft wird, wird ein stiller Sensor spätestens 5 Minuten nach Ablauf der Offline-Schwelle `unavailable`.
- **Ein Stick je Eintrag:** Mehrere Sticks lassen sich als getrennte Einträge einrichten. Jeder verwaltet seine eigenen Sensoren.

## Protokoll

Erwartet wird die `LaCrosseITPlusReader`-Ausgabe:

```
OK 9 <ID> <STATUS> <T_H> <T_L> <HUM>
```

- Temperatur = `(T_H * 256 + T_L − 1000) / 10` °C
- `HUM`-Bit 7 → Schwachbatterie; verbleibende Bits → Luftfeuchte (Wert 106 = kein Feuchtesensor)
- `STATUS`-Bit 7 → neue Batterie

## Fehlerbehebung

- **Kein Port im Dropdown / „kann nicht verbinden":**
  - Steckt der Stick? Wird er als `/dev/ttyUSB*` erkannt?
  - In **virtuellen Maschinen** muss der USB-Stick an die VM durchgereicht werden (Proxmox: *VM → Hardware → USB-Gerät hinzufügen*, dann VM neu starten). Ohne Passthrough ist innerhalb von HA kein serielles Gerät sichtbar.
- **Sensor wird nicht erkannt:** Mit Debug-Logging die empfangenen IDs prüfen:
  ```yaml
  logger:
    logs:
      custom_components.jeelink_lacrosse: debug
  ```
- **Sensor wird zu schnell/zu langsam `unavailable`:** Die Offline-Schwelle unter **Konfigurieren → Einstellungen** anpassen (siehe [Sensoren verwalten](#sensoren-verwalten-options-flow)).
- **Diagnose für einen Fehlerbericht:** Beim Eintrag (oder auf der Geräteseite eines Sensors) im Drei-Punkte-Menü **Diagnose herunterladen** wählen und die Datei an das [Issue](https://github.com/EvilKnievel89/jeelink-lacrosse-ha/issues) anhängen. Sie enthält Gerätepfad, konfigurierte Sensoren mit letzten Messwerten und Empfangszeiten sowie die empfangenen unbekannten IDs, aber keine Zugangsdaten.
- **Alle Sensoren gleichzeitig `unavailable`:** Meist ist die Verbindung zum Stick weg. Im Log nach „JeeLink auf … nicht erreichbar“ suchen; ändert sich der Pfad nach dem Umstecken, über **Neu konfigurieren** den stabilen `/dev/serial/by-id/…`-Pfad eintragen.

## Entwicklung

```bash
# Schnell, ohne Home Assistant (schlanke Import-Stubs aus conftest.py)
pip install -r requirements-test.txt
pytest -q

# Vollständig gegen echten HA-Core (Linux/WSL, Python 3.14)
pip install -r requirements-test-ha.txt
JEELINK_REQUIRE_HA=1 pytest -q --cov=custom_components.jeelink_lacrosse
mypy   # strenge Typprüfung, Einstellungen in mypy.ini
```

Ohne HA-Core werden die Setup-, Flow- und Registry-Tests übersprungen. Mit `JEELINK_REQUIRE_HA=1` schlägt der Lauf fehl, sobald etwas übersprungen wird. Die CI führt beide Varianten aus.

## Lizenz

[MIT](LICENSE) © Patrick Schuller
