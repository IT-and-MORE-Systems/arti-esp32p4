# Engineering Communication #033 · Smaller SQLite profile on Waveshare P4

7 December 2026 · Native Tor Development to Native Tor Engineering

**Hardware acceptance passed.** The 2,277,248-byte opt-in profile C image completed one warm-up, ten measured create/workload/drop cycles and shutdown on the Waveshare ESP32-P4 v1.3 on COM8. The device emitted `PASS` with `rc=0` and `alloc_fail=0`. The unmodified validator accepted all 38 phases, and an independent file-only replay with the matching ELF returned `PASS`. The candidate remains installed on COM8. [Ordered candidate records](../../experiments/arti-p4-resources/waveshare-v1.3-C-sqlite-footprint.jsonl) · [Baseline hardware run](../../experiments/arti-p4-resources/waveshare.md)

## Image and board identity

The worktree was `C:/Projects/SimpleGo/arti-esp32p4-sqlite`, branch `feat/sqlite-footprint`. Remote main at intake was `3a7d9fe043924c13d3b1b9a0d912b56451d619cc` and remote PR #2 head was `2854c387eec9b0047401074ea311f5ae9861cc92`. The implementation is `b3732ef8c5b182020e92fdfa2beeda98c12fc75b`, based on upstream Arti `1feb307b60d84e6e87d5477728d2465b785e2f42` and ESP-IDF 6.1.1 `051e4c4eb20346e043cdd47bc388fde75ff8af63`. The exact candidate prepared-tree digest and 2,130 files passed provenance verification. The workload and capture sources matched the verified inputs. This run reused the #031 binaries and host-test evidence. [Build provenance and host results](031-sqlite-footprint-results.md)

| Input or artifact | SHA-256 |
|---|---|
| Prepared tree | `a66ac608044e8913655ac79f0331f04234215cc1690c8ff776da525bbf3fec62` |
| #031 build evidence ZIP | `6fc5b5f940bea9745db997c390766e00f9912002ae5d6f1fd97d6c2ebd6c0237` |
| Generated sdkconfig, both 16 KiB links | `6f29186aa546aff769d16d07f56921543b7c75dc4c40fdc02a1cff504771c82d` |
| Generated flash arguments | `5b3b00589c01cec17a5c05c4435f9905ae58912e2bac621ce37ec6f2fb9450c3` |
| Bootloader, 0x2000 | `ef2f695103953b6896cda3a44513936df140fe33d0ac2824032c7101f0bd4d17` |
| Partition table, 0x8000 | `fd8026bff850ca0dee41c41305160317fffe604dda30a9bd5a701ac82d96fa17` |
| Application, 0x10000 | `910a585860403ef55e9c0095d6ba438b756828360b4f0c8ca6564cf100472576` |
| Candidate ELF, also reported at boot | `1d6594757a8e9274dfff48001be79faf98c7a51a04ef441e9761d4af307de74f` |

Before writing, esptool identified ESP32-P4 v1.3 and 32 MiB flash on COM8. The retained revision range was 0.0–1.99. All three writes reported hash verification. The boot record confirmed two cores, 360 MHz, a 100 Hz tick, 33,554,432 bytes each of flash and PSRAM, and the expected ELF. Both images have the 16,384-byte main stack, hardware guard and FreeRTOS canary. The historical successful baseline relinked the original 8 KiB build's Rust archive with the 16 KiB configuration.

## Heap and stack across the workload

Each heap cell gives **free / minimum-free / largest free block**, in bytes. Internal and PSRAM readings are sampled separately. Each minimum-free value is ESP-IDF's sum of regional lifetime low-water marks. Each row below groups only cycles with identical measurements in both runs. The ordered records retain every sample, timestamp, core, counter and task count. [Baseline records](../../experiments/arti-p4-resources/waveshare-v1.3-C.jsonl) · [Candidate records](../../experiments/arti-p4-resources/waveshare-v1.3-C-sqlite-footprint.jsonl)

| Phase | Cycle | Internal heap, baseline | Internal heap, candidate | Stack free, baseline / candidate | Tasks |
|---|---|---:|---:|---:|---:|
| 1 · Before runtime | 0 | 412,156 / 412,140 / 253,952 | 413,436 / 413,420 / 253,952 | 16,108 / 16,108 | 6 |
| 20 · Worker timer | 0 | 402,860 / 402,604 / 253,952 | 404,140 / 403,884 / 253,952 | 2,828 / 2,828 | 7 |
| 2 · After join | 0 | 403,056 / 402,604 / 253,952 | 404,336 / 403,884 / 253,952 | 14,844 / 14,844 | 7 |
| 3 · Client constructed | 0 | 399,184 / 399,168 / 253,952 | 400,568 / 400,552 / 253,952 | 7,860 / 7,876 | 7 |
| 21 · Worker contention | 0 | 398,692 / 398,396 / 253,952 | 400,084 / 399,788 / 253,952 | 2,588 / 2,588 | 7 |
| 4 · Open transaction | 0 | 398,616 / 398,396 / 253,952 | 399,992 / 399,788 / 253,952 | 7,860 / 7,876 | 7 |
| 5 · After drop | 0 | 401,800 / 398,396 / 253,952 | 403,184 / 399,788 / 253,952 | 7,860 / 7,876 | 7 |
| 3 · Client constructed | 1–10 | 398,744 / 398,396 / 253,952 | 400,140 / 399,788 / 253,952 | 7,860 / 7,876 | 7 |
| 4 · Open transaction | 1, 3, 5, 7, 9 | 398,540 / 398,396 / 253,952 | 399,964 / 399,788 / 253,952 | 7,860 / 7,876 | 7 |
| 5 · After drop | 1–10 | 401,800 / 398,396 / 253,952 | 403,184 / 399,788 / 253,952 | 7,860 / 7,876 | 7 |
| 4 · Open transaction | 2, 4, 6, 8, 10 | 398,552 / 398,396 / 253,952 | 399,964 / 399,788 / 253,952 | 7,860 / 7,876 | 7 |
| 6 · After shutdown | 10 | 410,060 / 398,396 / 253,952 | 411,444 / 399,788 / 253,952 | 7,860 / 7,876 | 6 |

| Phase | Cycle | PSRAM heap, baseline | PSRAM heap, candidate |
|---|---|---:|---:|
| 1 · Before runtime | 0 | 31,013,188 / 31,013,188 / 30,408,704 | 31,375,812 / 31,375,812 / 30,932,992 |
| 20 · Worker timer | 0 | 31,008,988 / 31,008,988 / 30,408,704 | 31,371,612 / 31,371,612 / 30,932,992 |
| 2 · After join | 0 | 31,008,988 / 31,008,988 / 30,408,704 | 31,371,612 / 31,371,612 / 30,932,992 |
| 3 · Client constructed | 0 | 29,436,120 / 29,436,120 / 28,835,840 | 29,798,744 / 29,798,744 / 29,360,128 |
| 21 · Worker contention | 0 | 29,436,120 / 29,436,120 / 28,835,840 | 29,798,744 / 29,798,744 / 29,360,128 |
| 4 · Open transaction | 0 | 29,360,328 / 29,351,104 / 28,835,840 | 29,722,952 / 29,713,728 / 29,360,128 |
| 5 · After drop | 0 | 29,401,296 / 29,326,524 / 28,835,840 | 29,763,920 / 29,689,148 / 29,360,128 |
| 3 · Client constructed | 1–10 | 29,401,296 / 29,326,524 / 28,835,840 | 29,763,920 / 29,689,148 / 29,360,128 |
| 4 · Open transaction | 1, 3, 5, 7, 9 | 29,360,328 / 29,326,524 / 28,835,840 | 29,722,952 / 29,689,148 / 29,360,128 |
| 5 · After drop | 1–10 | 29,401,296 / 29,326,524 / 28,835,840 | 29,763,920 / 29,689,148 / 29,360,128 |
| 4 · Open transaction | 2, 4, 6, 8, 10 | 29,360,328 / 29,326,524 / 28,835,840 | 29,722,952 / 29,689,148 / 29,360,128 |
| 6 · After shutdown | 10 | 30,978,364 / 29,326,524 / 30,408,704 | 31,340,988 / 29,689,148 / 30,932,992 |

Main-task phases ran on core 0, worker phases 20 and 21 on core 1. Both stacks were internal in every sample. The main-task minimum remaining stack rose by 16 bytes, from 7,860 to 7,876. Worker headroom at the timer and during contention was 2,828 and 2,588 bytes in both runs. The task count in both runs went from six before runtime to seven with the worker present, then back to six after shutdown.

After every measured drop the candidate had **403,184 internal and 29,763,920 PSRAM bytes free**, with seven tasks. The ten measured endpoints were identical. Between phase 1 and shutdown the candidate retained 1,992 internal and 34,824 PSRAM bytes. The baseline retained 2,096 and 34,824 bytes respectively. These are endpoint differences; the RAM state namespace spans clients and individual retained allocations were not traced.

The application shrank by **363,872 bytes**. Gross instruction mapping fell by five 65,536-byte pages, from 2,293,760 to 1,966,080 bytes. Read-only mapping remained at 327,680 bytes. The measured candidate had **362,624 more PSRAM bytes free** at phase 1 and at shutdown. The allocator also recovers alignment gaps: the boot logs report the main PSRAM pool increasing from 30,208 to 30,528 KiB and the instruction/data gap pools increasing from 48/34 to 54/61 KiB (whole-KiB log values). Gross page counts describe the mapping; heap queries include these usable gaps. Phase 1 internal free increased by 1,280 bytes, matching the static DRAM data reduction in #031.

## SQLite and positive controls

| Measurement | Baseline | Candidate |
|---|---:|---:|
| Fixed external memsys5 arena | 1,572,864 B | 1,572,864 B |
| SQLite used, each of 11 samples | 436,032 B | 430,528 B |
| SQLite high-water, each of 11 samples | 497,472 B | 491,968 B |
| SQLite OOM events | 0 | 0 |
| Internal / PSRAM / other allocation failures, all phases | 0 / 0 / 0 | 0 / 0 / 0 |
| Aligned allocation, zeroing and cross-heap reallocation placement | 1 | 1 |
| Contended SQLite mutex (`SQLITE_BUSY`) | 5 | 5 |
| Atomic value before successful compare-and-swap | 4,294,967,808 | 4,294,967,808 |
| Offline provider denials | 2 | 2 |
| Worker timer, requested 50 ms | 70,768 µs | 70,754 µs |

SQLite used and peak each fell by 5,504 bytes inside its fixed arena. The arena already contributes to the PSRAM heap measurements. This workload exercises a bounded cache with state replacement, transactional rollback, readback and ownership release. A real consensus and descriptor cache would require separate capacity measurements.

## Offline workload duration

Intervals use the phase records' monotonic microsecond timestamps. They include instrumentation, scheduling and UART activity. Cycle 0 includes the extra ownership and contention controls. The individual measured-cycle interval runs from the preceding cycle's post-drop sample to the current post-drop sample.

| Interval | Baseline (µs) | Candidate (µs) | Delta (µs) |
|---|---:|---:|---:|
| Phase 1 to phase 6, full sampled interval | 1,120,613 | 1,110,613 | −10,000 |
| Phase 1 to phase 2, runtime and timer join | 107,126 | 107,127 | +1 |
| Phase 2 to first phase 5, warm-up including arena setup | 125,025 | 122,522 | −2,503 |
| Phase 5 cycle 0 to phase 5 cycle 10, ten measured cycles | 834,534 | 821,470 | −13,064 |
| Shortest measured cycle | 83,133 | 81,806 | −1,327 |
| Longest measured cycle | 83,803 | 82,531 | −1,272 |
| Last phase 5 to phase 6, shutdown interval | 53,928 | 59,494 | +5,566 |

The final post-drop-to-shutdown interval grew by 5,566 µs. It includes SQLite shutdown and reporting, runtime drop and an explicit 30 ms sleep. The capture has no intermediate timestamp to attribute the difference to one operation. All ten measured cycles completed, cleanup was stable and the final task count returned to six. These timings describe one offline run per image. Live-client costs, Tor bootstrap time and phone integration remain unmeasured.

## Capture, independent replay and retained evidence

The established COM8 recorder opened the UART at 115200 baud, armed the output file, issued one P4 hard reset and retained the ROM banner through completion. Two separate validator processes read the same original stream with `--board waveshare-pre3` and the candidate ELF. Both wrote `{"status":"PASS"}` and byte-identical parsed records. The source-history copy uses LF line endings.

| Evidence | Bytes or identity | SHA-256 |
|---|---|---|
| Original `serial.raw` | 14,152 bytes | `6587064f5369c6dbf41e456c7d62af958a2a23db0e3cdb14e193451b7c3bd960` |
| Parsed `records.jsonl`, both validators | Windows line endings | `ce12fb68316ef27f1a8a544b823b67a2c7e61221b1003b5c1e5218ce8d5f2c22` |
| Published candidate records | LF | `2201d15be389de4144b25c07a75d9ffe86b5c86e1009a40a7c571895e2330d2b` |
| Unmodified validator `capture.py` | Both passes | `c691bb1db1876b69e418520a89c81f8d0cac562f7b2754a318e798b8f00bb738` |
| Hardware evidence ZIP | 4,578,974 bytes | `9115d4e8a6bab7d937e25e53604eb49c365806e6ed3e29cd50530f4e577988e6` |

The local archive is `D:/sq33-com8-run01/033-com8-sqlite-pass.zip`. All 24 payloads were read back and checked against `SHA256.json`. It includes the three installed binaries, ELF, sdkconfig, flash layout, chip/flash identification, write log, original UART, validator and board definitions, both sets of records and verdicts, and capture scripts. The accepted 16 KiB baseline and the separate 8 KiB stack-fault archive retain their original verified hashes. [Baseline evidence locations](../../experiments/arti-p4-resources/waveshare.md#separate-failure-with-the-8-kib-main-stack)

For an independent file-only check, run this from the repository root in the Windows IDF Python environment. Choose a fresh output directory.

```powershell
$run = 'D:/sq33-com8-run01'
$set = 'D:/sq31e/matched/C'
python -B experiments/arti-p4-resources/capture.py --board waveshare-pre3 --elf "$set/arti_runtime_probe.elf" --replay "$run/serial.raw" --out "$run/replay-review"
```

To reproduce the hardware run with COM8 available for the lab, use the same verified set, a fresh output directory and the recorder from the evidence archive. The following PowerShell 7.3+ commands check the candidate inputs, repeat board identification, use the generated layout and verify all three writes before resetting for capture.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$repo = (Get-Location).Path
$trial = (New-Item -ItemType Directory 'D:/sq33-com8-repeat' -ErrorAction Stop).FullName
$manifest = "$run/input-hashes.json"
if ((Get-FileHash $manifest).Hash -ne '9f8d1a1ddd94b99d6da75b31fccdf5f8f28c3fbef0fd6e056f62fa0e04534bb6') { throw 'Unexpected candidate manifest' }
foreach ($f in (Get-Content -Raw $manifest | ConvertFrom-Json).PSObject.Properties) {
    if ((Get-FileHash (Join-Path $set $f.Name)).Hash -ne $f.Value) { throw "Candidate mismatch: $($f.Name)" }
}
Push-Location $set
try {
    python -m esptool --chip esp32p4 --port COM8 chip-id *> "$trial/chip-id.txt"
    python -m esptool --chip esp32p4 --port COM8 flash-id *> "$trial/flash-id.txt"
    if (!(Select-String -LiteralPath "$trial/chip-id.txt" -SimpleMatch -Pattern 'ESP32-P4 (revision v1.3)') -or
        !(Select-String -LiteralPath "$trial/flash-id.txt" -SimpleMatch -Pattern 'ESP32-P4 (revision v1.3)') -or
        !(Select-String -LiteralPath "$trial/flash-id.txt" -SimpleMatch -Pattern 'Detected flash size: 32MB')) { throw 'Unexpected board' }
    $layout = Get-Content -Raw flasher_args.json | ConvertFrom-Json
    $writeArgs = @($layout.write_flash_args)
    foreach ($entry in $layout.flash_files.PSObject.Properties) { $writeArgs += @($entry.Name, $entry.Value) }
    python -m esptool --chip esp32p4 --port COM8 --baud 921600 --after no-reset write-flash @writeArgs *> "$trial/write-flash.txt"
    if (@(Select-String -LiteralPath "$trial/write-flash.txt" -SimpleMatch -Pattern 'Hash of data verified').Count -ne 3) { throw 'Incomplete write verification' }
    python "$run/record.py" "$trial/serial.raw"
    foreach ($pass in 'validation','independent-replay') {
        python -B "$repo/experiments/arti-p4-resources/capture.py" --board waveshare-pre3 --elf arti_runtime_probe.elf --replay "$trial/serial.raw" --out "$trial/$pass"
    }
} finally { Pop-Location }
```

**Decision.** Accept the reviewed opt-in candidate for this offline Waveshare laboratory. Baseline preparation remains selectable. The next functional milestone is durable client and Guard state with defined restart and write-failure behavior. Live networking is subsequent work. [Assignment #032](032-sqlite-hardware-assignment.md)
