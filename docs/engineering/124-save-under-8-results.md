# #124 results: the save after a cold start, the refresh and the cold peak under 8 MB; the archive's gate measured

Assignment: [#124](124-save-under-8.md). COM8 only (COM14 not touched). Desk images r124a (lab `59e3cc9`) and
r124b (lab `997482c`), both with the settings of r123a/b: XIP off, exit path off, the home relay's onion,
Phone-like heap of 12,288 KiB with the largest free block outside the region 983,040 B, 7 MiB region, Tor at
priority 3, the desk card FAT16 with 16 KiB clusters. Lab: [`lab124.patch`](../../experiments/arti-p4-desk/lab/lab124.patch)
against "lab123 state (r123b)" (`d48be48`). 1 MB = 10^6 bytes. Times of day are local (UTC+1).

## Result

| | |
| --- | --- |
| Common cause (steps 1 to 3) | **Found and fixed.** The compact directory's policy table found a policy by the address of its interned value; parsed microdescriptors on the board do not share it, so every directory built from downloaded texts held one entry per microdescriptor: **14,732 entries for 185 values** in #123's refresh run, about 0.8 MB of Tor's heap and 15,000 blocks. Now found by value (stock's equality): 185 for 185; side-by-side 0 differences (section 1) |
| Step 1: refresh regression | **Cause:** #123's refresh ran after a cold start (a directory built from texts: base +0.77 MB), and its first new value copied the whole 14,732-entry table while both directories lived (+1.0 MB from "partial" to "replaced"; #121, after a warm start: +0.24 MB). **Fix:** the table by value. **Refresh under the load: INCONCLUSIVE** on the board (two waits, no refresh applied: section 6); the cause and the fix stand on the attribution of #123's rows, the measured tables (185 for 185 after a cold start) and the host side-by-side |
| Step 2: save after a cold start | **Attributed:** #123's save totals counted the save's place twice (corrected 8.36 to 8.82 MB); the rest was the policy table and, under the load, the last microdescriptor responses parsed beside the save (+0.73 / +0.95 MB). **Fixes:** the table, and a due save waits for the missing microdescriptors (at most 300 s). After cold A (no load): **7.37 MB, met**. After cold C (load): **8.10 MB, not met** (0.10 MB over; its own growth only +0.18 MB, the base of the start is higher). After cold B: **not measured** (r124a's save wait never let the save go ahead while microdescriptors stayed missing: found on the board, fixed in r124b, archive 0.124.0 withdrawn) (section 2) |
| Step 3: cold start without load | **Attributed:** seven microdescriptor responses of about 240 KB alive together (a free network and CPU complete Arti's parallel requests at once) above a base that held the policy table. **7.17 MB, met** (#123: 8.48 MB) (section 3). The same responses reappeared in **cold C under the load with a fast network: 8.12 MB, not met** (section 3a; the lever needs a cold start, the budget's three were used) |
| Step 4: the archive's gate as shipped | Measured once (cold B, r124a = the archive's gate, no reactor gate): READY **426.0 s** after `torgo` (#122: 309.6 s; r123a: 457.3 s; r123b: 304.9 s), gate **5,730 ticks / 1,151 sleeps**, **10** `task_wdt` reports (no target); directory phases as r123b's except the microdescriptors' last attempts, the relay link after READY 103.3 s (section 4) |
| Step 5: host tests | **PASS:** side-by-side 5 of 5, 0 differences (with the new `policies_by_value_124`); the mutation and cut cases of #121 to #123; p4-tor 23 test files; tor-dirmgr 64; tor-consdiff 19 (section 5) |
| Step 6: board | Cold A (no load) READY 84.9 s, saved; cold B (load) READY 426.0 s, save held (bug); cold C (load, r124b) READY 293.2 s, saved; a warm start from cold C's save READY 31.1 s after boot (6.92 MB, met); the refresh under the load **INCONCLUSIVE** (two waits, no refresh); **Region during every start: 0 B**; internal RAM lowest **188,596 B** (section 6) |
| Step 7: region | Unchanged: the save's span at most **1,525,312 B**; allowed about **4.25 MiB** with today's layout, 1.5 MiB with one place for the save; kept at 7 MiB (section 7) |
| Archive 0.124.1 | 64,978,508 B, SHA-256 `cdd62012fd3d1a547d5d8d4be62c982f08c34e911acc45a576d06290bbab7d9f`, pinned; no lab export; Phone link check **PASS** (build only). 0.124.0 (`430291985c4a1b7bdd640e4a92b63e666524d63fa368d0cd499dc083396d7f9b`) built, pinned and **withdrawn** (the save-wait bug). Both have the table by value, the save wait and the archive's gate (no reactor gate) |

## 1. The common cause: the directory's policy table (steps 1 to 3)

**Found by A/B of #121's and #123's rows** (`update` stages, `mem_tor` blocks and largest live blocks,
`dir_saved.compact.tables`):

| | #121 t121b (refresh after a warm start) | #123 t123c (refresh after cold C) |
| --- | ---: | ---: |
| Tor's heap outside before the request | 4,185,935 | 4,956,470 (+0.77 MB) |
| Live blocks at rest | 3,115 | 18,586 (+15,471) |
| Policy table: entries / distinct values | 360 / 184 | **14,732 / 185** |
| Heap at "partial" (the new directory filled beside the old one) | 6,301,588 | 7,116,854 |
| Peak before "replaced", time from "partial" | 6,543,748, 1.1 s | **8,121,267, 9.6 s** |
| Largest live blocks at the peak | 807,920 + 807,440 (the two directories' rows), 294,912, ... | 809,360 + 809,040, 294,916, then pairs of 210, 147 and 113 KB |

- **The table.** The compact directory (`tor-netdir` `compact.rs`, lab since #117) keeps each microdescriptor's
  exit policies as an index into a table of distinct values. It found a value by the **address** of its interned
  `Arc`. On the board, parsed microdescriptors do not share their interned policies (#119 saw 14,713 entries for
  185 values), so a directory **built from downloaded texts** held one table entry and one live allocation per
  policy: 12,541 to 14,732 entries for 171 to 185 values in #123's runs, about 0.8 MB of Tor's heap and some
  15,000 small blocks. A directory loaded from the compact file (every warm start since #118) holds each value
  once; that is why #121's refresh, after a warm start, did not show it.
- **The refresh (step 1).** #123's refresh ran on cold C's directory, built from texts: its base was 0.77 MB
  higher, and the new directory starts by sharing the old one's tables (`Arc`), so the first new value a new
  microdescriptor brought made `Arc::make_mut` copy the whole 14,732-entry table and its index while both
  directories lived: the 9.6 s from "partial" to "replaced" carried 1.0 MB more (#121: 0.24 MB). Together:
  9.47 MB instead of 7.89 MB.
- **The save right after a cold start (step 2)** and **the cold start's peak (step 3)** sat on the same base.

**The fix** (lab `59e3cc9`, `compact.rs`): the table's index is keyed by the policy **value**
(`HashMap<Intern<PortPolicy>, u32>`; `PortPolicy`'s equality and hash are stock's). A row's policy is the table's
first equal value, so every answer is unchanged; the microdescriptor's own copy is freed with the parsed
document. Measured (`dir_saved.compact.tables`): cold A **185 entries for 185 values** (#123: 13,130 for 176),
live blocks at rest after cold A 3,981 (#123: 19,275 at rest after cold B).

Host proof: the side-by-side test `policies_by_value_124` gives every microdescriptor of Arti's test network its
own policy allocations (80 allocations, 3 values, as on the board): the table holds **3**, and the directory
answers as stock's in 25,224 checks, **0 differences**; the whole side-by-side suite, 0 differences (section 5).

## 2. The save right after a cold start (step 2)

**#123's save totals counted the place twice.** `dir_saved.save_heap.peak` is the window peak of Tor's whole heap,
and the save place's blocks are in it (`alloc.rs`: `place_alloc` adds to `CURRENT`); #121 used the heap outside
the region during the save (`place.normal_peak`), #123 used `save_heap.peak` and added the place again. Corrected
with #121's method (place peak + `place.normal_peak` + C heap + stacks):

| #123 save | Place peak | Heap outside: at the save's start, peak | **Total, corrected** | #123 reported |
| --- | ---: | ---: | ---: | ---: |
| after cold A (no load) | 1,394,800 | 5,261,496, 5,618,050 (+0.36 MB) | **8,362,790** | 9,630,032 |
| after cold B (load, r123a) | 1,394,800 | 5,343,783, 6,075,446 (+0.73 MB) | **8,819,486** | 9,974,532 |
| after cold C (load, r123b) | 1,394,800 | 5,026,753, 5,979,602 (+0.95 MB) | **8,724,078** | 10,043,769 |
| after the refresh (t123c) | 1,395,696 | 5,431,664, 5,698,142 (+0.27 MB) | **8,443,514** | 9,672,672 |

Still over 8 MB. **What Tor held at that moment:** the region only the save's place (1.39 MB of texts in use,
span 1.53 MB); outside it the base of the start (two rows blocks of 0.8 MB each while the snapshot is built, the
microdescriptor index, circuits and buffers) **with the policy table's 0.8 MB** (section 1); and, under the load,
**the last microdescriptor responses**: the save started 20 s after READY, while Arti still fetched the last
1,500 microdescriptors (`mdcard` 8,613 at READY, 10,113 by the save's end), so their texts and parse came on top
of the save (+0.73 / +0.95 MB above the save's start, against +0.13 to +0.42 MB for saves with nothing arriving:
#121's and #123's warm and refresh saves). Stacks 1,253,376 B, C heap about 96 KB.

**The fixes:**

1. The policy table by value (section 1).
2. **A due save waits for the missing microdescriptors** (`p4-tor/src/warm.rs` `save_due`, `md_hold`, used by the
   desk and the Phone package alike): while the directory in use misses microdescriptors (stock's
   `MdReceiver::n_missing`), a due save is held, at most **300 s** from its first held check; a directory without
   missing microdescriptors ends the wait (Arti's "Directory is complete" also wakes the snapshot thread at once).
   Forced saves (the legacy migration) do not wait. Row `dir_saved.md_wait`: [checks held, the last wait in ms,
   microdescriptors still missing when the save went ahead, saves that went ahead at the limit]. No check is
   changed or skipped: the save is the same save, later.

**A bug found on the board and fixed (r124b, lab `997482c`).** The snapshot thread asks `save_due` and then
`maybe_save` asks it again; r124a's go-ahead at the limit also reset the wait, so the second question started a
new one, and **a save never went ahead while microdescriptors stayed missing**. Cold B (r124a) hit it: Arti gave
up on its last 1,500 microdescriptors after three attempts (`Unable to advance downloading state ... missing
1500`; 98 of 113 connections failed under the load), and its save stayed held (13 checks, 0 saves) for 25 minutes.
The archive 0.124.0 had been built with it: **withdrawn**, replaced by 0.124.1. Fixed: a wait that reached the
limit stays reached for both questions of a round and ends at the save itself (`md_wait_end`). The host test
`save_wait_124` covers the rule (limit, completion, a new wait after a save).

A consequence found on the way: with cold B's directory never saved, its consensus file and microdescriptor
file stayed open on the card, and a requested refresh failed three times with "could not create the refresh
file" (the desk's card mount allows 4 open files, #122). With the save going ahead after at most 300 s this
does not arise in normal operation (the next consensus comes an hour later); the open-file limit is named as a
follow-up.

**Measured** (Tor's total during the save = the place's peak + the heap outside at its peak + the C heap at its
peak + the stacks; `save_heap.peak`, the whole heap at its peak, shows whether the two peaks fell together):

| Save | Run | Wait (`md_wait`) | Place peak / span | Heap outside: start, peak | Whole heap peak | **Total** | 8 MB |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| after cold A (no load, r124a) | t124a | none needed: [0, 0, 0, 0] | 1,394,240 / 1,525,312 | 4,542,624, 4,625,772 (+0.08 MB) | (row cut in the capture) | **7,369,952** | **met** (#123: 8,362,790 corrected) |
| after cold B (load, r124a) | t124b | held, never went ahead (the bug above) | - | - | - | **not measured** | - |
| after cold C (load, r124b) | t124f | 10 checks, **303.8 s**, went ahead at the limit with 1,093 still missing in the directory in use | 1,392,560 / 1,523,632 | 5,180,461, 5,357,999 (+0.18 MB) | 6,750,559 (= the two peaks at once) | **8,100,407** (8,003,935 without the C heap, which is a start's decoder peak) | **not met** (0.10 MB over; #123: 8,724,078 corrected) |

- The wait did what it was for: cold C's save grew 0.18 MB above its start (#123's saves under the load: +0.73
  and +0.95 MB); the policy table held 176 entries for 176 values.
- What keeps cold C's save over: its **base**. At the save's start Tor's heap outside the region was 5.18 MB
  (cold A's save: 4.54 MB): the start under the load left more behind (cold C's peak, section 3a), and the
  snapshot's vectors outside the place. The place's 1.39 MB and the stacks' 1.25 MB are fixed costs.
- **Open:** the directory in use (`current_netdir`, read live) still missed 1,093 microdescriptors when the wait
  ended, although the store had written 10,093 texts to the card by then (Arti's next attempt keeps the ones it
  fetches in its own directory until that is complete; not settled). So the wait ended at its limit, not at
  completion; the compact file then held 9,000 rows.

## 3. The cold start without the load (step 3)

**Why it was above the loaded case (#123: 8.48 against 7.33 / 7.42 MB):** at cold A's peak (7,131,049 B) the
largest live blocks were the rows (809,040), two index blocks (671,744 and 454,808) and **seven blocks of about
240 KB**: microdescriptor responses (text and its parse) arriving together. Without the load the network and both
cores are free, so Arti's parallel microdescriptor requests complete at the same time; under the load the
CPU-starved runtime takes them one after another (peaks 6.08 / 5.98 MB). Under both sat the policy table, which
grows with every parsed microdescriptor (13,130 entries at cold A's save: about 0.7 MB at the peak).

**After the fix (no other change; Arti's download parallelism unchanged):** cold A's peak outside the region
**5,822,947 B** (-1.31 MB), largest live blocks at the end 808,640 (rows), 646,912 and 550,720 (made at the
warm-up), 207,972; live blocks at rest 3,981 (#123: 19,275 after cold B). READY 84.9 s after `torgo` (#123: 86.6 s).
**Total 7,172,887 B: met** (0.83 MB to spare).

## 3a. Cold C under the load: the same peak, now under the load (r124b)

The fixed image's cold start under the load (t124f) met a fast network: all 9,000 microdescriptors to READY arrived
in 90 s (cold B: 1,500 never came, 98 of 113 connections failed). Its peak outside the region was **6,773,181 B**,
with the same picture as #123's cold A without load: rows 807,440, 671,744, 454,040 and **seven blocks of about
240 KB** (microdescriptor responses alive together while the CPU-starved runtime worked through them; the heap
rose from 4.7 MB at 3,000 texts to 6.2 MB at 5,000 and fell back to 5.2 MB by 8,000). **Total 8,123,029 B: not met**
(0.12 MB over). The lever is the number of microdescriptor responses alive at once (Arti's download parallelism, or
holding a response until the one before it is parsed); it needs a cold start to measure, and the budget's three
were used (cold A, cold B, cold C), so it is a follow-up, not shipped unmeasured.

## 4. The archive's idle gate as shipped (step 4)

r124a's gate is exactly the archive's: the C side of r123b (1 s starved, at most one sleep per thread per 100 ms,
`sg_tor_threads.c`) at r123a's yield points; the reactor gate of r123b was removed from the lab (it was never in the
archive). One cold start under the load (cold B, t124b), no target:

| Cold start under the load | #122 (cold B) | r123a cold B: eager gate (0.4 s, every yield point) | r123b cold C: spaced gate, also in the reactors | **r124a cold B: the archive's gate** |
| --- | ---: | ---: | ---: | ---: |
| READY after `torgo` | 309.6 s | 457.3 s | 304.9 s | **426.0 s** |
| `torgo` to the consensus phase | - | 12.0 s | 11.4 s | 11.8 s |
| Consensus phase (`dir_consensus` to `dir_certs`) | - | 294.9 s | 136.6 s | **145.5 s** |
| Microdescriptor phase (`dir_microdescs` to bootstrap 100 %) | - | 45.8 s | 54.1 s | **103.6 s** |
| Bootstrap 100 % to the first circuit | - | 51.9 s | 53.2 s | 51.2 s |
| First circuit to READY (the relay link over its onion) | - | 44.1 s | 40.1 s | **103.3 s** |
| Gate: ticks slept / sleeps | - | 29,676 / 6,108 | 11,070 / 2,260 | **5,730 / 1,151** |
| `task_wdt` reports (IDLE0) | 14 | 2 | 6 | **10** (7 between 68 and 188 s after boot, 1 at 233 s, 2 at 379 and 399 s) |
| Tor's heap outside the region, peak (start and save; r124a: no save ran) | 8,581,888 | 6,075,446 | 5,979,602 | **4,956,797** |
| Internal RAM, lowest | 179,124 | 181,692 | 187,268 | 188,596 |

Phase times from the `SG96` phase rows and the last `bootstrap` row (#123 measured its phases differently, so
#122's column has READY and the counts only). The gate slept about half as often as r123b's (no reactor gate). The
consensus phase took as long as r123b's; the microdescriptor phase took twice as long (Arti's attempts for the last
1,500 failed: 98 of 113 connections failed, section 2), and the relay link after Tor was ready took 103.3 s
against 40 to 44 s (the SMP relay over its onion address). As measured; one start, so no ranking of the gates
follows from it.

## 5. Host tests (step 5)

| Test | What | Result |
| --- | --- | --- |
| Side-by-side suite (`lab117/side-by-side.ps1`) | stock tor-netdir against the compact one; private: streamed 1,772,469, refresh 1,291,389, cold 1,570,981, compact 3,812,234 checks (10,656,518 in all); generated networks 125,880 / 121,056 / 125,862 | **PASS, 0 differences** (5 of 5; the counts are #123's) |
| `policies_by_value_124` (new, in the suite) | every microdescriptor of Arti's test network with its own policy allocations (80 allocations, 3 values, as on the board) | **PASS**: table 3 entries for 3 values; 25,224 checks against stock, 0 differences |
| `save_wait_124` (new, p4-tor) | `md_hold`: no wait with nothing missing; a wait from its first check; at the limit the save goes ahead and stays allowed; completion ends the wait; a later wait starts anew | **PASS** (also after r124b's fix) |
| Mutation and cut cases of #121 to #123 (p4-tor) | `refresh_121` (a changed base byte refused by the base's digest), `stream_120` (stock's verdicts on changed documents), `cold_122` (the cold body file against stock), `md_123` (card against RAM 0 differences, a changed byte refused 40 of 40, a cut download never filed, changed between write and read refused 20 of 20) | **PASS** |
| Regression, p4-tor (`--features host-compact`, 23 test files) | #123's 22 (`arena_114` to `xz_099`, with `store_103`) and `save_wait_124` | **PASS** (after r124b's change: `save_wait_124`, `save_check_121`, `save_place_120` run again, PASS) |
| Arti's own tests in the lab | tor-dirmgr `--lib` (lab features) 64; tor-consdiff 19 | **PASS** |

## 6. Board (step 6)

Images r124a (runs t124a, t124b, t124c) and r124b (runs t124f, t124g, t124h), each installed with `--hold` and
started by `comreset`; every first boot watched (r124a: READY 32.4 s after boot; r124b: its hold row, then cold C;
no panic). Phone-like heap (the largest free block outside the region **983,040 B** in every sample), 7 MiB
region, the #115 load (`cpusample on`, `dispload on 3000 15000`) where named. Runner
[`series124.py`](../../experiments/arti-p4-desk/series124.py), summaries
[`sum124.py`](../../experiments/arti-p4-desk/sum124.py). Cold starts: Tor stopped (`torcancelat 0`), `sdformat16`
(the card's store cleared and the card formatted again; guard state untouched), then a boot that holds for `torgo`.

| | Cold A (no load, r124a) | Cold B (load, r124a) | Cold C (load, r124b) | Warm from cold C's save (r124b) | #123 cold A / cold C |
| --- | --- | --- | --- | --- | --- |
| READY after `torgo` | **84.9 s** | **426.0 s** | **293.2 s** | 31.1 s after boot | 86.6 s / 304.9 s |
| **Region during the start** | **0 B** | **0 B** | **0 B** | **0 B** | 0 B / 0 B |
| Region at all | the save's place (after READY) | none (no save ran) | the save's place | none | the save's place |
| Tor's heap outside the region, peak | 5,822,947 B | 4,956,797 B | 6,773,181 B | 5,664,728 B | 7,131,049 / 5,979,602 B |
| C heap, peak | 96,564 B | 96,496 B | 96,472 B | 308 B | 96,564 / 96,300 B |
| Policy table at the save (entries / values) | 185 / 185 | - | 176 / 176 | - (9,000 rows from the compact file, 1,093 from texts) | 13,130 / 176; 12,574 / 171 |
| Saved | **yes** (4.0 s for the compact file; place peak 1,394,240 B, span 1,525,312 B) | **no** (held: section 2) | **yes** (after the 303.8 s wait; place peak 1,392,560 B, span 1,523,632 B) | - | yes / yes |
| Internal RAM, lowest | 213,708 B | 188,596 B | 188,644 B | 225,260 B | 216,364 / 187,268 B |
| `task_wdt` reports | 0 | 10 | 4 | 0 | 0 / 6 |
| Panic, unexpected boot | none | none | none | none | none |

r124a's first boot (warm from #123's store, t124a): READY 32.4 s after boot, Tor's heap outside 5,423,251 B (total
6,773,175 B with C heap and stacks), 0 reports.

**Refresh under the load: INCONCLUSIVE.** Two waits, as allowed:

| Wait | Session | Board | Requested | Outcome |
| --- | --- | --- | --- | --- |
| 1 | t124c | r124a after cold B (directory built from texts, never saved) | 18:12, under the load | **no refresh**: Arti could not fetch a consensus in three rounds of three attempts, and three times "could not create the refresh file" (cold B's unsaved consensus and microdescriptor files still open on the card; section 2); stopped after 9 minutes |
| 2 | t124g | r124b after cold C (directory built from texts, saved) | 19:05:35, under the load | **no refresh** in 20 minutes: 14 or more rounds of three attempts ended in "Unable to advance downloading state ... Downloading a consensus", no consensus response came back (no `dl_trace` row; Arti asks only for a consensus newer than its own, from 18:00), and the two `update` rows of the session only repeated cold C's own start record |

Neither wait gave a refresh to measure, so the refresh's total against 8 MB is not measured in #124. What stands:
the cause (section 1) from #123's rows, and the fix's effect on what the refresh started from: after a cold
start the policy table now holds 176 to 185 entries (#123: 14,732), so a refresh's copy of it is a few KB. The
base before the request, however, was **4.50 MB** after cold B (t124c) but **5.16 MB after cold C** (t124g; 6,088
live blocks), above #123's t123c (4.96 MB) and #121's t121b (4.19 MB): what cold C's start left behind outside the
table is not attributed, so whether a refresh after it fits in 8 MB is open.

## 7. Region and the 8 MB target

**What the region holds now:** as #122 and #123, nothing during any start or refresh; only the save uses the text
place, with a span of at most **1,525,312 B** (cold A), 1,523,632 B (cold C).

**The size the measurements allow** (not changed, as asked): unchanged from #123: with today's fixed layout (a
text place and two list places of 1,441,792 B) the text place must hold the save's span, **about 4.25 MiB**
(4,456,448 B: a text place of 1,572,864 B and the two list places); with one place for the save, **1.5 MiB**
(1,572,864 B). Kept at 7 MiB.

**Tor's actual use per case** (as #117 to #123: the region's peak in use, Tor's heap outside the region at its
peak, the C heap at its peak, and #115's figure for all of Tor's thread stacks, 1,253,376 B; the saves as in
section 2):

| Case | Run | Region in use | Heap outside, peak | C heap | Stacks | **Total** | 8 MB (8,000,000 B) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| **Cold start, no load** | t124a cold A | **0** | 5,822,947 | 96,564 | 1,253,376 | **7,172,887** | **met** (#123: 8,480,989) |
| **Save right after cold A** | t124a | 1,394,240 | 4,625,772 | 96,564 | 1,253,376 | **7,369,952** | **met** (#123 corrected: 8,362,790) |
| **Cold start under the load** (archive's gate) | t124b cold B | **0** | 4,956,797 | 96,496 | 1,253,376 | **6,306,669** | **met** (1,500 microdescriptors never came) |
| Save right after cold B | t124b | - | - | - | - | not measured | - (held: the bug of section 2) |
| **Cold start under the load** (r124b) | t124f cold C | **0** | 6,773,181 | 96,472 | 1,253,376 | **8,123,029** | **not met** (0.12 MB over) |
| **Save right after cold C** (load) | t124f | 1,392,560 | 5,357,999 | 96,472 | 1,253,376 | **8,100,407** | **not met** (0.10 MB over; 8,003,935 without the C heap) |
| Warm start, r124a's first boot | t124a | 0 | 5,423,251 | 96,548 | 1,253,376 | 6,773,175 | met |
| **Warm start from cold C's save** | t124h | **0** | 5,664,728 | 308 | 1,253,376 | **6,918,412** | **met** (#123: 6,963,349) |
| Refresh under the load, and its save | t124c, t124g | - | - | - | - | not measured | **INCONCLUSIVE** (section 6) |

## Against the four criteria

| Criterion | Now | Status |
| --- | --- | --- |
| (1) All of Tor's PSRAM, stacks included, at most 8 MB in one region, every case | cold without load 7.17 MB and its save 7.37 MB (met); cold under the load 6.31 MB (cold B) and **8.12 MB (cold C)**; the save after cold C **8.10 MB**; the refresh under the load not measured (INCONCLUSIVE); region 0 B during every start | **not met** for the cold start under the load with a fast network (cold C) and its save, by 0.12 and 0.10 MB; not met as "one region" (the heap is outside) |
| (2) Cold start and refresh clean 100 of 100 on the Phone | not measured here (desk: 3 cold starts READY; 2 of 3 saved, the third held by the bug fixed in r124b) | open |
| (3) UI 60 fps, never below 50 | desk load model only; not measured on the Phone | open |
| (4) Internal RAM never below 100 KB | lowest 188,596 B (cold B under the load) | met on the desk |

## Checks

| Check | Result |
| --- | --- |
| Host: side-by-side 5 of 5 (with `policies_by_value_124`), 0 differences; p4-tor 23 test files; tor-dirmgr 64; tor-consdiff 19 | PASS |
| Board: first boots of r124a and r124b watched | PASS (r124a READY 32.4 s; r124b held for `torgo`, then cold C READY) |
| Board: Tor's total within 8 MB | PASS for cold A (7.17), its save (7.37), cold B (6.31), the warm start (6.92); **FAIL** for cold C under the load (8.12) and its save (8.10) |
| Board: the save right after a cold start under the load | cold B: **FAIL** (never went ahead, r124a's save-wait bug; fixed in r124b); cold C: saved, 8.10 MB **FAIL** against 8 MB |
| Board: refresh under the load | **INCONCLUSIVE** (two waits, no refresh: section 6) |
| Board: panics, unexpected boots, boot loops | none |
| Archive 0.124.1: no lab exports; Phone link check | PASS; 0.124.0 built, pinned and withdrawn (section 2) |
| Privacy check on the diff | PASS (`privacy092.py`, base `967f6b7`, private folders 086, 088, 090, 092, 095, 101, 116 and 122): 9 published files, 104,979 needles, 0 failures. The branch's first push (the code commit) went out before the check; the check then ran on it: 7 files, 0 failures |

## Boots (budget 3 cold, 4 warm)

| Ledger | Run | What | Booked |
| --- | --- | --- | --- |
| 182 | t124a | r124a's first boot (`comreset`; warm from #123's store), READY 32.4 s | warm 1 |
| 183 | t124a | cold A (`sdformat16`, `torphone warm 12288`, `torgo`): READY 84.9 s after `torgo`, saved | cold 1 |
| 184 | t124b | cold B under the load: READY 426.0 s after `torgo`, save held (bug) | cold 2 |
| - | t124c | console session on the running board (the refresh request at 18:12; failed: no refresh file): no boot | - |
| - | t124e | console session: Tor stopped, `sdformat16` (store and marker cleared): no boot | - |
| 185 | t124f | r124b's first boot (`comreset` after the install, held for `torgo`) = cold C under the load: READY 293.2 s after `torgo`, saved | cold 3 |
| - | t124g | console session on the running board (the refresh request at 19:05:35, wait 2; no refresh): no boot | - |
| 186 | t124h | warm start from cold C's save: READY 31.1 s after boot | warm 2 |
| - | - | r113a (main's normal image) installed with `--hold` (no boot) | - |

**3 of 3 cold, 2 of 4 warm**, no unexpected boot, no boot loop. Every first boot of a new image watched.

## Follow-ups (named, not done)

- **The cold start under the load with a fast network (8.12 MB) and its save (8.10 MB):** fewer microdescriptor
  responses alive at once (Arti's microdescriptor download parallelism, or a response held until the previous one
  is parsed); needs one cold start under the load to measure.
- **The save wait's completion signal:** the directory in use still missed 1,093 microdescriptors that the store
  already had (cold C); the wait ended at its 300 s limit. Find where Arti's later attempt keeps them, so the save
  can start at completion.
- **The card's open-file limit** (4 on the desk mount): an unsaved cold start's consensus and microdescriptor files
  plus a refresh's file did not fit ("could not create the refresh file"). Check the Phone's mount.
- The two console sessions that waited on a cut `dir_saved` row (console114 does not see a cut row): stopped by
  hand here; the runner should check the capture.



Evidence: [`save-124.json`](../../experiments/arti-p4-desk/evidence/save-124.json) (`sum124.py` per run: sizes,
counts and times only). **COM8:** r113a (main's normal image) written and verified with `--hold`; it runs at its
next reset or power-on. tor_state verified unchanged by every install.

Time: 17:20 to 19:35 (about 2 h 15 min) of the 2 h 30 min. Code: lab `59e3cc9` (r124a), `997482c` (r124b). PR: [#39](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/39) (draft, base `feat/stream-microdescs`).
