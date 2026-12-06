# Waveshare ESP32-P4-WIFI6-POE-ETH für die Offline-Tests aus #026

Arbeitsgrundlage ist das eigenständige Repository `arti-esp32p4` bei `38c058ec8e34c2e208be53fad9f0a28c6ed8318f`. Sascha ordnet das zusätzliche Board COM8 zu. Die Windows-PnP-Inventur vom 6. Dezember 2026 führt dort einen `USB-Enhanced-SERIAL CH343` mit `VID_1A86&PID_55D3` und Status `OK`. Im Waveshare-Schaltplan ist U5 ein CH343P an GPIO37/38. Damit ist die Zuordnung zum UART-Anschluss plausibel. Das P4-Silizium hinter der Brücke lässt sich erst nach separater Freigabe am Gerät bestimmen. COM14 ist für das Guition mit Phone 15b reserviert. [Schaltplan, Blatt 1](https://files.waveshare.com/wiki/ESP32-P4-WIFI6-POE-ETH/ESP32-P4-WIFI6-POE-ETH-Schematic.pdf)

## Auswahl der Images

ESP-IDF 6.1.1 benötigt für die frühen P4-Chips andere ROM-Symbole, Speicheradressen und Compileroptionen als für die 3.x-Chips. Jede Tabellenzeile hat deshalb ein eigenes Labor einschließlich eigener Bootloader, IDF-Konfiguration, Cargo-Artefakte und drei Anwendungsimages. Der spätere Revisionsbefund bestimmt die gesamte Zeile. [Waveshare-Revisionshinweise](https://docs.waveshare.com/ESP32-P4-WIFI6-POE-ETH/ESP-IDF#esp32-p4-chip-revision-configuration)

| Auswahl für Vorbereitung und Capture | Revisionsbereich im Image | CPU | Flash-Takt im Header | Lokale Ausgaben A/B/C |
|---|---|---:|---:|---|
| `waveshare-pre3` | 0.0 bis 1.99 | 360 MHz | 40 MHz | `D:/ws27e/matched/{A,B,C}` |
| `waveshare-v3` | 3.0 bis 3.99 | 400 MHz | 80 MHz | `D:/ws27p/matched/{A,B,C}` |

Waveshare beschreibt das Board mit 360 MHz und je 32 MB Flash und PSRAM. Der 400-MHz-Satz verwendet den IDF-6.1.1-Takt für die Produktionsrevision und ist ausschließlich ein Kandidat für ein dafür geeignetes 3.x-Board. Die Konsole beider Sätze verwendet UART0 mit 115200 Baud, TX auf GPIO37 und RX auf GPIO38. Beide verwenden 32 MiB NOR, QIO mit DIO-Bootheader, 32 MiB 16-line-PSRAM mit 200 MHz, XiP, getrennte Capability-Heaps und 100-Hz-FreeRTOS-Tick. Der Offline-Harness behält Timer, Stackgrößen, Speicherpolitik und 4-MiB-Factory-Partition aus #027 bei. Ethernet, Wi-Fi, C6 und SD werden für diesen Test nicht initialisiert. [Boarddaten](https://docs.waveshare.com/ESP32-P4-WIFI6-POE-ETH) · [PSRAM-Vorgaben des Herstellerbeispiels](https://raw.githubusercontent.com/waveshareteam/ESP32-P4-Platform/main/examples/esp-idf/00_board_check/sdkconfig.defaults)

## Geprüfte Build-Artefakte

| Revisionsfamilie | Profil | App-Byte | SHA-256 der App |
|---|---|---:|---|
| 0.x/1.x | A | 437.152 | `caf44ff2594d4a5a8b188fee38203dcd577de70a585f17956bd87bf7638d5434` |
| 0.x/1.x | B | 552.656 | `1bfa7bf8201043a1a9e208a4e00449895b7838617e1b63f720dc0a6bc73d42db` |
| 0.x/1.x | C | 2.641.120 | `c56fc21d2904127641706db3552c6b4f3202bfe5e9ac0c2f1dff5cb3394cddd3` |
| 3.x | A | 437.280 | `dc3e6e0ef553b33fcc80f239e1c367f5a5cb0e3012148e4e8e966cf242e261ab` |
| 3.x | B | 552.528 | `3b6b4bd4be1139c23b91e1b3de5e2cc79b26c1ea3b3fbb2b78c54b3bb878cb1a` |
| 3.x | C | 2.626.368 | `b5d504e08e84aa7d171b70d1f53bbcdabe6c30ea9ec625c60480b0c27611aacd` |

Für jede Revisionsfamilie stimmten die 2.130 Quelldateien des Build-Labors mit einem frisch aus dem eigenständigen Repository vorbereiteten Baum überein. Nach diesem Abgleich nutzte der Standalone-Builder dieselben sechs Waveshare-Rust-Archive bytegleich für den abschließenden Link. Die Featurebäume entsprechen den jeweiligen #027-Profilen. Die freigegebenen Guition-Manifeste und die Artefaktsätze beider C-Reproduktionen aus #029 behielten ihre Prüfsummen. [Quelldigests](../../provenance/waveshare.json)

Geprüft wurden Revisionsgrenzen und Flashgröße in Bootloader- und App-Headern, Image-Prüfsummen, eingebettete ELF-Identitäten und Profilmanifeste. Vier Parser-Tests bestanden. Der Datei-Replay über die CLI akzeptierte für beide C-ELFs passende synthetische Datensätze und lehnte die falsche Boardauswahl ab. Der tatsächliche Boot, die Chiprevision und alle Laufzeitmessungen auf COM8 stehen aus.

## Reproduktion

Mit der [gepinnten Toolchain und dem Cargo-Cache des eigenständigen Repositorys](../../README.md#prepare-and-build) und einem neuen kurzen Pfad je Revision:

```powershell
$exp = (Resolve-Path experiments/arti-p4-resources).Path
foreach ($variant in @(
    @{board='waveshare-pre3'; lab='D:/rebuild-wse'},
    @{board='waveshare-v3'; lab='D:/rebuild-wsp'}
)) {
    python -B "$exp/prepare.py" $variant.lab --board $variant.board --source D:/sg25final
    if ($LASTEXITCODE) { throw 'Vorbereitung fehlgeschlagen' }
    python -B provenance/verify.py --lab $variant.lab --board $variant.board
    if ($LASTEXITCODE) { throw 'Quellstand weicht ab' }
    python -B "$exp/build.py" $variant.lab A B C
    if ($LASTEXITCODE) { throw 'Build fehlgeschlagen' }
    python -B "$exp/measure.py" "$($variant.lab)/matched"
    if ($LASTEXITCODE) { throw 'Manifest- oder ELF-Prüfung fehlgeschlagen' }
}
python -B "$exp/test_capture.py" -v
```

Jeder Profilordner enthält BIN, ELF, Map, Bootloader, Partitionstabelle, generierte Konfiguration, Featurebaum, Image-Info und ein SHA-256-Manifest. Die Anwendungsdatei heißt jeweils `arti_runtime_probe.bin`. Bootloader und App gehören zur selben Revisionsfamilie.

## Capture für Profil C

Verwende denselben Boardnamen für `prepare.py` und `capture.py --board`. Das Waveshare-Bootrecord enthält eine Build-Kennung für das Board sowie die physische Flashgröße aus `esp_flash_get_physical_size`. Der Prüfer fordert je 32 MiB erkannten Flash und PSRAM, die CPU-Frequenz und den Revisionsbereich der gewählten Variante. Der ELF-Hash bindet die Aufzeichnung an die konkrete C-Binärdatei. Die Prüfungen für Phasenfolge, Reset, Timeout, beide Kerne, Timerfortschritt, Stack, Allokationsfehler, SQLite, Atomics, Transportverweigerung, zehn Zyklen und Shutdown laufen für beide Varianten. Ohne Boardargument verwendet Capture weiterhin das ursprüngliche Guition-Schema.

Das folgende Beispiel prüft eine bereits vorhandene Aufzeichnung vollständig offline. Es setzt einen echten Lauf voraus.

```powershell
python -B "$exp/capture.py" --board waveshare-pre3 --elf D:/ws27e/matched/C/arti_runtime_probe.elf --replay D:/waveshare-run/serial.raw --out D:/waveshare-replay
```

Die Vorbereitung umfasste ausschließlich PnP-Inventur, Builds und Hostprüfungen. Portöffnung, Chipabfrage, Reset und Flashen auf COM8 erfordern das ausdrückliche Go für dieses Board. Die frühere Guition-Freigabe gilt ausschließlich für das Guition.
