# #135 results: save after a refresh, ETA without plateau, tor-main stack, foreign row

Code and host tests only, 2026-12-18 ([assignment](135-save-eta-stack.md)). No board, no COM8, no COM14, no archive.
Lab `D:/t82` at `8ef4f8f` (lab135 state: `caeb010` plus [`lab135.patch`](../../experiments/arti-p4-desk/lab/lab135.patch)).

## Result

| Step | Result |
| --- | --- |
| 1. Save after a refresh | **Cause found and fixed**: the save thread's memory filter, not the save check, the md wait, the phase lock or the card gate. With one region it asked for a free block of 768 KiB; after C's refresh the region's largest free block stayed between 393,216 and 638,976 B for all 26 min, so every check (every 60 s) put the save off **without a row**. Now 256 KiB with one region (the save asks for no block of 256 KiB or more since #133), and a put-off due save writes `dir_save_deferred`. Host test `save_after_refresh_135`: the save follows a diff refresh at the **first check** after the update under #127's concurrency; #134's filter in the same round never saves |
| 2. ETA | **No run of more than 2 equal values** in the replay of #134's A, B and E (before: 6, 21 and 20 rows). Cold table from cold starts under load (#134 B and E); first estimate of B **342 s with 353 s left** (was 47 s), E 346 s with 336 s left (was 49 s). Errors per phase in section 2 |
| 3. tor-main stack | **20 KiB** under `SIMPLEGO_TOR_STACKS_133` (6,112 B x 2.62 = 16,013 B: 22 % margin) |
| 4. foreign row | Verdict "0 in every exact row, inexact rows counted" in the desk summarizer (`foreign_verdict`); why the region cannot receive foreign allocations: section 4. No pause of Tor's threads |
| 5. Host tests | **PASS**: C region and estimate tests (#131, #133, #135), p4-tor regression #103 to #135 (29 files, 91 tests), side-by-side 0 differences, `large_133`, tor-dirmgr 66, tor-consdiff 19, tor-dirclient 26 |
| 6. r135a | Built, **not flashed**: `D:/t135/desk-r135a/build/sg_desk_device.bin`, SHA-256 `a626f8dc...d2db` (section 6) |

## 1. The missing save after a refresh

### 1.1 Where it stopped

C ran on D's boot (warm from A's save, so no save was due before the refresh). After the refresh the
`tor_res` row showed `cardphase` `[0, 2, 0, 0, 0, 0]`: 0 saves, 2 refreshes, **0 saves put off by a refresh**, no
phase held. So no save ever reached the card phase (`maybe_save`'s `try_phase`), and `md_wait` (counted inside
`save_due`) was never shown. Ahead of `maybe_save` the snapshot thread (`board_smp.rs`, task `tor-dirsnap`) checks:

1. `save_place::region_present()`: since #130 `sgtor_arena_threshold()` returns 0 (the places of #113/#114 are
   unused), so this is **false** with one region, and the thread goes to the next rule;
2. the memory filter: `psram()`'s free bytes and largest free block (with one region: the region's) against
   `SAVE_NEED_FREE_REGION` (1,310,720 B + the 256 KiB reserve) and **`SAVE_NEED_LARGEST` = 768 KiB**. Failing it,
   the thread waits 60 s, counts `deferred` and writes **no row**.

C's rows after the refresh: free 2,947,564 B (passes), largest free block 393,216 to 638,976 B (t134f, t134g):
below 768 KiB at every row. The save was put off every minute for 26 min. 768 KiB was the snapshot vector and the
save index of #114 (each one request of 0.5 to 0.8 MB); #133 cut both into pieces of at most 64 KiB, and
`large_save_133` shows no save request of 256 KiB or more. #132's C saved after 20.5 min when a block of 768 KiB
happened to be free; A, B and E saved because a cold start leaves the region less fragmented.

The save check decision (`warm::decide`), the md wait (`md_hold`, 300 s), the save/refresh phase (`gate::try_phase`)
and the card gate were not involved and are unchanged.

### 1.2 The fix

- `warm::save_room(free, largest, one_region)` and `warm::save_need()` (lab `p4-tor/src/warm.rs`): with one region
  `SAVE_NEED_FREE_REGION` (unchanged) and **`SAVE_NEED_LARGEST_REGION` = 256 KiB**; without a region 2 MiB and 768 KiB
  as before. The filter stays a first filter: the save's requests are fallible and an out-of-memory snapshot still
  defers the save (`dir_save_deferred` "no memory for the snapshot", #114).
- `board_smp.rs` calls it, and when a **due** save is put off by it (the first time and every tenth) writes
  `{"event":"dir_save_deferred","reason":"low memory","psram":[free, largest],"need":[...],"deferred_low_memory":n}`.
  #134's C would have shown it.
- Nothing else changed: the decision, the md wait, the phase, the card permits, the save itself.

### 1.3 Host test `save_after_refresh_135` (lab `p4-tor/tests`)

`filter_figures_135`: C's five largest-block values with C's free figure: #134's rule refuses each, #135's passes
each; the free figure and the no-region rule unchanged.

`save_follows_refresh_135`, under #127's concurrency (`card_phase_127`'s load): a refresh with a **real diff**
(`gen_cons_diff` from a made-up 12,000-relay base to a newer text, a twentieth of the relays changed; the lab's
streamed `lab_apply_diff_to` into the result file under the refresh phase and both card permits, written slowly,
then read back slowly and its SHA3 checked against the target), spooled responses polling permits every 10 ms,
microdescriptor appends, and the snapshot thread's loop as `board_smp` runs it (scaled: a check every 50 ms, a put-off
of 600 ms) with C's region figures. Results:

| Filter | Refresh | Checks after the update to the save | Put off | Save | Requests of 256 KiB or more in the save | Waits run out | Card files peak |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: |
| #134 (768 KiB) | ok | **never** (6 s = 10 put-offs) | 12 | none | - | 0 | 2 |
| #135 (256 KiB) | ok | **1** | 0 | ok | **0** | 0 | 2 |

On the board a check runs at the update (`dir::COMPLETE` changes) and then every 60 s; the save follows the refresh's
update at once, or after the md wait (at most 300 s) if microdescriptors are missing.

## 2. ETA

### 2.1 Why it stood at 34 s

The consensus phase's progress is the kilobytes received by Tor's channels since the phase began against 742 KiB.
Under load the desk's own streams count too: the figure reached 100 % 30 to 45 s into a phase that took 150 s, the
rest was then 0 and `eta_s` stood at the next phase's table time (33.7 s, #105's quiet cold starts) until the phase
ended. A (no load) did the same for 30 s. The jump to 482 s (B) was the microdescriptor phase's first rate (5 % after
25 s) taken alone.

### 2.2 The change (`sg_tor_eta.c`, internal header `sg_tor_eta.h`)

- **Time rest**: falls 1 s per s inside the phase's measured time, then grows 0.5 s per s from 0 (a phase late by x
  gets another x / 2), uncertain. Continuous (#133 jumped from 0 to half the time spent at the table's end).
- **Consensus phase** (`SGTOR_ETA_RATE_FLOOR`): the rate never shortens the table's rest, it only lengthens it; once
  the figure is used up the time rest decides.
- **Progress at 100 % while the phase still runs** (other phases): the rest is an eighth of the time spent, uncertain
  (#133: 0, standing still).
- **An early rate** (under 20 %) is weighed against the time rest by its progress (microdescriptors).
- **Cold table** (to READY, 0.1 s): the mean of #134 B and E (time left at each phase's first row plus 2.5 s):
  consensus 3,445, certificates 1,975, microdescriptors 1,895, first circuit 455 (E), relay 425; the three phases before
  the consensus 3,465 / 3,455 / 3,445. #105's (471 for the consensus) came from quiet cold starts. Warm table unchanged.
  The tables moved from `sg_tor_status.c` to `sg_tor_eta.c` (`sgtor_eta_table()`), so the host test uses the same ones.
- `uncertain` stays; `simplego_tor_status_eta()` and the public v2 snapshot are unchanged.

### 2.3 Replay (`test/host_eta/test_eta_135.c`)

`board-134.json` keeps each row's output (phase, `eta_s`, real time left, uncertain), not its inputs.
[`gen_rows_135.py`](../../components/simplego_tor/test/host_eta/gen_rows_135.py) recovers them: the time in the phase
from the 5 s rows (entry half a row before the first), the progress by inverting #133's rule. The test checks the
recovery (#133's rule gives #134's value within 1 s again for **17 of 18, 61 of 63 and 51 of 57 rows**), then runs
#135's rule:

| Start | Longest run of equal values while the time left changes, #133 / **#135** | First estimate (real left) #133 / **#135** |
| --- | --- | --- |
| A cold, no load | 6 / **1** | 42 / **342** (90) |
| B cold, load | 21 / **1** | 47 / **342** (353) |
| E cold, load | 20 / **1** | 49 / **346** (336) |

Error per phase (shown minus real seconds left; mean, mean of the absolute, mean as a share of the time left):

| Start | Phase | Rows | Mean | Mean abs. | Mean share |
| --- | --- | ---: | ---: | ---: | ---: |
| A | consensus | 8 | +252.0 s | 252.0 s | +357 % |
| A | microdescriptors | 8 | +66.4 s | 66.4 s | +213 % |
| A | relay | 2 | +32.0 s | 32.0 s | +733 % |
| B | consensus | 28 | -11.0 s | 11.0 s | -4 % |
| B | certificates | 1 | -7.0 s | 7.0 s | -3 % |
| B | microdescriptors | 26 | +19.1 s | 40.6 s | +19 % |
| B | relay | 8 | -2.0 s | 2.0 s | -18 % |
| E | clock | 1 | +10.0 s | 10.0 s | +3 % |
| E | consensus | 26 | +11.0 s | 11.0 s | +4 % |
| E | certificates | 2 | +8.0 s | 8.0 s | +4 % |
| E | microdescriptors | 20 | +38.8 s | 38.8 s | +33 % |
| E | first circuit | 1 | 0.0 s | 0.0 s | 0 % |
| E | relay | 7 | +2.0 s | 2.0 s | +15 % |

Asserted: no run of more than 2 (A, B, E); B and E's first estimate within 25 %; every consensus row of B and E within
25 %; without progress the estimate moves every 5 s for 300 s; used-up progress grows; the floor. Mutations: #133's
"rest 0 at 100 %" back: 5 failures (runs of 6, 21, 20); the consensus floor removed: 10 failures. Both caught.

Open: **A cold start without load is now shown far too long** (342 s with 90 s left; the table is the loaded one,
and the consensus figure cannot tell load from download). The microdescriptor phase still jumps once at its first
usable rate (B: 57 s, then 258 s with 173 s left; #133: 14 s, then 482 s) and runs +19 to +33 % on the mean: the
rate there is Arti's own count, unchanged. `test_eta_133` passes with one changed expectation (100 % while the phase
runs: 14 s instead of 9 s, the rule above).

## 3. tor-main stack

`STACK_MAIN_133` = 20 KiB (`board_smp.rs`; Kconfig help names it). `tor-dirpre` and `tor-dirsnap` stay 36 KiB, the
default (Kconfig off) stays 48 KiB each.

## 4. The `foreign` row

**Verdict** (desk summarizer `sum134.py`, `foreign_verdict`, additive fields `r133.foreign_verdict` and
`r133.foreign_counted`): **PASS** when every row with `foreign_exact` 1 (the desk's `SG133 region133` rows and the
archive's `mem_tor.region.foreign_exact`) reads 0; rows with `foreign_exact` 0 are counted (`inexact`), not judged;
FAIL on any exact row that is not 0; "NO EXACT ROW" when there is none. #134's t134f with it: PASS, 92 exact rows,
0 not 0, 24 inexact.

**Why the region cannot receive a foreign allocation** (#131, [results](131-region-closed-results.md) section 1):
ESP-IDF serves a request from a heap only if that heap has every capability bit the request asks for. The region is
registered with the caps `{MALLOC_CAP_PID7, 0, 0}`; every request of the device (plain SPIRAM, 8BIT, 32BIT, DEFAULT,
DMA, and mixes) asks for at least one bit the region does not have, so it can never be served there, however full
the device's heaps are. Tor's own requests reach it through the component's `--wrap=heap_caps_malloc` (PID7 added on
Tor's threads only). Host test: `components/simplego_tor/test/host_region/test_region_131.c`, `test_foreign`: 546
foreign requests (every allocator call, every cap mix) with every device heap full, **0 in the region**; a control heap
with #130's caps was filled by the same requests. It ran again in this session (section 5). The `foreign` figure is a
reading of the region's bytes against Tor's own accounting; it is exact only at a moment with no Tor allocation in
flight, so inexact rows say nothing about foreign blocks. No pause of Tor's threads was added.

## 5. Host tests

Lab `caeb010` plus `lab135.patch`, with this branch's archive sources, serially (logs local: `D:/t135/*.log`, not
committed).

| Suite | Result |
| --- | --- |
| C, ESP-IDF 6.1.1's heap code (`test/host_region/run.sh`, WSL Ubuntu, `-m32`) | **PASS**: `test_region_131` (546 foreign requests, 0 in the region; wipes; escape), `test_region_133` with and without the large place, `test_eta_133`, `test_eta_135` (now also built by `run.sh`) |
| Mutations | ETA: #133's "rest 0 at 100 %" back: 5 failures; the consensus floor removed: 10 failures. Save: #134's filter in `save_follows_refresh_135`'s control round never saves (asserted) |
| `test_status_header.py` | 11 of 12, the start header's known failure (as #133); no public header changed |
| p4-tor regression #103 to #135 (`--features host-compact --test '*' --no-fail-fast -- --test-threads=1`, `SG_DIR_117` and `SG_COLD_122` set as `side-by-side.ps1`) | **PASS, 29 files, 91 tests** (2 flow-only ignored, as before), `region_130`, `card_phase_127`, `save_wait_124`, `large_save_133` and the new `save_after_refresh_135` included |
| `large_133` (tor-netdir-sbs, private copy) | **PASS** |
| Side-by-side (`lab117/side-by-side.ps1`) | **PASS, 0 differences**, 5 of 5 (10,656,518 checks on the private copy, as #133) |
| tor-dirmgr `--lib` (`lab-private-cache,lab-compact-cache,static,rusqlite/bundled`) | **PASS, 66** |
| tor-consdiff | **PASS, 19** |
| tor-dirclient (`--test-threads=1`) | **PASS, 26** |

## 6. Desk image r135a

Built, **not flashed**: `D:/t135/desk-r135a/build/sg_desk_device.bin`, SHA-256
`a626f8dcad322a57e16632e2cd0fd87897d07908e337557049d33c36e9d2d2db`; bootloader (`aea9a93c...`) and partition table
(`95d476c9...`, unchanged layout) beside it; Tor archive `D:/t135/desk-r135a/sgtor-desk.a` (`e1ab795a...`); log
`D:/t135/build-r135a.log` (rc 0, no warning in a changed file, no Wi-Fi symbols linked).

- **Settings** as r133a: `build-desk.ps1 -Out D:/t135/desk-r135a -SimpleGo D:/t101/simplego -Core 2b814e1 -Relay
  relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3 -Stacks133`; `sdkconfig`:
  `CONFIG_SIMPLEGO_TOR_REGION_BYTES=8000000`, `CONFIG_SIMPLEGO_TOR_STACKS_133=y` (tor-main now 20 KiB),
  `CONFIG_SIMPLEGO_TOR_REGION_LARGE_BYTES=0`, `CONFIG_FREERTOS_USE_TRACE_FACILITY=y`.
- **In the ELF**: `dir_save_deferred` with `low memory`, `sgtor_eta_table`.
- **For the board session**: C's refresh should be followed by `dir_saved` within minutes (or by
  `dir_save_deferred` "low memory" rows that say why not); `SG133 eta` never three equal values in a row while a start
  runs; `tor_stacks` for `tor-main 20480`; the `foreign` verdict from `sum134.py`'s `foreign_verdict`.

## Rules

Security checks and request headers: nothing changed (the filter in front of the save, the estimate, a stack size,
a summarizer field). Public headers: none changed (`sg_tor_eta.h` is internal; `test_status_header.py` 11 of 12, the
start header's known failure as in #133). The SimpleGo core untouched. No directory, compact, key, guard, relay id,
address or capture in the diff: the replay rows are phases, seconds and counts; the test consensus is made up
(documentation addresses). The stacks switch stays off by default. The 0001 upstream patch not touched.

## Time

08:04 to about 08:40 (about 36 min) of the 1 h 15 min.
