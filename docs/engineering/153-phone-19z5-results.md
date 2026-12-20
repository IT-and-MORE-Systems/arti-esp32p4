# #153 results: false BLOCKED 6, prompt stop, refresh right after a cold start, ETA for the Phone

Code and host tests only, 2026-12-20, branch `feat/phone-19z5` from main `74cad20` (archive 0.150.0). No board, no COM8,
no COM14, no archive. Lab (Arti tree `D:/t82`): `773e303` on top of `04a6ad3` (r150a state), diff in
[`lab153.patch`](../../experiments/arti-p4-desk/lab/lab153.patch) (the copied `board_smp.rs` left out: its source is
[`board_smp.rs`](../../components/simplego_tor/rust/board_smp.rs)). Input: Phone 19z5 (0.145.0 and 0.150.0, setting (b),
region 8,000,000 B). 1 KB = 1000 B.

| Step | Result |
| --- | --- |
| 1. False BLOCKED 6 | **Two causes found by reading (the Phone's log has no field that tells them apart), both fixed.** (a) Any request of 1 MiB or more that the region's largest free block did not hold stopped the start, whether or not the region had the bytes in total. The refusal happens before any heap call (Rust's `fits`, `alloc.rs`), so `alloc_fail` stays 0, as on the Phone. (b) One failed open of the card folder made every later start of the boot run with the directory in memory only (`slots()` wrote `DIR_STORE = 2`). Such a start decodes a cold consensus in RAM, one block of about 3.6 MB (first guess 4 MiB) instead of to the card (#122), and the Phone's region had a largest block of 3.2 MB. Fixes: a refusal while the region holds the bytes and its reserve in total is a failed request (an IO error, out of memory, which stock Arti retries); BLOCKED 6 only for a real shortage or after 4 such refusals in one start. The card is tried again at each start. A growing block tries the heap's in-place realloc first. New fields in the `start_ceiling_exceeded` row tell the two cases apart next time. Host tests: below |
| 2. Prompt stop | **Done.** The stop sets a cancel flag (`lab_prof::cancel`). The flag is checked at the existing batch boundaries: each line of a diff apply, each batch of a streamed parse, each page of a card file, each microdescriptor spool flush, each save chunk and each compact block. The work returns an error ("stopped"). A cancelled save is not counted as a store failure, and its slot has no header, so the other slot stays in use. `sgtor_service_stop` waits for the `tor` thread, then for the long loops still running (`busy` scopes), within its timeout. Host: at most 1 write after the stop, previous generation intact; a loop with 50 ms batches ended 10 ms after the stop. Board times: not measured (no board) |
| 3. Refresh right after a cold start | **Replay: early refresh 1,404 to 1,686 refusals in each of 20 runs (C peak 7.99 MB, the region full); with the hold 0 refusals in 20 of 20.** The start's last three microdescriptor batches (3.03 to 3.21 MB) are still live when the refresh begins. Fix: the refresh waits until the start's work is released: microdescriptors complete and the start's save done or not due (`tor-dirmgr` `lab::START_WORK`, at most 300 s). Then the start's buffers are released again |
| 4. ETA for the Phone | **Done.** Kconfig profile `SIMPLEGO_TOR_ETA_PROFILE_PHONE_B` (set in `phone.defaults`): first estimate cold 200 s, warm 58 s. After a start that reached READY without a block, the next starts of the same kind use this device's own measured phase times (RAM, per boot). The estimate still moves with time and progress, and the uncertain flag works as before |
| 5. Host tests | See section 5 |
| 6. r153a | Built, **not flashed** (section 6) |

## 1. The false BLOCKED 6

### What the Phone showed

0.150.0, cold start 5 of 6: BLOCKED 6 at 37 s in `dir_consensus`, "Request failed ... IO error, IO error, out of memory",
then "the start needs a larger free memory block". Region peak 4.85 MB, largest free block 3.2 MB, `alloc_fail` 0, internal
RAM 158 KB free. No recovery in 10 minutes.

### Reading

- The message chain is `tor-dirclient`'s `RequestError::IoError` around an `io::Error` of kind `OutOfMemory`. Every such
  error in a directory download comes from a failed `try_reserve*` (body pieces, decoder buffers, card window pages, the
  decoded text).
- `alloc_fail` 0: no heap call failed. A refusal in the region (`sgtor_heap_alloc`, `heap_caps_*`) would have counted one.
  The one refusal without a heap call is Rust's own `fits` (`alloc.rs`, #112): a request of 1 MiB or more that
  `lab_largest_free` (the region's largest block) does not hold is refused at once, and it is counted as a short event.
  The start's watcher (`board_smp.rs`, `mem_watch` in the consensus phase) turns any short event since the start's mark
  into BLOCKED 6. So a request of more than 3.2 MB was refused in the consensus phase.
- Requests of that size in the consensus phase: only the decoded consensus held in RAM. That is the LZMA first guess of
  4 MiB (`lib.rs`, `XzThread` without a body file; the text place is off under the one region), or zstd's bound (about
  1.07 times the text). Either is one block of 3.6 MB or more. On the card path (#122) the body goes to `cnsdN.txt`
  through 32 KiB pages, and no request of that size is made.
- So that start decoded the consensus in RAM. The card path is off when the store is memory only. `slots()` (`board_smp.rs`)
  made that permanent: one failed `FileSlots::open("/sdcard/tor")` set `DIR_STORE = 2` for the rest of the boot. Every
  later start, including every cold start, then used RAM. It also lost its directory saves.
- Why BLOCKED and not a retry: Arti retries a failed directory request by itself (stock retry schedule, another cache). The
  stop came from the watcher, which counted the refusal as a shortage of the region.

Neither is proven on the Phone: its log has no row that names the store or the body's path. The `start_ceiling_exceeded`
row now carries `card` (this start's store is the card), `card_open_failed` (starts that fell back to memory),
`body_to_card` (a downloaded consensus goes to the card) and `transient`.

### Fixes

| Where | Change |
| --- | --- |
| `p4-tor/src/alloc.rs` `fits` | A refusal while the one region holds the request and its reserve (256 KiB) in total is a **transient** refusal: the request fails (its caller returns the error, the directory request is retried as in stock Arti), the start goes on. Counted apart (`alloc::transient()`). A refusal without room in total is a short event as before |
| `alloc.rs` `memory_stop_since` | BLOCKED 6 for the ceiling, a short event, or `TRANSIENT_MAX` = 4 transient refusals since the start's mark (a shortage a retry does not cure) |
| `alloc.rs` `realloc` | A block that grows past the largest free block tries the heap's realloc first (in place when the next block is free). Before, `fits` refused it although it could grow where it was |
| `sg_tor_arena.c` | The region side of the same rule: a large request (1 MiB or more, never served outside) refused while the region holds its bytes and the reserve in total counts as transient (`sgtor_region_transient`) and is cancelled out of `sgtor_region_short`. New: `sgtor_region_free` |
| `board_smp.rs` `slots()` | A card folder that cannot be opened means memory only **for this start**. The next start tries the card again (`CARD_OPEN_FAILED`, `CARD_THIS_START`) |

What stays: a real shortage (no room in total) still stops the start with BLOCKED 6 at once. The Phone's own figures for an
in-RAM consensus (3.15 MB free in total for a 4 MiB first guess) are such a shortage. A start that decodes in RAM needs a
region with that room. The card path is the fix for that, and it no longer falls away for the whole boot. A tried
alternative, growing texts in steps under the one region, was dropped: in a general TLSF heap a step that cannot grow in
place needs the old and the new block at once.

Host tests: `blocked_153.rs` (p4-tor, the allocator twin with the Phone's figures) and `test_refusal_137.c` cases D and E
(ESP-IDF's heap):

| Case | Request | Largest free | Free in total | Served | Stop | Transient |
| --- | --- | --- | --- | --- | --- | --- |
| D (C, fragmented) | 1,572,864 | 1,245,184 | 3,867,408 | no | no | 1 |
| E (C, shortage) | 1,572,864 | 200,704 | 823,760 | no | **yes** | 0 |
| twin: Phone layout, room in total | 4 MiB | 3.2 MB | about 8 MB | no | no (1 to 3), yes at 4 | 1 to 4 |
| twin: Phone layout, 4.85 MB used | 4 MiB | 3.2 MB | about 3.15 MB | no | **yes** | 0 |
| twin: 7.2 MB used | 1.5 MiB | 0.7 MB | about 0.8 MB | no | **yes** | 0 |

## 2. Prompt stop

The Phone: a stop during `dir_update` took 26 s and 53 to 70 s (rc -1 first), against 0.3 to 0.8 s otherwise. The stop
waited for the snapshot thread (`snap.join()`) while it saved, and the directory work had no point where it ends early.

- `tor-llcrypto` `lab_prof::cancel`: a flag set by `sgtor_service_stop` (and `sgtor_start_cancel`), cleared at the next
  start and preload. The error is `io::ErrorKind::Other` "stopped" (`cancel::error`, `cancel::is_stop`), not `Interrupted`,
  because `write_all` and `read_exact` retry `Interrupted`. The first host run hung in exactly that loop.
- Checks at the batch boundaries that exist already:

| Phase | Where | On a stop |
| --- | --- | --- |
| Diff apply (refresh) | `tor-consdiff` `Lines::next` (every line) | `Error::CantApply("stopped")`; the result is never used |
| Streamed parse (warm start, refresh) | `tor-netdir` `lab_stream` (every batch) | error; no netdir is built |
| Card files: body, refresh result, reading | `tor-dirclient` `CardWriter::write`, `CardReader::fill_buf` (every 32 KiB page) | error; a body file is removed on error, a refresh file is not used |
| Microdescriptor spool | `tor-dirmgr` `lab_snapshot` flush | error after the flush |
| Directory load | `dirflash` read loop (every 64 KiB) | error |
| Save | `dirflash` slot writer `emit` (every 16 KiB chunk), compact writer | error **before the header** (written last): the slot stays invalid, the other slot is used; row `dir_save_cancelled`, not counted as a failure |

- `sgtor_service_stop`: flag, `START_WORK` off, streams end, wait for the `tor` thread. Then it waits for the long loops
  (`yielding::busy` scopes, counted by `cancel::active`) within the same timeout. Row `tor_stop`: `ms`,
  `active_at_stop`, `active_left`, `cancelled`. rc 0 only when nothing is left running.

Host (`stop_153.rs`, tor-consdiff `stop_ends_the_apply`):

| Phase | Result |
| --- | --- |
| Save (70 writes per save, stopped at writes 0, 1, 17, 35, 67) | ends at the next chunk: at most 1 write after the stop; store reopens on the previous generation with all 3,000 microdescriptors; the next save runs |
| Card file write / read | ends at the next page with the stop's error |
| Diff apply (stream and to-file) | ends with `CantApply("stopped")`; with the flag cleared the same apply equals Arti's own |
| A long loop (50 ms batches) | ended 10 ms after the stop; `active` back to 0 |

Expected on the board: the batches are tens to a few hundred ms (a 16 KiB chunk on the card, a parse batch of about 64 KB,
a 32 KiB page), plus the session loop's 200 ms and the runtime's 200 ms shutdown. That is under 2 s by estimate, **not
measured**. The one-shot stock parses (a whole consensus text in RAM, a microdescriptor response) have no cancel point; the
stop waits for them within its timeout.

## 3. Refresh right after a cold start

Phone (2): a refresh 37 s after READY, before the start's save: region peak 7.40 MB, largest free block 71 KB, one request
refused and served outside.

Replay (`test_zones_141.c` with labels, gate and fix as r150a; new args `r153` and `r153 hold`; 2 calibrations by 10 seeds):

- **early**: the refresh begins while the start's last three microdescriptor batches are still in flight. Their pieces,
  md texts and transient build blocks are live (`inflight_at_c` 3,033,348 to 3,209,314 B), and the start has not saved.
- **hold**: the refresh waits until the start's batches are done and its save ran (#153's fix), then the same refresh.

| Mode | Refused (per run) | C peak | Region peak | Put-off saves |
| --- | --- | --- | --- | --- |
| early | 1,404 to 1,686 (20 of 20 runs) | 7,992,656 to 7,995,136 | 7.99 MB | 1 per run (gate: two directories live) |
| hold | **0 (20 of 20 runs)** | 7,095,252 to 7,342,196 | 7,491,460 to 7,870,696 | 0 |

What is live from the start at that moment: the microdescriptor downloads Arti still makes after READY (the decode pieces,
the md text of each batch, the netdir's transient blocks). `sgtor_release_start_memory` at READY cannot free these, because
they are in use.

Fix:

- `tor-dirmgr` `lab::START_WORK`: the download loop, after the wait for the next fetch time and before it begins a
  refresh, waits while the start's work is live, at most `START_HOLD_MAX` = 300 s (the consensus in use stays valid far
  longer). The counts go to `lab::START_HELD`. The download and its checks are stock Arti's.
- `board_smp.rs`: set at `start()`. The snapshot thread clears it once the netdir misses no microdescriptor and the save
  is done or not due (`warm::save_due == Nothing`). It then releases the start's memory again (`sgtor_release_start_memory`)
  and emits row `start_work_released` (`ms`, `refresh_held`). Cleared at a stop.

## 4. ETA for the Phone

The Phone showed cold 343 to 346 s at the start (real 199 to 214 s) and warm 26 s (real 54 to 62 s): the desk's tables.

- Profiles (Kconfig choice `SIMPLEGO_TOR_ETA_PROFILE`): `_DESK` (default; #105/#135/#137 tables unchanged) and
  `_PHONE_B`. The Phone's per-phase split is not measured, so the desk tables' shape is scaled to the Phone's totals:
  cold under load × 2000/3465, warm × 580/307. The Phone profile has one cold table; the body-rate choice of #137 is
  calibrated on the desk's link. `phone.defaults` selects `_PHONE_B`.
- The device's own times (`sg_tor_eta.c`, RAM only): from leaving OFF, each phase's first entry is noted. At READY, each
  entered phase's time to READY becomes the table for the next starts of that kind (warm when a stored directory was
  used). A phase that start did not enter takes the next entered phase's time. A start with BLOCKED or a lost link is not
  taken. The tables never rise from one phase to the next.
- Unchanged: `sgtor_eta_calc` (moves with time and progress, never stands still; uncertain flag as now), the API and its
  headers (`sg_tor_eta.h` is internal).

Host test `test_eta_153.c`: desk tables as before. Phone profile: cold first estimate 200 s (consensus phase 199 s, the
same table either rate), warm 58 s. A measured cold start (READY at 212 s) gives the next start 212 s, and its consensus
phase is followed within 15 % and changes at least every 10 s. Warm and cold are learned separately; a blocked start and
a READY outside a start are not taken. **PASS**.

## 5. Host tests

| Test | Profile | Result |
| --- | --- | --- |
| `host_region/run.sh` (WSL gcc -m32): #131 region, #137 sync and refusal (**new cases D and E**), #133 region (two), #133/#135/#137/#139 ETA, **#153 ETA**, #139 TLS idf/wrap, #150 TLS keys, #141 zones (2 × 6 runs), #142 replay (0 of 20), #145 labels replay (0 of 20), **#153 replay (hold: 0 of 20 refused)**, #150 gens on/off | -O1 | **PASS** all |
| p4-tor `blocked_153` (new) | release | **PASS** 2 |
| p4-tor `stop_153` (new) | release | **PASS** 3 |
| tor-consdiff (with **`lab088::stop_ends_the_apply`**) | debug | **PASS** 18 + 2 |
| tor-netdir-sbs `side_by_side` | release | **PASS** 5, 0 differences (`fails` 0 in all 13 SBS rows) |
| tor-netdir lib + `lab_live_145` | debug | **PASS** 49 + 1 |
| tor-dirmgr lib (`lab-private-cache, lab-compact-cache, static`) | release | **PASS** 66 |
| tor-dirclient | debug | **PASS** 26 |
| tor-chanmgr `lab::` | debug | **PASS** 1 |
| p4-tor, all 35 test files (#088 to #153, `arena_114` ... `xz_099`) | release | **PASS** 103, 0 failed; ignored 3 as before (`region_130` 2 flow-only, `leak_137`) |

Own target dir `D:/t153/tgt-rel` (deleted after the run). Private directory copies by path only (`SG_DIR_117`, `SG_COLD_122`).
Privacy check (`privacy092.py`, base `74cad20`, private folders 086, 088, 090, 092, 095, 101, 116 and 122): 0 failures.

## 6. r153a

Settings as r150a (labels and generation tags on, return-address tags and zones off, priority 3, region 8,000,000 B):
`build-desk.ps1 -Out D:/t153/desk-r153a -SimpleGo D:/t101/simplego -Core 2b814e1 -Relay relay-onion.defaults -ExitOff -NoXip
-PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3 -Stacks133 -Labels145 -Gens150` (pwsh 7, started from PowerShell).

- `D:/t153/desk-r153a/build/sg_desk_device.bin`, 6,063,632 B, SHA-256
  `7f197f2a17c539ecab746ee63304b2028969480fb29dbf04683b5f33edc42995`.
- `sdkconfig`: `CONFIG_SIMPLEGO_TOR_LABELS_145=y`, `CONFIG_SIMPLEGO_TOR_GENS_150=y`, `CONFIG_SIMPLEGO_TOR_STACKS_133=y`,
  `CONFIG_SIMPLEGO_TOR_TASK_PRIORITY=3`, `# CONFIG_SIMPLEGO_TOR_TAGS_141 is not set`, `# CONFIG_SIMPLEGO_TOR_ZONES_141 is not set`,
  `CONFIG_SIMPLEGO_TOR_ETA_PROFILE_DESK=y` (the desk board's own tables for its first start).
- The ELF has the new rows and fields: `tor_stop` (`active_left`), `start_work_released`, `dir_save_cancelled`,
  `card_open_failed`, `body_to_card`, and `SG150`. Lab tree at `773e303`.

Not flashed. What the board should show: a stop during a refresh, a diff apply, a parse and a save (row `tor_stop`:
`ms` under 2,000, `active_left` 0, rc 0); a refresh due within a minute of a cold start's READY held until
`start_work_released`; and on any BLOCKED 6, the `start_ceiling_exceeded` fields `card`, `card_open_failed`, `body_to_card`,
`transient`.

## Rules

- Security checks and request headers: untouched. The diff apply, parse, signature and digest checks are stock code that
  now may end early with an error; a stopped piece of work is never used. The refresh hold only delays when a stock
  download begins. Side-by-side suite: section 5.
- Public headers: none changed. New C symbols `sgtor_region_transient`, `sgtor_region_free` and the `sgtor_eta_*` learning
  functions are internal (archive and component only).
- Lab features (labels, generation tags) stay off in the archive's default path. Fixes 1 to 4 are not lab switches: they
  take effect at the next archive.
- No stored directory, compact file, key, guard state, relay id, address or capture in this change or its logs. The suite
  reads the private directory copies by path only (`SG_DIR_117`, `SG_COLD_122`).

## Time

09:12 to about 10:45 by the PC clock: about 1 h 33 min of 1 h 45 min.
