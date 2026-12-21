# #156 results: fault after an interrupted save, the two escapes, the refresh hold, a "fully stopped" signal

Code and host tests only, 2026-12-20, branch `feat/phone-19z5` (draft PR #45) on top of #155. No board, no COM8, no COM14,
no archive. Lab (Arti tree `D:/t82`): `74e7076` on top of `49e2c3a` (r154a state), diff in
[`lab156.patch`](../../experiments/arti-p4-desk/lab/lab156.patch). Input: #155's board series (r154a) and the Phone's
comm-057 (a stop status it can trust). Captures were read locally only; nothing of them is in this change.

| Step | Result |
| --- | --- |
| 1. Fault after an interrupted save | **Cause: the stop hit the save's compact part.** The new slot (generation 3) was complete, its compact file not (its header is zeroed first). The restart loaded that slot *without* compact rows and parsed every stored microdescriptor text: heap peak 8,199,307 B in the 8,000,000 B region, 16 blocks of 270 to 671 KB served outside it, `memory_stop()` at `bootstrap` (Arti's 100 % "ready", before the session's own READY). Every later restart loaded the same slot and failed the same way. **Fix:** under the one region a slot is loaded only together with its compact file; the older slot (compact intact) first, with no such slot a cold start. A save also goes above every decoding header (the passed-over slot kept its generation). Section 1 |
| 2. The two escapes | **S's 16:** the same no-compact load (sizes 270,336 to 671,744 B, activity `start`), gone with step 1. **O's 70,968 B:** activity `circuit`, about 2 s after READY, the region's free part momentarily below its 256 KiB reserve (`below_reserve` 1) while the start's buffers and the first circuits overlapped; one block, not attributable to a site from the board rows. Not split (section 2). Census at 64 KiB on the host: section 2.2 |
| 3. Refresh hold | **The hold worked; the counter was read too early.** C1: asked 1.2 s after READY, the refresh started right after `start_work_released` (0 refused), but the row was written the moment the start's work ended, before tor-dirmgr's waiting loop woke and counted it. Now counted when the hold begins, plus `refresh_waiting`. **No second save** because nothing newer existed: the refresh came 3 min after the hour's consensus; every attempt found no newer one (20 times "Unable to advance … Downloading a consensus", stock retries with backoff). The save follows the next consensus. Section 3 |
| 4. "Fully stopped" | New `simplego_tor_stopped()` (additive): stopped only when the session's thread, every thread Tor made, every directory loop and (board) every Tor FreeRTOS task has ended. `simplego_tor_region_wipe()` refuses before. Host: stop to signal 203 to 209 ms during a refresh, a save and the first save after a cold start; a thread the stop left is waited for (608 ms). Section 4 |
| 5. Host tests | All pass: suite 45 of 45 runs, 282 tests, side by side 0 differences; C host suite PASS. Section 5 |
| 6. r156a | Built, **not flashed**, SHA-256 `2d9a11b6…c19251`. Section 6 |

## 1. Fault after an interrupted save

### 1.1 What happened in S (r154a, #155)

| Moment | Row |
| --- | --- |
| stop 60 s after a refresh | `dir_saved`: `saved.generation` 3 (slot 0) complete in 29,966 ms, `compact` `{"error":"stopped"}` |
| restart | `dir_loaded`: slot 0, generation 3, `compact.reason` "compact: no header", 10,293 microdescriptors as texts |
| bootstrap, microdescriptors | `heap_peak` 8,199,307 (5.87 MB at the certificates), region refused/escaped 16, requests 270 to 671 KB |
| bootstrap 100 % (Arti "ready") | `start_ceiling_exceeded` `at` `bootstrap`, `refused` 45 (since boot), `ceiling` 0, `transient` 0 → `tor_failed` "the start needs a larger free memory block" |

The ceiling (#154) was off as intended; the stop came from the region's own events (`sgtor_region_short`: below the reserve,
refused, escaped), counted since the start. The row read "after READY" in #155 is Arti's bootstrap 100 %; the session's own
READY never came. Every restart loaded the same slot (newest generation, no compact file), so every restart failed.

### 1.2 Fix (`dirflash.rs`)

- `load_inner`: when the compact form is on, the store keeps compact files and Tor lives in the one region
  (`compact_required`), a slot without a valid compact header for its generation and index is passed over:
  `rejected` gets "no compact file (older slot with one first)" or "no compact file (one region)". The older slot with its
  compact file is loaded (warm, the start S expected); with none, the start is cold (its peak fits the region: B and A of
  #155, 7.2 MB). Without the region nothing changes.
- `save`: the generation is above every header that decodes, also with a slot in use (the passed-over slot keeps
  generation 3; the next save was 2 = 1 + 1 before, a tie).
- For the Phone, in plain words: a stop during a save never makes the next start fail. During the slot part: the previous
  slot (as #154). During the compact part: the previous slot too. During the first save after a cold start: a cold start.

Host test `interrupted_save_156` (below): without the rule the new slot loads without compact rows (the S path); with it the
older slot with its compact file; the next save goes above the passed-over generation and loads with its compact file; a
first save stopped in its compact part gives a cold start.

## 2. The two escapes

### 2.1 Identified

| Boot | Escapes | Size | Activity | When | Region |
| --- | ---: | --- | --- | --- | --- |
| O (warm, compact) | 1 | 70,968 B | `circuit` | about 2 s after READY | `below_reserve` 1: the free part under 256 KiB for a moment (sampled peak 7,013,420) |
| S save-stop boot | 16 | 270,336 to 671,744 B (largest 671,744) | `start` | microdescriptor phase of the restarts | the no-compact load (1.1), heap peak 8.2 MB |

S's 16 are removed at their source by step 1 (that load no longer happens under the region). O's one: a single block
while the start's last buffers and the first circuits overlapped right after READY (activity labels say `circuit`; the
board rows give no site). **Not split or removed in this round**: no host path reproduces a circuit build, and guessing a
site would be a change without evidence. The next board series should take its site with `-Labels145` and a 64 KiB tag
(`-Tags141`) on the first warm boot.

### 2.2 Census at 64 KiB (host, `census_156`, private directory copy)

The old slot of the private copy (`SGTDIR04`, 10,265 microdescriptors, no compact file), loaded with every text parsed
ahead (S's path):

| Path | Requests ≥ 64 KiB | Largest | Sizes | Heap peak |
| --- | ---: | --- | --- | ---: |
| load from the old slot, texts parsed ahead | 118 (79 sizes) | 655,360 | 655,360, 514,560, 327,680, 11 × 237,568, 163,840, 130,552, about 100 parse batches of 99 to 105 KB | 6,082,256 |

This is the load alone, before Arti adds the microdescriptors to its directory (the board went from 5.87 MB to 8.2 MB in that
step). Since #156 this path is not taken under the region. A start after an interrupted save now loads the older slot
with compact rows (the O path: 1 escape, peak 7.01 MB in #155) or is cold (#139's census: no request of 128 KiB in the card
paths). The compact path was not censused on the host (its rows need the device's key and a built directory); site names
are empty in the release build.

## 3. Refresh hold

- **Cause of `refresh_held [0,0,0]`:** a race in the recording. The board's snapshot thread releases the start's work and
  writes `start_work_released` in the same moment; tor-dirmgr's loop counted a hold only after it woke (every 0.5 s) and
  left the wait. In A the hold did work: refresh asked at 138.4 s (boot), start's save done, `start_work_released`, then
  phase `dir_update` at 214.4 s, 0 refused.
- **Fix (`tor-dirmgr` lab):** `lab::hold_began()` counts the hold when it begins and sets `START_WAITING`;
  `hold_ended()` records the wait. The row has `refresh_waiting` (true: a refresh was held until now). Unit test
  `lab::hold_156`.
- **No second save:** after the hold the refresh asked for a newer consensus 3 min after the cold start had fetched the
  hour's; none existed, every attempt failed ("Unable to advance downloading state … Downloading a consensus", 20 times in
  the 4 minutes, stock Arti retrying with backoff). A save follows a newer consensus only, so it comes with the next one
  (the download is stock Arti's; nothing changed there). For the case to show both saves, ask the refresh after a new
  consensus is published (5 to 25 min past the hour on a start made before the hour).

## 4. "Fully stopped"

### 4.1 The call (`simplego_tor_start.h`, additive)

```c
#define SG_TOR_RUN_SESSION  0x1u   /* the session's thread (or its handle after a stop that timed out) */
#define SG_TOR_RUN_THREADS  0x2u   /* threads Tor made (runtime workers and blocking threads, save/load threads) */
#define SG_TOR_RUN_DIR_WORK 0x4u   /* directory work in a long loop */
#define SG_TOR_RUN_TASKS    0x8u   /* FreeRTOS tasks of Tor still there (tor-*, or a stack in the region) */
typedef struct { int stopped; uint32_t running; size_t tasks, threads, dir_work; } simplego_tor_stopped_t;
esp_err_t simplego_tor_stopped(simplego_tor_stopped_t *out);   /* ESP_OK stopped, ESP_ERR_INVALID_STATE running */
```

- Rust side (`p4-tor/src/stopped.rs`, `sgtor_service_stopped`): the session flag (set at start, cleared as the thread's
  last act), a count of Tor threads (each holds a guard: the session, the snapshot/save thread, the load at boot and its
  parse ahead, the runtime's workers and blocking threads via the runtime's start/stop hooks), and `cancel::active()`.
  Registered with the C side at `sgtor_service_init` (no link dependency for the C host tests).
- C side: adds Tor's FreeRTOS tasks (as the wipe counts them; an ended task until the idle task freed its stack).
- `simplego_tor_region_wipe()` returns `ESP_ERR_INVALID_STATE` until this says stopped.
- The stop is unchanged: it never waits for a save (Sascha, 2026-12-20); the save ends at its next chunk.
- For the Phone: after `simplego_tor_stop()`, poll `simplego_tor_stopped()` (e.g. every 50 ms) and show "stopped" and wipe
  only on `ESP_OK`. The desk lab's `torarenastop` does this and prints `SG156 tor_stopped` (`ms` from the stop,
  `after_stop_return_ms`, bits seen).

### 4.2 Host times (`stopped_156`, card at 8 ms per write, the runtime's 200 ms shutdown wait included)

| Stop during | Stop returned | Fully stopped |
| --- | ---: | ---: |
| a refresh (card file, then a streamed parse on a blocking thread not waited for) | 203 ms | 203 ms |
| a save (previous slot kept) | 209 ms | 209 ms |
| the first save after a cold start (no slot after it: cold start next) | 208 ms | 208 ms |
| a blocking thread that ends 600 ms after the stop | 202 ms | 608 ms (signal false when the stop returned) |

All under 2 s. Board times come with the next series (`SG156 tor_stopped` row).

## 5. Host tests

| Suite | Result |
| --- | --- |
| p4-tor `interrupted_save_156` (new): stop in the compact part → older slot with its compact file (without the rule: the new slot without compact rows); next save above the passed-over generation, loads with its compact file; first save stopped in its compact part → cold start | **2 passed** (the second save's generation tie failed before the save fix) |
| p4-tor `stopped_156` (new): times of 4.2; the signal stays false while a thread the stop left runs | **4 passed** |
| p4-tor `census_156` (new): 2.2 | passed |
| tor-dirmgr lab `hold_156` (new): the held refresh is counted when the release row is written | passed (in the tor-dirmgr run: 67) |
| `host_region/test_stopped_156.c` (new, WSL gcc -m32 on ESP-IDF 6.1.1's heap): no service → stopped; 4 running states → `INVALID_STATE` with bits and counts, the wipe refuses and wipes nothing; all ended → stopped, the wipe runs (7,997,680 B, 0 not wiped, intact) | **18 checks, PASS** |
| `host_region/run.sh` whole (#131 to #154 and the new one) | **PASS**; replays #142, #145, #153: 0 of 20 each |
| #153 `stop_153`, #154 `first_save_154`, `test_need_154*` | passed |
| Suite (`D:/t156/suite156.sh`, as #154's, release, own target dir, 15:49 to 16:22): tor-chanmgr lab, side by side, tor-netdir (`lab_live_145`), tor-dirmgr (67), tor-consdiff, tor-dirclient, every p4-tor test file #090 to #156 (39) | **45 of 45 runs rc 0, 282 passed, 0 failed**; side by side 13 case rows, all `"fails":0` (0 differences) |
| `test_status_header.py` | 11 of 12; `test_start_header_exact` fails as before #154 (no-`struct` rule vs #113's structs); `simplego_tor_stopped` added to its allow list |

## 6. r156a

Settings as r154a: `build-desk.ps1 -Out D:/t156/desk-r156a -SimpleGo D:/t101/simplego -Core 2b814e1 -Relay
relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3 -Stacks133 -Labels145 -Gens150`
(pwsh 7, started from PowerShell).

- `D:/t156/desk-r156a/build/sg_desk_device.bin`, 6,066,736 B, SHA-256
  `2d9a11b62e22ab49f0fb136042ce81600d6a410f0e4ba31cf213d8a0edc19251`. Lab tree at `74e7076`.
- `sdkconfig`: `CONFIG_SIMPLEGO_TOR_LABELS_145=y`, `CONFIG_SIMPLEGO_TOR_GENS_150=y`, `CONFIG_SIMPLEGO_TOR_STACKS_133=y`,
  `CONFIG_SIMPLEGO_TOR_TASK_PRIORITY=3`, `CONFIG_SIMPLEGO_TOR_START_CEILING_KB=0`, tags and zones off,
  `CONFIG_SIMPLEGO_TOR_ETA_PROFILE_DESK=y`, `CONFIG_FREERTOS_USE_TRACE_FACILITY=y` (task count for the signal).
- `simplego_tor_stopped` and `sgtor_service_stopped` are in the image's map. The desk's `torarenastop` waits for the
  signal before its wipe and prints `SG156 tor_stopped`.

Not flashed. For the next series: S (stop during a save's compact part and during the slot part) should restart warm
from the older slot and reach READY; `SG156 tor_stopped` gives the board's stop-to-signal times; C1 should show
`refresh_held[0]` 1 with `refresh_waiting` true; O's escape needs a site (`-Tags141`).

## Rules

- Security checks and request headers: untouched (store load choice, save generation, counters and a status call).
- Public headers: additive only (`SG_TOR_RUN_*`, `simplego_tor_stopped_t`, `simplego_tor_stopped()`). The SimpleGo core and
  the Phone's code: not changed.
- Lab features stay off in the archive's default path. The compact rule acts only with the one region; the stopped call
  and the wipe's refusal are not lab switches.
- `upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch` untouched.
- No stored directory, compact file, key, guard state, relay id, address or capture in this change or its logs.

## Time

15:30 to about 16:25 by the PC clock: about 55 min of 1 h 45 min. Temporary target dir `D:/t156/tgt-rel` deleted; the image
folder `D:/t156/desk-r156a` stays.
