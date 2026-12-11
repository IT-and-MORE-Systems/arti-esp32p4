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
