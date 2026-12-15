# #115 results: the directory download under CPU load, a progress-based timeout, the thread stacks

Assignment: [#115](115-load-download.md). COM8 only (COM14 not touched), core `2b814e1` (read only), desk
images r115a (first build), r115b (the sampler fixed, every measurement), r115c (smaller stacks, **FAIL**,
section 5), all with r114's settings (XIP off, exit path off, the home relay's onion, Phone-like heap,
7 MiB region) and **Tor's threads at priority 3**. Numbers: [`evidence/runs-115.json`](../../experiments/arti-p4-desk/evidence/runs-115.json).
Lab changes: `lab115.patch` against "lab114.1 state (start of #115)". 1 MB = 10^6 bytes, 1 KiB = 1,024 bytes.
Times of day are local (UTC+1).

## Result

| | |
| --- | --- |
| Hypothesis (the decoder throttles the download) | **refuted.** The download is throttled by Tor's **runtime**, not by the decoder: the runtime's workers ran at the **idle priority** whatever the Tor priority was. Under the load the runtime got 8.1 % of the CPU; the decoder waited for input 49 to 63 % of the time with at most 38 KiB queued; the reader never waits on the decoder (section 2) |
| Reproduced | **yes**: cold start under the display load with the old priorities: 6 consensus tries, each cut at 60 s after 208,784 to 254,450 B (3.4 to 4.0 KiB/s), **BLOCKED 2**, as on the Phone (19u) |
| Fix | the runtime's workers and the decoder at **priority 3** (new Kconfig `SIMPLEGO_TOR_RUNTIME_PRIORITY`, `SIMPLEGO_TOR_DECODE_PRIORITY`, default 3, capped at the Tor priority): the same cold start under the same load reached **READY**, consensus 770,158 B in 39.2 s (**19.2 KiB/s**, 5.5 times faster), first try |
| Timeout rule | a body is cut when it gets **less than 16 KiB in a 20 s window** (a stall times out after 20 to 40 s), and after **300 s in all**. Stock Arti's 60 s is one timer for the whole body in `tor-dirclient` `read_and_decompress` (not Arti's download schedule) |
| Decoupling | **not built**: the socket side already does not wait on the decoder (its input is an unbounded queue; measured at most 44.1 KiB). The decoder's priority is now set by Kconfig (default 3) |
| Stacks | **FAIL**: sized from FreeRTOS's high-water marks (r115c), `tor-dirpre` at 16 KiB hit the stack guard at every boot (a boot loop, about 9 minutes until held). The marks count touched bytes and miss large untouched frames. **All stacks stay as they were.** The measure found a 96 KiB thread (`dirpack`) and two 12 KiB threads that #114's list did not count |
| Budget (cold start, all stacks) | **19,576,988 B**: **746,988 B short** of 18.83 MB (section 6) |
| Archive 0.115.0 | see section 7 |

## 1. The load and the runs (step 1)

**The load** (`lab115.c`, desk app only, console `dispload on LV_US DRAW_US`): `lv_load` at priority 4 and
`lv_draw0`, `lv_draw1` at priority 3 draw a 480 x 800 RGB565 frame (768,000 B) at up to 53 frames a second
(19 ms pacing): `lv_load` works 3 ms, each draw task makes one pass over its half (384,000 B of a PSRAM
texture into a PSRAM draw buffer) and works up to 15 ms, then `lv_load` copies the frame (PSRAM to PSRAM).
That is 3,072,000 B of PSRAM traffic per frame. It reached **28.8 frames a second** with Tor at the idle
priority (88.5 MB/s through PSRAM) and **19.8** with Tor's runtime at 3 (60.8 MB/s), not 53: two
cores cannot do 33 ms of work in 19 ms. It is heavier than the Phone's start screen (one display stream
at 53 fps is 40.7 MB/s), so it is a hard case. **No uplink limit** was built (optional, not done).

**The sampler** (`cpusample on`, every 200 ms): FreeRTOS run-time counters per task, grouped (Tor's
runtime workers by name and 200 KiB stack, the decoder by its 32 KiB stack, other Tor threads, the load,
idle, the rest, the sampler itself), the workers' priority, each task's stack high-water mark, and the
receive window (`rcv_wnd`) of the busiest established TCP connection, read inside lwIP's thread. One row
every 2 s. **The download's timeline** (lab only, tor-dirclient `lab::trace`): bytes per 2 s, the reader's
time waiting for the stream and handing chunks to the decoder, the decoder's time waiting for input,
and its queue (handed to it, not yet taken). **The priorities** for a start: `torprio RT DEC FIXED`
(lab: 0 = idle as before, 255 = Kconfig; FIXED = stock Arti's 60 s).

Cold starts: Tor stopped, `sdformat`, `torphone warm 12288` (a boot that holds for `torgo`), the settings,
`torgo`. Times below are after `torgo`.

| Run | Load | Runtime / decoder priority | Timeout | Result | Consensus | Time to READY |
| --- | --- | --- | --- | --- | --- | --- |
| t115c1b | no | idle / idle (as before) | fixed 60 s | READY | 770,158 B in 22.8 s (32.9 KiB/s), first try | **100.8 s** |
| t115c2 | **yes** | idle / idle (as before) | fixed 60 s | **BLOCKED 2** at 268.2 s | 6 tries, each cut at 60.4 to 61.5 s after 208,784 to 254,450 B (3.4 to 4.0 KiB/s), 1,358,702 B in all | - |
| t115c3 | **yes** | **3 / 3** | progress | **READY** | 770,158 B in 39.2 s (19.2 KiB/s), first try | **289.4 s** |
| t115w | no | 3 / 3 | progress | READY (warm, no download) | - | - |

- t115c3's phases after `torgo`: consensus requested at 12.1 s, certificates at 98.1 s, microdescriptors
  at 105.3 s, first circuit at 237.4 s, READY at 289.4 s. Under this load the microdescriptors (132 s)
  now take longer than the consensus. In t115c2 the consensus was requested only 42.7 s after `torgo`
  (the clock probe on the idle-priority runtime under load).
- No watchdog event (`wdt` 0) in any run, also with the runtime at 3 under the load (idle 1.4 %).

## 2. Where the download waits (step 2)

Per consensus body (`dl_trace`); CPU in per mille of both cores, averaged from the consensus request to
READY or BLOCKED; window: the busiest connection's receive window, sampled every 200 ms.

| | t115c1b (no load, idle) | t115c2 (load, idle), each of 6 tries | t115c3 (load, priority 3) |
| --- | ---: | ---: | ---: |
| Body | 770,158 B, 22,842 ms | 208,784 to 254,450 B, cut at 60.4 to 61.5 s | 770,158 B, 39,179 ms |
| Rate | 32.9 KiB/s | 3.4 to 4.0 KiB/s (steady, 3.1 to 4.2 per 10 s) | 19.2 KiB/s (18.0 to 20.4 per 10 s) |
| Reader waiting for the stream | 22,665 ms (99 %) | 59,698 to 61,030 ms (99 %) | 38,907 ms (99 %) |
| Reader handing chunks to the decoder | 341 ms | 756 to 1,725 ms | 692 ms |
| Decoder waiting for input | 11,383 ms (50 %) | 29,995 to 37,843 ms (49 to 63 %) | 15,828 ms (40 %) |
| Decoder's queue, most | 44.1 KiB | 5.3 to 38.2 KiB | 41.5 KiB |
| Window below 8 KB | 41 % of samples (mean 35,416 B) | **90 %** (mean 6,074 B) | 48 % (mean 22,974 B) |
| CPU: runtime workers | 339 | **81** | 340 |
| CPU: decoder | 30 | 26 | 19 |
| CPU: other Tor threads | 71 | 51 | 84 |
| CPU: load | 0 | 663 | 464 |
| CPU: idle | 481 | 113 | 14 |
| Runtime workers' priority (sampled) | 0 (one blocking thread at 1) | 0 | 3 |

- **The decoder is not the bottleneck:** in every case it waited for input half the time or more, and its
  queue never passed 44.1 KiB of the 770 KB body. **The reader does not wait on it:** a chunk is handed over
  through an unbounded queue (`Tee` -> `mpsc`), measured at 1.2 to 2.8 % of the body's time (a copy, never a
  wait). So the chain "slow decode -> slow reads -> full window" does not happen here.
- **The window fills because the runtime does not drain it.** The runtime's workers carry TLS, the cells
  and the stream; they set themselves to the idle priority at thread start (`on_thread_start ->
  tor_lower_priority`, since lab082), so `SIMPLEGO_TOR_TASK_PRIORITY` never reached them. Under the load
  they got 8.1 % of the CPU and the window was nearly closed 90 % of the time. This also explains the
  Phone: at priority 2 and at priority 5 (lab) the same BLOCKED 2, because neither setting reached the
  runtime.
- **Even without load** the idle priority costs: the window was below 8 KB in 41 % of samples (a task at
  the idle priority shares its core with the idle task and is woken at the next tick).
- With the runtime at 3 it shares the cores with the draw tasks (34 % of the CPU), the window was open more
  than half the time, and the rate rose 5.5 times. Still below the no-load rate: under this load
  Tor gets what a priority-3 task gets.
- The PSRAM bandwidth is not the limit either: the same load with the runtime at 3 moved less PSRAM
  (60.8 against 88.5 MB/s) and Tor got its data 5.5 times faster.

## 3. The progress-based timeout (step 3)

- **Where the 60 s comes from:** stock Arti, `crates/tor-dirclient/src/lib.rs`, `read_and_decompress`:
  `let read_timeout = Duration::from_secs(60); let timer = runtime.sleep(read_timeout)`: one timer for the
  whole body, armed once. Arti's download schedule only decides the retries (3 tries a round, then the
  start reports BLOCKED 2). The header timeout (10 s) and the stream's begin timeout (5 s) are unchanged.
- **New rule** (same function, client side only): the body is read in **windows of 20 s**; a window that
  brought **less than 16 KiB (16,384 B)** ends the body with the same `DirTimeout` error as before; a
  body that keeps coming is cut at **300 s in all** (15 windows). A stalled body therefore times out after
  20 to 40 s (was 60 s); a slow one is no longer thrown away and retried from the start. Partial bodies are
  handled exactly as before (`partial_response_body_ok`, the error, the circuit retired).
- **Request headers are byte-identical:** no request code changed (`make_request`, `encode_request`, the
  headers and `Accept-Encoding` are untouched; only the body's read loop and the lab trace changed).
- **Lab switch** `set_fixed_timeout` (desk only, `torprio ... 1`) restores stock Arti's 60 s; it was on in
  t115c1b and t115c2.
- **Host test** `progress_timeout_115` (tor-dirclient, mock time): a body at 1 KiB/s for 150 s
  (20 KiB per window) completes; the same body with the fixed 60 s is cut at 60 s; a body that stalls after
  100 KiB is cut within 40 s; 512 B/s (10 KiB per window) is cut at 20 s; an endless body at 2 KiB/s is cut
  at 300 s. PASS.
- **On the board** the rule did not have to act: t115c3's body took 39.2 s. **Inference, not run:** each
  of t115c2's tries brought about 70 KB per 20 s, so none would have been cut by the new rule, and at its
  3.5 KiB/s the 770,158 B body would have taken about 215 s, inside the 300 s bound.

## 4. Decoupling (step 4)

The hypothesis does not hold, so no buffer was built: the decoder's input already is a queue the reader
never waits on, and the queue held at most 44.1 KiB (decoder at the idle priority, no load), 38.2 KiB
(under load) and 41.5 KiB (decoder at 3, under load). What was built is the priority, as Kconfig:

| Kconfig | Default | What runs there |
| --- | --- | --- |
| `SIMPLEGO_TOR_RUNTIME_PRIORITY` (new) | 3 | the runtime's workers and the blocking threads they start (TLS, cells, circuits, directory reads, the consensus parse); 0 = idle (before 0.115.0) |
| `SIMPLEGO_TOR_DECODE_PRIORITY` (new) | 3 | the thread that decodes an LZMA consensus while it arrives; 0 = idle (before 0.115.0) |

Both are capped at `SIMPLEGO_TOR_TASK_PRIORITY` (the Phone: 3). The directory's long background work
(the stored directory's load and parse ahead, the snapshot and its deflate) still runs at 1 or idle.
The parse and other long loops yield every 200 ms (#112), so a priority-3 runtime does not starve the
idle task: no watchdog event in any run.

- **Seen, not changed:** after t115c3's READY the save (the snapshot thread, idle priority) took
  between 2.5 and 3.5 minutes under the load; until then Tor's normal heap stayed at 10.7 MB (the texts
  wait for the save), then fell to 7,505,954 B. The card held the store (2,551,909 B) before the next
  install.

## 5. Thread stacks (step 5): FAIL

**Measured** (FreeRTOS high-water mark, the lowest free bytes of the fill pattern seen in 200 ms samples,
per thread name and stack span; most-used of the cold, warm and load runs):

| Thread | Stack | "Used" by the fill pattern | Where |
| --- | ---: | ---: | --- |
| tor-rt (runtime workers and blocking threads) | 200 KiB | 162,348 | warm and cold |
| tor-main | 48 KiB | 5,856 | |
| tor-dirpre | 48 KiB | 6,804 | **needs more than 17.8 KB** (below) |
| tor-mdahead | 64 KiB | 11,672 | warm |
| tor-dirsnap | 48 KiB | 13,544 | with a save |
| decoder (dirxz) | 32 KiB | 5,504 | cold |
| sha3 | 16 KiB | 1,340 | cold |
| dirpack (the store's deflate) | **96 KiB** | 7,216 | cold start and save; **not in #114's list** |
| a thread of the runtime, one of the snapshot thread | **12 KiB** each | 2,416 / 2,332 | **not in #114's list**, not identified |
| tor-dirload | 48 KiB | not used on these paths | |

**Set and tried (r115c):** each to its mark plus 25 % or at least 8 KiB (main 16, dirpre 16, dirsnap 24,
mdahead 20, decoder 16, sha3 12, dirpack 16 KiB; the runtime stays 200 KiB). **Result: FAIL.** At every
boot `tor-dirpre` (the boot-time parse of the stored directory) hit the stack guard ("Stack protection
fault", stack pointer 1,428 B beyond the 16 KiB bound): a **boot loop** from the install (10:43)
until I held the board in the ROM loader at 10:52, about 9 minutes. Every boot crashed in the boot-time
preload, before Tor made any network contact. The capture shows two of the crashes; the runner stopped at
the first panic it saw (10:44), and the loop went unwatched for about 7 minutes because I did not look at
the run as soon as it ended. The number of boots in the loop is not known (a boot and its crash took
about 2 s).

**Why the measure failed:** the fill pattern counts bytes that were written. A large stack frame that is
only partly written (a big local buffer) moves the stack pointer far beyond the bytes it touches; the
stack dump at the fault shows such a frame. So the marks above are lower bounds, not needs.

**Decision:** all stacks stay as they were; archive 0.115.0 has the sizes of 0.114.1. The reduction
needs a measure of the stack pointer's depth (for example the hardware stack guard at stepped sizes, or
the deepest saved stack pointer per task), which this assignment's boot budget did not allow after the loop.

| | Bytes |
| --- | ---: |
| Configured, #114's list (4 x 200 + 48 main + 48 snapshot + 48 + 48 + 64 load threads + 32 decoder + 16 hashing, KiB) | **1,130,496** (unchanged) |
| Plus what the measure found: dirpack 96 KiB, two 12 KiB threads | 98,304 + 24,576 |
| **All of Tor's threads at once** | **1,253,376** |

## 6. Total budget (step 6)

Against the Phone's **18,830,000 B** free after its own use. The region is reserved for good; the normal
heap and the C heap are the highest measured peaks of #114 and #115 for the case; the stacks are all of
Tor's threads that run in the case (configured sizes, section 5).

| Case | Region | Normal heap, peak | C heap, peak | Thread stacks | **Total** | **Spare (+) / gap (-)** |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold start, with its first save | 7,340,032 | 10,887,052 (t115c3, under load) | 96,528 | 1,253,376 | **19,576,988** | **-746,988** |
| Cold start, to READY | 7,340,032 | 10,810,046 (t114k) | 96,528 | 1,253,376 | **19,499,982** | **-669,982** |
| Warm start | 7,340,032 | 9,239,657 (t114w) | 368 | 1,253,376 | **17,833,433** | **+996,567** |
| Refresh (a diff while READY, with its save) | 7,340,032 | 10,079,714 (t114o) | 96,112 | 1,073,152 | **18,589,010** | **+240,990** |
| At rest after READY | 7,340,032 | 7,636,326 (t114w) | 368 | 942,080 | **15,918,806** | **+2,911,194** |

- Stacks per case: cold and warm all threads (1,253,376); refresh the runtime, main, snapshot, decoder,
  dirpack and the two 12 KiB threads (1,073,152); at rest the runtime, main, snapshot and the two 12 KiB
  threads (942,080).
- **Against the assignment's 19.28 MB:** that figure counted #114's thread list (1,130,496) and the
  normal heap to READY (10,810,046). The cold gap grows by the dirpack and 12 KiB stacks (122,880 B), the
  C heap (96,528 B) and, with the first save under load, 77,006 B more heap.
- Under the load the normal heap stays near its start peak until the save has run (10.7 MB for 2.5 to
  3.5 minutes after READY in t115c3): on a busy screen "at rest" begins only after the save.
- **Refresh under the load, measured (t115f, r115b, runtime at 3):** `torupdate` while READY got a diff
  (29,831 B; its compressed body 7,998 B in 43 ms) and applied it in 69.5 s (21.8 s of it applying the diff
  on a blocking thread); Tor's normal heap rose from 8,209,878 to 9,251,787 B, its peak in that boot was
  9,979,020 B, below #114's 10,079,714 B, which the table keeps. The save did not run within 400 s under
  the load. Stacks: the same marks as in the other runs.

## 7. Archive 0.115.0 (step 7)

- **0.115.0**: 63,782,034 B, SHA-256 `b6fc3d1cfc463f89894677050e7a471dbb6442fcecef45f45e84ecf98de23eba`,
  pinned in `components/simplego_tor/prebuilt/archive.cmake`. Built once (after the stack reductions were
  withdrawn), production profile (`board`, no `lab`): no `sgtor_lab_*` symbol, no `dl_trace` row; the
  trace recorder in tor-dirclient stays off (only the lab image turns it on). Its Rust code is r115b's
  (the board runs), with the stack constants named but unchanged and the host test added.
- It imports two new functions from the component, `sgtor_runtime_priority` and `sgtor_decode_priority`
  (`sg_tor_threads.c`, always built), which return the new Kconfig values.
- **Phone link check (build only): PASS** ("pinned archive 0.115.0 (SHA-256 checked)", build complete).
- **API:** the frozen transport API and the public headers are unchanged; two Kconfig options are new.
- **Docs:** `docs/integration-phone.md` section 16 (sections 14 and 15 kept).

## Checks

| Check | Result |
| --- | --- |
| tor-dirclient lib tests (with `progress_timeout_115`) | 23 pass |
| p4-tor xz_099, store_103, lzma_window_112 | PASS |
| p4-tor pack_109 | PASS |
| Board: watchdog events | 0 in every run |
| Board: request headers | no request code changed |
| Phone link check with 0.115.0 | PASS (build only) |
| Privacy check on the diff (`privacy092.py`, base `a68d274`) | PASS: 39 published files, 7,055 needles, 0 failures (private folders 086 to 095 and 101) |

Unchanged: certificates, consensus signatures, lifetime and the device floor, every digest, relay
selection, the clock rule, request headers, the frozen transport API, the public headers.

## Boots (budget 8 warm, 4 cold)

| Ledger | What | Booked |
| --- | --- | --- |
| 127, 128 | install r115a, its COM-open (no reset seen: the install boot's warm start went on, t115w) | warm 1, 2 |
| 129 | t115c1: `sdformat`, `torphone warm` (cold) | cold 1 |
| - | **one panic reboot** right after `torgo`: my sampler called lwIP's `tcpip_callback` during the boot's hold, before lwIP runs (assert "Invalid mbox"). Not booked; fixed in r115b (only once lwIP's thread exists) | (not booked) |
| 130, 131 | install r115b, its COM-open (no reset seen) | warm 3, 4 |
| 132 | t115c1b cold, no load | cold 2 |
| 133 | t115c2 cold, load, old priorities | cold 3 |
| 134 | t115c3 cold, load, priority 3 | cold 4 |
| 135, 136 | install r115c (smaller stacks), its COM-open | warm 5, 6 |
| - | **boot loop** of r115c (stack guard in `tor-dirpre`), 10:43 to 10:52, number of boots unknown; held in the ROM loader (`esptool --after no-reset`) | (not booked) |
| 137, 138 | install r115b again, its COM-open (no reset seen; t115f, the refresh) | warm 7, 8 |
| - | install r113a with `--hold` at the end (no boot) | - |

**8 of 8 warm, 4 of 4 cold booked; one cold start (129) was lost to my sampler bug. Two unplanned
events:** one panic reboot (r115a) and **one boot loop** (r115c, about 9 minutes, stopped by holding the
board). Not boots: the console attaches (t115w2, t115c3s), the card listing. **COM8:** r113a (main, normal
heap, no region) written and verified with `--hold`; it waits in the ROM loader and runs r113a at its next
reset or power-on. The card holds the store saved after t115c3 (or a later one of t115f's boot).

## Follow-ups

- **Measure the stacks by depth, not by touched bytes**, then shrink them (section 5).
- **The microdescriptors under load** now take longest (132 s of t115c3's 289 s): their download and
  parse run on the runtime (priority 3) and their registration in the directory work below it.
- **The save under load** runs at the idle priority (2.5 to 3.5 minutes after READY in t115c3); until it
  has run the normal heap stays at its peak.
- **The cold gap** (747 KB with all stacks and the first save) remains; stacks alone cannot close it.

Time: 09:36 to 11:30 (about 1 h 55 min) of the 3 hours.
