# #160: refresh right after a cold start overflows the region, the stop waits for the save under load

Desk board COM8 only, 2026-12-20, 22:49 to about 01:00 (2026-12-21) by the PC clock (about 2 h 10 min of 3 h). Branch `feat/phone-19z5` (draft PR #45), on top of #159
(70fa34c). Lab (Arti tree `D:/t82`): `b886f5a` (r160a) on top of `e37c669` (r158b), diff in
[`lab160.patch`](../../experiments/arti-p4-desk/lab/lab160.patch). No merge, no archive. Captures stay private (runs `O160`,
`S160`, `P160`, `C1160`, `B160`). 1 KB = 1000 B.

Method for each fault, in this order: 1) what demonstrably works, 2) the exact difference to the failing run, 3) which state
changed. Then the fix and the board proof.

| Fault | Cause | Fix | Board proof |
| --- | --- | --- | --- |
| A: refresh right after a cold start overflows (C1 #159) | **Proven by measurement**: the refresh's own growth is the same as on a warm board (2.36 MB: new consensus and new partial directory next to the old one); C1 started it 363 KB higher (a fresh cold start's circuits and channels, 45 KB parse leftovers, one more runtime stack), and the region's peak always carries the store's microdescriptor index at 1.1 MB, 39 % of it empty hash buckets. The refusal was a real shortage: at the refusal the largest free block was **21,012 B** (688,128 is the next tick's figure), free in total < the 256 KiB reserve; a small refused request is served outside by rule (escape) | The index as exactly sized sorted shards plus a 32-entry tail (lab `tor-dirmgr` `storage/ram.rs`): about 0.4 MB less at every peak; nothing stored, checked or fetched changes. No architecture change needed | **C2160** (r160a): cold start, a **full** refresh asked at READY (00:16), ran 200 to 257 s: region peak **7,328,204, margin 671,796** (C1 #159: 241,672), **0 refused, 0 escapes**, `rust_outside` 0/0/0; index 698,600 B at the peak (was 1,106,200). C1160 (plain `torupdate` at READY): the refresh found nothing newer, no download: **not a proof**. P160 (`torupdatefull`, warm): 7,216,324, margin 783,676, 0/0, saved generation 4 |
| B: the stop waits for the save under load (B #159) | **Proven**: the save looked at the stop only at each 16 KiB slot chunk and 32 KiB compact block; under the load (save at the idle priority until the stop raises it) the slot's read-back alone was one 19.5 s stretch without a look (B159's own save row), the compact read-back 7.2 s; the raise does take effect (`raised_prio` 3) | The save looks at the stop for every text, before index and header, every 16 KiB of the slot read-back (a stop there erases the header just written), every 8 KiB of deflate input, in the compact export, syncs and read-back (a stop zeroes its header); meter `savegap` | Under the #115 load (30 to 75 %), r160a/r160b: slot part x3 (consensus stream): **stop 1,489 / 1,388 / 1,550 ms, `tor_stopped` 1,626 / 1,635 / 1,834 ms**, seen 169 / 13 / 3 ms after the stop; compact part: **1,525 ms, `tor_stopped` 1,693 ms**, seen 6 ms; cold start's first save (B160b): **stop 1,550 ms**, seen 24 ms (`tor_stopped` not polled by `torcancelat`: not measured). Every restart loaded the older complete slot with its compact file |

New images: **r160a** `cae11c909392fa020c0985811544029d153ff88699ad5e3e9e8348b1c6914c3b` (6,077,872 B: O160, S160, P160, C1160, C2160) and
**r160b** `f9031f4446ec2326e6be0e111b00c7f9b661dd71ebb5315b4230d0ce383cd634` (6,077,888 B: + the deflate input in 8 KiB pieces; O160b,
B160, B160b). Partition table and sdkconfig identical to r158b.

**New, not caused by #160 (B160):** the first cold start under the load got a consensus body (788,910 B on the wire) that went
through the **one-shot decoder** (`dl_decode_oneshot` 77.5 s, 2 calls; no backlog, no streamed decoder): one block of
**3,801,088 B**, the region at 7,822,868 (below the reserve), **BLOCKED 6**. This matches #158's open item (an x-zstd consensus is still
decoded in one shot into one block, about 1.07 x the text); the body's encoding itself was not printed (the start stopped before
its row), so x-zstd is inferred from the one-shot path, the wire size and the block size, not read. The first time a cache sent such a body in a capture
(#088 to #159: never). The proposal of #158 stands (decode it into pieces on the card, as #139 did for microdescriptors); not built.

## Fault A: refresh right after a cold start overflows the region (C1 of #159)

### 1. What works
P159 (`torupdatefull` on a warm board, r158b): region peak 7,414,048 B (margin 585,952), 0 refused, 0 escapes. #159's other
refreshes and every warm start: 0 refused.

### 2. The exact difference: what is live at the two peaks
Both peaks fall in the same stage of the refresh: between `verified` and `partial` (the new consensus parsed, the new partial
directory built from it and filled from the old directory, the old directory still live; `replaced` drops it 11 ms later).
The refresh's own growth is the same in both runs:

| Refresh (stages of the `update` row) | Tor heap at `request` | Heap peak (`partial`) | Growth | Region peak | Margin |
| --- | ---: | ---: | ---: | ---: | ---: |
| P159 (full, x-tor-lzma body to the card) | 4,068,576 | 6,436,716 | 2,368,140 | 7,414,048 | 585,952 |
| C1 #159 (diff, 8,632 B on the wire) | 4,431,696 | 6,793,978 | 2,362,282 | 7,758,328 | 241,672 |

The difference is the level the refresh starts from (+363 KB Tor heap). Live bytes by activity label at the region's peak
(`act` rows, `at_peak_b`; a label is where a block was made, not its owner):

| Label | P159 at its peak | C1 #159 at its peak | What it holds there |
| --- | ---: | ---: | --- |
| `none` | 1,095,308 | 34,660 | P159: the store's microdescriptor index of the warm start (made by the store's load before Tor's threads label) |
| `store` | 22,016 | 1,106,200 | C1: the same index, filled by the cold start's downloads (`md_store`) |
| `start` | 2,227,212 | 20,352 | P159: the old directory (built by the warm start) |
| `netdir_build` + `netdir_swap` | 1,324 | 1,167,740 | C1: the old directory's parts built by the cold start's rounds |
| `circuit` | 3,103,328 | 4,424,828 | both: the new consensus and partial directory (the refresh runs on the runtime's threads), the C1 old directory's microdescriptor parts added during the cold start, channels and circuits |
| `parse`, `save`, `decode` | 10,500 | 58,232 | C1: 45 KB of parse leftovers of the cold start (live before and after the refresh) |
| sum | 6,459,688 | 6,812,012 | + thread stacks (C1: 10 to 11 threads, 925,696 to 937,984 B; P159: 8 to 9, 708,608 to 913,408) |

- The decoder is **not** live at either peak (`decode` 372 B in C1, 0 in P159). The 512 KiB read-back cache **is** in force:
  C1's `start_work_released` row has `body_cache` 524,288 (set when the start's work was released, before the refresh); P159's
  decode peak was 615,420 (512 KiB + the decoder). C1's refresh was a diff (8,632 B on the wire, no consensus body decoded at
  all); the 2,199,880 B `decode` peak in C1 is the cold start's own download (2 MiB cache at a start).
- Microdescriptor index: 1.1 MB live at both peaks (`none` in P159, `store` in C1): 16 hash maps of 1,024 buckets x 65 B
  (key 32 B + slot 32 B + control byte) for about 10,000 entries (61 % used: a map doubles at 7/8 load).
- The rest of the 363 KB is what a fresh cold start still holds 76 s after READY: its download circuits and channels (C1's
  `circuit` level falls from 3.34 MB at 252 s to 3.11 MB at 432 s without any directory work), 45 KB parse leftovers, one more
  runtime thread (204,800 B stack) than P159 at its refresh's start.

### 3. Which state changed, and the refusal
Only the level the refresh starts from: no structure is in C1 that P159 does not have, nothing is twice. The refresh's peak
(two directories plus the index, the circuits and the stacks) left P159 586 KB, and C1, started 363 KB higher, 242 KB in total.

**Why a refused request escaped "while 688 KB were free"**: it did not. 688,128 B is the largest free block at the **next**
tick (252 s), after the refresh had freed its old directory. At the refusal the region's largest free block was **21,012 B**
(`refusal` = [27,860, 21,012, 0, 0]: the refused size, the largest free block at that moment, refusals a free block could
hold, class misses), and the region's free part in total was below the 262,144 B reserve (`below_reserve` 1, peak 7,758,328 =
241,672 B free in pieces of at most 21 KB). The rule (sg_tor_arena.c, #131/#137): the reserve is never held back from a
request; it only marks the start BLOCKED when the free part falls below it. A request the region's heap refuses is a real
shortage when no free block holds it (here), a class miss when one does; a small request (< 1 MiB) is then served from the
device's PSRAM and counted (`escaped`), a large one fails. **Is the rule right?** Yes, as a last resort: a refused small Rust
request would otherwise abort the device, and the escape is counted and shown (expected 0, every escape is a fault to find,
as this one was). What was misleading is #159's reading of the tick's `largest_free` as the state at the refusal; the row
with the state at the refusal is `refusal`.

### Fix
The index, not the timing: no structure of the refresh could be dropped without changing Arti's directory logic (the old
directory must stay usable until the new one replaces it), but the store's microdescriptor index had 39 % empty buckets.
`tor-dirmgr` (lab, `storage/ram.rs`, `#160`): `MdIndex` keeps its 16 shards (by the digest's first four bits), each now a
vector sorted by digest at its exact length plus a tail of at most 32 unsorted new entries, merged from the back into the
sorted part (no scratch copy; the part grows by exactly the tail). Lookups (binary search, then the tail), inserts (an existing
digest is replaced and its slot returned), removals, filters, counts and the snapshot (sorted by itself) are unchanged.
For 10,000 entries: 16 x 1,024 x 65 B = 1,065 KB before, about 640 KB plus the tails after. Nothing about what is stored,
checked or fetched changes.

Host tests (`tor-dirmgr`, lab): `md_index_sorted_same_as_map_160` (20,000 random inserts, replaces, removes and filters against
a `HashMap`, the same answers; 10,000 entries from empty use their number plus at most one tail per shard), the #110 shard test;
whole `tor-dirmgr` lab suite **68 of 68 passed**.

### Board (r160a)
| Run | Case | Refresh | Region peak (margin) | Refused / escapes | `rust_outside` | Live at the peak (labels) |
| --- | --- | --- | ---: | --- | --- | --- |
| C1 #159 (r158b) | cold start, `torupdate` at READY | diff, 8,632 B, ran 214 to 244 s | 7,758,328 (241,672) | 1 / 1 (27,860 B, largest free 21,012) | 0 / 0 / 27,860 | `store` 1,106,200, `circuit` 4,424,828, `netdir_build`+`swap` 1,167,740, `parse` 55,808 |
| C1160 | cold start, `torupdate` at READY (00:06) | **none**: held (`refresh_held` [1,0,0]), ran at 214 s and found nothing newer (the cold start at 00:04 had fetched the newest consensus): no download, no `update` row | 6,297,168 (the cold start's own) | 0 / 0 | 0 / 0 / 0 | **not a proof of A** (recorded as measured) |
| **C2160** | cold start, **`torupdatefull`** at READY (00:16) | **full** consensus (x-tor-lzma) with the cold start's directory live, held until the start's save was done, ran 200 to 257 s | **7,328,204 (671,796)** | **0 / 0** | **0 / 0 / 0** | `store` **698,600**, `circuit` 4,426,548, `netdir_build`+`swap` 1,129,632, `parse` 55,900, `none` 36,716, `start` 20,216; stacks 8 to 11 threads |
| P160 | warm board, `torupdatefull` | full, newer, saved (generation 4) | 7,216,324 (783,676) | 0 / 0 | 0 / 0 / 0 | `none` (warm start's index) 702,920 (P159: 1,095,308), `circuit` 3,272,044, `start` 2,227,460 |

C2160's refresh stages (Tor heap): request 4,063,855, verified 5,063,616, partial 6,221,201 (peak before it 6,323,765), replaced
4,125,658: a growth of 2,259,910 B, as P159 (2,368,140) and C1 #159 (2,362,282). The full refresh right after a cold start is
the heavier case of #159's C1 (a whole consensus decoded and parsed with the cold start's directory live, against a diff): it
stays 672 KB below the region's end. The index's saving at every peak: 1,106,200 to 698,600 B after a cold start (-408 KB),
1,095,308 to 702,920 B after a warm start (-392 KB). Warm starts: O160 READY 24.7 s (peak 5,558,972), O160b 33.8 s; cold
starts C1160 and C2160 READY 109.6 s and 114.5 s (runner), saved (generation 1, 34.5 s and 36.9 s); internal RAM lowest
232,868 (C2160).


## Fault B: the stop waits for the save under load (B of #159)

### 1. What works
#158's three stops under the #115 load: save joined 0.2 to 0.5 s after the stop, stop 1,440 to 1,532 ms. #159's stops without
load: 641 to 1,781 ms.

### 2. The exact difference in B159
`tor_stop.steps` of B159: loop left 779, raised 781, flushed 781, **save joined 3,026**: 2.2 s between the save thread being
raised and its end. The stop hit the first save after a cold start (its slot part); the save's own row of that boot (the
restart's first save, completed) shows what the save does under the load: 284 s in all, of which **19,510 ms reading the slot
back** after the header, and 7,201 ms reading the compact file back.

Where the save looked at the stop (r158b, `p4-tor/src/dirflash.rs`): only at each 16 KiB chunk written to the slot
(`SlotWriter::emit`) and at each 32 KiB block of the compact file (`CompactWriter::emit`). Never in: the snapshot before the
slot, the reading of microdescriptor texts from the card between two chunks (up to about 40 KB of texts, each SHA-256
checked, per 16 KiB of deflated output), the slot's read-back (the whole slot, 1 to 2.5 MB through the flash owner, SHA-256),
the compact file's syncs and header, its read-back (1.13 MB from the card), the compact export's table build and the
once-per-session compact check (1 MB read).

### 3. Which state changed
The load and where the stop fell. Under the load the save thread runs at the idle priority (by design, #098) until the stop
raises it; the stretch it is in must then end before it looks again. A stop in a long stretch (the read-back: one stretch of
up to 19.5 s at the idle priority) waits for that stretch at Tor's priority, behind the load's two priority-3 tasks and
its priority-4 task.

**Does the raise take effect?** Yes: the stop row now carries the priority each raised task has right after the raise
(`raised_prio`, `uxTaskPriorityGet`): **3** (Tor's priority) in every stop of this series. The session loop itself (at
Tor's priority) left its loop 22 to 43 ms after the stop.

### Fix (lab `p4-tor/src/dirflash.rs`, `warm.rs`, `tor-netdir` compact export; meter in `tor-llcrypto` `lab_prof::savegap`)
- The save looks at the stop: before the slot (the snapshot's end), for **every microdescriptor text**, before the index and
  before the header; the slot's **read-back** looks before every 16 KiB chunk; the compact part looks at its start, at every
  32 KiB block, every 256 rows of the export's table build and every 64 table entries, before the syncs and header, and every
  4 KiB of its read-back; the once-per-session compact check every 4 KiB.
- r160b: the consensus streams' deflate input (a card file after a cold start or refresh, a text in RAM) and every 32 KiB
  microdescriptor block go to the deflater in pieces of at most 8 KiB with a look before each (C1160 without load: 967 ms
  between two looks in the consensus part, the deflate of the card consensus between two 16 KiB slot chunks). The same text
  in the same order goes in; what is written is checked as before (SHA-256 while written, the read-back), and a load inflates
  it as any deflate stream (host tests above pass with it).
- Nothing stored is left half valid: a stop before the header leaves the slot without one (as before); a stop **in the slot's
  read-back** (the header is written) erases the header, as a failed read-back does (any read error there now does the same;
  before, a read error returned with the header in place, unverified); a stop in the compact read-back zeroes the compact
  file's header, as a failed read-back does. The older complete slot stays the one that loads (#156's rule under the one
  region), or none.
- Meter (lab rows, every board image): `savegap` keeps the longest stretch between two looks per part (snapshot, consensus,
  md_texts, index, slot_readback, commit, compact_export, compact_sync, compact_readback) since boot, the looks, and at a stop
  the ms from the stop to the look that saw it and the part. In `tor_stop` (`save_gaps`, `raised_prio`) and in every save row.
  Lab row `save_slot_done` (the slot part done: a stop can be aimed at the compact part).

Host tests (`p4-tor`, lab): `stop_160` (2 of 2): a stop at the third read of the slot's read-back ends the save with the stop
error, the meter names `slot_readback`, the new slot has no valid header, the older slot loads, the next save goes above it;
a stop set before the save leaves the older slot. **Mutation check**: with the read-back's looks removed the first test fails.
`interrupted_save_156` (2), `first_save_154` (3), `compact_118`, `compact_119`, `chunks_142`, `save_check_121`, `store_103`:
passed (r160a and again with r160b's change). `stop_153`: 3 of 3 with `--test-threads=1`; run with the default parallel threads
**1 of 3 FAILED** (`stop_ends_a_save_and_keeps_the_stored_directory`: its tests share the global stop switch, which another test
sets and clears; the save now reads it at every text, so it meets the other test's stop sooner); recorded as measured. `md_123`: 3 of 4, **`changed_byte_refused_as_stock_refuses` FAILED** at its precondition (the private
directory copy's first 3,000 texts are 854,413 B on the card, the test wants more than 1 MiB); the test touches only the card
file path (`MdFile`), which #160 does not change; recorded as measured. `tor-netdir` lab suite: 50 of 50.

### Board
| Case (run, image) | Load (CPU rows) | Where the stop fell | Seen after the stop (ms) | Stop (ms, rc 0) | `tor_stopped` (ms) | `steps` (ms): loop left, raised, flushed, save joined, row, owner, client, task, runtime, thread end | `raised_prio` | Restart |
| --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |
| B159 for comparison (r158b) | 52 to 57 % | first save after a cold start, slot part | (no meter) | 3,800 | 4,285 | 779, 781, 781, 3,026, 3,216, 3,216, 3,217, 3,221, 3,429, 3,624 | (no row) | cold |
| S160 1: `torsavenow` + 5 s (r160a) | 38 to 73 % (idle 0 to 16 %) | slot part, consensus stream | 169 | **1,489** | **1,626** | 31, 34, 543, 791, 1,042, 1,042, 1,042, 1,047, 1,253, 1,328 | [3] | warm, older slot (gen 1) with compact |
| S160 2: + 12 s | same | slot part, consensus stream | 13 | **1,388** | **1,635** | 22, 23, 499, 722, 945, 946, 946, 950, 1,154, 1,248 | [3] | same |
| S160 3: + 20 s | same | slot part, consensus stream | 3 | **1,550** | **1,834** | 43, 45, 547, 789, 1,030, 1,031, 1,032, 1,037, 1,243, 1,359 | [3] | same |
| S160 4: 1 s after `save_slot_done` (slot part 143.4 s under the load) | same | **compact part** (export) | 6 | **1,525** | **1,693** | 32, 39, 539, 789, 1,090, 1,090, 1,093, 1,097, 1,306, 1,386 | [3] | warm, **older slot gen 1 with its compact file**; the new slot (gen 2) "no compact file (older slot with one first)" |
| B160b: cold start under load, stop 90 s after READY (r160b) | 30 to 75 % | the first save, slot part, consensus stream | 24 | **1,550** | not measured (`torcancelat 0` does not poll it) | 37, 39, 550, 837, 1,096, 1,096, 1,099, 1,102, 1,309, 1,389 | [3] | none (start budget used up); `dir_save_cancelled`, no slot written |

S160's last forced save under the load completed: generation 3, slot part 131.8 s, compact 33.1 s (read-back 8.1 s).

The meter (longest stretch between two looks since boot, wall time; under the load the save runs at the idle priority until
a stop raises it):

| Part | C1160 / C2160: a cold start's save, no load (r160a) | S160 under the load, 5 saves (r160a) | B160b under the load (r160b) |
| --- | ---: | ---: | ---: |
| snapshot (before the slot) | 363 / 580 | 4,905 | 22,408 |
| consensus | **967 / 1,120** | 2,000 | 2,735 |
| md_texts | 250 / 306 | 1,688 | (not reached) |
| index | 128 / 103 | 695 | |
| slot_readback (was one stretch: 3.1 to 19.5 s) | 66 / 70 | 1,156 | |
| commit | 42 / 41 | 249 | |
| compact_export | 251 / 391 | 3,854 | |
| compact_sync | 58 / 59 | 575 | |
| compact_readback (was one stretch: 1.5 to 8.1 s) | 200 / 62 | 667 | |

What the stretches are: with no load they are the work itself (C1160: the consensus part, the card consensus file deflated,
967 ms between two chunks: the reason for r160b's 8 KiB pieces); under the load they are mostly waiting at the idle priority
(the snapshot's 4.9 to 22.4 s and the compact export's 3.9 s are the save thread getting 0 to 16 % idle CPU, not work). After
the stop raises the thread, a stretch ends after the rest of its work: the stops were seen **3 to 169 ms** after they were set.
What remains of a stop under the load is not the save: Guard state flush 0.5 s (flash), the large `tor_stopping` row 0.25 s,
the runtime's 200 ms shutdown wait, and after the stop returned 0.09 to 0.20 s until the idle task freed the ended tasks.

**Not met / open:**
- The meter's worst stretch with the load at the idle priority can hide work up to the no-load figures above: after r160b the
  largest no-load stretch left is the snapshot's (363 to 580 ms, the store's export and sort under its lock, one piece) and the
  compact export's table build (251 to 391 ms). A stop landing at the start of one of these under the load ends it at Tor's
  priority; the case was not provoked on the board (the series' stops fell in the consensus stream and the compact export).
- `tor_stopped` in the cold case (B160b) was not measured (the plan ended with `torcancelat 0`; the 4th cold start was used,
  no restart). The stop itself: 1,550 ms.
- Task-wdt reports (IDLE0 starved, not resets) under the load: S160 3, B160 4, B160b 5; none without the load.

## Board series
Images installed with the lab installer and `--hold` (`board092.py install`, PASS: identity, 32 MiB flash, nvs_keep, phy_init and the core
NVS unchanged). Every new image's first boot watched to READY (O160: 24.7 s, O160b: 33.8 s): no panic, no stack overflow, no boot
loop. COM8 only; COM14 not touched. `run092.py` boot budget 242 -> 248; ledger 238 -> 244 (6 entries: O160 twice: the first
console stopped at a missing `identity.json` after the entry was booked, before it opened the port, no boot; C1160, C2160, O160b,
B160).

| Run | Image | Plan | Starts | Result | Refused / escapes | Region peak (boot) | Internal RAM lowest | Task-wdt |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: |
| O160 | r160a | install `--hold`, `comreset`, first boot | 1 warm | READY 24.7 s (slot 0 generation 1 with compact) | 0 / 0 | 5,558,972 | | 0 |
| S160 | r160a | load on, `torsavenow` + stop at 5, 12, 20 s, `torsavenow` + stop 1 s after `save_slot_done`, last `torsavenow` | 4 warm (restarts) | 4 stops rc 0 (table above), every restart the older slot with its compact file, READY 109 to 152 s under the load; last save done (gen 3) | 0 / 0 | 6,819,168 | 217,084 | 3 |
| P160 | r160a | `torupdatefull`, 10 min | none | full consensus, newer, saved (gen 4) | 0 / 0 | 7,216,324 | | 0 |
| C1160 | r160a | `sdformat16`, cold start, `torupdate` at READY | 1 cold | READY 109.6 s (runner), saved (gen 1); the refresh found nothing newer | 0 / 0 | 6,297,168 | | 0 |
| C2160 | r160a | as C1160 with `torupdatefull` at READY | 1 cold | READY 114.5 s, saved (gen 1), full refresh 200 to 257 s | **0 / 0** | **7,328,204** | 232,868 | 0 |
| O160b | r160b | install `--hold`, `comreset`, first boot | 1 warm | READY 33.8 s (compact load used) | 0 / 0 | 5,559,176 | | 0 |
| B160 | r160b | `sdformat16`, load on, cold start | 1 cold | **BLOCKED 6** at 148.6 s: one-shot consensus decode, one block of 3,801,088 B (see above); runner stopped | 0 / 0 (region: below the reserve once) | 7,822,868 | | 4 |
| B160b | r160b | same boot: load on, `torarenastop` (stop the blocked session, wipe, cold start), stop 90 s after READY | 1 cold | READY 347.5 s under the load (consensus x-tor-lzma, streamed), first save stopped (table above) | 0 / 0 | (boot: 7,822,868 from B160) | 211,748 | 5 |

Starts: **4 cold** (C1160, C2160, B160, B160b) of 4, **6 warm** (O160, S160 x 4, O160b) of 6. Not done for lack of starts: a
restart after B160b's stopped first save (#158 and #159 showed it cold, as it must be). COM8 is back on **r113a with `--hold`**
(install PASS, not booted).

| Expected | Result |
| --- | --- |
| A: a refresh right after a cold start inside the region, 0 refused, 0 escapes | **met** with a full refresh (C2160: margin 671,796, 0/0); the plain refresh case (C1160) **INCONCLUSIVE** (nothing newer to fetch) |
| A: the 512 KiB decoder cache in force for the refresh | **met** (`body_cache` 524,288 in C1160 and C2160 before the refresh; the decoder is not live at either peak) |
| B: stop within 2 s under the load in the slot part (3 x) and the compact part (1 x) | **met**: 1,388 to 1,550 ms; `tor_stopped` 1,626 to 1,834 ms |
| B: stop within 2 s in a cold start's first save under the load | stop **met** (1,550 ms); `tor_stopped` **not measured** |
| B: an ended save leaves the older complete slot or none | **met** (4 warm restarts on the older slot with its compact file; host test for a stop after the header) |
| full refresh probe still 0 refused / 0 escapes | **met** (P160, and C2160 right after a cold start) |
| every first boot to READY, no panic | met |
| refused 0, escapes 0 in every run | **met**; but B160 stopped BLOCKED (region below the reserve) on a one-shot consensus decode, #158's open item |

## Rules
- Security checks, request headers, the frozen transport API: unchanged. The index holds the same entries and answers the same
  lookups (host test against a `HashMap`); the save writes and checks the same bytes; a stop never leaves a header on an
  unverified slot. Public headers unchanged; `sgtor_task_raise` (component-internal) now returns the priority it set.
- `upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch` untouched.
- No stored directory, compact file, key, guard state, relay id, address or capture in this change, its logs or this report.
- No eFuse, Secure Boot or flash encryption action; no erase-flash; guard state not touched; COM14 not touched.

## Time
22:49 to about 01:00 by the PC clock: about 2 h 10 min of 3 h. Two board builds (r160a 23:10 to 23:14 after a first attempt
that failed to compile, r160b 00:13 to 00:18; pwsh 7 from PowerShell, `build-desk.ps1 -Out D:/t160/desk-r160X -SimpleGo D:/t101/simplego
-Core 2b814e1 -Relay relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3 -Stacks133
-Labels145 -Gens150`, settings as r158b). No wait for a network event longer than 20 minutes (longest: B160b's READY, 6.9 min).
Temporary target dir `D:/t160/tgt-host` deleted; the image folders `D:/t160/desk-r160a` and `D:/t160/desk-r160b` stay.

## Follow-ups
- **x-zstd consensus decoded in one block** (B160: BLOCKED 6 on a cold start under the load, one block of 3,801,088 B). #158's
  proposal (decode it into pieces on the card) is now needed, not hypothetical.
- The snapshot step (the store's export and sort under its lock, 363 to 580 ms without load) and the compact export's table
  build (251 to 391 ms) are the save's longest remaining stretches between two looks; a stop under the load at their start is
  not yet measured.
- `tor_stopped` of a stop in a cold start's first save under the load (B160b: not polled).
- `stop_153`'s tests share the global stop switch: run it with `--test-threads=1`, or give the switch a test guard.
