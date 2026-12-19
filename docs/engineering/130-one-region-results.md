# #130 results: all of Tor in one fixed region of at most 8 MB (criterion 1)

Assignment: [#130](130-one-region.md), draft PR [#42](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/42). Code and host tests only: no board, COM8 and
COM14 not touched, no archive built. Lab: [`lab130.patch`](../../experiments/arti-p4-desk/lab/lab130.patch) against
"lab127 state (r127a)" (`3c4def2`). Desk image **r130a** built, not flashed (section 6). 1 MB = 10^6 bytes.

## Result

| | |
| --- | --- |
| Design | The region becomes an **ESP-IDF heap of its own** (TLSF, its own lock), registered with a capability bit no other code asks for. Tor's Rust heap of every size, its C heap and its thread stacks ask for that bit, so they come from the region only. The #114 places are gone (section 1) |
| Region size | **8,000,000 B** (`SIMPLEGO_TOR_ARENA_MIN_BYTES`, Kconfig `SIMPLEGO_TOR_REGION_BYTES`). Expected peak from #128's board figures in one heap: **about 7.8 to 8.0 MB**, so the margin is **small, 0 to about 0.2 MB**; the board run decides (section 3) |
| BLOCKED 6, never an abort | The free part below a 256 KiB reserve, or a refused request, stops a start with BLOCKED, reason MEMORY (6). A request under 1 MiB is never refused (that would abort Rust): served from the reserve, past it outside and counted (expected 0) |
| Stop, cancel, restart | Same heap for every start of a boot; a stop gives everything back but the boot's statics (host: +40 B after the first counted start, then flat) |
| What stays outside | lwIP, esp_hosted, Ethernet and FATFS buffers, the FreeRTOS task control blocks and esp_pthread's small records (internal RAM, the device's), the status and flash-owner task stacks (internal by design). Section 2 |
| Rows for the board | `SG130 region` (lab), `res.region` and `mem_tor.region` (archive): use, peak, largest free, free blocks, refusals, reserve events, escapes, Tor's stacks in and out of the region, Tor's Rust bytes outside it (section 4) |
| Host tests | **PASS**: side-by-side 5 of 5, 0 differences; the 2 new tests and the twin flows (Tor's own paths: 0 refused, 0 outside); p4-tor 27 files, 88 tests; tor-dirmgr 66; tor-consdiff 19; tor-dirclient 26. `files_125` races with itself in parallel, also on r127a's code (section 5) |
| r130a | **Built, not flashed:** `D:/t130/desk-a/build/sg_desk_device.bin`, r127a's settings with an 8,000,000 B region (section 6) |
| Device-side fix found | The desk's Phone-like heap took "all free PSRAM" with bare `MALLOC_CAP_SPIRAM` requests and would have pinned the region; the desk's PSRAM requests now carry `MALLOC_CAP_DEFAULT`. The Phone needs the same (section 1.6, integration-phone section 27) |

## 1. Design

### 1.1 The region as Tor's heap

- `simplego_tor_set_arena(base, len)` (unchanged signature) registers the region as a heap with
  `heap_caps_add_region_with_caps()`. ESP-IDF allows a region that lies inside a block taken from an existing heap
  (`heap_caps_check_add_region_allowed`, case 3: "allocate memory from heap, then change the capability and call this
  function to create a new region for special application") and inserts the new heap **in front of** the others, so
  `heap_caps_free()` and `heap_caps_realloc()` find a region block by its address.
- The region's capabilities: `MALLOC_CAP_PID7` at the first priority (ESP-IDF: "PIDs are not currently used"), and
  `SPIRAM | 8BIT | 32BIT` at the last. Tor asks for `PID7 | SPIRAM | 8BIT`: only the region has PID7, so Tor's
  requests are served there and nowhere else. The device's `malloc()` asks for `MALLOC_CAP_DEFAULT`, which the region
  lacks: it never reaches the region.
- Every allocation of Tor goes through `sg_tor_arena.c`:
  - **Rust heap, every size:** the archive's global allocator (`lab_alloc`, `lab_realloc`, new `lab_free`;
    `sgtor_heap_alloc`, `sgtor_heap_realloc`, `sgtor_heap_free`). The #113/#114 threshold and places are switched off
    (`sgtor_arena_threshold()` returns 0); the save works on the one heap (its place logic stays in the code, unused).
  - **C heap** (zstd, SQLite, ring; `malloc` renamed to `tor_c_malloc` by the archive build): the same calls.
  - **Thread stacks:** `sgtor_thread_next()` sets esp_pthread's `stack_alloc_caps` to Tor's capabilities; FreeRTOS
    takes each Tor thread's stack with `heap_caps_malloc(caps)` and frees it into the region when the thread ends.
    The runtime's workers inherit the configuration (`inherit_cfg`).
- No region (the call not made): everything as 0.112.0 (the device's PSRAM heap).

### 1.2 Fragmentation

- TLSF: good fit, constant time, neighbours merged at once.
- The large texts that split #113's shared heap (12 MiB needed) no longer live in memory: the consensus, the diff
  results and the microdescriptors go through the card since #120 to #125. The largest single requests left are the
  save's vectors and the runtime stacks (200 KiB).
- A request of 1 MiB or more is tried only if the region's largest free block holds it (#112's check, now on the
  region); the archive asks for these fallibly, so a refusal is an error that ends the start with BLOCKED 6.
- A save starts only with 1,572,864 B free in the region (1.25 MiB, the most a save grew in #128, plus the reserve) and a
  largest free block of 768 KiB; else it waits 60 s and asks again (`SAVE_NEED_FREE_REGION`).
- Rows: largest free block and free blocks (`free_blocks`) at every resource row, for the board run to show how far
  the heap is split.

### 1.3 When the region is full

- **Reserve:** 256 KiB at the end of the region are never planned for. When the free part falls below it, the event
  is counted (`below_reserve`) and the start stops at its next check with BLOCKED, reason MEMORY (6)
  (`alloc::memory_stop`, as #112's refusals). Requests still in flight are served from the reserve.
- **Refused:** a request of 1 MiB or more that the region cannot hold returns null (the caller asked fallibly).
- **Never an abort:** a request under 1 MiB is never refused, because Rust aborts on a failed infallible allocation.
  Past the reserve it is served from the device's PSRAM heap, counted (`escaped`, `escaped_bytes`, `escaped_live`),
  and stops the start. Expected 0; the board run reports it.

### 1.4 First and last allocation: start, stop, cancel, restart

- The region is registered once per boot, before the first start (`ESP_ERR_INVALID_STATE` after a start has begun).
  It cannot be unregistered (ESP-IDF has no call for it) and stays Tor's until the restart: the device must neither
  free nor zero it (the latter was allowed for #113's region; no longer).
- Each start (`start_mark`, `sgtor_arena_begin`) restarts the start's peak at what is in use and records it
  (`used_at_start`). Nothing is laid out again: the same heap serves every start of a boot.
- A stop or a cancel frees what the start held back into the region; the threads' stacks go back when they end. What
  Tor keeps for the boot (statics, made once) stays. Rows: `used_at_start` of the next start against the first.
- Blocks made before the region was set (none on the desk board: the region is set before Tor's first allocation)
  are freed where they are and counted as outside until then.

### 1.5 What stays outside, and why

| What | Where | Why |
| --- | --- | --- |
| lwIP: sockets, PCBs, pbufs of Tor's TCP connections | internal RAM / lwIP pools | the device's network stack allocates them for any socket |
| esp_hosted (Wi-Fi) and the Ethernet driver: DMA buffers | internal (DMA) RAM | DMA-capable memory, the drivers' own |
| FATFS: the file objects (`FIL`, about 4.6 KB each, at most 2 for Tor) and directory handles of Tor's card files | the device's `malloc` (internal under 16 KiB with `SPIRAM_MALLOC_ALWAYSINTERNAL`) | allocated by the VFS/FATFS layer, not by Tor |
| FreeRTOS task control blocks of Tor's threads (about 0.4 KB each) | internal RAM | `pvPortMalloc` in FreeRTOS; a dynamic task's TCB is always internal |
| esp_pthread's records (`esp_pthread_t`, the start argument, thread-specific data nodes; tens of bytes each) | the device's `malloc` | made by ESP-IDF's pthread layer with `malloc` |
| The status task `torstat` (6 KiB) and the flash owner `sgtorflash` | internal RAM | flash and NVS work needs an internal stack (unchanged; `SIMPLEGO_TOR_STATUS_STACK_PSRAM` as before) |
| The region's heap record (`heap_t`, a few dozen bytes) | internal RAM | ESP-IDF's heap registry |

Tor's own allocations never took internal RAM through `ALWAYSINTERNAL`: the archive's allocators always asked for
PSRAM explicitly (`lab_alloc`, `tor_c_malloc`), and still do. What internal RAM Tor causes is the table's list, which
#130 does not change.

### 1.6 Known limit: the device's PSRAM requests

A device request for `MALLOC_CAP_SPIRAM` (without `MALLOC_CAP_DEFAULT`) that the device's PSRAM heap cannot serve
falls to the region at the last priority (ESP-IDF matches any heap holding the asked capabilities). It would take
Tor's memory. The device avoids it by adding `MALLOC_CAP_DEFAULT` to its own PSRAM requests (the region lacks it), or
by keeping its PSRAM heap from running out. The stack row counts other tasks' stacks found in the region; other
foreign blocks are not separated from Tor's in the rows.

## 2. What changed

| File | Change |
| --- | --- |
| `components/simplego_tor/sg_tor_arena.c` | rewritten: the region as a heap, Tor's alloc/free/realloc, reserve, escapes, rows, stack census; the #113/#114 place calls kept as stubs (threshold 0) |
| `include/simplego_tor_start.h` | additive: `simplego_tor_region_stats_t`, `simplego_tor_region_stats()`; `SIMPLEGO_TOR_ARENA_MIN_BYTES` = 8,000,000 |
| `Kconfig` | new `SIMPLEGO_TOR_REGION_BYTES` (default 8,000,000); `SIMPLEGO_TOR_ARENA_THRESHOLD_KB` marked unused |
| `sg_tor_threads.c` | stacks with Tor's capabilities, thread names recorded for the stack rows |
| `platform/sg_tor_platform.c` | `lab_alloc`, `lab_free`, `lab_realloc`, `lab_largest_free`, `tor_c_*` through the region; `tor_resources` reports the region as Tor's PSRAM |
| `CMakeLists.txt` | `-u` for the new archive imports |
| `rust/board_smp.rs` | save gate with the region's figure (`SAVE_NEED_FREE_REGION`); `region` in `mem_tor` |
| Lab `p4-tor` (`lab130.patch`) | `alloc::one`: region events stop a start, Tor's Rust bytes outside the region (by address), rows, the host twin; `board.rs`: `TorHeap` (frees through `lab_free`), `res.region`; `warm.rs`: the save's rows also without a place; test `region_130.rs` |
| Desk device (lab) | `lab.c` as the platform file; `lab113.c` row `SG130 region`; `app.c`/CMake/`build-desk.ps1`: `-ArenaBytes` |

Security checks and request headers: untouched (no change in any Arti crate; the side-by-side suite, section 5).

## 3. Region size

### 3.1 Proposal: 8,000,000 B

`SIMPLEGO_TOR_ARENA_MIN_BYTES` = `CONFIG_SIMPLEGO_TOR_REGION_BYTES` = **8,000,000 B**, the most criterion 1 allows. A
smaller region is not proposed: the board figures below leave no room under 8 MB to give away.

### 3.2 What Tor needs in one heap (from #128's board figures)

The host cannot run Tor's whole life (circuits, channels, the network) offline, so the peak in the region comes from
#128's rows on the desk board, recounted for one heap: what was "region in use + heap outside" is now one Rust heap,
measured as the archive's counting allocator's peak (`save_heap.peak` during a save, the heap's peak since boot for a
start); plus the C heap and all of Tor's thread stacks (#115: 1,253,376 B, every thread at once: an upper bound).
Unlike #128's method, peaks that fell at different moments are no longer added: in one heap only what lives at once
counts.

| Case (#128 run) | Rust heap peak | C heap | Stacks | **Sum** | Under 8,000,000 by |
| --- | ---: | ---: | ---: | ---: | ---: |
| A cold, no load (t128b) | 5,854,416 | 96,576 | 1,253,376 | **7,204,368** | 795,632 |
| A's save | 6,191,065 | 96,576 | 1,253,376 | **7,541,017** | 458,983 |
| D warm (t128c) | 5,423,259 | 320 | 1,253,376 | **6,676,955** | 1,323,045 |
| C refresh under load (t128d) | 6,332,993 | 96,444 | 1,253,376 | **7,682,813** | 317,187 |
| C's save | 5,700,612 | 96,444 | 1,253,376 | **7,050,432** | 949,568 |
| B cold, load (t128e) | 5,771,655 | 96,520 | 1,253,376 | **7,121,551** | 878,449 |
| F warm (t128f) | 5,419,468 | 96,572 | 1,253,376 | **6,769,416** | 1,230,584 |
| E cold, load (t128g) | 5,443,593 | 96,324 | 1,253,376 | **6,793,293** | 1,206,707 |
| **E's save** | 6,473,660 | 96,324 | 1,253,376 | **7,823,360** | **176,640** |

Not in these sums, and new in one heap:

- **The heap's own overhead:** TLSF adds 4 B per block on the P4 plus rounding to 4 B, and a control structure of a
  few KB. With some 20,000 to 40,000 live blocks (an estimate: the host's directory flows alone peak at 1,100 to
  5,900 blocks, `blocks_peak` in 3.3) that is about **0.1 to 0.3 MB**.
- **Fragmentation:** free pieces too small for the next request. Not measurable on the host (the twin has no
  layout); the board rows give `largest_free` and `free_blocks`.

**Expected peak: about 7.3 to 7.7 MB at starts and warm starts, 7.8 to 8.0 MB in a refresh under load and in a
save after a cold start under load.** The margin at 8,000,000 B is therefore **about 0.2 to 0.8 MB at starts and
close to 0 in the worst save**. Two rules keep the worst case from running the region out:

- a start stops (BLOCKED 6) when the free part falls below the 256 KiB reserve, so starts end at most about
  7.74 MB in use;
- a save begins only with 1,572,864 B free (`SAVE_NEED_FREE_REGION`: E's save grew 1.37 MB) and waits otherwise
  (`deferred_low_memory` in its row). A refresh is not gated: one that crosses the reserve after READY goes on from
  the reserve (counted, `below_reserve`).

Whether 8,000,000 B holds in every case is for the board series of r130a: the figure that decides is
`region.heap[3]` (peak since boot, heap overhead and fragmentation included) against 8,000,000, with `escaped` 0.

### 3.3 Host measurements (the twin)

`alloc::one` on the host: a region of a given length over Tor's Rust heap (requested bytes + 8 B per block, no
layout), with the board's reserve and refusal rules; 64-bit host (pointer-heavy structures are larger than on the
P4). The flows are #120 to #127's tests run under the twin, one flow per process
(`a000_twin_on FLOW zzz_twin_report`).

| Flow (test) | What it runs | Rust peak, unbounded | Blocks peak | At the board's share (6,650,048 B) |
| --- | --- | ---: | ---: | --- |
| `files_125::phases_together_stay_at_two_125` | cold body file, microdescriptor file, refresh and save phases together | 4,017,948 | 4,058 | fits: 0 refused, 0 outside, 1.46 MB to spare |
| `files_125::refresh_right_after_unsaved_cold_start_125` | refresh right after an unsaved cold start | 3,526,892 | 2,054 | fits, 3.12 MB to spare |
| `card_phase_127::save_never_beside_refresh_127` | **#115-like concurrency**: refreshes, saves of 3,000 texts, spooled responses and appends at once | 4,175,508 | 3,066 | fits, 2.47 MB to spare |
| `md_fault_127::lost_card_write_never_blocks_saves_127` | three sessions: 3 threads appending, spooler, lost write, saves, refresh | 3,550,784 | 3,338 | fits, 3.10 MB to spare |
| `save_wait_124::save_waits_for_missing_microdescs` | the save's wait | 14,626 | 108 | fits |
| `stream_120` (warm: the stored consensus streamed) | stock and lab side by side on the private copy | 19,387,515 | 5,656 | not a measure of Tor (below) |
| `refresh_121` (refresh against stock) | stock and lab side by side | 19,631,050 | 5,650 | not a measure of Tor |
| `cold_122` (cold download against stock / body to file) | stock and lab side by side | 18,783,373 / 8,026,383 | 5,892 / 1,556 | not a measure of Tor |
| `md_123::real_mds_card_against_ram` | every real microdescriptor in RAM for the comparison | 31,104,042 | 51,380 | not a measure of Tor |

The flows that compare against stock keep stock's whole parse, the 16 MiB store copy and the whole texts in the
same process; their peaks are the test's, not Tor's. At the board's share they run short **without an abort**
where the request is fallible (counted as refusals: `stream_120`, `cold_122`), and **abort** on two infallible
requests of the tests' own stock side (3,634,773 B in `refresh_121`, 1,179,648 B in `md_123`). Tor's own
paths ask fallibly from 1 MiB on (#112); smaller requests are never refused (section 1.3).

The flows of Tor's own card, save and refresh paths, the concurrency case included, peak at 3.5 to 4.2 MB of Rust
heap on the 64-bit host: below the board's 5.4 to 6.5 MB for whole starts, as expected (no circuits, no channels).

## 4. Rows for the board session

| Row | Where | Fields |
| --- | --- | --- |
| `SG130 region` | desk (`lab113.c`), with every `SG113 arena` row: memory rows, `torarenastop` (stop and restart), events | `len`, `used`, `peak` (start), `peak_boot`, `largest_free`, `blocks`, `free_blocks`, `refused`, `refused_size`, `biggest`, `below_reserve`, `reserve`, `escaped`, `escaped_bytes`, `escaped_live`, `starts`, `used_at_start`, `stacks` [Tor threads with the stack in the region, their bytes, Tor threads with it outside, their bytes, other tasks' stacks in the region], `tor_block_bytes`, `all_block_bytes`, `foreign`, `psram_free_outside` (the device's heap only), `internal_free`, `internal_lowest` |
| `res.region` | archive, in every resource row (`dir_saved`, `ready`, updates, ...) | `heap` (the 20 figures of `sgtor_region_row`: len, used, peak, peak since boot, largest free, blocks, free blocks, refused, last refused size, biggest, below reserve, escaped, escaped bytes, escaped live, escaped live peak, escaped not followed, starts, used at start, Tor's block bytes, all block bytes), `stacks` [5], `rust_outside` [bytes, blocks, peak] (Tor's Rust blocks outside the region, by address), `c_heap` [now, peak], `foreign` |
| `mem_tor.region` | archive, the desk's memory rows | as `res.region` |
| `dir_saved.region`, `need` | archive, at each save | as `res.region`; `need` now [1,572,864, 786,432] with a region |
| `res.psram` | archive | **the region's** free, minimum free, largest free (was the device's PSRAM heap) |
| `SG27 phase`, `SG102 mem`, `SG112 phone_heap` | desk | the device's PSRAM heap only (`MALLOC_CAP_DEFAULT`: the region not counted) |

**"Nothing outside", for the board run:**

- PSRAM: `escaped` 0 and `escaped_live` 0 (no small request outside), `rust_outside` [0, 0, 0] after the region was set
  (Tor's Rust blocks by address), the C heap through the same calls (in `tor_block_bytes`), `stacks[2]` = 0 (no Tor
  thread with its stack outside).
- Internal: Tor's own allocators never ask for internal RAM (section 1.5); what Tor causes there is ESP-IDF's and
  the drivers' (table in 1.5), visible as `internal_free` / `internal_lowest` against #128.
- Not Tor's in the region: `foreign` 0 and `stacks[4]` 0.
- Peak: `peak_boot` <= 8,000,000 in every case; `largest_free` and `free_blocks` for fragmentation.
- Stop and restart in the same boot: `torarenastop` (stops Tor, prints the rows, starts again): `used` after the stop
  and `used_at_start` of the next start; `starts` counts them.

**Desk changes the board session must know:** every PSRAM request and figure of the desk app now carries
`MALLOC_CAP_DEFAULT`, so the Phone-like heap (`SG112 phone_heap`), the display load and the rows never take or count
the region. The region is set at a Phone-like boot (power-on or external reset), as #113's, now 8,000,000 B
(`-ArenaBytes`).

## 5. Host tests (step 5)

| Test | What | Result |
| --- | --- | --- |
| Side-by-side suite (`tor-netdir-sbs`, as `lab117/side-by-side.ps1`) | stock tor-netdir against the compact one (private copy, streamed, refresh, cold, compact, policies by value, generated networks) | **PASS, 0 differences** (5 of 5; 10,656,518 checks on the private copy, 3,812,234 compact checks, as #127) |
| `region_full_blocks_the_start_and_recovers` (new) | the free part falls below the reserve: `memory_stop` (BLOCKED, reason MEMORY = 6); a 2 MiB request refused as an error; 64 small requests past the end served, never an abort, counted; after the stop the next start is not stopped and a 2 MiB request is served again | **PASS** |
| `stop_and_start_leave_the_region_as_before` (new) | one warm-up start, then three starts each with a Tokio runtime (2 workers, 2 blocking threads), 16 tasks with blocks of every size up to 96 KiB and 512 KiB blocking jobs, each stopped (the runtime dropped) | **PASS**: in use before the first counted start 13,827 B, after the three stops 13,867 / 13,867 / 13,867 B (40 B a lazily made static, then flat); nothing outside |
| No allocation of Tor's escapes the region during the host flows (new, `a000_twin_on FLOW zzz_twin_report`) | the flows of Tor's own card, save and refresh paths at the board's Rust share, the #127 concurrency case included | **PASS** for the 5 flows of section 3.3 that run Tor's own paths: 0 refused, 0 outside. The stock-comparison flows do not fit by design (section 3.3) |
| Mutation and cut cases of #121 to #127 | `refresh_121`, `save_check_121`, `stream_120`, `cold_122` (cut bodies, changed byte), `md_123` (changed byte, cut download, changed between write and read), `save_wait_124`, `files_125`, `md_fault_127`, `card_phase_127` | **PASS** |
| Regression, p4-tor (`--features host-compact`, 27 test files, `--test-threads=1`) | #127's 26 files (71 tests) and `region_130` (17: its 2 and the 15 tests of the included flows) | **PASS, 88 tests** |
| Arti's own tests in the lab | tor-dirmgr `--lib` (lab features, bundled SQLite) 66; tor-consdiff 19; tor-dirclient 26 (`--test-threads=1`) | **PASS** |

- **`files_125` in parallel:** the suite's first run (default threads) failed in `files_125`: its two tests share
  Tor's global card gate, and `refresh_right_after_unsaved_cold_start_125` saw the other test's two open files. The
  same failure on the unchanged r127a lab state (3 of 3 runs, lab changes stashed), and 3 of 3 passes with
  `--test-threads=1`: an existing race between the two tests, not #130 (the test file runs on the system allocator,
  none of #130's code runs in it). #127's run passed it by timing. The suite above ran with `--test-threads=1`.
- Not run: p4-tor's own library unit tests (`--lib`): they do not compile (an unresolved import in
  `p4-network/src/stream.rs`, as in #125 and #127).
- Logs (local): `D:/t130-sbs.log`, `D:/t130-reg-p4tor2.log`, `D:/t130-reg-dirmgr.log`, `D:/t130-reg-consdiff.log`,
  `D:/t130-reg-dirclient.log`, `D:/t130-own.log`, `D:/t130-flows-big.log`, `D:/t130-flows-share.log`.
- Security checks and request headers: no Arti crate changed (`lab130.patch` touches only `p4-tor`); the
  side-by-side suite compares every accessor with stock.

## 6. Desk image r130a (step 6)

- **Path:** `D:/t130/desk-a/build/sg_desk_device.bin` (6,011,392 B, SHA-256
  `cc84ab8da5c602dbe7805eef3ec8e013c7f9ff1f2ea47d4536781d68de636145`), bootloader (`fafd03e1...`) and partition table
  (`95d476c9...`, unchanged layout) beside it; Tor archive `D:/t130/desk-a/sgtor-desk.a`; log `D:/t130/build-a.log`
  ("Project build complete", the same three "overflow evaluating the requirement" warnings as r127a's build, no Wi-Fi
  symbols linked).
- **Settings (as r127a except the region):** `build-desk.ps1 -Out D:/t130/desk-a -SimpleGo D:/t101/simplego -Core
  2b814e1 -Relay relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3`: XIP
  off, exit path off, the home relay's onion, Phone-like heap 12,288 KiB, **region 8,000,000 B** (new switch
  `-ArenaBytes`; r127a: `-ArenaKB 7168`), Tor at priority 3. Lab `8c1f739` "lab130 state (r130a)".
- New row keys in the ELF: `SG130`, `"region"`, `rust_outside`, `peak_boot`, `tor_block_bytes`, `"foreign"`;
  `sdkconfig`: `CONFIG_SIMPLEGO_TOR_REGION_BYTES=8000000`, `CONFIG_FREERTOS_USE_TRACE_FACILITY=y` (the stack census).
- The Phone's platform file (`platform/sg_tor_platform.c`, not in the desk image) compiled on its own with the
  image's flags (`-Wall -Werror`): clean.
- **Not flashed** (COM8 not touched); **no archive built** (0.127.0 stays pinned).

## 7. Phone

[integration-phone.md section 27](../integration-phone.md#27-one-region-for-all-of-tor-130).

## 8. PR, time

Draft PR [#42](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/42) (base `main`, no merge). Privacy check
(`privacy092.py`, base `a7a4740`, private folders 086, 088, 090, 092, 095, 101, 116 and 122): 0 failures before each
push.

Time: 14:05 to 15:06 (about 1 h 1 min) of the 2 h 30 min.
