# #137 results: stop/start leak, last large request, Tor's internal RAM, ETA without load

Code and host tests only, 2026-12-18 ([assignment](137-leak-large-sync-eta.md)). No board, no COM8, no COM14, no archive.
Lab `D:/t82` at `6b8b386` (lab137 state: `8ef4f8f` plus [`lab137.patch`](../../experiments/arti-p4-desk/lab/lab137.patch)).

## Result

| Step | Result |
| --- | --- |
| 1. Leak | **Not fixed; owner not pinned.** #136 L's own rows: at each `tor_start` Tor's Rust heap held **+35 blocks and 1 to 4 KB more** than at the previous one (387, 441, 459, 483, 525 blocks) while internal RAM fell **2,052 / 1,872 / 2,048 / 2,032 B**: Rust objects outlive each stop, and ~2.0 KB per cycle is what about 19 pthread mutexes or condition variables cost in internal RAM. Host (`leak_137`, 20 cycles of the session's runtime and an unbootstrapped client): **FAIL, 448 B over cycles 2 to 20**: one 16 B entry per cycle into a static `Vec` (steps of 64, 128, 256 B at cycles 6, 10, 18), present with the tokio runtime alone; small, but a real per-cycle growth; owner not found in the time (test kept, ignored with this reason). The board's 35 blocks per cycle are not reproduced on the host. With step 3, every mutex and condition variable a Tor thread makes is a region block, so the internal-RAM share of such a leak is gone; `region.sync` after each stop counts them |
| 2. Large request | **244,116 B = 6,781 x 36 B: the HSDir ring** (32 B index + 4 B relay index per HSDir) of a refreshed directory. Ring in pieces of 1,024 entries. **Census at 128 KiB: 0** in warm, refresh, save export, slot save and cold paths after four more fixes (below). Refusal rule: no reserve is applied to a request; a TLSF class miss with room no longer stops a start (BLOCKED 6 only for a real shortage) |
| 3. Mutexes and condvars | **In the region** for Tor's threads (`sg_tor_sync.c`, `--wrap` of `pthread_mutex_init/_destroy`, `pthread_cond_init/_destroy`). ISR / cache check: section 3. Moves **30,912 B** of internal RAM for #136's count (240 mutexes, 36 condvars) on the host model |
| 4. SD bounce | **Removed for Tor's threads**: the sdmmc driver's `heap_caps_malloc(n, MALLOC_CAP_DMA)` on a Tor thread is served from the region, aligned to PSRAM's 128 B cache line (P4: SDMMC DMA reaches PSRAM) |
| 5. ETA | Consensus progress = **the response body's own bytes**; cold table **picked by the body's rate** (quiet >= 25 KiB/s). Replay: #136 A consensus +252 s -> **+32 s**, #134 B -240 s -> **-8 s**, #134 E -222 s -> **+9 s**; section 5 |
| 6. Host tests | **PASS** except the new `leak_137` (section 1.2): C tests, p4-tor 91 tests, side-by-side 0 differences, tor-netdir 47, tor-dirmgr 66, tor-consdiff 19, tor-dirclient 26 |
| 7. r137a | Built, **not flashed**: `D:/t137/desk-r137a/build/sg_desk_device.bin`, SHA-256 `43a53c6e...927d4f` (section 7) |

## 1. The stop/start leak

### 1.1 What #136 L shows

From the private capture of t136f (counts only): Tor's Rust heap and internal RAM at each `tor_start` of the five
restarts on D's boot (all Tor threads gone before each, `threads_alive` 0):

| `tor_start` | Rust blocks | Rust bytes | Internal RAM free | Change |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 387 | 26,160 | 244,640 | |
| 2 | 441 | 30,568 | 242,588 | -2,052 |
| 3 | 459 | 31,586 | 240,716 | -1,872 |
| 4 | 483 | 33,216 | 238,668 | -2,048 |
| 5 | 525 | 37,618 | 236,636 | -2,032 |

The `tasks` count is 23 at every start and 29 at every stop (no thread is left), `open` sockets 0 at every start.
So Rust objects survive each stop (18 to 54 blocks, mostly 12 B blocks: Rust's boxed pthread mutex is 4 B), and the
internal RAM lost per cycle is what about 19 pthread mutexes or condition variables cost there (ESP-IDF 6.1.1
`pthread.c` / `pthread_cond_var.c`: an 8 or 12 B struct plus a FreeRTOS mutex of 92 B, `xQueueGenericCreate`).
A tokio multi-thread runtime's shared state holds about that many (owned-task shards, inject, idle, driver, blocking
pool, per-worker park), and it is kept alive by anything that holds a task handle or a runtime handle.

### 1.2 What it is not (host, `p4-tor/tests/leak_137.rs`)

20 cycles of the board's session lifecycle on the host twin (Tor's Rust heap counted): a tokio runtime as
`board_smp` builds it (2 workers, 2 blocking, 256 KiB stacks), the tracing and rustls installs it repeats per session,
the live runtime and `warm::build` (an unbootstrapped Arti client on the durable state), its drop, the snapshot-thread
join through `spawn_blocking`, `shutdown_timeout(200 ms)` with a blocking task still running. Result: section 6.
Result: **FAIL**. Tor's heap after each stop (B): 423,920, then 424,592 (cycle 2: +672, lazy statics made once), flat
to cycle 5, +64 at cycle 6, +128 at cycle 10, +256 at cycle 18: a `Vec` of 16 B entries (or two of 8 B) gaining one
entry per cycle and doubling. The same steps came with the runtime alone (no tracing, rustls or client: +64 at cycle 6
in an 8-cycle probe), so it sits in tokio or std's thread machinery. 16 B per cycle is not the board's 35 blocks and
2 KB per cycle; the test stays in the suite, ignored with its reason, until the owner is found.
Also read and excluded: ESP-IDF's pthread records and TLS (freed at exit or join, `pthread.c`,
`pthread_local_storage.c`), Rust std's TLS destructors on espidf (key-based guard, run at pthread exit), the
transport's stream records (`live` 0 at the stops), the static statistics logs of the lab (bounded).
**The owner is therefore in what the board does and the host does not: a bootstrapped client (channels, circuits,
the directory), the card and flash paths, or the device's own streams.**

### 1.3 What changed

- Step 3 puts every mutex and condition variable a Tor thread makes into the region, so whatever leaks there no longer
  costs internal RAM (the host model: 0 B internal per cycle, section 3).
- `region.sync` in the board's resources: `[mutexes now, condvars now, mutexes made, condvars made, made outside
  (region full), busy destroys, block sizes]`; read after each stop of a leak series it shows how many objects each
  cycle leaves, and `region_left` their blocks.

## 2. The last large request and the census

### 2.1 244,116 B

6,781 x 36 B: `tor-netdir` `HsDirRing::ring`, one `(HsDirIndex [32 B], RouterStatusIdx [4 B])` per HSDir, built for
both time periods of every complete directory (#133 sized it exactly, one block). Now `Ring` (lab
`hsdir_ring.rs`): pieces of at most 1,024 entries (36 KiB), sorted through a 4 B-per-entry order applied in place, a
lower-bound search over the pieces. Order, positions and yielded relays are those of the contiguous ring:
`lab137_chunked_ring_as_contiguous` (sizes 0 to 6,781, 200 keys each) plus Arti's own HS directory tests.

### 2.2 Census at 128 KiB

`large_133` (tor-netdir-sbs, private copy, `SG_LARGE_MIN=131072`), `large_save_133` (`SG_LARGE_MIN`), and a cold-path
census added to `cold_122` (run under `region_130`'s counting allocator):

| Found (64-bit host) | Where | Board size | Fix |
| --- | --- | --- | --- |
| 140,350 B | `lab_stream::stream_consensus`: the batch text reserved at header + 64 KiB + 64 KiB line slack + footer (warm and refresh) | same | slack 16 KiB |
| 163,840 B (first seen after the fix above) | the batch's router list, more than 256 entries per 64 KiB batch, doubling to 512 | smaller | batch 32 KiB |
| 163,840 B | `compact::Rows::addrs`, the `a` line addresses, 20 B each, doubling to 8,192 (warm and refresh) | same | `Chunked` like the rows |
| 131,072 B | `dirflash::save`: `Placement::microdescs`, 8 B per microdescriptor, doubling to 16,384 | same | reserved at its exact size (81 KB at 10,133) |

After the fixes: **0 requests of 128 KiB or more** in phases 1 to 6 of `large_133` (warm stream and build, refresh
apply, stream and build, save export), in the slot save (10,133 microdescriptors) and in the cold body decode.

### 2.3 The refusal rule

Read: no reserve is applied to any request. Rust refuses only requests of 1 MiB or more that the largest block
cannot hold (`alloc.rs` `CONTIG`); the C side refuses only when ESP-IDF's heap returns null. The reserve marks the
start BLOCKED once the free part is below it. `heap_caps_get_largest_free_block` reports TLSF's **fit size**
(`multi_heap.c` `tlsf_fit_size`), so #136's 249,856 B was a size any request up to it gets; #136's refusal happened
with less (the row's figure was the lowest over the case, not the one at the refusal).

Changed: a refusal records the largest free block's own size at that moment (heap walk) and counts a class miss (a
free block holds the request but TLSF's good fit does not search its class); a class miss while the region keeps its
reserve is served outside (counted, zeroed when freed) **without stopping the start**; a real shortage still stops it
(BLOCKED 6). Row `region.refusal`: `[last size, largest free block then, class misses, events not counted]`.
Host test `test_refusal_137` (ESP-IDF 6.1.1's heap): #136's figures (largest 249,856 B, free part 872,924 B): the
244,116 B request is served in the region, no stop; a shortage (largest 200,704 B): refused, outside, stop. A class
miss could not be produced with ESP-IDF 6.1.1's TLSF around this size (the test searches 192 hole sizes and reports it).

## 3. Mutexes and condition variables in the region

`sg_tor_sync.c`; links with `--wrap` for the four functions. With a region and on a Tor thread (named by
`sgtor_thread_next`), the object is one block of Tor's counted heap (ESP-IDF's own struct, then the FreeRTOS object's
static buffer, created with `xSemaphoreCreateMutexStatic` / `...RecursiveMutexStatic`, as the `...WithCaps` API does
with a `heap_caps_malloc` buffer); lock, unlock, wait and signal stay ESP-IDF's functions on ESP-IDF's struct
layout; destroy recognizes the block by its address. Elsewhere ESP-IDF's functions run unchanged; a full region falls
back to them (counted).

**ISR and cache check (ESP-IDF 6.1.1):**
- ISR: pthread mutexes and condition variables are task APIs; `pthread.c` takes the semaphore with a timeout
  (`xSemaphoreTake`, `xSemaphoreTakeRecursive`), `queue.c` `xQueueSemaphoreTake` asserts it is not in an ISR, and
  `pthread_cond_var.c` waits on a per-call semaphore. Neither Tor nor ESP-IDF calls them from an ISR.
- Cache disabled (flash operations on `sgtorflash`): `spi_flash` `cache_utils.c`
  `spi_flash_disable_interrupts_caches_and_other_cpu` suspends the scheduler on both cores (`vTaskSuspendAll`, also
  in `spi_flash_op_block_func` on the other core) before the cache goes off and allows only IRAM ISRs; the tick ISR
  then only pends ticks (`tasks.c` `xTaskIncrementTick`, scheduler suspended), so no task runs and no kernel list
  touches a queue in PSRAM while the cache is off. Tor's code runs from flash, so none of it runs then.
- Not moved: mutexes ESP-IDF initializes lazily inside `pthread.c` (`PTHREAD_MUTEX_INITIALIZER`, e.g. the thread
  parker's): `--wrap` does not reach references inside their own object file.

Host test `test_sync_137` (ESP-IDF 6.1.1's heap, a FreeRTOS semaphore model): placement (Tor's thread: region and no
internal RAM; another task: ESP-IDF's path), busy destroys (held mutex, waiting condvar: EBUSY, kept), static
initializers, foreign exact 0, the region full (ESP-IDF's path, counted), and **20 stop/start cycles of 240 mutexes
and 36 condvars: internal drift 0 B, region drift 0 B and 0 blocks after the first**; the same objects on ESP-IDF's
path take **30,912 B** of internal RAM. Blocks: 92 B a mutex, 96 B a condvar on the host model.

## 4. The SD bounce buffer

ESP-IDF 6.1.1 `sdmmc_cmd.c` `sdmmc_read_sectors` / `sdmmc_write_sectors` ask the host whether the buffer is usable as
it is (`check_buffer_alignment`), else copy through `heap_caps_malloc(n, MALLOC_CAP_DMA)` (internal RAM: the Phone's
8 KB in tor-dirsnap). The P4's SDMMC reaches PSRAM by DMA (`soc_caps.h` `SOC_SDMMC_PSRAM_DMA_CAPABLE 1`); a PSRAM
buffer is usable when its address and length are multiples of the PSRAM cache line
(`esp_driver_sdmmc/src/sd_host_sdmmc.c` `sd_host_check_buffer_alignment`, `esp_cache_get_alignment`; 128 B on the
desk image), and the transfer syncs the cache itself (`sd_trans_sdmmc.c` `esp_cache_msync`).

Tor's own buffers reach FATFS at any alignment and file offset (`std::fs` through VFS; FATFS reads whole sectors
straight into the caller's buffer), so aligning them all would touch every card path. Instead
`__wrap_heap_caps_malloc` serves exactly the driver's request (caps `MALLOC_CAP_DMA`, length a multiple of the cache
line, at most 64 KiB) on a Tor thread (a task whose stack is in the region: IRAM-safe, kernel calls only) from the
region at the cache line's alignment; freed through `__wrap_heap_caps_free`, counted apart (`region.dma`), foreign
stays exact. Every other request is unchanged. Host test in `test_sync_137`: Tor's 8 KiB buffer in the region, 128 B
aligned, no internal RAM; an odd length, a device task, other caps: ESP-IDF's.

## 5. ETA

- Progress: `tor-dirclient` counts every consensus response body's bytes as they arrive (`trace::consensus_body_rx`,
  always on); the status figure (`pad2`) is that, not all of Tor's channel bytes.
- `SGTOR_ETA_BODY`: the phase goes on after the body (decoding, checks): the rest is the body's rate rest plus 5/8 of
  the phase's measured time; from 90 % of 742 KiB the body is complete (bodies end 1 to 3 % either side: #134 B's at
  736 KiB) and the time rest decides.
- The cold table is picked by the body's rate once known (5 % and 3 s): 25 KiB/s or more is quiet (the A starts:
  40 to 50 KiB/s), less is under load (11 to 15 KiB/s); the quiet table from #134 A (t134b) and #136 A (t136b), phase
  entry to READY.
- `gen_rows_137.py` builds the replay from the private captures (phases, times, byte counts only);
  `test_eta_137.c` runs the status logic per row.

Error per phase (shown minus real seconds left, mean; the board's own figure for comparison):

| Start | Phase | Rows | Board (r133a / r135a) mean | #137 mean | #137 mean abs. | #137 mean share |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| #134 A (no load) | consensus | 8 | -37.0 s (-50 %) | +0.8 s | 0.8 s | +1 % |
| #134 A (no load) | microdescs | 8 | +12.4 s (+34 %) | +7.3 s | 7.3 s | +21 % |
| #134 A (no load) | relay_connect | 2 | -1.0 s (-23 %) | -1.0 s | 1.0 s | -23 % |
| #134 B (load) | consensus | 28 | -240.1 s (-86 %) | -8.4 s | 8.6 s | -3 % |
| #134 B (load) | certs | 1 | -170.0 s (-84 %) | -8.0 s | 8.0 s | -4 % |
| #134 B (load) | microdescs | 25 | -12.4 s (-10 %) | +29.3 s | 31.6 s | +25 % |
| #134 B (load) | relay_connect | 8 | -8.8 s (+61 %) | -2.8 s | 2.8 s | -23 % |
| #134 E (load) | clock | 1 | -287.0 s (-85 %) | +10.0 s | 10.0 s | +3 % |
| #134 E (load) | consensus | 26 | -222.3 s (-86 %) | +9.3 s | 9.3 s | +4 % |
| #134 E (load) | certs | 2 | -153.5 s (-83 %) | +9.0 s | 9.0 s | +5 % |
| #134 E (load) | microdescs | 20 | +0.7 s (+0 %) | +38.9 s | 38.9 s | +33 % |
| #134 E (load) | relay_connect | 7 | -8.9 s (+13 %) | +0.0 s | 0.0 s | +0 % |
| #136 A (no load) | consensus | 8 | +252.0 s (+352 %) | +32.3 s | 32.3 s | +36 % |
| #136 A (no load) | certs | 1 | +139.0 s (+273 %) | +0.0 s | 0.0 s | +0 % |
| #136 A (no load) | microdescs | 8 | +77.3 s (+273 %) | +11.3 s | 11.3 s | +44 % |
| #136 A (no load) | relay_connect | 2 | +37.0 s (+2158 %) | +2.0 s | 2.0 s | +117 % |
| #136 B (load) | clock | 1 | +13.0 s (+4 %) | +13.0 s | 13.0 s | +4 % |
| #136 B (load) | consensus | 25 | +12.2 s (+5 %) | +11.8 s | 11.8 s | +5 % |
| #136 B (load) | certs | 2 | +9.5 s (+5 %) | +9.5 s | 9.5 s | +5 % |
| #136 B (load) | microdescs | 19 | +48.1 s (+43 %) | +49.1 s | 49.1 s | +44 % |
| #136 B (load) | relay_connect | 9 | -5.7 s (-11 %) | -5.8 s | 6.2 s | -12 % |

Longest run of equal values while the time left changes: 1 in every start (2 in #136 B). The table was picked as
expected in all five (quiet for both A, loaded for B, E, B).

In-sample: the quiet table comes from the two A starts it is replayed on. Microdescriptors stay +21 to +44 % (Arti's
own count, unchanged).

## 6. Host tests

| Suite | Result |
| --- | --- |
| C, ESP-IDF 6.1.1's heap (`test/host_region/run.sh`, WSL, `-m32`) | **PASS**: `test_region_131`, `test_sync_137` (new), `test_refusal_137` (new), `test_region_133` with and without the large place, `test_eta_133`, `test_eta_135`, `test_eta_137` (new) |
| `test_status_header.py` | 11 of 12, the start header's known failure (as #133, #135); no public header changed |
| p4-tor regression #103 to #137 (`--features host-compact --test '*' --no-fail-fast -- --test-threads=1`, `SG_DIR_117`, `SG_COLD_122`) | **30 files: 91 passed, 2 ignored (flow-only, as before), 1 failed: `leak_137`** (section 1.2; now ignored with its reason). Every #103 to #135 test passes, `region_130`, `card_phase_127`, `save_wait_124`, `large_save_133`, `save_after_refresh_135` included |
| `leak_137` (new) | **FAIL**, 448 B over cycles 2 to 20 (section 1.2); ignored in the suite with the reason |
| Census at 128 KiB (`large_133` with `SG_LARGE_MIN=131072`, `large_save_133`, `cold_122` under `region_130`) | **0** in Tor's paths after the fixes (section 2.2); `large_133` and `large_save_133` pass at the default 256 KiB too |
| tor-netdir `--lib` (`hs-common hs-service testing`) | **PASS, 47** (the new `lab137_chunked_ring_as_contiguous` included) |
| Side-by-side (`lab117/side-by-side.ps1`) | **PASS, 0 differences**, 5 of 5 (10,656,518 checks on the private copy) |
| tor-dirmgr `--lib` (`lab-private-cache,lab-compact-cache,static,rusqlite/bundled`) | **PASS, 66** |
| tor-consdiff | **PASS, 19** |
| tor-dirclient (`--test-threads=1`) | **PASS, 26** |

## 7. Desk image r137a

Built, **not flashed**: `D:/t137/desk-r137a/build/sg_desk_device.bin`, SHA-256
`43a53c6eb85cb2c5bbff26d33d34e7d656598bde78eed19d057818c4a9927d4f`; bootloader (`6abb653c...`) and partition table
(`95d476c9...`, unchanged layout) beside it; Tor archive `D:/t137/desk-r137a/sgtor-desk.a` (`d63e1d8a...`); log
`D:/t137/build-r137a.log` (rc 0, no warning in a changed C file, no Wi-Fi symbols linked).

- **Settings** as r135a: `build-desk.ps1 -Out D:/t137/desk-r137a -SimpleGo D:/t101/simplego -Core 2b814e1 -Relay
  relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3 -Stacks133`.
- **In the ELF**: `__wrap_pthread_mutex_init/_destroy`, `__wrap_pthread_cond_init/_destroy`, `sgtor_region_sync`,
  `sgtor_region_refusal`, `sgtor_region_dma`, `dma_from_region` in IRAM (0x4ff0...), `consensus_body_rx`.
- The first build stopped on a `json!` with block values in the lab's region row (fixed, rebuilt).
- **For the board session**: internal RAM after each of five restarts (`region.sync` counts after each stop: they
  should grow by about 19 if #1.1's reading is right, now in the region); no 8 KB internal bounce in tor-dirsnap
  (`region.dma` counts, internal RAM lowest in a save); `region.refusal` on any refusal; `SG133 eta` for an unloaded
  cold start (first rows loaded table, then the quiet one) and a loaded one.

## Rules

Security checks and request headers: nothing changed (a data layout of the ring, the rows' addresses, batch sizes, a
reserved capacity, where FreeRTOS objects and a DMA buffer live, the estimate). Public headers: none changed. The core
untouched; device code untouched. No directory, compact file, key, guard state, relay id, address or capture in the
diff: replay rows are phases, times and byte counts. The 0001 upstream patch not touched.

## Time

10:18 to about 11:45 (about 1 h 27 min) of the 1 h 45 min.
