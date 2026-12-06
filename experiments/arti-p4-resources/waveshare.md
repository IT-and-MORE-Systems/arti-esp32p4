# Waveshare ESP32-P4-WIFI6-POE-ETH für die Offline-Tests aus #026

Arbeitsgrundlage ist das eigenständige Repository `arti-esp32p4` bei `38c058ec8e34c2e208be53fad9f0a28c6ed8318f`. Sascha ordnet das zusätzliche Board COM8 zu. Die Windows-PnP-Inventur vom 6. Dezember 2026 führt dort einen `USB-Enhanced-SERIAL CH343` mit `VID_1A86&PID_55D3` und Status `OK`. Im Waveshare-Schaltplan ist U5 ein CH343P an GPIO37/38. Damit ist die Zuordnung zum UART-Anschluss plausibel. Die anschließende freigegebene Chipabfrage bestätigte Revision v1.3. COM14 ist für das Guition mit Phone 15b reserviert. [Schaltplan, Blatt 1](https://files.waveshare.com/wiki/ESP32-P4-WIFI6-POE-ETH/ESP32-P4-WIFI6-POE-ETH-Schematic.pdf)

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

## Hardwarelauf auf COM8

Saschas Go galt für diesen Waveshare-Test. `esptool chip-id` identifizierte einen ESP32-P4 v1.3, `flash-id` meldete 32 MiB. Secure Boot und Flash-Verschlüsselung waren deaktiviert. esptool verifizierte Bootloader bei `0x2000`, Partitionstabelle bei `0x8000` und App bei `0x10000` nach jedem der beiden Schreibvorgänge für den kompletten Satz. Die UART-Aufzeichnung begann vor dem Reset über RTS mit 115200 Baud.

**Erster Lauf, 8 KiB Main-Stack — FAIL.** Das C-Vergleichsimage aus der Tabelle startete auf beiden Kernen mit 360 MHz und erkannte 32 MiB PSRAM. Nach Einrichtung der SQLite-Arena löste der Stackschutz auf Kern 0 im Task `main` aus. Der Stackpointer lag bei `0x4ff1f2d0`, die untere Grenze bei `0x4ff1f2f4`. Das zugehörige ELF löst PC und Rücksprungadresse zu `resolveExprStep` und `sqlite3WalkExprNN` auf. Die erste Konstruktion erreichte Phase 3 nicht. Der Rohmitschnitt einschließlich Neustart liegt in `D:/ws27-com8-run01/serial.raw` (SHA-256 `930fd6d779113e066255fc03a465afb52f8e27d355c87c5a31dc8d4450143c3e`).

**Zweiter Lauf, 16 KiB Main-Stack — PASS auf Gerät und im Replay.** Für Profil C wurde das geprüfte Rust-Archiv erneut mit ESP-IDF gelinkt. Die generierte Konfiguration unterscheidet sich nur in der Main-Stackgröße und ihrem Kompatibilitätsalias. Die zusätzliche Stackreservierung beträgt 8.192 Byte intern. Beim ersten Messpunkt waren 8.704 Byte weniger interner Heap frei als im Fehlerlauf. Der pthread-Standard beträgt weiterhin 4.096 Byte. Die kleinste beobachtete Stackreserve betrug 7.860 Byte auf dem Main-Task und 2.588 Byte auf dem Worker.

| Phase | Zyklus | Tasks | Intern frei (Byte) | PSRAM frei (Byte) |
|---|---:|---:|---:|---:|
| Vor Runtime-Start | 0 | 6 | 412.156 | 31.013.188 |
| Nach Timer und Join | 0 | 7 | 403.056 | 31.008.988 |
| Erster Client konstruiert | 0 | 7 | 399.184 | 29.436.120 |
| Offene Rollback-Transaktion | 0 | 7 | 398.616 | 29.360.328 |
| Nach Client-Drop | 1–10, jeweils | 7 | 401.800 | 29.401.296 |
| Nach Runtime-Shutdown | 10 | 6 | 410.060 | 30.978.364 |

Die regionalen IDF-Low-Water-Werte am Ende betrugen intern 398.396 Byte und im PSRAM 29.326.524 Byte. Diese getrennt beobachteten Minima erlauben keine Aussage über einen gemeinsamen Spitzenzeitpunkt. Die größten freien Blöcke nach Shutdown betrugen 253.952 und 30.408.704 Byte. Die Differenz zwischen Start und Shutdown betrug 2.096 Byte intern und 34.824 Byte im PSRAM. Der globale RAM-Zustand bleibt über den Client-Drop erhalten. Die Messung schlüsselt den verbleibenden Speicher nach Shutdown nicht nach Einzelallokation auf.

Der 50-ms-Timer auf Kern 1 meldete 70.768 µs. Die SQLite-Mutexprobe ergab `SQLITE_BUSY` (5), der Atomic-Zähler erreichte vor dem Compare-and-Swap 4.294.967.808 und beide direkten Provider-Proben wurden verweigert. Der SQLite-High-Water betrug 497.472 Byte innerhalb der festen 1.572.864-Byte-Arena. Alle elf Durchläufe meldeten am definierten Arbeitslastpunkt 436.032 Byte SQLite-Belegung. Es gab keine Allokationsfehler. Alle 38 Phasen und der Abschlussdatensatz sind im Branch verfügbar. [Maschinenlesbare Messung](waveshare-v1.3-C.jsonl)

Der geprüfte 16-KiB-Satz liegt unter `D:/ws27-com8-run01/stack16/idf`. Die App umfasst 2.641.120 Byte (SHA-256 `768e6cc267b87dda3bdb77d9140f9272a4e55e159feeb5789e113f1c147bcc1d`). Der Bootdatensatz nennt das ELF mit SHA-256 `40b3e7e599c1c66e0a058abe7c7b392dbd2e166924b340c3fdac5ed77381ab03`. Im übergeordneten Ordner liegen `image-hashes.json`, der Build- und Flashbeleg, das Replay und `serial.raw` (SHA-256 `3b9ed03ad2e2b20dbe5e4f9e30c68c70aeba6f1f807fe19654d945c7d1be4c0b`). Die statischen A/B/C-Vergleichsbauten verwenden weiterhin die ursprüngliche identische Konfiguration. Die Hardwaremessung betrifft ausschließlich das frühe Waveshare mit Profil C.

### Hardwarevariante aus dem vorhandenen C-Build erzeugen

Im aktivierten ESP-IDF-6.1.1-Labor einen neuen Ausgabeordner verwenden. Der folgende Aufruf baut den geprüften Konfigurationsunterschied mit dem C-Archiv der frühen Revision.

```powershell
$lab = 'D:/ws27e'
$trial = 'D:/waveshare-c-stack16'
New-Item -ItemType Directory -Path $trial -ErrorAction Stop | Out-Null
$config = [IO.File]::ReadAllText("$lab/matched/C/sdkconfig")
if (!$config.Contains('CONFIG_ESP_MAIN_TASK_STACK_SIZE=8192')) { throw 'Falsche Basiskonfiguration' }
[IO.File]::WriteAllText("$trial/sdkconfig", $config.Replace('CONFIG_ESP_MAIN_TASK_STACK_SIZE=8192', 'CONFIG_ESP_MAIN_TASK_STACK_SIZE=16384'))
python "$env:IDF_PATH/tools/idf.py" -C "$lab/p4-image" -B "$trial/idf" -D "SDKCONFIG=$trial/sdkconfig" -D IDF_TARGET=esp32p4 -D "PROBE_ARCHIVE=$lab/matched/C/profile.a" build
```

Der archivierte Lauf lässt sich mit dem damals geflashten ELF prüfen. Für jeden Replay ein neues Ausgabeverzeichnis angeben.

```powershell
$run = 'D:/ws27-com8-run01/stack16'
python -B experiments/arti-p4-resources/capture.py --board waveshare-pre3 --elf "$run/idf/arti_runtime_probe.elf" --replay "$run/serial.raw" --out "$run/replay-independent"
```
