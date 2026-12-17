# #133 results: one region clean (large requests, old-save warm start, rest outside, foreign, stacks), internal RAM, ETA

Assignment: [#133](133-region-clean.md), on draft PR [#42](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/42)
(branch `feat/one-region`). Code and host tests only: no board, COM8 and COM14 not touched, no archive built. Lab:
[`lab133.patch`](../../experiments/arti-p4-desk/lab/lab133.patch) against "lab130 state (r130a)" (`8c1f739`); the lab's
own commit "lab133 state (r133a)" (`caeb010`). Desk image
**r133a** built, not flashed (section 9). 1 MB = 10^6 bytes; KiB = 1,024 B.

## Result

| Step | Done | Host evidence |
| --- | --- | --- |
| 1. Large requests | **The four large requests found are gone at their source**: the save's index (64 KiB + 48 B per microdescriptor: exactly #132's 539,968, 549,328 and 551,920 B) is written in pieces; the directory's row table (80 B per relay: exactly #132's 806,320 B) and the save's list of microdescriptors (64 B each) are kept in chunks; the HSDir ring is made at its exact size (it grew by doubling to 8,192 entries); the refresh's diff commands are kept in chunks. A reserved place at the region's start was built too (lab Kconfig, **off**): it does not help (section 1.3) | `large_133` (warm from an aged store, its refresh, the save's export): **0 requests of 256 KiB or more** in Tor's paths (before: 768,800, 327,680, 327,680, 809,280, 327,680 B on the 64-bit host); `large_save_133` (a slot save of 10,133 microdescriptors): **0** |
| 2. Old-save warm start | Reproduced: an aged copy of the real consensus (an eighth of the microdescriptor digests changed, a twentieth of the relays gone, half of the bandwidths changed), streamed from a file, its directory built, then the diff to the real one applied to a file, streamed, the new directory built with the old one carried over while a reader holds the old one. #132's BLOCKED 6 was the **806,320 B row table of the newer consensus** (80 B x 10,079 relays), now chunked | heap peak (host, the directory paths only) before / after: warm 2.29 / **1.97 MB**, refresh 4.48 / **4.15 MB**, export 4.73 / **4.15 MB**; no request of 256 KiB or more in these paths now (asserted) |
| 3. Rest outside | The 200 B in 10 blocks are the service statics `simplego_tor_init()` makes (`sgtor_service_init`: the service record with its link, counters and sink, the status text, the logger closure, std's lazily boxed locks). The desk made them before it set the region. **The desk now sets the region before `simplego_tor_init()`**; the header and integration-phone 27.2 say so for the Phone | by construction (the first Rust allocation comes after `simplego_tor_set_arena`); the board's `rust_outside` row shows it |
| 4. `foreign` | Explained: the three terms (all block bytes, Tor's heap bytes, Tor's stack bytes) were read at different moments while Tor's threads allocated, and stacks were counted from the task list (a stack whose task is gone but not yet freed counted as foreign). Now **exact**: Tor's own operations on the region are bracketed (in flight count, generation), stacks are counted when FreeRTOS takes and frees them (`--wrap=heap_caps_free`), and `sgtor_region_foreign()` reads the three terms with no operation of Tor's under way | C test on ESP-IDF's heap: 0 with Tor's heap blocks and 6 stacks made and freed, **exactly the block's size** for a block made behind Tor's back, 0 again after its free |
| 5. Stacks | Proposed and applied behind lab Kconfig `SIMPLEGO_TOR_STACKS_133` (default **off**): tor-main 16 KiB, tor-dirpre 36 KiB, tor-dirsnap 36 KiB (section 5) | on in r133a only |
| 6. Internal RAM | Listed with sizes and sources (section 6). **Nothing moved in #133**: every item is made by ESP-IDF or a driver for Tor, in internal RAM by ESP-IDF's own rule, or device-wide configuration | source references (ESP-IDF 6.1.1) |
| 7. ETA | `eta_s` revised during a phase from real progress (consensus KiB received, certificates and microdescriptors done against total), grows past a phase's measured time, never stands still; additive `simplego_tor_status_eta()` with `uncertain` and the progress (section 7) | `test_eta_133`: a cold consensus phase measured at 13.4 s that really takes 120 s is followed within -20 % / +25 % from 10 s on and never stands still 10 s; past the measured time without figures it grows and is uncertain |
| 8. Host tests | **PASS**: C tests on ESP-IDF's heap (#131's and #133's, mutation-checked), the estimate's test, p4-tor 28 files / 89 tests (the #130 and #131 tests and the new `large_save_133`), side-by-side 5 of 5 with 0 differences, tor-dirmgr 66, tor-consdiff 19, tor-dirclient 26, `large_133` | section 8 |
| 9. r133a | **Built, not flashed**: `D:/t133/desk-r133a/build/sg_desk_device.bin`, SHA-256 `56566e2ac5114d79eb47b25b621f542b262e79f0cd011321c5da1eba9bf3701c`; region 8,000,000 B, #133 stacks on, large place off | section 9 |

## 1. Step 1: requests of 256 KiB or more

### 1.1 Where they were (host census and the board's sizes)

`tor-netdir-sbs/tests/large_133.rs` (lab) records every request of 256 KiB or more with its phase and size, on the
real directory copy (private, `SG_DIR_117`), in the compact directory's paths (the board's). 64-bit host: blocks
holding pointers are larger than on the board; the board's sizes below are computed from the types (riscv32) and
match #132's refused sizes exactly where #132 recorded them.

| Request | Where | Host (before) | Board | #132 |
| --- | --- | ---: | ---: | --- |
| The save's index, one buffer | `p4-tor` `dirflash::save` (`idx.try_reserve_exact(64 KiB + 48 B x microdescriptors)`) | (save path, not in this flow) | 65,536 + 48 n | **539,968 (n 9,884), 549,328 (n 10,079), 551,920 (n 10,133)**: A's save, E after READY, C |
| The directory's row table | `tor-netdir` lab `compact::RowsBuilder` (`Vec<CRow>`, 80 B a row, no pointers) | 768,800 (warm), 809,280 (refresh) | 80 x relays | **806,320 (10,079 relays)**: the old-save warm start, BLOCKED 6 |
| The save's list of microdescriptors | `tor-dirmgr` lab `lab_snapshot::Snapshot::microdescs` (`Vec<SnapMd>`) | | 64 x microdescriptors (about 0.63 MB) | not refused (made while the region had room) |
| The HSDir ring | `tor-netdir` `hsdir_ring.rs` (`collect` of a filtered iterator: doubling to 8,192 entries, then a stable sort's scratch) | 327,680 (x2) | 294,912 | |
| The diff's commands | `tor-consdiff` lab apply (`Vec<DiffCommand>`, doubling) | 327,680 | 196,608 today; over 256 KiB from about 10,900 commands (a base some hours old) | |

### 1.2 The changes (no check touched)

- **Save index** (`dirflash.rs`): the head (consensuses, certificates, protocols) in one buffer of 64 KiB as before,
  then the microdescriptor entries 1,024 at a time (48 KiB), each piece written and hashed as it goes. The index's
  length is computed before the first byte (head + 48 B per kept entry + end mark) and checked against `MAX_INDEX`
  as before; the bytes, the length and the SHA-256 are the same as the one-buffer version (the slot reads back:
  `large_save_133`, and every existing save/load test).
- **Row table** (`compact.rs`): `Chunked<CRow>`, chunks of 1,024 rows (81,920 B), with the vector's index, `get`,
  `iter` and `len`; nothing else changed. The side-by-side suite compares the whole directory with stock.
- **Snapshot list** (`lab_snapshot.rs`): `ChunkVec<SnapMd>`, chunks of 1,024 (65,536 B), the same API the callers
  used (`push`, `len`, `iter`, index, `try_reserve_exact`, `extend`, both `IntoIterator`s). The sort is done on an
  index list (4 B per entry) and applied along its cycles in place: no second copy (#114 follow-up's rule).
- **HSDir ring** (`hsdir_ring.rs`): counted first, made at its exact size (6,449 HSDirs: 232,164 B on the board),
  sorted unstably on (index, row): the ring is built in row order, so the order equals the stable sort's.
- **Diff commands** (`tor-consdiff` lab apply only; stock's `apply_diff` unchanged): chunks of 1,024, walked last to
  first as stock's reversed vector.

What still asks for 256 KiB or more, and why it is not "while the region is fragmented":

- At the start of a warm start (the region holds only the boot's statics): the slot's index read (`load_v3`, one
  buffer of the index's length, about 0.5 MB) and the parse-ahead list (40 B per microdescriptor). Both are freed
  before the directory is built.
- Fallible requests of 1 MiB or more (the cold download's decoder window, #112's check): a refusal is an error the
  caller handles (BLOCKED 6), never an escape.
- The region's rows now list the last 8 sizes of 256 KiB or more (`SG133 region133.large_last`), so the board
  series shows anything this census did not reach (circuits, channels, the network).

### 1.3 The reserved place: built, measured, left off

`CONFIG_SIMPLEGO_TOR_REGION_LARGE_BYTES` (lab, default 0) registers the first part of the region as a second heap
(capability `MALLOC_CAP_PID6`, also unused by ESP-IDF and the device): requests of 256 KiB or more go there first,
the rest to the remainder; each side falls back to the other. Host C test (`test_region_133`, ESP-IDF's heap code):
correct in every case (nothing refused in a Tor-like pattern, wipe and foreign figures over both heaps). But in the
fragmentation case (six large blocks among small ones, freed, a burst of small blocks larger than the free room
outside the holes, the six again) the place and the control **both refuse 3**: once the small side is full, the
burst spills into the place exactly as it splits a freed hole in one heap, and TLSF's good fit already uses small
fragments first. A fixed place only moves the problem. Removing the large requests at their source does not, so
r133a has the place **off**; the code stays for a board comparison if one is wanted.

## 2. Step 2: warm start from an old save

- **Host flow** (`large_133`): an aged store (see the table above) streamed from a file and built (warm), then its
  refresh: the diff (389,492 B) applied to a file, the new consensus streamed, the new directory built with the old
  one carried over (1,771 microdescriptors missing after the carry, added in batches of 500) while a reader holds the
  old directory, then the compact export of the new one.
- **Peak (host, directory paths only; heap above the test's own data):** before the changes warm 2,292,952 B, refresh
  4,477,717 B, export 4,727,677 B; after them warm 1,965,860 B, refresh 4,149,340 B, export 4,149,340 B (the export
  now goes to a counting sink, not a test vector). #132's BLOCKED 6 was not the total but one block.
- **What failed on the board:** the newer consensus's row table, 806,320 B in one block (80 B x 10,079), at 55 s into
  the start while the old directory and the warm start's blocks were live (largest free block 901,120 B at the
  sample, lower at the request). It is now 10 chunks of at most 81,920 B. The test asserts that no request of
  256 KiB or more is made in phases 1 to 6.

## 3. Step 3: the 200 B outside

`simplego_tor_init()` -> `sgtor_service_init()` (`rust/board_smp.rs`): `svc()` makes the service record
(`Arc<wire::Link>`, `Arc<wire::Counters>`, the sink `Arc<Board>`, its `Mutex`es), `set_status` stores "Tor off" in
the transport's global (`OnceLock`, a `String`), `set_logger` boxes the log closure. 10 blocks, about 200 B, on the
riscv32 heap. The desk called `simplego_tor_init()` at boot and set the region later (only on a Phone-like boot,
after the SD card and the flash owner); these blocks were made in the device's heap and counted in
`rust_outside` for the boot. They cannot move (Rust does not move a live block), so the order is the fix: the desk
(`app.c`) now reserves and sets the region first. The public header's sentence "simplego_tor_init() allocates
nothing of Tor" was wrong and now says to set the region before it (integration-phone 27.2).

## 4. Step 4: `foreign`

Before: `foreign` = all block bytes in the region (ESP-IDF's heap info) - Tor's heap block bytes (an atomic updated
after each allocation returns and before each free) - Tor's stack bytes (from the task list). Three readings at
three moments, while Tor's threads allocate: an allocation between the heap info and the counter read gives a
positive value, a free gives a negative one (#132: -656 to +19,668 B), and a thread that ended but whose stack the
idle task has not freed yet is in the heap but not in the task list.

Now (`sg_tor_arena.c`):

- Tor's heap operations on the region (`sgtor_heap_alloc/free/realloc`) and Tor's stack allocations (the
  `heap_caps_malloc` wrap) bump an in-flight count and a generation around the heap call and the counter update.
- Stacks are counted by block when FreeRTOS takes them (the wrap) and when it frees them (`vPortFree` ->
  `heap_caps_free`, now also wrapped: two compares for a block outside the region).
- `sgtor_region_foreign(out[4])`: reads heap info, Tor's heap bytes and Tor's stack bytes, and keeps the reading only
  if nothing of Tor's was in flight and the generation did not move (up to 64 tries): `[foreign, exact, tries,
  stack bytes]`. Rows: `SG133 region133` (desk) and `foreign_exact` in `mem_tor.region` (archive).

## 5. Step 5: stack sizes

The larger of twice #132's high-water mark and #115's ratio (the stack pointer reached 17.8 KB in a thread whose mark
said 6,804 B: 2.62 times), rounded up to 4 KiB, never below 12 KiB.

| Thread | Stack now | Most used (#132) | 2 x used | 2.62 x used | **Proposed** |
| --- | ---: | ---: | ---: | ---: | ---: |
| tor-rt (runtime workers, `RUNTIME_STACK`) | 204,800 | 162,220 | | | **204,800 (stays)** |
| tor-main (`STACK_MAIN`) | 49,152 | 6,092 | 12,184 | 15,961 | **16,384** |
| tor-dirpre (`STACK_DIRPRE`) | 49,152 | 13,976 | 27,952 | 36,617 | **36,864** |
| tor-dirsnap (`STACK_DIRSNAP`) | 49,152 | 13,820 | 27,640 | 36,208 | **36,864** |
| tor-rt 32,768 / tor-rt 12,288 / tor-dirsnap 12,288 / tor-dirsnap 204,800 | | 6,880 / 2,416 / 2,332 / 15,392 | | | **unchanged** |

The last row's threads are not Tor's own spawns with a size of ours: a thread inherits the name set by the last
`thread_next`, so these are threads made by Arti or the runtime after a named one (the 204,800 B "tor-dirsnap" has the
runtime's stack size, so it is probably a runtime worker started after the snapshot thread was named; not
checked). Their sizes are not set at our named spawns; changing them needs finding their spawn first.
Saving with the three applied: 3 x 48 KiB - (16 + 36 + 36) KiB = **57,344 B** of the region while all three live.

Applied in `rust/board_smp.rs` through `sgtor_stacks_133()` (C, from Kconfig `SIMPLEGO_TOR_STACKS_133`, default
**n**): the archive's default path keeps 48 KiB each. r133a has it on (`-Stacks133`).

## 6. Step 6: internal RAM caused by Tor at a cold start

ESP-IDF 6.1.1 sources; sizes for riscv32. "Internal by rule" means ESP-IDF allocates it with `MALLOC_CAP_INTERNAL`
whatever the caller does.

| What | Made by | Size each | How many | Can it move to the region? |
| --- | --- | --- | --- | --- |
| FreeRTOS task control block of each Tor thread | `prvTaskCreateDynamicPinnedToCoreWithCaps` (`freertos_tasks_c_additions.h` 1198): `pvPortMalloc(sizeof(TCB_t))` -> `heap_caps_malloc(MALLOC_CAP_INTERNAL \| 8BIT)` (`heap_idf.c` 43, 55) | about 0.4 KB | 8 to 10 threads | **No**: internal by rule (the scheduler reads TCBs with the cache off) |
| esp_pthread records per thread | `pthread.c` 312, 318: `calloc` of `esp_pthread_task_arg_t` and `esp_pthread_t`; 172 `esp_pthread_cfg_t` | 20 to 60 B | per thread | Only by the device: `malloc` goes internal below `SPIRAM_MALLOC_ALWAYSINTERNAL` (16 KiB on the Phone) |
| **Rust std locks** (each `Mutex`, `RwLock` boxes a pthread mutex on ESP-IDF) | `pthread_mutex_init` (`pthread.c` 641: `malloc(esp_pthread_mutex_t)`, 8 B) + `xSemaphoreCreateMutex` (`pvPortMalloc`, internal by rule) | about 100 B (2 blocks) | one per live lock of Arti and the runtime: hundreds, growing with circuits, channels and the directory's download state | Not without changing how Tor's threads make mutexes (a wrap of `pthread_mutex_init` with static FreeRTOS mutexes in the region; FreeRTOS objects in PSRAM are allowed only if never touched with the cache off: Tor's threads already run on PSRAM stacks, but the wrap is new code for every lock: proposed, not built) |
| Rust std `Condvar` | `pthread_cond_init` (`pthread_cond_var.c` 226: `calloc` 12 B) + newlib's lazily made recursive lock (internal) ; each wait makes a semaphore (`pthread_cond_timedwait`, transient) | about 100 B | per condvar; per waiter while it waits | as the locks |
| Thread-local data with destructors | `pthread_local_storage.c` 57, 214, 239 (`malloc`) | 12 to 20 B | per thread and key | only by the device's `ALWAYSINTERNAL` |
| PSA / mbedTLS (RSA signature checks of certificates and the consensus, SHA) | `sg_tor_hw.c` (`psa_import_key`, `psa_verify_hash`, `psa_hash_*`); mbedTLS allocates with `CONFIG_MBEDTLS_INTERNAL_MEM_ALLOC=y` (desk) | key context and bignum temporaries, a few KB while a check runs | about 10 checks at a cold start, transient | Only device-wide (`CONFIG_MBEDTLS_EXTERNAL_MEM_ALLOC`, or a custom allocator); not Tor's to set |
| lwIP for Tor's TCP connections | `tcp_pcb`, netconn, socket, pbufs (`memp` pools internal; with `CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP=y` lwIP's heap tries PSRAM) | about 0.2 KB per connection plus buffers | per channel and directory connection (more at a cold start) | No: the network stack's own pools |
| FATFS objects of Tor's card files | `FIL` and its sector buffer (`ff_memalloc`); with `CONFIG_FATFS_ALLOC_PREFER_EXTRAM=y` (desk) in PSRAM | about 4.6 KB | at most 2 open (#125) | Already PSRAM on the desk; **the Phone should set `CONFIG_FATFS_ALLOC_PREFER_EXTRAM=y`** if it has not |
| The region's heap record | `heap_caps_add_region_with_caps` (`heap_t`) | about 40 B | 1 | No (ESP-IDF's registry) |
| `torstat` and `sgtorflash` stacks | component | 6 KiB and the flash owner's | 2 | No: flash and NVS work needs an internal stack (by design) |

**The likely source of "about 600 more internal blocks than warm" at a cold start is the Rust std locks and
condvars** (2 internal blocks each, about 100 B): a cold start keeps the download state of the consensus,
certificates and microdescriptors (requests, timers, per-download records with their locks) and opens more directory
connections. That is an inference from the sources, not a measurement: a per-task census needs
`CONFIG_HEAP_TASK_TRACKING` (it adds a word to every block of every heap, the region included, so it would change
the region's figures; a separate lab image is the way to measure it). The cold start's low point would rise by
whatever of these the region took; nothing was moved in #133.

## 7. Step 7: the estimate

`sg_tor_eta.c` (pure C, host-tested) and `sg_tor_status.c`:

- Inputs: the phase's measured time to READY (#105's tables, warm and cold), the next phase's, the time in the phase,
  and the phase's progress where Tor reports it: **DIR_CONSENSUS** Tor's channel kilobytes received since the phase
  began against the expected compressed consensus (742 KiB, #110's 758,951 B; carried in the raw status's spare
  word, `Raw::pad2`), **DIR_CERTS** and **DIR_MICRODESCS** Arti's done/total (certificates; microdescriptors fetched
  against needed).
- With progress p of at least 5 % after 3 s: the phase's rest is the rate so far, elapsed x (1 - p) / p, plus the
  next phase's measured rest. Under 20 %: `uncertain`.
- Without progress figures: the table's rest; past the phase's measured time, half the time spent so far (it grows
  with the overrun) and `uncertain`. A countdown never stands still: it moves with time or with progress.
- FIRST_CIRCUIT and RELAY_CONNECT have no progress figure (a circuit is built or not): table, then overrun rule.
- Public, additive: `simplego_tor_status_public_v2()` keeps its layout and gives the revised `eta_s` (basis WARM or
  COLD as before); new `simplego_tor_status_eta(sg_tor_eta_t *)` gives `eta_s`, the basis (`SG_TOR_ETA_PROGRESS`
  when from progress), `uncertain` and the phase's progress in per mille. `test_status_header.py` lists the new
  call.

## 8. Host tests

Lab `caeb010` with this branch's archive sources, serially (logs local: `D:/t133/*.log`, not committed).

| Suite | Result |
| --- | --- |
| C, ESP-IDF 6.1.1's heap code (`test/host_region/run.sh`, WSL Ubuntu, `-m32`, now linked with `--wrap=heap_caps_free` too) | **PASS**: #131's tests unchanged (546 foreign requests, 0 in the region; 4 wipes; escape zeroed); `test_region_133` with the place (3.5 MiB) and without: nothing refused in the Tor-like pattern, foreign exact (0 with heap blocks and 6 stacks made and freed, exactly 1,008 B for a block made behind Tor's back, 0 after its free), the wipe over both heaps (no run of Tor's pattern left, usable after); the fragmentation case refuses 3 with and 3 without the place (printed, section 1.3) |
| C, the estimate (`test/host_eta/test_eta_133.c`, `sg_tor_eta.c`) | **PASS** |
| Mutations | stacks not uncounted at their free: 3 failures (foreign -258,048 B); the estimate without progress: 197 failures; the save index without pieces (`IDX_PIECE` = 2^30): `large_save_133` fails with requests of 262,144 and 524,288 B. All caught |
| `test_status_header.py` | 11 of 12: the new call is listed; `test_start_header_exact` fails as before this change (the start header has carried structs since #113; the function list is now complete) |
| p4-tor regression #103 to #133 (`--features host-compact --test '*' --no-fail-fast -- --test-threads=1`, `SG_DIR_117` and `SG_COLD_122` set as `side-by-side.ps1`) | **PASS, 28 files, 89 tests** (2 flow-only ignored, as #130 and #131), `region_130`'s tests and `large_save_133` included |
| `large_133` (tor-netdir-sbs, private copy) | **PASS**: no request of 256 KiB or more in Tor's paths (phases 1 to 6) |
| Side-by-side (`lab117/side-by-side.ps1`) | **PASS, 0 differences**, 5 of 5 (10,656,518 checks on the private copy, as #130 and #131; the HSDir rings compared in every case) |
| tor-dirmgr `--lib` (`lab-private-cache,lab-compact-cache,static`) | **PASS, 66** (the #113 snapshot test's exact-capacity check now allows one chunk's room: the list has no doubling slack) |
| tor-consdiff | **PASS, 19** |
| tor-dirclient (`--test-threads=1`) | **PASS, 26** |

Security checks and request headers: no check changed. The lab changes are storage (chunks, an exact-size vector,
an unstable sort with a total order equal to the stable one, an index written in pieces with the same bytes, length
check and digest); the side-by-side suite compares every directory answer with stock Arti.

## 9. Desk image r133a

- **Path:** `D:/t133/desk-r133a/build/sg_desk_device.bin` (6,025,840 B, SHA-256
  `56566e2ac5114d79eb47b25b621f542b262e79f0cd011321c5da1eba9bf3701c`), bootloader (`ae18da59...`, rebuilt in a new
  folder) and partition table (`95d476c9...`, unchanged layout) beside it; Tor archive `D:/t133/desk-r133a/sgtor-desk.a`
  (`33a814c0...`); log `D:/t133/build-r133a.log` ("Project build complete", no warning in a changed file, no Wi-Fi
  symbols linked).
- **Settings:** r131a's plus `-Stacks133`: `build-desk.ps1 -Out D:/t133/desk-r133a -SimpleGo D:/t101/simplego -Core
  2b814e1 -Relay relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3
  -Stacks133`; `sdkconfig`: `CONFIG_SIMPLEGO_TOR_REGION_BYTES=8000000`, `CONFIG_SIMPLEGO_TOR_STACKS_133=y`,
  `CONFIG_SIMPLEGO_TOR_REGION_LARGE_BYTES=0`, `CONFIG_FREERTOS_USE_TRACE_FACILITY=y`.
- **Checked in the ELF:** `__wrap_heap_caps_malloc` and `__wrap_heap_caps_free` in IRAM (130 calls to the free
  wrap); `sgtor_region_foreign`, `sgtor_region_large_row`, `sgtor_stacks_133`, `sgtor_eta_calc`,
  `simplego_tor_status_eta` linked; row keys `region133`, `foreign_exact`, `large_last`, `v2_eta_s`, `permille`.
- **New in the desk (lab):** the region is set before `simplego_tor_init()`; row `SG133 region133` with every region
  row (`foreign` exact, the large requests' live bytes and last 8 sizes, internal RAM free, lowest and largest);
  row `SG133 eta` every 5 s while a start runs (task `sg133eta`, 8 KiB PSRAM stack: it calls into the archive).
- An earlier build of the same lab state without the ETA row (`D:/t133/desk-r133a-first`) was a compile check only.
- **Not flashed** (COM8 not touched); **no archive built** (0.127.0 stays pinned).

### 9.1 For the board session

- `rust_outside`: expect **0** from the first row on.
- `SG133 region133`: `foreign` 0 with `foreign_exact` 1 in every row, also while Tor runs; `large_last` lists any
  request of 256 KiB or more that is left (expected: only the warm start's index read and parse-ahead list, at
  the start).
- Escapes and refusals 0 in A, C and E; a warm start from a save some hours old (keep the board off for some hours
  before a warm boot) to READY.
- Stacks: no stack-guard panic or boot loop with tor-main 16 KiB, tor-dirpre 36 KiB, tor-dirsnap 36 KiB; their
  high-water marks in `SG131 tor_stacks`.
- `SG133 eta`: `eta_s` next to the real time to READY at a cold start; it must move every row; `uncertain` 1 where
  a phase overruns.
- Internal RAM: `internal_lowest` at a cold start, against warm.

## 10. Time

19:54 to 20:49 (about 55 min) of the 2 h. Draft PR [#42](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/42), no merge.
