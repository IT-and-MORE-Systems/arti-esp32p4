# #139 results: leak via per-thread data, large requests in the decode path, cold start slowdown, ETA under load

Code and host tests only, 2026-12-18 ([assignment](139-leak-decode-slowdown-eta.md)). No board, no COM8, no COM14, no
archive. Lab `D:/t82` at `6b8b386` plus [`lab139.patch`](../../experiments/arti-p4-desk/lab/lab139.patch) (on top of
lab137). Captures read locally for numbers only; nothing from them is in the repo except phases, times and byte counts
(the ETA replay rows, as #137).

## Result

| Step | |
| --- | --- |
| 1. Leak | **Cause found and fixed (host-proven on ESP-IDF's own TLS code).** Every Rust thread that ends leaks its `std::thread::Thread` handle (Arc: name + Parker = one pthread condvar, counted in the region, and one pthread mutex ESP-IDF makes lazily from internal RAM): ESP-IDF's TLS teardown removes the values of keys *without* a destructor before Rust's deferred cleanup reads `CURRENT`. Fix: `sg_tor_tls.c` (`--wrap` of `pthread_key_create/_delete`, `pthread_get/setspecific`). Host `test_tls_139`: without the wrap 9 handles per cycle stay (the board's +9 condvars per cycle), with it 0 handles, 0 blocks over 20 cycles |
| +83 KB step | **Transient, not a leak**: 260 ms after cycle 10's wipe the region was at 70,556 B / 800 blocks (13 blocks, 81,736 B freed after the leftover count), and the region used after the next start grew only 1.4 KB; a late free after the stop (a thread's last blocks freed after `tor_thread_end`) |
| 2. Decode census | Census at 128 KiB with real bodies under a counting allocator (`decode_139`): cold consensus to the card **0**, refresh diff to the card **0** (page window 64 KiB pages, 4 KiB blocks, 2 MiB cache); microdescriptor x-tor-lzma one-shot **24 -> 0** (decoded into 64 KiB pieces written to the spool file one by one). Not 0: x-zstd one-shots (zstd keeps its history in one buffer; md batch 1 request, consensus 2), and the md text read whole for the stock parser (section 2.3). #137's cold census in `cold_122` ran without a counting allocator and could not record anything |
| 3. Slowdown | **Not ours, not #137**: B138 fetched the consensus three times; the first two bodies were refused as *older than the device's floor* (C's refresh had stored the 12:00 consensus; caches still served 11:00), then Arti's "can't make progress" (BLOCKED 147 s) and the third body. Each download took 44 to 47 s on the wire, as #134 B/E and #136 B (43 to 45 s); certs, microdescriptors, circuit and relay phases as #136 B |
| 4. ETA | B138 replay: longest run of equal values **26 -> 1**; the 27 BLOCKED rows (65,535 on the board) now estimated, mean error **+3 s**; per-phase errors for #134, #136, #138 in section 4 |
| 5. Host tests | **PASS**: C tests (#131 to #139), p4-tor 31 files 95 passed / 3 ignored (as before: 2 flow-only, `leak_137`), side-by-side 0 differences, tor-netdir 47, tor-dirmgr 66, tor-consdiff 19, tor-dirclient 26 |
| 6. r139a | Built, **not flashed**: `D:/t139/desk-r139a/build/sg_desk_device.bin`, SHA-256 `8479f765...6dd3ac` |

## 1. The leak

### 1.1 Cause (sources)

Rust nightly-2026-10-19 (the board's toolchain), `riscv32imafc-esp-espidf`: `rustc --print cfg` has no
`target_thread_local`, so std's thread-locals are pthread keys (`library/std/src/sys/thread_local/mod.rs`: `os.rs`,
`guard/key.rs`, `key/unix.rs`).

- `thread/current.rs`: the current thread's handle is `local_pointer! { static CURRENT; }`, a key **without a
  destructor** (`os.rs` `LocalPointer`: `LazyKey::new(None)`). `set_current` calls `guard::enable()` and then sets
  `CURRENT`.
- `guard/key.rs` (`not(target_thread_local)`): the CLEANUP key's destructor runs `rt::thread_cleanup` (`rt.rs` ->
  `thread::drop_current`) only on its **second** call: the first (value DEFER) sets RUN, relying on POSIX's destructor
  rounds. `drop_current` then reads `CURRENT`; if it sees no handle, nothing is dropped.
- `sys/sync/thread_parking/pthread.rs`: the Parker is `pal::sync::Mutex` (static initializer, no init call) plus
  `pal::sync::Condvar` (`init()` -> `pthread_cond_init`, espidf branch in `sys/pal/unix/sync/condvar.rs`).
- ESP-IDF 6.1.1 `components/pthread/pthread_local_storage.c`,
  `pthread_cleanup_thread_specific_data_callback`: walks the thread's list and takes **every** entry off
  (`SLIST_REMOVE_HEAD`, `free(entry)`), destructor or not; called from `pthread_exit` (`pthread.c`) before the task is
  deleted. A value set during the walk is appended and taken in the same walk (so DEFER -> RUN works), but by then
  `CURRENT`'s entry is gone: `pthread_getspecific` returns NULL and the handle stays. POSIX and glibc keep values of
  keys without a destructor during the rounds.
- `pthread.c` `pthread_mutex_lock` -> `pthread_mutex_init_if_static` -> `pthread_mutex_init` inside `pthread.c` (not
  reachable by `--wrap`): the parker's mutex is an `esp_pthread_mutex_t` and a FreeRTOS mutex from internal RAM.

So per ended thread: the Arc (with the thread's name), the parker's condvar (a region block since #137, counted in
`region.sync`) and, if the parker was ever locked, the lazily made mutex in internal RAM. That matches #138 L: condvars
+9 per cycle with mutexes flat (the lazy mutex is not counted by #137's wrap), internal RAM -1,036 B per cycle (about
115 B per thread), and #136/#137's "+35 Rust blocks per cycle". Tokio's blocking threads that end after their idle time
leak the same way while Tor runs.

### 1.2 Fix

`components/simplego_tor/sg_tor_tls.c`, linked with `--wrap=pthread_key_create/_delete/_getspecific/_setspecific`
(CMakeLists.txt). Values of keys made without a destructor live in a small table per thread (16 values), which is
itself the value of one ESP-IDF key with a destructor. That destructor puts the table back at the end of ESP-IDF's list
as long as something was set since its last turn, and frees it only after a full turn without a set: after Rust's
CLEANUP RUN has dropped the handle. Keys with a destructor and all other values stay ESP-IDF's own; a full table or key
set falls back to ESP-IDF's functions (counted `spill`). A table met on another task (ESP-IDF's idle-task cleanup of a
plain FreeRTOS task) is freed there and not re-attached. Counters: `sgtor_tls_stats` -> region row key `tls` (lab).

### 1.3 Host test `test_tls_139` (`test/host_region/run.sh`)

ESP-IDF 6.1.1's own `pthread_local_storage.c` (its functions renamed `__real_*`, as `--wrap` sees them), FreeRTOS's
TLS pointer and deletion callback stubbed, and Rust std's key-based TLS modelled call for call (`set_current`,
CLEANUP DEFER/RUN, `os.rs` `destroy_value`, the 32-bit thread id keys). 20 cycles of 9 threads (one without other
thread-locals), each joined:

| Mode | Handles left after 20 cycles | ESP-IDF / table blocks | cleanup RUN calls |
| --- | ---: | ---: | ---: |
| ESP-IDF alone (r137a) | **180 (9 per cycle)** | +0 | 180 |
| with `sg_tor_tls.c` | **0** | +0 | 180 |

With the wrap: 3 keys without a destructor, 180 tables made and freed, 0 spilled, at most 4 turns per thread end; a
FreeRTOS task's table is freed in the idle task (idle task's TLS untouched).

Only the board can prove: that real Rust std on the board follows this path (the model is a C restatement), and the
effect on #138 L's figures (condvars after each stop flat, internal RAM flat, region leftovers flat). For the next L
series: `tls` in the region row after each stop should read tables live = Tor's threads running (0 after the stop),
made = freed.

### 1.4 The +83 KB step (cycle 10)

After cycle 10's stop the leftover count was 813 blocks / 146,740 B (cycle 9: 764 / 63,748). The `after_wipe` region
row 260 ms later shows **70,556 B in 800 blocks**: 13 blocks with 81,736 B were freed after the count, and the region
used after the next start grew only 1,440 B. It is a late free during the count (a thread's last blocks, freed after
`tor_thread_end`), not a leak.

## 2. Decode path census

### 2.1 Board sizes against code

- 453,632 to 459,520 B (A, B; nine per start): the microdescriptor spool's one-shot x-tor-lzma decode
  (`lab::decode`, #125): `out.try_reserve_exact(src.len() * 5)` (bodies about 91 KB), then `shrink_to_fit` to the text
  (about 240 KB): two requests of 128 KiB or more per batch.
- 262,144 B (repeated in every case, C's refused one): x-zstd one-shot of a microdescriptor batch: `decompress_bound` of
  a Tor frame without content size, 2 blocks x 128 KiB.
- The cold body and the diff body go to the card through lzma-rs's page window (#122): 64 KiB pages, block slots of
  4 KiB (board: 2 MiB cache = 512 slots, slot list 12 KB): no large request.

### 2.2 Host census (`p4-tor/tests/decode_139.rs`, counting allocator, `SG_LARGE_MIN` 131072)

| Path (real bodies, private copy) | Requests >= 128 KiB |
| --- | ---: |
| cold consensus `full.arti` (763,550 B) to the card, block 4 KiB, cache 2 MiB | **0** |
| refresh body `diff.arti` to the card, same window | **0** (the private copy's diff body is a full consensus) |
| 12 md batches of 500 (x-tor-lzma), one vector (r137a) | **24** (2 per batch, up to 836,875 B with lzma-rs's encoder) |
| the same, pieces (#139) | **0**; text identical byte for byte, 8 changed bytes per batch with the same verdict, the size limit at text-1 / text |
| 4 md batches, x-zstd one-shot | 4 (the text size) |
| consensus `full.zstd`, one-shot | 2 (up to 3,801,088 B) |

### 2.3 The fix and what is left

- lzma-rs lab `lzma_decompress_into_pieces` (`PiecesBuffer`: lzma-rs's checks as `VecBuffer`, distances against the
  dictionary and the output so far, the limit), tor-dirclient `lab::decode_pieces` (x-tor-lzma alone; others as before)
  and `SpoolWriter::into_text_pieces` (one write and one digest update per piece). Request headers unchanged.
- Left: x-zstd one-shots (zstd's decoder needs its history in one buffer; streaming needs a window of the frame's window
  size, larger), the microdescriptor text read whole for the stock parser (`DirResponse::lab_load_spool`, about 240 KB a
  batch; splitting the stock md parse at md boundaries changes its error accounting) and an identity/deflate body
  joined in one vector. Not done in this session.

## 3. Cold start slowdown

Phase times from the `phase` rows (s, from the start's first phase to READY):

| Start | total | consensus | blocked | certs | microdescs | first circuit | relay | wdt lines |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| #134 B (t134h) | 355 | 146 | - | 9 | 149 | 2 | 46 | 36 |
| #134 E (t134j) | 339 | 145 | - | 9 | 121 | 16 | 43 | 36 |
| #136 B (t136d) | 336 | 145 | - | 10 | 124 | 4 | 50 | 48 |
| #138 B (t138d) | 647 | **300** | **147** | 10 | 140 | 7 | 39 | 54 |

Consensus downloads (`dl_trace`): #134 B 1, #134 E 1, #136 B 1, **#138 B 3** (each 753,781 to 755,375 B, read wait
43.2 / 44.2 / 44.8 / 44.2, 47.1, 46.2 s; decoder wait 0.3 to 0.6 s). After B138's first and second body:
`Received an object we didn't ask for: consensus older than the device's floor` (the floor is the device's own
anti-rollback record; C's refresh on the same day had stored the 12:00 consensus, B's caches still served 11:00). After
the second, Arti blocked ("can't make progress") and its retry took the third body, which passed. So 300 + 147 s are
two refused bodies and Arti's retry, not slower code: every phase that ran once took #136's time, and each body came
at #136's rate. #137's changes (mutexes and condvars in PSRAM, the SD bounce in PSRAM, chunked structures) show no
cost in these figures; there is nothing to measure on the host for PSRAM latency. Network/order effect, reported.

## 4. ETA under load

`sg_tor_eta.c` / `sg_tor_status.c`:

- BLOCKED with reason DIR_EXPIRED or FAILED (Arti retries by itself): estimated as the phase it blocked in begun again
  at the block (`sgtor_eta_retry_phase`: the consensus for the phases before it), body bytes since the block,
  uncertain. Other reasons keep `SG_TOR_ETA_UNKNOWN`.
- A consensus body after a complete one in the same phase: the current body's rest at the phase's mean rate; a body
  complete again: the time rest (it moves).

Replay (`test_eta_139.c`, rows from `gen_rows_139.py`; error = shown minus real seconds left, mean, board figure in
brackets):

| Start | consensus | blocked | certs | microdescs | relay | longest equal run |
| --- | --- | --- | --- | --- | --- | ---: |
| #134 A | +0.8 s (-37.0) | - | - | +7.2 (+12.4) | -1.0 (-1.0) | 1 |
| #134 B | -8.4 (-240.1) | - | -8.0 (-170.0) | +29.3 (-12.4) | -2.8 (-8.8) | 1 |
| #134 E | +9.3 (-222.3) | - | +9.0 (-153.5) | +38.9 (+0.7) | 0.0 (-8.9) | 1 |
| #136 A | +32.2 (+252.0) | - | 0.0 (+139.0) | +11.2 (+77.2) | +2.0 (+37.0) | 1 |
| #136 B | +11.8 (+12.2) | - | +9.5 (+9.5) | +49.1 (+48.1) | -5.8 (-5.7) | 2 |
| #138 A | +35.8 (+35.8) | - | +4.0 (+4.0) | +10.3 (+10.3) | +3.0 (+3.0) | 1 |
| #138 B | -220.3 (-238.1) | **+3.0 (none: 65,535)** | +3.0 (+3.0) | +53.7 (+53.7) | +3.6 (+3.6) | **1** (board 26) |

B138's consensus phase stays about 220 s short: no estimate can know ahead that two bodies will be refused; once the
block comes, the estimate is right within seconds.

## 5. Host tests

| Suite | Result |
| --- | --- |
| C host tests (`test/host_region/run.sh`, WSL, ESP-IDF 6.1.1): `test_region_131`, `test_sync_137`, `test_refusal_137`, `test_region_133` (both), `test_eta_133`, `_135`, `_137`, **`test_tls_139` (idf: leak reproduced; wrap: PASS)**, **`test_eta_139`** | **PASS** |
| p4-tor regression #103 to #139 (`--features host-compact --test '*' --no-fail-fast -- --test-threads=1`, `SG_DIR_117`, `SG_COLD_122`) | **31 files: 95 passed, 3 ignored** (2 flow-only, `leak_137` with its reason, as in #137), 0 failed; `decode_139` (new, 4 tests) included |
| Side-by-side (`lab117/side-by-side.ps1`) | **PASS, 0 differences**, 5 of 5 (10,656,518 checks on the private copy) |
| tor-netdir `--lib` (`hs-common hs-service testing`) | **PASS, 47** |
| tor-dirmgr `--lib` (`lab-private-cache,lab-compact-cache,static,rusqlite/bundled`) | **PASS, 66** |
| tor-consdiff | **PASS, 19** |
| tor-dirclient (`--test-threads=1`) | **PASS, 26** |

## 6. Desk image r139a

Built, **not flashed**: `D:/t139/desk-r139a/build/sg_desk_device.bin`, SHA-256
`8479f7658389bcf9c9ac4ff79f2e66a5a4230794b3c4a484490d1a00136dd3ac`; bootloader `df75ee85...` and partition table
`95d476c9...` (layout unchanged) beside it; Tor archive `D:/t139/desk-r139a/sgtor-desk.a` (`98d7d361...`); log
`D:/t139/build-r139a.log` (project build complete, no Wi-Fi symbols linked).

- **Settings** as r137a: `build-desk.ps1 -Out D:/t139/desk-r139a -SimpleGo D:/t101/simplego -Core 2b814e1 -Relay
  relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3 -Stacks133`.
- **In the ELF**: `__wrap_pthread_key_create/_key_delete/_getspecific/_setspecific`, `sgtor_tls_stats`,
  `sgtor_eta_retry_phase`, lzma-rs `lzma_decompress_into_pieces`, tor-dirclient `lab::decode_pieces`, the row key `tls`.
- **For the board session**: L (ten cycles): `region.sync` condvars after each stop flat, internal RAM free after each
  stop flat, region leftovers flat, `tls` tables live 0 after each stop and made = freed; A/B: no 45x KB rows in
  `large_last` (x-zstd's 262,144 B may still appear); B under load: `SG133 eta` during a BLOCKED retry not 65,535.
