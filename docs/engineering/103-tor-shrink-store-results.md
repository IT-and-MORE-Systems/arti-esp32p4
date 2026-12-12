# #103 results: a smaller Tor start, a start ceiling, and pluggable directory slots

Assignment: [#103](103-tor-shrink-store.md). COM8, core `2b814e1` (read only), Arti lab with
[`lab103.patch`](../../experiments/arti-p4-desk/lab/lab103.patch). Runs:
[`evidence/runs-103.json`](../../experiments/arti-p4-desk/evidence/runs-103.json). 6 of the 6
granted bootstraps (ledger 58). The Phone budget page is extended:
[102-phone-budget.md](102-phone-budget.md).

**Step 0**: PR #21 merged with merge commit `4c8c3c33` (parents `6714efe2`, main before, and
`c2b87231`, the PR head).

**A correction to #102.** Its report named the two 3.5 MB blocks at the warm peak "the consensus
text and its parse buffer". Host backtraces of every block of 1 MiB or more show otherwise: one is
the consensus text, the other is the hash table of the microdescriptors parsed ahead (16,384
buckets of 216 bytes on the board), and `microdescs_take` then built a second vector beside it.
There never were two consensus copies.

## Changes

| # | Change | Result (board) |
| --- | --- | --- |
| 1 | Microdescriptors parsed ahead in one vector reserved for the stored count, filtered in place to the digests the validated consensus lists (the same condition), no second vector. Same parser, same SHA-256 over exactly the parsed text, same order. | Tor heap at Tor ready: **16.57 MB (#102) to 11.95, 11.95 and 12.05 MB**; lowest free PSRAM 9.2 to 10.9-11.1 MB. M |
| 2 | `sgtor_release_start_memory()` (C call, also run at ready): drops what was parsed ahead and not taken, an unused consensus parse, a preload nobody took; reports the bytes. | **0 bytes freed** in every run: after item 1 nothing start-only is left at ready. The big release after ready is the snapshot save (8.28 MB after the cold start, 3.58 MB after an update in #102). M |
| 3 | Start ceiling `sgtor_set_start_ceiling(bytes)`: the allocator records a crossing; the session stops the start within 100 ms with BLOCKED reason 6 (memory), no allocation abort. Cleared at ready. | Warm: **12 MiB passes** (peak 12.05 MB), **11 MiB stops** at 15.5 s with BLOCKED memory (heap seen 12.05 MB), no crash; the Tor heap was back to 0.11 MB afterwards. Cold: **17 MiB passes** (peak 17.03 MB). M |
| 4 | Pluggable store behind the slot interface: the flash partition, two files on the SD card (`/sdcard/tor/slot0.bin`, `slot1.bin`, FAT under the VFS; header written last and synced), or none (memory only). New slot format v4: microdescriptors compressed in blocks of 64 KiB raw, random access by inflating only the touched blocks; v3 slots stay readable. Guard state stays in the internal NVS. | **Slot 6.13 MB (v3) to 2.27 MB (v4)**: microdescriptors 4.71 to 0.89 MB. Warm start from a v4 slot: same times; peak +0.1 MB (block buffers). M |

**Missing or unreadable card.** Tor starts cold from the network and keeps the directory in memory:
every start costs a cold start (Tor ready about 43 to 45 s instead of about 15 s, a full download),
and without a slot no save frees the texts, so about 8.3 MB more stay in PSRAM at rest (the bytes the
first save freed after the cold start). E (measured parts, not run as one case).

## 5. SD backend: board run OPEN

The desk board's SD probe (slot 0, pins 39 to 44, on-chip LDO 4, as ESP-IDF's P4 example) found no
card on every boot: `esp_vfs_fat_sdmmc_mount` returned 263 (timeout). Whether no card is inserted or
the slot is wired otherwise cannot be told from here. **The board run of the SD backend is open.**
Host test (`p4-tor/tests/store_103.rs`, PASS): the file backend writes v3 then v4 slots and reads
every text back (v3, then v4 over v3, then v4 over v4); a save stopped at 26 points spread over all
its writes, each once cleanly and once with the failing write torn in half (52 cases), leaves the
previous slot intact every time; a folder that cannot be made is an error. These files were on the
host's NTFS: a real FAT image was not used (no FAT library offline): INCONCLUSIVE for FAT itself.
A real slot from #101 on the host: written as v4 in 2.15 MB, loaded and bootstrapped from it.

## 6. Measurements (seconds since the app started; heap in MB)

| | #102 warm | t103w1 warm (v3) | t103w2 warm (v3) | t103cw12 warm (v4, 12 MiB) | #101 cold (2 runs) | t103c cold | t103cc17 cold (17 MiB) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Tor heap at Tor ready | 16.57 | 11.95 | 11.95 | 12.05 | not recorded | 17.11 | 17.03 |
| Tor heap peak incl. update and save | 16.57 | 13.75 | 13.72 | 13.73 | 17.5 to 18.2 | 18.05 | 17.63 |
| At rest | 8.0-8.2 | 7.74 | 7.70-7.74 | 7.84 | | 8.27 (after the save) | 16.9 (before its save) |
| Lowest free PSRAM | 9.16 | 10.94 | 11.05 | 10.90 | 7.3 to 7.8 | 7.39 | 7.62 |
| Lowest free internal RAM (KB) | 222 | 215 | 230 | 225 | 87 to 114 | 143 | 106 |
| first_circuit (Tor ready) | 14.7 | 15.3 | 15.4 | 15.4 | 41.5 to 45.2 | 45.4 | 43.0 |
| Relay online | 30.6 | 34.3 | 37.1 | 34.9 | 51.3 to 56.2 | 54.1 | 51.8 |
| Slot per save (flash or card) | 6.1 | | | | | **2.27** | |

Image 5.70 MB (+0.10 MB: FAT, SDMMC 68 KB and the new code). Leak counters 0 in every run.
INCONCLUSIVE: the cold start's times vary with the network (43 to 45 s here, 41.5 to 45.2 s in #101); only one warm start loaded a v4 slot without a ceiling difference (the ceiling run t103cw12;
the ceiling does not change what the start does unless it is crossed).

## Added after #104 (2026-12-12; the text above stays as reported)

The SD probe of this report used the IDF default host slot (slot 1), not slot 0 as written above.
With slot 0 the card in the desk board answers, and the SD store ran on the board: see
[#104 results](104-sd-card-results.md).
