# #112 results: Tor on a fragmented heap, no abort

Assignment: [#112](112-phone-robust.md). COM8 only (COM14 not touched), core `2b814e1` (read only),
desk images r112a to r112d (r110a's settings: XIP off, exit path off, the home relay's onion). Numbers:
[`evidence/runs-112.json`](../../experiments/arti-p4-desk/evidence/runs-112.json). 1 MB = 10^6 bytes; the
allocator's threshold "1 MiB" = 1,048,576 bytes. Lab changes: `lab112.patch` and `lzma-rs-lab112.patch`
against "lab110 state (start of #112)".

## Result

| | |
| --- | --- |
| Phone-like heap, warm start (t112pw) | **BLOCKED (memory)** at 4.6 s, no abort. Refused: the stored consensus text, 3,634,420 B, against a largest free block of 1,835,008 B |
| Phone-like heap, cold start (t112pc) | **BLOCKED (memory)** at 4.5 s, no abort, at the same block. **INCONCLUSIVE for the download path**: the lab cold start still loads the stored directory before it ignores it (below) |
| Phone-like heap, consensus diff | **not run**: no tool can put an older store copy on the board (below) |
| Retry after BLOCKED, same boot | pinned PSRAM given back, `torstart`: **READY** 27 s later, no reboot |
| Normal heap, warm (t112i, t112j, t112k) and cold (t112c) | **READY** each time; cold first circuit 77.6 s (#110: 82.6 s), peak 11.08 MB |
| Panic on a failing stderr | **none**: fd 2 failing with EIO, every Rust print path returned, Tor stopped and started again |
| Longest non-yielding stretch of a Tor thread | **733 ms** of CPU time (r112d); before the last fix 2,579 ms. Idle gaps caused by Tor threads: at most 901 ms |
| Second Guard state provisioning in one boot | reproduced (host, Arti's own error text) and fixed; same-boot stop and start on the board: READY |
| Archive 0.112.0 | 63,751,132 B, SHA-256 `e83ef632dc069a88ceeded32b1b219661f73d6a6c8d302833b3f0c9bb6392795`; Phone link check **PASS** (build only) |

**What the Phone-like heap shows.** With no free block above 2 MB no start can reach READY: the consensus
text (about 3.63 MB) must be one block, because Arti's parser and the signature digest take it as one
`&str` (not rewritten, as the assignment says). What changed is how the start ends: before, a failed
allocation of that size, or of the 1.97 MB router list, aborted the device; now the start ends in
BLOCKED reason 6 at once, frees what it held, and `simplego_tor_start` again is the retry. The Phone
needs one free block of about 3.7 MB (with the 4 MiB decoder reservation of a download: 4.2 MB, section 2)
at the time Tor starts or refreshes.

## 1. The Phone-like heap (lab, step 1)

`lab112.c` `lab_phone_heap(16,500,000, 2,000,000)`: all free PSRAM is taken in holes of 1,833,280 bytes
(16.5 MB / 9), each followed by a pinned 256-byte block; the rest is pinned whole; then exactly 9 holes are
freed. Measured before Tor (both runs the same): free PSRAM 16,515,444 B, largest free block 1,835,008 B
(before the pin: 33,547,496 free, 33,030,144 largest). Ways to get it, desk app only:

- console `torphone warm|cold KB`: one software restart with the heap pinned and the start ceiling KB;
- image built with `build-desk.ps1 -PhoneHeapKB KB` (r112d): every power-on or external reset boots
  pinned (a panic or watchdog restart does not, so it cannot loop);
- console `torphone release`: the pinned blocks back (the retry test).

The ceiling was 15,872 KiB (`start_ceiling_exceeded.ceiling` = 16,252,928). The archive has none of this.

## 2. Allocations of 1 MiB or more (step 2, 3)

### The mechanism (p4-tor `alloc.rs`, product code)

- **Checked before it is tried.** A request of at least 1 MiB (alloc, alloc_zeroed, a growing realloc)
  is tried only if the largest free PSRAM block holds it plus 64 bytes (new C hook `lab_largest_free`,
  `heap_caps_get_largest_free_block`). Otherwise the allocator returns null and records the refusal (size,
  largest free block, session step).
- **BLOCKED (memory).** The watchers that stopped a start at its ceiling (#103) also stop it when a block
  was refused since the start began: before the runtime, after the preload, during the bootstrap and, new,
  during the wait for a consensus inside its window after the bootstrap (the overnight case retried there
  until BLOCKED DIR_EXPIRED). Row `start_ceiling_exceeded` carries `refused_size`,
  `refused_largest_free`, `refused_step`, `biggest_request`; status text "the start needs a larger free
  memory block". The start's memory is released; a new `simplego_tor_start` is the retry.
- **realloc in place.** The archive's allocator had no `realloc`: `GlobalAlloc`'s default makes a second
  block of the new size, copies and frees. Every `shrink_to_fit` of a consensus text therefore asked for
  a second contiguous block of the text's size, infallibly. It now calls `heap_caps_realloc` (new C hook
  `lab_realloc`) for natural alignment: a shrink stays in place without a second block.

### What the Phone's aborts were

| Phone abort | What it was | Now |
| --- | --- | --- |
| 1,966,080 B (warm start after use, 7.3 s) | 16,384 × 120 B: the consensus router list grown by doubling after its one exact reservation (fallible) had failed | growth fallible (`try_reserve`): the parse ends with an error, the start with BLOCKED |
| 3,631,147 B (applying a diff) | the diff result's length: `out.shrink_to_fit()` in `tor-consdiff` with the default realloc (second block, infallible) | shrink in place; the result's reservation was already fallible and is now checked |
| 4,194,304 B per download try | the streamed LZMA decoder's first reservation (fallible): Arti retried until DIR_EXPIRED | refused at once, BLOCKED (memory) also in the wait after the bootstrap |

### Allocation list

Sizes on the board (32-bit) from the `mem_tor` rows and the refusal rows of these runs; host twin sizes
(64-bit, `host-warm` with line tables, `P4TOR_SITE_MIN=1048576`: cold, and warm from a 22-hour-old private
store copy, which applied a consensus diff) where marked.

**Chunked (no single block of 1 MiB or more any more):**

| Block | Before | Now | Where |
| --- | --- | --- | --- |
| LZMA window of the stock decoder (`lzma_decompress`, `LzCircularBuffer`) | up to the dictionary (4 MiB), grown by doubling reallocations | pages of 64 KiB, each made when first written (fallible) | vendored lzma-rs `decode/lzbuffer.rs` |
| Parse-ahead microdescriptors | 2,217,240 B, one vector | batches of 1,024 (about 222 KB), each reserved once (fallible; a microdescriptor that gets no room is left out and takes the cache path with every check) | `tor-dirmgr` `lab_pre.rs`, `bootstrap.rs` |
| Registered microdescriptors (`register_microdescs` collected all at once) | about 2.2 MB | one batch at a time | same |
| Deflated consensus and the deflate's output buffer | about 1.05 MB and 1.2 MB | chunks of 128 KiB; the slot writer copies them in order, the reader inflates across them | `storage/lab_pack.rs`, `p4-tor` `dirflash.rs` |

The chunked deflate stream is not byte-equal to the one-vector stream (miniz flushes by the room it gets:
429,760 against 429,895 B in the test) but is valid raw deflate that inflates to the same text (host test,
and on the board: t112c's first save wrote it, and the read-back checked it).

**Fallible and checked (they stay contiguous):**

| Block | Board size | Site |
| --- | --- | --- |
| Consensus text read from the store | 3,634,420 B (t112pw, t112pc: the refused block) | `dirflash::inflate_exact` |
| Decoder output of a downloaded consensus | first reservation 4,194,304 B (streamed LZMA), then shrunk in place to the text (3,632,137 B, t112c) | `tor-dirclient` lab `XzThread`; one-shot: `src × 5` (3,828,080 B on the twin) |
| Diff result | base + inserted lines (3,827,305 B on the twin), shrunk in place to the text | `tor-consdiff` `lab_apply_diff_stream` |
| Consensus router list | 1,201,200 to 1,213,680 B (10,010 to 10,114 × 120 B) | `tor-netdoc` `parse2::multiplicity` (exact reservation from the "r " lines, then fallible growth) |

**Left, not identified:** one block of **1,263,616 B** (t112c, made after READY, session step
`warmup_start`: the first save and the home relay's onion connection) and **1,284,096 B** (t112i, live at the
peak of the refresh during the start). Both are 128 B × about 10,000 (9,872 and 10,032), so probably one
entry per relay; the host twin never makes it (it opens no onion connection), and the board has no
backtraces. Whether it is fallible is not known. It fits the Phone's blocks of 1.4 MB and more, but not the
1.0 MB seen during starts.

**Remaining contiguous needs above 1 MiB, exact sizes (board):** the consensus text 3,632,137 to 3,634,420 B
(it depends on the consensus); the streamed decoder's reservation 4,194,304 B; a diff result's reservation
of the base plus the inserted lines (3,827,305 B on the twin); the router list 1,201,200 to 1,213,680 B;
the unidentified 1,263,616 / 1,284,096 B. Not on the board: the twin's 16 MiB slot file.

## 3. Board runs (step 7)

| Run | Image | Heap | Result | Tor heap peak | Lowest largest free PSRAM (30 s samples) | Largest single request | Time |
| --- | --- | --- | --- | --- | --- | --- | --- |
| t112i | r112a | normal | READY (a refresh inside the start) | 14.63 MB (refresh); start 10.28 MB | 15,728,640 | 3,632,137 | ready 43.8 s, first circuit 15.3 s |
| t112j | r112b | normal | READY | 10.30 MB | 19,922,944 | 3,632,137 | 26.4 s / 15.6 s |
| t112k | r112c | normal | READY | 10.29 MB | 19,922,944 | 3,632,137 | 27.0 s / 15.9 s |
| t112c | r112c | normal, cold | READY | 11.08 MB start, 12.76 MB first save | 15,990,784 | 3,634,420 | 91.3 s / 77.6 s |
| **t112pw** | r112d | **Phone-like, 15,872 KiB** | **BLOCKED (memory)** | 3.07 MB | **1,835,008** | 3,634,420 (refused) | blocked at 4.6 s |
| **t112pc** | r112d | **Phone-like, 15,872 KiB, cold** | **BLOCKED (memory)** | 1.74 MB | **1,835,008** | 3,634,420 (refused) | blocked at 4.5 s |
| t112pw retry | r112d | released | READY | (in the boot's counters) | | | 27 s after `torstart` |

No run had a panic, an abort line, an unexplained restart or a task watchdog line.

- **The cold run on the Phone-like heap did not reach the download.** The desk's lab cold start
  (`torcolddir`, `torphone cold`) ignores the stored directory only after the boot-time preload has
  loaded it (also in t112c: loaded, then discarded), and that load asked for the 3.63 MB text. So
  t112pc ended where t112pw did. On the Phone, a cold start without a stored directory would ask for
  the decoder's 4 MiB reservation first, which the check refuses the same way. **INCONCLUSIVE on the
  board.** The host twin ran that path with a pretended largest block of 2,000,000 B (`P4TOR_LARGEST`):
  every consensus download refused, no abort and no panic in 5 minutes (it has no BLOCKED logic, so it
  retried). A board run needs a lab cold start that skips the preload; no boots were left for it.
- **The diff run was not possible.** The board's store is refreshed within 10 minutes while it runs, so it
  holds no old directory. The private lab area has older copies (the twin's 22-hour-old store of #110 and a
  pre-#092 board backup), but `run092.py` and `board092.py` can only back up and erase the directory
  partition, not write a copy to it. A restore command for `tor_dir`, or holding the board off for hours,
  would be needed; neither was done. On the Phone-like heap the diff could not be reached anyway: the
  start stops at the stored text first. The diff path ran on the host twin (no fragmentation): reservation
  3,827,305 B, text 3,632,137 B.
- **Retry path:** after t112pw's BLOCKED, `torphone release` gave back 29 pinned blocks (free 32,018,528,
  largest 16,777,216) and `torstart` reached READY at 111.2 s (started 84.6 s), in the same boot.

## 4. No panic on a failing console (step 4)

- **Writer.** p4-tor's rows (`SG82`) and the tracing subscriber go through `sgtor::lossy::Lossy`, which
  drops output when the write fails; the subscriber's own error report (`log_internal_errors`, an
  `eprintln!`) is off.
- **Every other path.** Both archive builds (`build-desk.ps1`, `build-archive.ps1`) rename the archive's
  `write` import to `sgtor_stdio_write` (new `sg_tor_threads.c` in the component): a failed write to fd 1 or 2
  is reported as done and counted. Rust's `print!`, `eprint!` and panic messages, in any crate, call `write`,
  so none of them can fail any more. The archive imports no `writev`. Other descriptors are unchanged.
- **Proof on COM8 (t112i, `torstderr`, lab):** fd 2 was closed and reopened on a file system whose writes
  fail with EIO (`stderr_failing`: fd 2, `write` -1, errno 5). Then `eprintln!`, `eprint!`,
  `writeln!(stderr)`, the lossy writer and a `tracing` event: all returned (`stderr_probe.returned`
  true), 130 bytes dropped by the guard, no panic. Then `torrestart` with fd 2 still failing: READY.

## 5. Threads (step 5)

- **Names:** the archive sets each thread's configuration before it spawns it (`sgtor_thread_next`):
  `tor-main`, `tor-rt` (the runtime's workers and the blocking threads they start), `tor-dirpre`,
  `tor-dirload`, `tor-dirsnap`, `tor-mdahead`; threads spawned inside Arti's crates (deflate, SHA3,
  LZMA) inherit their spawner's. The C start sets `tor`. Seen in the `stacks` rows.
- **Kconfig:** `SIMPLEGO_TOR_TASK_PRIORITY`, **default 3**: below ESP-IDF's default for POSIX threads (5,
  what Tor had inherited) and below a UI task at 4 or more (LVGL's port task); it is also the highest a Tor
  thread takes (`tor_task_priority` is capped), the directory work runs lower (1 or idle) as before.
  `SIMPLEGO_TOR_TASK_CORE`, **default -1** (no affinity).
- **Yield points:** in the SHA3 of the stored consensus (64 KiB pieces), the parser's `next_item`, the
  parse ahead, the microdescriptor registration, the diff, the store's inflate and deflate, and the LZMA
  input. A thread that ran 200 ms since its last yield sleeps one tick (the idle task and lower
  priorities run). No check, order or result changes.
- **Measured (step 5's number).** Two measures: the Rust side's longest stretch between yields inside the
  long loops, in the thread's own CPU time (FreeRTOS run-time stats, lab sdkconfig only); and, in the desk
  app, how long each core's idle task was kept out, with the task sampled on that core every 20 ms.

| Image | Longest Tor stretch (CPU) | Idle gaps from Tor threads | Other idle gaps |
| --- | --- | --- | --- |
| r112c (t112k) | **2,579 ms** | 1,162 and 1,915 ms on core 1, `tor-dirpre` (the boot-time parse of the stored consensus) | core 0 not attributed in that build |
| r112d (t112pw retry) | **733 ms** | at most **901 ms** (`tor-dirpre`, `tor-mdahead`) | 1,629 ms `pq_crypto`/`main` at boot, 1,258 ms `main` after the relay connection (SimpleGo core tasks, not Tor) |

  The 2.6 s came from the parser: the derived parsers call `next_item()`, not the iterator's `next()`
  where the first yield point was. r112d moved it. The r112d figure is from one start (the retry in
  the same boot); the earlier wall-clock figures (29.8 s r112a, 3.2 s r112b) counted time the thread was
  blocked or preempted and are not stretches.

## 6. The second Guard state provisioning (step 6)

- **Cause.** `simplego_tor_start_cold` provisions the state (`DurableStateMgr::provision`), which refuses
  a state that exists: `AlreadyExists`, reported as "IO error while storing persistent data on persistent
  storage manager". The first provisioning of a boot writes the state, so the second in the same boot
  found its own state (or the first session still held it) and failed; after a reboot the Phone opened the
  existing state instead.
- **Reproduced** on the host with Arti's own call (`p4-tor/tests/provision_112.rs`): the second
  `provision()` in one process fails with exactly that text.
- **Fix** (`p4-tor` `warm::open_state`): a provisioning that fails while this boot has provisioned already
  opens the state with `open_existing` and its checks. A state from before the boot is still refused (same
  test). On the board the state from before the boot exists and may not be cleared, so the board ran the
  rest of the sequence: `torrestart` (stop, start, no reboot) in t112i, three sessions in one boot, READY
  each time (stop 1.3 s and 0.8 s).

## 7. Archive 0.112.0 (step 8)

- **0.112.0**: 63,751,132 B, SHA-256 `e83ef632dc069a88ceeded32b1b219661f73d6a6c8d302833b3f0c9bb6392795`,
  pinned in `components/simplego_tor/prebuilt/archive.cmake`. Production profile (`board`, no `lab`): no lab
  export, no `write` import.
- Phone link check (build only): **PASS** ("pinned archive 0.112.0 (SHA-256 checked)", build complete).
- For the Phone: the frozen transport API and `simplego_tor_status.h` are unchanged. The component has one
  more C file (`sg_tor_threads.c`, in its CMake list) and two Kconfig options; the archive imports four
  more symbols from it and the platform layer (`sgtor_thread_next`, `sgtor_thread_cpu_us`,
  `sgtor_stdio_write`, `lab_realloc`, `lab_largest_free`). A device with its own platform layer
  (`SIMPLEGO_TOR_PLATFORM=n`) must provide `lab_realloc` and `lab_largest_free`.

## Checks

| Check | Result |
| --- | --- |
| tor-dirmgr lib (lab-compact-cache) | 62 pass (61 + `chunked_deflate_round_trips`) |
| tor-dirclient lib, tor-consdiff lib, tor-netdoc lib | 22, 16, 126 pass |
| p4-tor: pack_109, store_103, stop_106, stop_load_107, sha3_098, xz_099 (2), sgtor 22, **lzma_window_112**, **provision_112** | PASS |
| lzma-rs's own tests | not run (its dev-dependencies are not in the offline lab); the paged window is tested through p4-tor |
| Phone link check with 0.112.0 | PASS (build only) |
| Privacy check on the diff (`privacy092.py`, base `bbd7cfc`, private folders 086 to 101 and the #112 work folder) | PASS: 27 published files, 0 failures |

Unchanged: certificates, consensus signatures, lifetime and the device floor, the SHA3 of a stored
consensus, each microdescriptor's SHA-256, relay selection, the clock rule, request headers (no request
code changed).

## Boots (budget 8 warm, 6 cold)

| Ledger | Run | Kind |
| --- | --- | --- |
| 94 | install r112a (t112i) | warm 1 |
| 100 | r112a: reset when COM8 opened after the flash (booked after the fact, #107) | warm 2 |
| 95 | install r112b (t112j) | warm 3 |
| 101 | r112b: COM8 open reset | warm 4 |
| 96 | install r112c (t112k) | warm 5 |
| 102 | r112c: COM8 open reset | warm 6 |
| 97 | t112c (`torcolddir`) | cold 1 |
| 98 | install r112d (t112pw, Phone-like heap) | warm 7 |
| 103 | r112d: COM8 open reset (Phone-like heap) | warm 8 |
| 99 | t112pc (`torphone cold`) | cold 2 |

**8 of 8 warm, 2 of 6 cold.** No boot loop, no panic. Not boots: the in-process restarts (`torrestart`
twice, `torstart` once) and the console probes. The board is left running **r112d** after t112pc: Phone-like heap pinned, Tor
BLOCKED (memory). Every power-on or hard reset of this image pins the heap again; the next assignment
should install a normal image first (two boots). Four images instead of one: r112b to r112d each fixed a measurement or the parser's yield
point found by the run before.

Time: 19:17 to 20:40 (1 h 23 min) of the 3 hours.
