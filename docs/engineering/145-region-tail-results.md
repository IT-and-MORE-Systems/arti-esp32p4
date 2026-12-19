# #145 results: activity labels, save after the old directory is gone, lower refresh peak

Code and host tests only, 2026-12-19 ([assignment](145-region-tail.md)). No board, no COM8, no COM14, no archive.
Lab `D:/t82` at `5e0a492` (lab145 state, from `5569934` lab142b) with [`lab145.patch`](../../experiments/arti-p4-desk/lab/lab145.patch). The private
directory copy (`SG_DIR_117`) was read locally by the host tests only; nothing from it is in the repo. 1 MB = 10^6 bytes.

## Result

| Step | |
| --- | --- |
| 1. Labels | **Done (lab, `CONFIG_SIMPLEGO_TOR_LABELS_145`).** 13 activities, set per thread at phase boundaries (section 1). The region records per activity requests, KiB, live blocks and bytes, peak, what it held at the region's peak, refusals and the largest refused size, and the last 16 refused requests with their activity. Rows `SG145 act` / `act_misc`. Replaces #141's tags in the lab image (r145a: tags off) |
| 2. Save rule | **Done.** With a region a due save starts only when one directory is alive (`tor_netdir::compact::lab_live_dirs() == 1`), the region's free bytes are at least 1,048,576 B (reserve 256 KiB + 768 KiB) and its largest free block at least 131,072 B; else `dir_save_deferred` with `reason` (`old directory live`, `region free below threshold`, `region largest block below threshold`), `dirs_live`, `psram`, `need`, the first time and every tenth, checked again every 5 s (section 2) |
| 3. Refresh peak | **Found and lowered.** #143's refused size is a per-relay index: 9,216 relays x 4 B = **36,864 B** (two sorted indexes, their sort vectors, the microdescriptor map, the compact export's row map); with it the 65,536 B ed25519 index, the 81,920 B row chunks and the 110,592 B export table (9,216 x 12 B). All now in pieces of at most 30,720 B; a directory clone that gains a microdescriptor copies one 16 KiB chunk of the map and of the ed25519 index instead of both whole. Replay of #143 C: refusals **4 to 9 per run (20 of 20 runs) -> 0 (0 of 20)**; C's peak **7,373,628 -> 7,209,412 B** on average (section 3) |
| 4. Leak owner | **Not resolved on the host.** The labels put every block a start leaves under the activity that made it (`SG145 act` after `region_wipe`: `live_n`/`live_b` per activity); no host run reproduces the board's ~320 blocks per start. Only the next L series can name it (section 4) |
| 5. Host tests | See section 5 |
| 6. r145a | See section 6 |

## 1. Activity labels

**Where the activity comes from.** `tor_llcrypto::lab_prof::activity` (lab, re-exported as
`arti_client::lab_observe::prof::activity`): a per-thread activity, set for a scope with `enter(a)` (restored on drop).
Every existing `lab_prof` span of a directory part (#097's 33 parts) now also sets its part's activity for its lifetime,
nested spans restoring the outer one, so the directory code's phase boundaries label themselves without new code in the
directory path:

| Activity | Set by |
| --- | --- |
| `store` | spans 0, 1, 10, 11, 12, 28 (slot index and inflate, store reads, md texts stored) |
| `parse` | spans 2 to 9, 13, 14, 24, 32 (consensus, certificates, signatures, microdescriptors parsed and hashed) |
| `netdir_build` | spans 15, 18, 25, 26, 27 (rows and microdescriptors added, downloads applied) |
| `start` | spans 16, 17, 20 (load from the store); the `tor-main` thread |
| `netdir_swap` | span 19 (cache path) and the three download-path `apply_state` calls in tor-dirmgr `bootstrap.rs` (`enter`) |
| `refresh_apply` | span 29 (a response made document text: the diff applied) |
| `decode` | spans 30, 31 (decompression) |
| `save` | p4-tor `warm::maybe_save` |
| `compact` | p4-tor `warm::write_compact` |
| `circuit` | the runtime's threads (`on_thread_start`): channels, circuits, the downloads' network work, when no part is set |
| `download`, `idle` | defined, not set in r145a (the download's network work runs on the runtime's threads: `circuit`) |

Async code: the labels are set only around synchronous scopes (spans and guards do not cross an await in these sites);
a runtime thread's default is `circuit`.

**On the board** the hook (`activity::set_hook`, set once by `board_smp`) calls `sgtor_label_set(a)`, which writes a C
`__thread` byte in `sg_tor_arena.c`; with the hook Rust keeps no thread-local of its own (no per-thread block).

**In the region** (`sg_tor_arena.c`, `CONFIG_SIMPLEGO_TOR_LABELS_145`, default `n`):

- A table of 131,072 slots x 4 B (512 KiB, the device's PSRAM outside the region, as #141's leftover table): per region
  block one word, its offset in the region and its activity; one hash probe per request and per free.
- Per activity (16): requests, KiB, live blocks, live bytes, peak live bytes, live bytes at the region's peak of this
  start (copied when the start's peak rises), refusals, largest refused request. A block freed under another activity
  counts to its maker. A realloc moves the block to the current activity.
- The last 16 refused requests, `size << 4 | activity`; blocks not followed (table full), frees of blocks made before
  this start.
- `sgtor_arena_begin` (each start) clears it, so after a stop the live figures are what the start left, by activity.
- Rows (desk `lab113.c`): `SG145 act` per activity with requests (each arena row and after `region_wipe`) and
  `SG145 act_misc` (`lost`, `unknown_free`, `refusals`, `last` as `[size, activity]`). Sizes and counts only.
- Archive: the option is off; `sgtor_label_set` is a no-op and the existing counters stay as they are.
- The return-address tags of #141 stay in the code (`CONFIG_SIMPLEGO_TOR_TAGS_141`), off in r145a.

## 2. The save rule

`warm::save_gate_145(dirs_live, free, largest)` (pure, host-tested), checked by the snapshot thread before the text
place check, only for a due save and only with a region:

- `dirs_live`: `tor_netdir::compact::lab_live_dirs()`, the number of directories' consensus rows alive. Each `Rows`
  (one per consensus made into a directory, not `Clone`) counts itself while it lives; directory clones share it. A
  refresh's new `PartialNetDir` makes it 2 until the old directory's last holder lets it go.
- Thresholds: free >= `RESERVE` (256 KiB) + 768 KiB = 1,048,576 B; largest free block >= 131,072 B (the save's largest
  request is now 16 KiB; #142's 110,592 B table is in pieces since this change; 128 KiB keeps a margin for the
  compact file's writer).
- Put off: `{"event":"dir_save_deferred","reason":...,"dirs_live":n,"psram":[free,largest],"need":[1048576,131072],"deferred_145":k}`
  the first time and every tenth; the next check 5 s later. The saved row gets `deferred_145` and `dirs_live`.
- No memory waiver: a save never runs while two directories are alive. If the thresholds are never met the save stays
  put off and the rows say why (the board series will show whether B under load ever waits long).

## 3. The refresh peak

**What is live while the new directory is built and swapped** (replay of #143 C, labels at C's peak, base calibration,
seed 141): before, `netdir_build` 5,562,840 B (both directories' rows and microdescriptor tables), `save` 535,176 B (the
save during the refresh), `decode` 392,980 B, `parse` 183,184 B, `start` 140,088 B. With r145a's changes the peak moves to
the diff's apply (`decode` 1,365,908 B, `parse` 481,632 B) with `netdir_build` 4,792,152 B and the save 8,832 B (its
check only; the save itself waits for the swap).

**Refused requests in the model** before: 81,920 B row chunks of the new directory (`netdir_build`, 70 in 20 runs),
the save's 110,592 B export table (`save`, 52), the 65,536 B ed25519 index (8) and one 36,864 B index. On the board
(#143) only 36,864 B was refused: the per-relay index vectors.

**The sources** (lab tor-netdir `compact.rs`), each one request per directory:

| Table | Before | Now |
| --- | ---: | --- |
| Consensus rows (`CRow`, 80 B) | 81,920 B chunks (1,024 rows) | 30,720 B chunks (384 rows) |
| `by_rsa`, `wanted` (sorted row indexes, 4 B per relay) | 36,864 B each, plus a 36,864 B sort vector each | `Chunked<u32>` of 384 entries; the stable sort in runs of 4,096 merged (ties to the earlier run: the same order as one stable sort; host-tested against the one-vector version) |
| `md_of` (microdescriptor of each row) | 36,864 B, **copied whole** by `Arc::make_mut` when a shared directory gains a microdescriptor | `CowChunks<u32>`: chunks of 4,096 entries (16 KiB), shared by clones; a write copies only its chunk |
| ed25519 index slots | 65,536 B (16,384 slots), **copied whole** in the same case | `CowChunks<u32>` (4 chunks) |
| Compact export: row map, remap table | 36,864 B and 110,592 B | `Chunked` |

Lookups, orders and every check are unchanged (binary search over the same sorted indexes, the same last-wins rule,
the same export bytes); side-by-side compares this tor-netdir with stock (section 5).

**Replay** (`test_zones_141.c` `r145`, built as r145a: one zone, tags off, labels on; #143 C: save chunk 16 KiB, pieces
32 KiB; 10 seeds x base/heavy; `run.sh` asserts `gate fix`):

| C | Runs with refusals | Refusals (20 runs) | C peak, mean (min to max) |
| --- | ---: | ---: | --- |
| before (r142b: save during the refresh, tables whole) | 20 of 20 | 131 | 7,373,628 B (7,279,128 to 7,448,556) |
| gate only | 20 of 20 | 79 (all `netdir_build`) | 7,209,194 B |
| tables in pieces only | 20 of 20 | 564 (16,384 B `save` chunks: more held in the region while both directories live) | 7,651,147 B |
| **gate + tables in pieces (r145a)** | **0 of 20** | **0** | **7,209,412 B** (7,095,252 to 7,342,196) |

"Before" holds fewer bytes in the region because its refused requests went outside; the gate alone does not help the
rows; the pieces alone make the save fail in smaller pieces. Together: no refusal, and C's peak 164 KB lower than
before on average (base 7,391,016 -> 7,270,662 B, heavy 7,356,240 -> 7,148,162 B) with nothing served outside.

## 4. Leak owner

With r145a, the `SG145 act` rows after each `region_wipe` give the blocks the start left per activity (`live_n`,
`live_b`; `unknown_free` the frees of older blocks). On the host no run reproduces #143's about 320 blocks per start
(`leak_137` is still the +16 B static Vec of #137), so the owner is **not named and not fixed here**. Checked and
ruled out: the lab profiler's statics (`REQS` at most 128, `EVENTS` at most 512 entries: bounded), the labels
themselves (no Rust thread-local with the hook; the C label is a `__thread` byte in the task's TLS). Only the next L
series can show which activity (expected candidates by #143's pattern: `start` or `circuit`) holds the blocks.

## 5. Host tests

(filled in below)

## 6. Desk image r145a

Built, **not flashed**: `D:/t145/desk-r145a/build/sg_desk_device.bin` (6,057,232 B), SHA-256
`60e511e4b020d9c0a58e48693f25767167d29ff08ce0715b28f4cafa2484cd85`; partition table `95d476c9...` (unchanged);
bootloader `84ecb838...` (build time only, as #142 section 4; the installer does not write it); Tor archive
`D:/t145/desk-r145a/sgtor-desk.a` (`e2437487...`); log `D:/t145/build-r145a.log`; no Wi-Fi symbols linked.

- Settings as r142b, return-address tags off, labels on: `build-desk.ps1 -Out D:/t145/desk-r145a -SimpleGo D:/t101/simplego
  -Core 2b814e1 -Relay relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3 -Stacks133
  -Labels145` (pwsh 7 from PowerShell). `sdkconfig`: `# CONFIG_SIMPLEGO_TOR_ZONES_141 is not set`,
  `# CONFIG_SIMPLEGO_TOR_TAGS_141 is not set`, `CONFIG_SIMPLEGO_TOR_LABELS_145=y`, `CONFIG_SIMPLEGO_TOR_STACKS_133=y`.
- The ELF has `sgtor_label_set`, `sgtor_label_row`, the `SG145` rows (`act`, `act_misc`), the gate's reasons, `SGTDIR05`,
  `SGTCMP20`.
- Note for later lab sessions: `build-desk.ps1` copies `components/simplego_tor/rust/*.rs` (`board_smp.rs` among them)
  over the lab's `p4-tor/src/sgtor/`; board code is edited in this repo's copy, not in the lab.

**For the board session**: C (refresh under load): `SG145 act_misc.last` names the activity of any refusal;
`dir_save_deferred` rows with `reason`/`dirs_live` show how long the save waited for the swap (expected: `old directory
live` until the old directory goes, then the save; the save should no longer land 14 min after the request); B: whether
the gate's thresholds put the save off (rows say so). L: `SG145 act` after each `region_wipe` = what each start left,
by activity (`labels145.py`).
