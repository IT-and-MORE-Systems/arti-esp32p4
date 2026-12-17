# #131 results: no foreign allocation can reach Tor's region; secure wipe of the region

Assignment: [#131](131-region-closed.md), on draft PR [#42](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/42)
(branch `feat/one-region`). Code and host tests only: no board, COM8 and COM14 not touched, no archive built. Lab
unchanged (`8c1f739`, "lab130 state (r130a)"): every #131 change is in this repository. Desk image **r131a** built, not
flashed (section 6).

## Result

| | |
| --- | --- |
| Step 1, option chosen | **(c): the region carries Tor's capability alone, `{MALLOC_CAP_PID7, 0, 0}`; Tor's thread stacks reach it through `-Wl,--wrap=heap_caps_malloc`**, which turns exactly Tor's stack request (`PID7 \| SPIRAM \| 8BIT`) into `PID7` and passes every other request unchanged. No change in the device's code. (a) is not possible, (b) costs a pthread replacement (section 1) |
| By construction | ESP-IDF serves a request from a heap only if the heap has all of the request's bits; the region has only PID7, so no request without PID7 can land in it, however full the device's heaps are. Host: 546 foreign requests (plain SPIRAM, 8BIT, 32BIT, DEFAULT, mixes, every allocator call) with every device heap full, **0 in the region**; a control heap with #130's caps was filled by the same requests |
| Step 2, the wipe | New additive call **`simplego_tor_region_wipe()`**: after the stop, overwrites every free data byte of the region with 0, keeps the heap's own words (12 B per free block on the P4), checks itself (no free data byte left, ESP-IDF's integrity check), refuses while a thread of Tor is still there. Escaped blocks (outside the region, expected 0) are zeroed when freed (section 2) |
| Stop leaves | Only Tor's boot-time statics (section 3). New: the session's **compact-store key** and the transport's **isolation groups** (peers' relay ids) were kept across a stop; they are now dropped at the end of each session, so the wipe reaches them |
| Step 3, rows | `SG131 tor_stacks` (high-water mark per Tor thread, report only), `SG131 region_overhead` (heap metadata, fragmentation, next to Tor's bytes), `SG131 region_wipe` and `SG131 region_left` (sizes of the blocks a stop leaves) |
| Host tests | **PASS**: the new C tests on ESP-IDF 6.1.1's own heap code (mutation-checked); side-by-side 5 of 5, 0 differences; p4-tor 27 files, 88 tests (the #130 tests included); tor-dirmgr 66; tor-consdiff 19; tor-dirclient 26 (section 5) |
| r131a | **Built, not flashed:** `D:/t131/desk-a/build/sg_desk_device.bin`, SHA-256 `f8180d92fac7dfa70d6dcb492fe93710d1a34573cc9b8d92e14d9ac277b897b3`, settings as r130a (section 6) |

## 1. Step 1: no foreign allocation in the region

### 1.1 How ESP-IDF picks a heap (the rule the fix rests on)

`components/heap/heap_caps_base.c`, `heap_caps_aligned_alloc_base()` (6.1.1, lines 142 to 152): for each priority,
for each registered heap, a heap is tried only if `(heap->caps[prio] & caps) != 0` **and**
`(get_all_caps(heap) & caps) == caps` (all of the request's bits over the heap's priorities). `heap_caps_realloc`,
`heap_caps_calloc`, `heap_caps_aligned_alloc`, `heap_caps_malloc_prefer` and `heap_caps_malloc_default` / `malloc`
all end there (`heap_caps.c`).

- #130 registered the region with `{PID7, 0, SPIRAM | 8BIT | 32BIT}`: a plain `MALLOC_CAP_SPIRAM` request matches it at
  the last priority, after the device's PSRAM heap is full (the master review's finding).
- #131 registers it with `{PID7, 0, 0}`: for a request without PID7, `heap->caps[prio] & caps` is 0 at every
  priority, so the region is never tried. A request with PID7 and any other bit fails the "all bits" test. Only
  `MALLOC_CAP_PID7` alone is served from it.
- The one place that changes a request's caps before that test, `esp_heap_adjust_alignment_to_hw()`
  (`esp_hw_support/heap_align_hw.c` lines 28 to 37 and on), acts only on DMA, cache-aligned or SIMD requests and only
  ever adds `MALLOC_CAP_INVALID`: it cannot add PID7. (The host harness stubs it; none of its requests carry those
  bits.)

### 1.2 (a) A stack with Tor's cap alone: not accepted

- `components/pthread/pthread.c`, `esp_pthread_set_cfg()` (lines 158 to 161): `stack_alloc_caps` without
  `MALLOC_CAP_8BIT` returns `ESP_ERR_INVALID_ARG`.
- `components/freertos/esp_additions/freertos_tasks_c_additions.h`, `prvTaskCreateDynamicPinnedToCoreWithCaps()`
  (lines 1183 to 1185), which `pthread_create()` uses with SPIRAM on (`pthread.c` lines 269 to 288):
  `configASSERT(caps & MALLOC_CAP_8BIT)` and `configASSERT((caps & MALLOC_CAP_SPIRAM) || (caps & MALLOC_CAP_INTERNAL))`,
  then `heap_caps_malloc(stack_bytes, caps)` (line 1193).
- So a stack request must carry 8BIT and SPIRAM; with the region under PID7 alone, `heap_caps_malloc(PID7 | SPIRAM |
  8BIT)` finds no heap (section 1.1). (a) is not possible without a second mechanism.

### 1.3 (b) Stacks taken from the region directly: possible, at the cost of a pthread replacement

- ESP-IDF 6.1.1's pthread has no stack hook: `esp_pthread_cfg_t` (`pthread/include/esp_pthread.h` lines 22 to 32) has
  a size and caps, no stack pointer; `pthread_attr_setstack` / `setstackaddr` do not exist (`pthread.c` has only
  `pthread_attr_setstacksize`, line 883).
- Static tasks (`xTaskCreateStaticPinnedToCore` with a stack from the region) would have to replace
  `pthread_create` for the archive (Rust's `std::thread` uses it) together with `pthread_join`, `pthread_detach` and
  `pthread_self` (esp_pthread keeps its threads in its own list, `s_threads_list`), and free the stack itself after
  the task is gone (FreeRTOS does not free a static stack; ESP-IDF's own `vTaskDeleteWithCaps` needs a helper task
  for a self-deleting task, `idf_additions.c` lines 160 to 190). Cost: a second thread implementation under Rust's
  std, an archive change (`--redefine-sym pthread_create=...`), and new failure modes at thread end. Not chosen.

### 1.4 (c) Chosen: `--wrap=heap_caps_malloc` in the component

- `components/simplego_tor/CMakeLists.txt` links the image with `-Wl,--wrap=heap_caps_malloc` (and
  `-u __wrap_heap_caps_malloc`). ESP-IDF uses the same mechanism on its own heap functions for heap tracing
  (`components/heap/CMakeLists.txt` lines 91 to 101, `heap_caps_malloc_base` and friends; no conflict: those are other
  symbols).
- `__wrap_heap_caps_malloc` (`sg_tor_arena.c`, `IRAM_ATTR` as `heap_caps_malloc`): if `caps ==
  (PID7 | SPIRAM | 8BIT)` (Tor's stack request, `SGTOR_CAPS_STACK`, set in `esp_pthread_cfg_t.stack_alloc_caps` by
  `sgtor_thread_next`) it asks ESP-IDF for `PID7`; every other request goes to `__real_heap_caps_malloc` unchanged.
  One compare per call. FreeRTOS's call in `tasks.c` is a reference across objects, so the linker routes it through
  the wrapper; ESP-IDF's own calls inside `heap_caps.c` are not wrapped and never carry PID7.
- The stack goes back with `heap_caps_free` (`vPortFreeStack` -> `vPortFree` -> `heap_caps_free`, `tasks.c` line
  4914, `heap_idf.c` line 61), which finds the region by address: unchanged.
- Tor's heap (Rust, C) asks for `PID7` alone (`SGTOR_CAPS_REGION`); escapes keep `SPIRAM | 8BIT` (the device's heap).
- Holds without any change in the device's code: the Phone's and the core's plain `MALLOC_CAP_SPIRAM` requests are
  fine as they are. #130's desk change (`MALLOC_CAP_DEFAULT` on the desk's PSRAM requests) is harmless and stays.
- What it does not cover: a component that asks for `MALLOC_CAP_PID7` (none in ESP-IDF 6.1.1: "PIDs are not
  currently used"; none in the device). If the Phone's build ever wraps `heap_caps_malloc` itself, the two wraps
  conflict at link time (an error, not a silent fault).
- `CONFIG_FREERTOS_SMP` (off on the desk and the Phone): `prvTaskCreateDynamicAffinitySetWithCaps` takes the stack the
  same way; the wrapper covers it too.

## 2. Step 2: the secure wipe

`esp_err_t simplego_tor_region_wipe(simplego_tor_region_wipe_t *out)` (`simplego_tor_start.h`, additive).

- **When:** after `simplego_tor_stop()` returned 0, before the next start. It refuses (`ESP_ERR_INVALID_STATE`,
  `threads_alive` > 0, nothing written) while any task of Tor exists: one with a registered Tor thread name, or any
  task whose stack is in the region (a thread that ended but whose stack the idle task has not freed yet). The check
  needs `CONFIG_FREERTOS_USE_TRACE_FACILITY` (on in the desk image); without it the wipe trusts the stop's 0.
- **What:** walks the region's heap (`heap_caps_walk` -> `multi_heap_walk` -> `tlsf_walk_pool`, under the heap's own
  lock) and, for each free block, writes 0 over its data. It keeps the heap's own words: the free list's `next_free`
  and `prev_free` at the start of the block's payload and the next block's `prev_phys_block` in its last word
  (`tlsf_block_functions.h`: `block_header_t`, `block_to_ptr`, `block_next`). On the P4 that is 12 B per free block;
  they are pointers into the region, no data. (Under `CONFIG_HEAP_POISONING_COMPREHENSIVE`, which checks free bytes
  against 0xFE when it hands a block out, it writes 0xFE; the desk and the Phone have poisoning off.)
- **Check:** a second walk reads every free data byte back (`not_wiped`, expected 0) and ESP-IDF's
  `heap_caps_check_integrity(PID7)` runs (`intact` = 1). Otherwise `ESP_FAIL`.
- **Reports:** `wiped` (bytes written), `metadata_free`, `free_blocks`, `left_blocks` and `left_bytes` (still
  allocated: Tor's boot-time statics, not touched), `escaped_live`.
- **Outside the region:** a block of Tor's served outside (`escaped`, expected 0) is zeroed by `sgtor_heap_free`
  before it goes back to the device's heap; a block moved into the region by `sgtor_heap_realloc` is copied and
  zeroed by hand (ESP-IDF's realloc would free it unzeroed). So nothing of Tor's is left unwiped outside either.
- **Cost:** two passes over about 8 MB of PSRAM under the region heap's lock (only Tor uses that lock; Tor is
  stopped). The board run measures `took_ms` (`SG131 region_wipe`).
- **Section 27:** [integration-phone.md section 27.1](../integration-phone.md#271-the-region-closed-to-the-device-and-the-secure-wipe-131):
  the Phone's Deactivated lock calls the wipe after the stop instead of zeroing the region.

## 3. What a stop leaves in the region: Tor's boot-time statics

Everything in the region is Tor's (section 1). After a stop the live blocks are statics made once per boot and kept
for the next start. No host run can make a whole Tor start (network), so the sizes below are from the types
(riscv32: pointers 4 B, `u64` 8 B, TLSF adds 4 B per block); the board run lists the real blocks by size
(`SG131 region_left` after `torarenastop`, and `left_blocks` / `left_bytes` of the wipe).

| Static | Where | Blocks in the region | Data in it |
| --- | --- | --- | --- |
| The service (`Svc`, `OnceLock`) | `board_smp.rs` `svc()` | `Arc<wire::Link>`, `Arc<wire::Counters>`, the sink `Arc<Board>`: a few hundred bytes | counters, the link flag |
| The transport (`Global`, `OnceLock`) | `transport.rs` `g()` | status text (at most 63 B), the `live` list (4 B per open stream, pruned at the session's end), the log closure | status text ("Tor off") |
| Isolation groups | `transport.rs` `groups` | **#131: dropped at the session's end** (was up to 1,024 entries of 56 B plus control bytes, about 116 KB at most) | the peers' relay ids: no longer kept |
| Compact store key | `dirflash.rs` `MAC_KEY` (lab `p4-tor`) | **#131: dropped at the session's end** (was 40 B, `Arc<MacKey>`); loaded again at the next start (`warm::load_compact_key`) | the key: no longer kept |
| Step log | `board_smp.rs` `STEPS` | `Vec<(&str, i64)>`, 16 B per step, grows with every start (about 20 steps a start) | step names and times |
| Hardware row | `board_smp.rs` `HW_ROW` | taken by the first session (`take()`): none after it | none |
| Warm-up target (lab only) | `board_smp.rs` `WARMUP` | the onion host name of the desk's home relay (about 62 B) and its port, set by the desk (`sgtor_lab_set_warmup`); the Phone never sets it | the desk's relay host |
| std's lazily boxed locks | every `std::sync::Mutex` / `Condvar` used once (esp-idf: a boxed `pthread_mutex_t`) | one small block each (4 B data, 16 B with the heap's word and minimum) | none (a handle; the lock's own record is esp_pthread's, in the device's heap) |
| Arti's and the libraries' statics | `OnceLock`s and registries of Arti, rustls (the crypto provider installed once per boot, `install_default`), tracing's callsite registry | measured by the board run | none of Tor's session data known |

The two session data statics found here are now dropped when the session's thread ends, after a stop or a failure
(`board_smp.rs`, the `tor` thread: `dirflash::set_mac_key(None)` and `transport::forget_session()`, which drops the
groups table and prunes the `live` list). The key is loaded again at every session start before the directory is
read (`warm::load_compact_key`, as at boot), and a new groups table only means new group numbers (the counter goes
on). Their blocks are then free, and the wipe zeroes them.

`SG131 region_left` gives the board session the sizes; the session should compare them with this table and with the
same row after a second stop (a static grows only with `STEPS`).

## 4. Step 3: rows for the board session

- **`SG131 tor_stacks`** (with every `SG130 region` row, desk `lab113.c`): one entry per task of Tor (registered
  thread name, or a stack in the region): `[name, stack block bytes, fewest bytes ever free, in the region]`. The
  high-water mark is FreeRTOS's (untouched bytes): report only; stacks are not resized from it (#115's r115c lesson).
  Archive side: `sgtor_region_stack_marks()`.
- **`SG131 region_overhead`**: `len`, `heap_meta` (TLSF control and block headers: `len` minus all block bytes),
  `used_blocks_bytes`, `tor_block_bytes` (Tor's heap blocks; the rest of the used bytes are Tor's stacks), `free`,
  `largest_free`, `free_blocks`, `frag_permille` (1000 - 1000 * largest free / free), `used_blocks`, `wipes`. Archive
  side: `sgtor_region_overhead()`.
- **`SG131 region_wipe`** and **`SG131 region_left`**: `torarenastop` now stops, prints the region, wipes, prints the
  region again (`after_wipe`) and starts. New console command `torwipe` calls the wipe at once (while Tor runs it
  must refuse: rc 259, `threads_alive` > 0).

## 5. Host tests (step 4)

### 5.1 The region and the wipe on ESP-IDF's own heap code

`components/simplego_tor/test/host_region/` (`run.sh`, `test_region_131.c`): `sg_tor_arena.c` compiled with ESP-IDF
6.1.1's `heap_caps.c`, `heap_caps_base.c`, `multi_heap.c` and `tlsf/tlsf.c` unchanged, and
`heap_caps_add_region_with_caps` taken verbatim from `heap_caps_init.c`, linked with `--wrap=heap_caps_malloc` as
the image. 32-bit (`-m32`, as the target and as ESP-IDF's own `heap/test_multi_heap_host`; TLSF is not built for
64-bit hosts), gcc in WSL Ubuntu. Heaps as on the desk board: internal `{INTERNAL|DEFAULT|8BIT|32BIT|DMA}`, PSRAM
`{SPIRAM|DEFAULT, 0, 8BIT|32BIT}` (esp_psram's caps), the region taken from the PSRAM heap and handed to
`simplego_tor_set_arena()`.

| Test | Result |
| --- | --- |
| Foreign requests, every device heap exhausted: 13 cap sets (plain SPIRAM, 8BIT, 32BIT, DEFAULT, their mixes, INTERNAL, 0) x 6 sizes (1 B to 1 MiB) x 7 calls (`malloc`, `calloc`, `aligned_alloc`, `aligned_calloc`, `realloc(NULL)`, `malloc_prefer`, `malloc_default`) | **546 requests, 0 in the region**; the region's free bytes unchanged |
| Control: a heap registered with #130's caps before the exhaustion | filled by the same plain requests (4 of 261,204 B left): the test sees #130's fault |
| Tor's own requests | heap and stack requests in the region; `PID7 \| SPIRAM` and `PID7 \| 8BIT \| 32BIT` served nowhere |
| Escape: region full, a 4,000 B request of Tor's served outside, filled, freed | 0 bytes of Tor's data left there; `escaped_live` back to 0 |
| Wipe after a start-like cycle (3,000 blocks of 1 B to 8 KB with Tor's pattern, reallocs, 6 stacks of 32 KiB, 5 statics kept), then three more cycles, each followed by a wipe | each: `ESP_OK`, 6,287,944 B wiped, 48 B of heap words kept (4 free blocks), `not_wiped` 0, intact; an independent scan finds **0** runs of Tor's pattern outside the 5 statics (736,788 to 779,368 before each wipe); the statics untouched; `region_left` = the 5 statics; the next cycle works (usable for the next start) |
| Mutation check | #130's caps back: 8 failures (region's free bytes moved, PID7 mixes served); wipe without the write: 12 failures; wrapper without the cap change: the stack is not served from the region. All three caught |

### 5.2 Suites (lab `8c1f739` with the #131 archive sources, serially)

| Suite | Result |
| --- | --- |
| Side-by-side (`tor-netdir-sbs`, as `lab117/side-by-side.ps1`) | **PASS, 0 differences**, 5 of 5 (10,656,518 checks on the private copy, 3,812,234 compact checks, as #130) |
| Regression #103 to #130, p4-tor (`--features host-compact --test '*' --no-fail-fast -- --test-threads=1`, 27 files) | **PASS, 88 tests** (2 flow-only ignored, as #130), the #130 tests included: `region_full_blocks_the_start_and_recovers`, `stop_and_start_leave_the_region_as_before` and the flows of `region_130` |
| tor-dirmgr `--lib` (lab features, bundled SQLite) | **PASS, 66** |
| tor-consdiff | **PASS, 19** |
| tor-dirclient (`--test-threads=1`) | **PASS, 26** |

- A first p4-tor run used `--tests` and stopped at the known `--lib` compile error (`p4-network/src/stream.rs`, as
  in #125 to #130); a second ran without the private copy's path (`SG_DIR_117`), so `refresh_121` and `stream_120`
  could not read it (4 failures, "NotPresent"). The run above sets it as `side-by-side.ps1` does.
- Logs (local): `D:/t131/sbs.log`, `D:/t131/reg-p4tor.log`, `D:/t131/reg-dirmgr.log`, `D:/t131/reg-consdiff.log`,
  `D:/t131/reg-dirclient.log`; the C harness: `components/simplego_tor/test/host_region/build.log` (not committed).
- Security checks and request headers: no Arti crate changed; the archive's change is `transport.rs` and
  `board_smp.rs` (session end), outside every check.

## 6. Desk image r131a (step 5)

- **Path:** `D:/t131/desk-a/build/sg_desk_device.bin` (6,014,368 B, SHA-256
  `f8180d92fac7dfa70d6dcb492fe93710d1a34573cc9b8d92e14d9ac277b897b3`), bootloader (`0639f723...`) and partition table
  (`95d476c9...`, unchanged layout) beside it; Tor archive `D:/t131/desk-a/sgtor-desk.a` (`5f7c4787...`); log
  `D:/t131/build-a.log` ("Project build complete", the same three "overflow evaluating the requirement" warnings as
  r130a, no warning in the changed C files, no Wi-Fi symbols linked).
- **Settings as r130a:** `build-desk.ps1 -Out D:/t131/desk-a -SimpleGo D:/t101/simplego -Core 2b814e1 -Relay
  relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3`; lab `8c1f739`.
- **Checked in the ELF:** `__wrap_heap_caps_malloc` in IRAM; FreeRTOS's `prvTaskCreateDynamicPinnedToCoreWithCaps`
  calls it (`jalr ... <__wrap_heap_caps_malloc>`); `simplego_tor_region_wipe`, `sgtor_region_overhead`,
  `sgtor_region_stack_marks`, `sgtor_region_left_sizes`, `transport::forget_session` linked; row keys `SG131`,
  `region_wipe`, `region_left`, `tor_stacks`, `region_overhead` present. `sdkconfig`: `CONFIG_SIMPLEGO_TOR_REGION_BYTES=8000000`,
  `CONFIG_FREERTOS_USE_TRACE_FACILITY=y`.
- **Not flashed** (COM8 not touched); **no archive built** (0.127.0 stays pinned).

### 6.1 For the board session

- `torarenastop`: stop, `SG130 region` + `SG131` rows, `region_wipe` (expect rc 0, `not_wiped` 0, `intact` 1,
  `threads_alive` 0; note `took_ms`), `region_left` (the statics of section 3 by size), the rows again
  (`after_wipe`), then a start: it must reach READY as without the wipe.
- `torwipe` while Tor runs: must refuse (rc 259, `threads_alive` > 0) and change nothing.
- `SG131 tor_stacks` at the peak: the high-water marks, report only.
- `SG131 region_overhead`: `heap_meta` and `frag_permille` next to `tor_block_bytes`, against the 8,000,000 B margin.

## 7. Phone

[integration-phone.md section 27.1](../integration-phone.md#271-the-region-closed-to-the-device-and-the-secure-wipe-131):
nothing to change in the Phone's requests; the Deactivated lock calls `simplego_tor_region_wipe()` after the stop.

## 8. PR, time

Draft PR [#42](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/42) (no merge). Privacy check before the push:
`privacy092.py`, base `a7a4740`, private folders 086, 088, 090, 092, 095, 101, 116 and 122: 0 failures before the push.

Time: 15:46 to about 16:35 (about 50 min) of the 1 h 30 min.
