# #102: the Tor side's budget for SimpleGo Phone (one page)

Measured on the Waveshare P4 (32 MB PSRAM, ESP32-P4 v1.3) with main after #101 and core
`2b814e1`, onion-only relay, Ethernet. Source: [#102 results](102-tor-budget-results.md),
[`evidence/runs-102.json`](../../experiments/arti-p4-desk/evidence/runs-102.json). M = measured,
E = estimated, I = inconclusive. MB = 10^6 bytes. The Phone board (ESP32-P4 v3.2, 16 MB flash) was not
measured; its chip revision allows 400 MHz (this board runs at 360 MHz), which changes times, not sizes.

## PSRAM (heap 28.06 MB after the code copy below)

| State | Tor heap (Rust + C) | PSRAM used (all) | Lowest free PSRAM | Largest free block | Source |
| --- | --- | --- | --- | --- | --- |
| At rest (Tor ready, relay online, after the first save) | 8.0 to 8.2 MB | 10.4 to 10.5 MB | 17.5 MB free | 11.5 MB | M |
| Directory update (diff, 20 to 30 s) | up to 15.0 MB | up to 17.2 MB (sampled) | 10.9 MB (sampled) | 4.1 to 8.0 MB | M |
| Warm start (stored directory) | peak 16.6 MB | | 9.2 MB | 7.3 MB | M |
| Cold start (full download) | peak 17.5 to 18.2 MB | | 7.3 to 7.8 MB | 6.6 to 7.2 MB | M (#101 runs) |
| Core and the rest of the firmware (at rest) | | 2.3 to 2.4 MB (not split) | | | I: the desk build has the core's tracking off |

Code and read-only data in PSRAM (SPIRAM_XIP_FROM_PSRAM): **5.49 MB** of the 32 MiB (image
5.60 MB), of which **Tor 4.28 MB**. M.

## Flash

| Item | Size | Source |
| --- | --- | --- |
| App image (factory partition 8 MiB) | 5.60 MB; Tor 4.30 MB (code 3.57, read-only data 0.71, internal 0.02), core with wolfSSL, libsodium, sntrup761, zstd 0.67 MB | M |
| Tor by part | Arti 1.15 MB, runtime and std 1.11 MB, TLS (rustls, ring) 0.24 MB, crypto 0.22 MB, serde/time/tracing 0.22 MB, lab and transport 0.12 MB, decompression 0.07 MB, not attributed 0.83 MB; hardware crypto and status in C 4 KB | M (symbols) |
| Directory slots (tor_dir) | **16 MiB** = 2 slots of 8 MiB; each holds 6.1 MB (consensus 0.88 deflated, microdescriptors 4.72 raw, index 0.50); a save writes 6.1 MB | M |
| Guard state (tor_state, NVS) | 256 KiB partition, 14.4 KB used | M |

**The Phone has 16 MB flash in all: today's two slots do not fit.** See options 4 to 6.

## Internal RAM (heap 402 KB)

| State | Lowest free | Source |
| --- | --- | --- |
| Warm start and at rest | 222 KB | M |
| 30 min with updates and a link loss | 192 KB | M |
| Cold start | 87 to 114 KB | M (#101) |

Static internal RAM: 162 KB of 441 KB (Tor 19 KB). Stacks: Tor's own threads are in PSRAM;
internal stacks with the least left: ipc 0.7 KB, sg92mem 2.5 KB, flashown 2.7 KB free. M.

## Shrink options (never at the price of a check)

| # | Option | Saving | Cost | Source |
| --- | --- | --- | --- | --- |
| 1 | Consensus text freed at the snapshot save | 3.58 MB (already done; at rest it is gone) | none | M |
| 2 | Warm start: one consensus copy, not two at once (inflated text and parse buffer, 3.5 MB each) | about 3.5 MB at the warm peak | change in the preload order | E |
| 3 | memquota 8 MiB to 4 MiB | 0 at rest; caps queued data under load at 4 MiB | earlier back-pressure on busy streams | E |
| 4 | Compressed microdescriptors in the slot (blocks of 64 KiB) | slot 6.1 MB to about 2.1 MB (deflate measured 4.26 to 0.77 MB); two slots in a 5 MiB partition, 11 MiB flash saved | about +0.5 to 0.8 s warm start (inflate), block index for lookups | compressibility M, rest E |
| 5 | One slot plus recovery | 8 MiB flash | a failed save loses the stored directory: next start is cold (+27 s to Tor ready, 1.9 MB download) | E |
| 6 | Slots on the SD card | 16 MiB flash | SD driver and power; a removed card means a cold start; the slot stays untrusted (all checks run) | E |
| 7 | Release build without lab code, tracing and JSON rows | about 0.3 MB flash and PSRAM (XIP) | fewer diagnostics | E |
| 8 | Preload tables freed right after ready | up to 2.3 MB at the warm peak (two blocks of 1.2 and 1.1 MB) | none if unused after ready | E |

## After #103 (added 2026-12-12; the tables above are #102's and stay as measured)

Source: [#103 results](103-tor-shrink-store-results.md). M = measured on the desk board, E =
estimated.

| Item | #102 | After #103 | Source |
| --- | --- | --- | --- |
| Warm start: Tor heap at Tor ready | 16.6 MB | **12.0 MB** (11.95 to 12.05) | M |
| Warm start: peak incl. the update and save after ready | 16.6 MB | 13.7 MB | M |
| Warm start: lowest free PSRAM | 9.2 MB | 10.9 to 11.1 MB | M |
| Cold start: Tor heap at Tor ready | not recorded | 17.0 to 17.1 MB | M |
| Cold start: peak incl. the save | 17.5 to 18.2 MB (#101) | 17.6 to 18.0 MB | M |
| At rest (after the first save) | 8.0 to 8.2 MB | 7.7 to 7.8 MB (warm), 8.3 MB (after a cold start's save) | M |
| Start ceiling that passes (`sgtor_set_start_ceiling`) | none | **warm 12 MiB (12.6 MB), cold 17 MiB (17.8 MB)**; 11 MiB stops a warm start with BLOCKED (memory), memory returned | M |
| Directory slot per save | 6.1 MB (v3) | **2.27 MB** (v4, block-compressed) | M |
| Directory store | tor_dir partition, 2 x 8 MiB | partition, or two files on the SD card, or none; a v4 slot fits in about 2.5 MB, two in a 5 MiB partition | M (size), E (partition) |
| No card (memory only) | | every start cold (about +28 s to Tor ready), about +8.3 MB PSRAM at rest (no save frees the texts) | E |
| Start-only memory freed at ready (`sgtor_release_start_memory`) | | 0 bytes left to free | M |
| App image | 5.60 MB | 5.70 MB (FAT and SDMMC 68 KB) | M |

Shrink options of #102 now done: option 2 was a wrong attribution (see the #103 correction): the
saving came from option 8's neighbour, the microdescriptor table (-4.6 MB at the warm peak);
option 4 (compressed slots) is built and measured; option 6 (SD card) is built, its board run is
open (no card answered on the desk board).

## After #104 (added 2026-12-12)

| Item | Result | Source |
| --- | --- | --- |
| Directory slots on the SD card | ran on the desk board: warm start as fast as from flash; a save 28 s (flash 23 s) | M ([#104](104-sd-card-results.md), one run) |
| Card tested | 120 MB SDSC, FAT32 1 KiB clusters: write 0.44 MB/s, read 3.0 MB/s | M |

## After #106 (added 2026-12-12)

Source: [#106 results](106-psram-gap-results.md). M = measured on the desk board.

| Item | Before | After #106 | Source |
| --- | --- | --- | --- |
| Consensus loads per warm start | 2 (the download loop parsed it again) | 1 | M |
| Tor heap at Tor ready, warm | 11.19 MB (#105) | 7.99 MB | M |
| Warm start peak | 12.04 to 12.05 MB | 11.76 MB | M |
| Warm at rest | 7.81 MB (#105) | 8.36 MB (one run each) | M |
| Cold start peak (with the first save) | 17.0 (18.0) MB | 17.0 (18.0) MB | M |
| Cold at rest | 8.3 MB | 8.24 MB | M |
| PSRAM freed by XIP off | | 5.61 MB (PSRAM heap 27.94 to 33.55 MB) | M |
| Phone (19f) for Tor's heap, start / rest | | 8.35 / 6.2 MB; with XIP off 13.96 / 11.8 MB | E |
| Warm start against it | | short 3.4 / 2.2 MB; with XIP off fits (2.2 MB spare, about 1 MB after thread stacks) | E |
| Cold start against it | | short 8.7 (9.7 with the save) / 2.0 MB; with XIP off short 3.0 (4.1) MB / fits | E |

## After #107 (added 2026-12-12)

Source: [#107 results](107-fit-test-results.md). M = measured on the desk board, E = estimated.

| Item | Result | Source |
| --- | --- | --- |
| Fit test, warm, 8.35 MB | BLOCKED (memory) at 4.6 s, then an abort from load threads left running (fixed in code, not run) | M |
| Fit tests, XIP-off estimate 16.8 / 14.7 MB | not run (boot budget); by #106's peaks warm fits (about 3.9 MB spare), cold misses by 1.3 to 2.3 MB | E |
| Cancel of a warm start (board) | Arti stopped 2.9 s after the request, heap back after 4.4 s | M |

### After #107, second grant (board, M; the Phone numbers are estimates)

| Fit test | Result |
| --- | --- |
| Warm, 8.35 MB | BLOCKED (memory) at 4.8 s, no abort, Tor's heap back to 23 KB |
| Warm, 16.8 MB (XIP-off estimate) | fits: peak 11.70 MB, at rest 8.34 MB (14.7 MB available) |
| Cold, 16.8 MB (XIP-off estimate) | BLOCKED at 16.94 MB, no abort; short 0.2 MB of heap, about 1.4 MB with Tor's stacks (2.4 MB at the first save) |

## After #108 (added 2026-12-12): the lent block is withdrawn

**Withdrawn 2026-12-12 (#108), by Sascha's decision:** the lent 9 MB block of #105. Reason: only start
buffers could go there, and it took 0.0 to 0.3 MB off Tor's heap peak (11.8 to 12.0 MB with it,
12.05 MB without, [#105 results](105-phone-package-results.md)); with the block kept reserved the warm
start ran out of PSRAM. The Phone keeps its block. No row of this page counted the block as Tor's
memory, so the figures above stand. Archive 0.108.0 has no lend path; `sgtor_start_cancel()` and the
start ceiling stay.

