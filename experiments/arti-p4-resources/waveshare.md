# First hardware milestone on Waveshare ESP32-P4 v1.3

**The offline constructor and resource workload passed on Waveshare ESP32-P4 v1.3.** Profile C completed one warm-up, ten measured create/workload/drop cycles and runtime shutdown on the ESP32-P4-WIFI6-POE-ETH. The device emitted `PASS` with `rc=0` and `alloc_fail=0`. File-only replay with the matching ELF and the `waveshare-pre3` validator independently returned `{"status":"PASS"}`. The 38 recorded phases cover both cores. Live Tor bootstrap, relay streams and the full phone firmware are outside the scope of this result. [UART records in execution order](waveshare-v1.3-C.jsonl)

## Tested source and images

| Input | Identity |
|---|---|
| Standalone board-profile source commit | `e487816b1219c2948ba860d3c40a0af52d0335ca` |
| Standalone extraction baseline (boot record reports `38c058e`) | `38c058ec8e34c2e208be53fad9f0a28c6ed8318f` |
| Upstream Arti commit before overlays | `1feb307b60d84e6e87d5477728d2465b785e2f42` |
| Prepared early-revision tree, 2,130 files, SHA-256 | `2b39049712ee4d9c5967f623835e9d44a5b3832c64b3180d6c0ad7dc7d5726dd` |
| Archived C Rust library, SHA-256 | `6a10e50c6cb848792aa119cb418b6150e70314644ca4a53dfc949cf215740150` |
| Successful generated sdkconfig, SHA-256 | `6f29186aa546aff769d16d07f56921543b7c75dc4c40fdc02a1cff504771c82d` |
| Original evidence commit, after both runs | `2e456d012ef9c56c637d9e4ce4c742dfb0260bb0` |

The successful variant links the same Rust archive against ESP-IDF 6.1.1 with a 16,384-byte main stack. The only generated configuration changes relative to the failed 8,192-byte build are the main stack size and its compatibility alias. The boot record binds the test to the exact ELF below. [Board input and prepared-tree provenance](../../provenance/waveshare.json)

| Successful artifact | Flash offset | SHA-256 |
|---|---:|---|
| Bootloader | `0x2000` | `7db09324e467f70f7e3d4f5437b783303cf5560cae51cd03f1078e0034a974a4` |
| Partition table | `0x8000` | `fd8026bff850ca0dee41c41305160317fffe604dda30a9bd5a701ac82d96fa17` |
| Application (2,641,120 bytes) | `0x10000` | `768e6cc267b87dda3bdb77d9140f9272a4e55e159feeb5789e113f1c147bcc1d` |
| ELF | | `40b3e7e599c1c66e0a058abe7c7b392dbd2e166924b340c3fdac5ed77381ab03` |
| Raw boot-to-completion UART capture | | `3b9ed03ad2e2b20dbe5e4f9e30c68c70aeba6f1f807fe19654d945c7d1be4c0b` |

The original esptool log confirms all three writes by hash. Chip identification on COM8 reported v1.3. The application measured two cores, 360 MHz, a 100 Hz tick, 33,554,432 bytes of flash and 33,554,432 bytes of PSRAM. UART0 used the CH343 bridge at 115200 baud. The Guition #027 measurements retain their original board and build identity. All runtime figures below come from the Waveshare.

## Recorded heap and stack measurements

All memory figures are **bytes**. Each heap cell lists **free / minimum-free / largest free block**. Free and largest describe the sample. ESP-IDF sums per-region lifetime low-water marks for minimum-free. The two heaps are sampled sequentially, so their low-water marks cannot establish a simultaneous peak. Stack HWM is the smallest observed **remaining** space on the sampled task's stack, as reported by `uxTaskGetStackHighWaterMark(NULL)` in ESP-IDF 6.1.1. Cycle 0 is warm-up. Repeated rows are grouped only when all displayed measurements agree.

| Phase | Cycle | Task (core) | Tasks | Stack HWM | Internal heap | PSRAM heap |
|---|---|---|---:|---:|---:|---:|
| 1 Before runtime | 0 | Main (0) | 6 | 16,108 | 412,156 / 412,140 / 253,952 | 31,013,188 / 31,013,188 / 30,408,704 |
| 20 Worker timer | 0 | Worker (1) | 7 | 2,828 | 402,860 / 402,604 / 253,952 | 31,008,988 / 31,008,988 / 30,408,704 |
| 2 After timer join | 0 | Main (0) | 7 | 14,844 | 403,056 / 402,604 / 253,952 | 31,008,988 / 31,008,988 / 30,408,704 |
| 3 Client constructed | 0 | Main (0) | 7 | 7,860 | 399,184 / 399,168 / 253,952 | 29,436,120 / 29,436,120 / 28,835,840 |
| 21 Worker contention | 0 | Worker (1) | 7 | 2,588 | 398,692 / 398,396 / 253,952 | 29,436,120 / 29,436,120 / 28,835,840 |
| 4 Open rollback transaction | 0 | Main (0) | 7 | 7,860 | 398,616 / 398,396 / 253,952 | 29,360,328 / 29,351,104 / 28,835,840 |
| 5 After client drop | 0 through 10 | Main (0) | 7 | 7,860 | 401,800 / 398,396 / 253,952 | 29,401,296 / 29,326,524 / 28,835,840 |
| 3 Client constructed | 1 through 10 | Main (0) | 7 | 7,860 | 398,744 / 398,396 / 253,952 | 29,401,296 / 29,326,524 / 28,835,840 |
| 4 Open rollback transaction | 1, 3, 5, 7, 9 | Main (0) | 7 | 7,860 | 398,540 / 398,396 / 253,952 | 29,360,328 / 29,326,524 / 28,835,840 |
| 4 Open rollback transaction | 2, 4, 6, 8, 10 | Main (0) | 7 | 7,860 | 398,552 / 398,396 / 253,952 | 29,360,328 / 29,326,524 / 28,835,840 |
| 6 After runtime shutdown | 10 | Main (0) | 6 | 7,860 | 410,060 / 398,396 / 253,952 | 30,978,364 / 29,326,524 / 30,408,704 |

At the first completed constructor sample, after SQLite initialization, the main task had **7,860 bytes** of stack headroom. It reported the same value through shutdown. The worker reported 2,828 bytes after its timer and 2,588 bytes during contention. The pthread default remained 4,096 bytes. Both tasks reported internal stack placement.

The 50 ms timer on core 1 elapsed in 70,768 microseconds. The SQLite mutex probe returned `SQLITE_BUSY` (5). The 64-bit atomic reached 4,294,967,808 before compare-and-swap. Both provider denial controls fired. All eleven workload samples recorded **436,032 bytes used** and a **497,472-byte SQLite high-water mark** inside the fixed **1,572,864-byte PSRAM arena**. The arena already contributes to the PSRAM heap figures. All phases recorded zero internal, PSRAM and unclassified allocation failures. SQLite reported zero out-of-memory events.

The post-drop free heaps and seven tasks were identical across all ten measured cycles. Shutdown returned to the starting count of six tasks. Subtraction of the two measured endpoints gives 2,096 fewer free internal bytes and 34,824 fewer free PSRAM bytes after shutdown. The RAM namespace persists across clients. Individual allocations accounting for that endpoint difference were not traced. These are standalone lab measurements. They do not estimate the cost of integration into the messenger.

## Separate failure with the 8 KiB main stack

The original profile C reached phase 2 and reported the SQLite arena, then faulted before the first completed constructor sample. Replay returned `{"status":"FAIL","reason":"target panic"}`. The first register dump reports a core 0 stack protection fault in task `main`.

| Failed ELF location | Recorded address | Symbol from the matching ELF |
|---|---|---|
| Detected task PC | `0x4816b04e` | `resolveExprStep` |
| Exception PC (MEPC) | `0x4816b06c` | `resolveExprStep` |
| Return address (RA) | `0x481075d2` | `sqlite3WalkExprNN` |

The stack pointer was `0x4ff1f2d0` and the recorded bounds were `0x4ff1f2f4..0x4ff214f0`, placing the pointer 36 bytes below the lower bound. The matching ELF resolved both symbols to `sqlite3.c` without line numbers. These addresses document the failure location and its caller. The capture also contains the subsequent reboot.

**Stack protection remained enabled.** Both generated configurations set `CONFIG_ESP_SYSTEM_HW_STACK_GUARD=y` and `CONFIG_FREERTOS_CHECK_STACKOVERFLOW_CANARY=y`. The separate compiler stack-protector mode was `NONE` in both builds. The extra main-stack reservation was 8,192 bytes. Phase 1 measured 8,704 fewer free internal bytes in the successful build than in the failed Waveshare build.

| Preserved failed-run artifact | SHA-256 |
|---|---|
| Original 8 KiB application | `c56fc21d2904127641706db3552c6b4f3202bfe5e9ac0c2f1dff5cb3394cddd3` |
| Matching ELF | `7ea764bccb6d04111fee6d70c56fff6440c3d854e45938518074cd83cbe50c9c` |
| Raw UART capture including panic | `930fd6d779113e066255fc03a465afb52f8e27d355c87c5a31dc8d4450143c3e` |

Two local evidence archives under `D:/ws27-com8-run01/milestone-archives/` each preserve the three flashed images, matching ELF, flash layout, generated configuration, write log, original UART bytes, replay records and status, and a per-file SHA-256 manifest. The archive contents and manifests were rechecked.

| Local evidence archive | SHA-256 |
|---|---|
| `16KiB-PASS.zip` | `d28df792543c6c5841c0bbc80e9b4188d1c3a857b6cbb85d7472dbfa62ba306b` |
| `8KiB-FAIL.zip` | `9fe7f5556de47d2135ddd9a770b79011b10ffcdb7a62a32cef42df5f4ee9aa16` |

## Board selection and comparable builds

The Windows inventory identified a CH343 USB-UART bridge at COM8 with VID/PID `1A86:55D3`. The schematic connects the CH343P to GPIO37/38. Board selection follows the measured silicon revision. ESP-IDF uses separate ROM symbols and memory layouts for early silicon and revision 3.x. [Board schematic](https://files.waveshare.com/wiki/ESP32-P4-WIFI6-POE-ETH/ESP32-P4-WIFI6-POE-ETH-Schematic.pdf) · [Waveshare revision guidance](https://docs.waveshare.com/ESP32-P4-WIFI6-POE-ETH/ESP-IDF#esp32-p4-chip-revision-configuration)

| Board selector | Image revision range | CPU | Flash header | Retained A/B/C output |
|---|---|---:|---|---|
| `waveshare-pre3` | 0.0 through 1.99 | 360 MHz | DIO, 40 MHz | `D:/ws27e/matched/{A,B,C}` |
| `waveshare-v3` | 3.0 through 3.99 | 400 MHz | DIO, 80 MHz | `D:/ws27p/matched/{A,B,C}` |

Both configurations select QIO flash, 200 MHz HEX PSRAM, XiP, separate capability heaps, a 4 MiB factory partition and UART0 on TX37/RX38. Revision 3.x has build and parser evidence only. The matched static A/B/C sets retain the original 8 KiB main stack. The 16 KiB hardware variant was built separately for early-revision profile C. [Board specifications](https://docs.waveshare.com/ESP32-P4-WIFI6-POE-ETH) · [Vendor PSRAM defaults](https://raw.githubusercontent.com/waveshareteam/ESP32-P4-Platform/main/examples/esp-idf/00_board_check/sdkconfig.defaults)

| Image revision range | Profile | Application bytes | SHA-256 |
|---|---|---:|---|
| 0.x/1.x | A | 437,152 | `caf44ff2594d4a5a8b188fee38203dcd577de70a585f17956bd87bf7638d5434` |
| 0.x/1.x | B | 552,656 | `1bfa7bf8201043a1a9e208a4e00449895b7838617e1b63f720dc0a6bc73d42db` |
| 0.x/1.x | C | 2,641,120 | `c56fc21d2904127641706db3552c6b4f3202bfe5e9ac0c2f1dff5cb3394cddd3` |
| 3.x | A | 437,280 | `dc3e6e0ef553b33fcc80f239e1c367f5a5cb0e3012148e4e8e966cf242e261ab` |
| 3.x | B | 552,528 | `3b6b4bd4be1139c23b91e1b3de5e2cc79b26c1ea3b3fbb2b78c54b3bb878cb1a` |
| 3.x | C | 2,626,368 | `b5d504e08e84aa7d171b70d1f53bbcdabe6c30ea9ec625c60480b0c27611aacd` |

The two prepared trees were verified against their recorded digests. The six profile archives were reused for their respective standalone links. Profile manifests cover the image headers, checksums and ELF identities. Prior Guition and #029 artifacts retain their own identities.

## Reproduce the build and replay

Use the pinned toolchain and populated Cargo cache from the [build environment](../../README.md#prepare-and-build). Choose fresh, short, space-free paths for the two labs and the separate 16 KiB output. The first block prepares the historical matched A/B/C sets. The second block reuses that early-revision C archive to build the successful hardware configuration. An existing upstream Arti checkout or mirror is an optional acceleration: append `--source <mirror>` to the preparation command when one is available.

```powershell
$exp = (Resolve-Path experiments/arti-p4-resources).Path
$earlyLab = 'C:/arti-wse'
$productionLab = 'C:/arti-wsp'
foreach ($variant in @(
    @{board='waveshare-pre3'; lab=$earlyLab},
    @{board='waveshare-v3'; lab=$productionLab}
)) {
    python -B "$exp/prepare.py" $variant.lab --board $variant.board
    if ($LASTEXITCODE) { throw 'Preparation failed' }
    python -B provenance/verify.py --lab $variant.lab --board $variant.board
    if ($LASTEXITCODE) { throw 'Source verification failed' }
    python -B "$exp/build.py" $variant.lab A B C
    if ($LASTEXITCODE) { throw 'Build failed' }
    python -B "$exp/measure.py" "$($variant.lab)/matched"
    if ($LASTEXITCODE) { throw 'Manifest or ELF verification failed' }
}
python -B "$exp/test_capture.py" -v
```

```powershell
$lab = $earlyLab
$trial = 'C:/arti-wse16'
New-Item -ItemType Directory -Path $trial -ErrorAction Stop | Out-Null
$config = [IO.File]::ReadAllText("$lab/matched/C/sdkconfig")
if (!$config.Contains('CONFIG_ESP_MAIN_TASK_STACK_SIZE=8192')) { throw 'Unexpected baseline configuration' }
[IO.File]::WriteAllText("$trial/sdkconfig", $config.Replace('CONFIG_ESP_MAIN_TASK_STACK_SIZE=8192', 'CONFIG_ESP_MAIN_TASK_STACK_SIZE=16384'))
python "$env:IDF_PATH/tools/idf.py" -C "$lab/p4-image" -B "$trial/idf" -D "SDKCONFIG=$trial/sdkconfig" -D IDF_TARGET=esp32p4 -D "PROBE_ARCHIVE=$lab/matched/C/profile.a" build
if ($LASTEXITCODE) { throw '16 KiB profile-C link failed' }
$builtConfig = [IO.File]::ReadAllText("$trial/sdkconfig")
if ($builtConfig -notmatch '(?m)^CONFIG_ESP_MAIN_TASK_STACK_SIZE=16384\r?$') {
    throw 'The resulting image configuration does not select a 16 KiB main stack'
}
```

Replay the successful UART capture with its original ELF and a new output directory. The validator checks the embedded ELF hash, board configuration, ordered phases, timer and two-core controls, allocator and stack evidence, post-warm-up retention and task shutdown.

```powershell
$run = 'D:/ws27-com8-run01/stack16'
python -B experiments/arti-p4-resources/capture.py --board waveshare-pre3 --elf "$run/idf/arti_runtime_probe.elf" --replay "$run/serial.raw" --out "$run/replay-review"
```
