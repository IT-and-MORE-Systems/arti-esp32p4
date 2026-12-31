# Integrating Tor into SimpleGo Phone

The Tor transport is `components/simplego_tor`: the C side (transport, status, platform
layer) and a static Rust archive with Arti. This guide is for the Phone build (ESP32-P4 v3, Wi-Fi
through the ESP32-C6). The measured numbers come from the desk board (ESP32-P4 v1.3, Ethernet, the
same Tor code): [#105 results](engineering/105-phone-package-results.md).

> **The lent block is withdrawn (2026-12-12, #108).** It took only 0.0 to 0.3 MB off Tor's heap peak
> (#105), so it was removed from the package (archive 0.108.0) and the Phone keeps its block. Tor takes
> and returns no memory of the device: do not call `simplego_tor_set_lender` or the lend counters,
> they no longer exist. Sections and rows marked withdrawn below are kept as history.

## 1. What to link

Add `components/simplego_tor` to `EXTRA_COMPONENT_DIRS`. It needs `simplego_core` (the SimpleGo
core), and the Phone already has esp_hosted. There are two ways to provide the archive:

| Way | How | Rust toolchain |
| --- | --- | --- |
| prebuilt (default) | Put the archive into `components/simplego_tor/prebuilt/` (or point `SIMPLEGO_TOR_PREBUILT_DIR` at its folder). `prebuilt/archive.cmake` pins its version and SHA-256; the build refuses any other file. | not needed |
| source | `experiments/phone-package/build-archive.ps1` builds it from the Arti laboratory tree and writes the pin; or pass `-D SIMPLEGO_TOR_ARCHIVE=/abs/path/archive.a`. | nightly-2026-10-19, ESP-IDF v6.1.1 |

The archive is built for ESP-IDF v6.1.1 (`051e4c4`), esp32p4 rev 3, picolibc, with the production
profile: no laboratory hooks (`sgtor_lab_*` and the lab console rows are not in it; the build checks
this), source paths remapped, debug sections stripped. The archive file is not in git (about
63 MB); it is handed over next to the pin.

## 2. Kconfig

Append `components/simplego_tor/profiles/phone.defaults` to `SDKCONFIG_DEFAULTS` after the Phone's
own files. It sets:

- the component: its platform layer (`SIMPLEGO_TOR_PLATFORM=y`), the Guard state partition
  `tor_state`, the directory store on the SD card (`SIMPLEGO_TOR_DIR_STORE_SDCARD`), no start
  ceiling by default (`SIMPLEGO_TOR_START_CEILING_KB`);
- what the archive needs: picolibc, PSRAM and task stacks in PSRAM (Tor's threads), the NVS cache in
  PSRAM. **Corrected 2026-12-14 (#113):** `SPIRAM_USE_CAPS_ALLOC` is not required: Tor asks for PSRAM
  explicitly (`heap_caps_*` with `MALLOC_CAP_SPIRAM` for every Rust and C allocation of the archive, the
  stacks through `esp_pthread`), so a Phone built with `SPIRAM_USE_MALLOC` (PSRAM also behind `malloc`)
  works as well; `phone.defaults` keeps `CAPS_ALLOC` only as the configuration the archive was measured
  with;
- the TCP settings Tor was measured with (no IPv6, MSS 1440, 64 KB window, mailbox 64, out-of-order
  queue). Tor does not use IPv6; drop that line if the Phone needs IPv6 for something else.
- esp_hosted for the C6 (the Phone has these already).

## 3. Partitions

`partitions_dev_tor.csv` of Phone 19d fits as it is: one app slot of 10.25 MB (Phone plus Tor;
Tor's image share is about 4.3 MB), `tor_state` 256 KB (data, subtype 0x43). Tor keeps its Guard and
circuit timeout state there as NVS (initialised by partition pointer, so the subtype does not
matter), never on the card. No `tor_dir` partition is needed: the directory goes to `/sdcard/tor`.

## 4. The start sequence

```c
/* once, before simplego_core_init() */
simplego_tor_init();                       /* applies the Kconfig store and ceiling */
simplego_core_register_tor_transport(simplego_tor_transport());
simplego_tor_status_init();
/* the Phone mounts /sdcard itself (SDMMC slot 0; slot 1 is the C6) */

/* network events */
simplego_tor_status_link(true, SG_TOR_LINK_WIFI);   /* associated */
simplego_tor_network_changed(true);                 /* IP got (false: lost) */

/* after the unlock (p4_tor_begin) */
simplego_tor_start();          /* loads the stored directory, starts */
/* the locked start screen polls simplego_tor_status_public_v2() (phase, progress, eta_s) */
/* Tor calls sgtor_release_start_memory() itself at ready; build the UI at phase READY */
```

The first start of a device has no Guard state: call `simplego_tor_start_cold()` once at setup. Tor
never creates a Guard state on its own (a lost state stays visible as BLOCKED, FAILED).

`simplego_tor_start.h` has the rest: `sgtor_set_start_ceiling`, `sgtor_release_start_memory`,
`sgtor_start_cancel` (section 5a), `sgtor_set_dir_store` and `sgtor_new_circuits`.

If the Phone must stop a start (a lock, a calculation check), it calls `sgtor_start_cancel()` itself;
there is no callback any more.

## 5. The lend contract (withdrawn)

**Withdrawn 2026-12-12 (#108)**: the block took 0.0 to 0.3 MB off the peak (#105). Nothing in this section applies to archive
0.108.0 or later; the text is the contract as it was up to 0.107.1.

- Tor takes the block in `simplego_tor_start()` and places only buffers in it that are dropped before
  Tor is ready: the consensus text and index read from the stored directory, the bodies of directory
  downloads, and the microdescriptor text of a download. Everything that lives on is on the normal
  heap; after ready nothing new goes into the block.
- At ready the block is closed and returned with `lend_return` as soon as nothing is left in it
  (desk board, warm: 65 ms after Tor ready).
- A start that ends before ready (error, stop, ceiling) returns it the same way.
- `reclaim` (a lock, a calculation check): Tor's callback returns at once; Tor cancels the start on
  its own task (the load stops at its next check, the client is dropped) and calls `lend_return`
  once the block is empty. Tor is then off (phase OFF). When the block is idle again, call
  `simplego_tor_start()`; it lends it again. Measured: the block was back 2.50 s after the reclaim;
  the start itself was not stopped in that time (#105, FAIL 3), so a quick `simplego_tor_start()`
  may find the old start still running.
- `lend_return` is never called while Tor has a byte in the block. If emptying takes longer than
  3 s, the return is late (counted in `simplego_tor_lend_stats().returns_late`), never early.

## 5a. Cancel a start

`sgtor_start_cancel(timeout_ms)`, from a task with at least 24 KB of stack, stops the load of the
stored directory and Arti's bootstrap, drops the client and frees what the start held; Tor is then
off and `simplego_tor_start()` may be called again. Returns 0, or `SG_STREAM_TIMEOUT` while it is
still stopping. On the desk board (#107) Arti stopped 2.9 s after the request, the call returned
after 3.2 s and the heap was back after 4.4 s. A device that needs memory at once must wait for the
return, not assume it.

## 6. Memory

Measured on the desk board (#105). Phone 19d's own figures: 8.65 MB PSRAM free during the start
without Tor's code, plus the 9.44 MB block.

**Withdrawn 2026-12-12 (#108)**: the rows naming the block are history. Current figures are in sections 10 and 11 (no block).

| | Warm start | Cold start |
| --- | --- | --- |
| Normal heap peak, block lent | 11.8 to 12.0 MB (board) | 18.7 MB on the host; not run on the board |
| Normal heap peak, no block | 12.05 MB (board) | 17.0 to 18.0 MB (#103 board) |
| Most bytes in the block | 3.6 MB (the stored consensus text) | 2.6 MB (download buffers, host) |
| Block back after Tor ready | 65 ms (empty at ready) | about 30 ms (host) |
| Normal heap at rest after ready | about 7.8 MB | about 8.3 MB (after the first save) |
| Tor's image share (code and data, PSRAM with XIP) | about 4.3 MB | |

The block helps the start little: only start buffers may go there, and Tor's heap peaks with
long-lived data. With the block kept reserved, the desk board's warm start ran out of PSRAM after
ready (#105, FAIL 2). The Phone's start needs more PSRAM than the block gives; see the results.

## 7. New circuits

`sgtor_new_circuits()` (simplego_tor_start.h), from any task, is the "New identity" of Tor Browser:
no current circuit, general or onion service, is given out again; onion service connections and
cached descriptors are forgotten; every open stream ends with `SG_STREAM_CLOSED`, so the core
reconnects its relay on a new circuit and keeps outgoing messages in its outbox until then (core
unchanged). The Guards stay. The PUBLIC phase goes READY, RECONNECTING, READY, never back to the
start phases, and this RECONNECTING does not count in `reconnects`. Returns 0, or -1 if Tor is not
running (then leave the button inactive).

## 8. Failure modes

| Situation | What Tor does | Status (PUBLIC) |
| --- | --- | --- |
| No card or unreadable card | directory in memory only: a cold start from the network every time (about 30 s more to ready), no save; never waits for a card | phases of a cold start |
| Start ceiling crossed | stops the start and frees what it held | BLOCKED, MEMORY (6) |
| `sgtor_start_cancel()` | cancels the start, stays off | OFF until `simplego_tor_start()` |
| ~~Reclaim during the start~~ (withdrawn, #108) | ~~returns the lent block when empty~~; use `sgtor_start_cancel()` | |
| No Guard state | does not start | BLOCKED, FAILED |
| No address / no link | waits for the network | NET_LINK, NET_DHCP, LINK_LOST |
| Clock not established | no stream opens | CLOCK, or BLOCKED CLOCK_UNTRUSTED |
| Directory expired | no stream opens | BLOCKED, DIR_EXPIRED |
| Tor network unreachable | retries | BLOCKED, GUARD_UNREACHABLE or NO_NETWORK |

## 9. Status interface

`simplego_tor_status.h` v1 is unchanged (the Phone's verbatim copy at `4c8c3c3` keeps working;
`SG_TOR_BLOCKED_MEMORY` = 6 was appended in #103). v2 (`simplego_tor_status_public_v2`) is v1 plus
`eta_s` (seconds to READY, `SG_TOR_ETA_UNKNOWN` without an estimate) and `eta_basis` (warm or cold
measurements). `simplego_tor_status_unlocked_v2` is UNLOCKED v1 plus `vanguards_mode` (0 off, 1
lite, 2 full) and `guards_primary` (the primary Guards Arti keeps, from its guard parameters; with
`guards_usable` the page shows "2 of 3" honestly), both read from the running client; 0xFF until it
exists. The estimate comes from measured phase times of desk board starts (the medians are in
`sg_tor_status.c`); on the Phone, Wi-Fi association and the relay's distance will make it differ.

## 10. After #106

- **Memory.** Arti no longer loads the stored consensus twice. Tor's heap at ready is about 8.0 MB
  (warm), and the warm start peak is 11.8 MB. The Phone's 8.35 MB during the start and 6.2 MB at rest
  (19f) are still short: about 3.4 MB and 2.2 MB warm. The cold start is far over (17 to 18 MB).
- **XIP.** `CONFIG_SPIRAM_XIP_FROM_PSRAM=n` frees the image's copy in PSRAM (5.6 MB on the desk
  board) at the cost of code running from flash. It is one switch for the whole image; the Phone
  decides. With it the warm start would fit the Phone's 19f budget (estimate); the cold start would not
  (3.0 MB short).
- **Start ceiling.** With a ceiling set, a start that cannot fit stops with BLOCKED (MEMORY) before
  Tor's runtime threads are made. Before #106 it could abort there (t106fw). Tor's thread stacks (about 1.2 MB of PSRAM)
  are not part of the heap that the ceiling counts; plan for them.
- **Reclaim.** The cancel now stops Arti's bootstrap at once (host: within 4 to 48 ms), so the block
  is returned without waiting for the start. (The block part is withdrawn, #108; the board's cancel
  times are in section 5a.)
- **New circuits.** Measured on the board: RECONNECTING after 0.36 s, READY again after 11.4 s,
  `reconnects` unchanged.

## 11. After #107

- **Cancel time.** (The reclaim and block part is withdrawn, #108.) On the desk board a cancel stops
  Arti 2.9 s after the request and returns after 3.2 s; the heap is back after 4.4 s. A reclaim must not assume Tor is stopped within 3 s; the block
  itself still comes back only when empty. Do not call `simplego_tor_start()` before `lend_return`
  and about 2 s more.
- **BLOCKED and memory.** Before #107, BLOCKED left the boot-time load threads running; they could
  allocate after the release and abort the device. From archive 0.107.0 BLOCKED and the cancel stop
  and wait for them first (not yet run on a board).

- **Measured after the fix (desk board).** A warm start under an 8.35 MB budget ends in BLOCKED (memory)
  at 4.8 s without an abort, with the memory back. Under 16.8 MB (the XIP-off estimate) a warm start
  fits with about 3.9 MB to spare after Tor's stacks; a cold start is stopped at 43 s, about 1.4 MB
  short. Plan the ceiling about 1.2 MB below the PSRAM Tor may use.

## 12. After #109

- **Cold start fits.** Archive 0.109.0 keeps the directory texts the store holds until the first save
  deflated in RAM. On the desk board with XIP off, a cold start (no stored directory, Guard state
  kept) under a 15.5 MB start ceiling reaches READY with a Tor heap peak of 11.1 to 11.6 MB (before:
  BLOCKED at 16.8 MB; 17.0 MB peak when allowed to finish). The heap at rest before the first save falls
  from about 17.6 to about 10.3 MB, and the first save peaks at 11.5 MB (#106: 18.0 MB). No API change: the exports are those of 0.108.0.
- **Static data.** Tor's `.data` and `.bss` (about 20 KB) are in internal RAM; with XIP off its code and
  read-only data are in flash. Tor adds no static PSRAM, so the ceiling stays 15.5 MB. With XIP on its
  code and read-only data (4.3 MB) would be in PSRAM.
- **One more thread.** During the start a worker (`dirpack`) deflates the texts: 96 KiB of PSRAM stack
  while it runs, not Tor heap. Count it with Tor's thread stacks.
- **Contiguous blocks.** The start makes single allocations of about 1.1 to 1.2 MB (the microdescriptor
  index, the parsed router list). On the desk board an XIP-off run aborted when free PSRAM was 2.3 MB but
  the largest block only 1.28 MB (t109c1). Keep PSRAM headroom beyond the ceiling, and expect
  fragmentation to matter more than the total.
- **Still open: a warm start with a stale stored directory** fetched a new consensus during the start
  and peaked at 16.35 MB (t109i), above 15.5 MB, while the new directory replaced the old one.

## 13. After #112

- **Fragmented PSRAM ends in BLOCKED, not an abort.** Archive 0.112.0 tries a request of 1 MiB or more
  only if the largest free PSRAM block holds it; otherwise the start stops with BLOCKED reason 6 (memory)
  and `simplego_tor_start` again is the retry. On the desk board with the Phone's fragmentation (16.5 MB
  free, no block above 2 MB) a warm start ends BLOCKED at 4.6 s; with the memory back, the retry in the
  same boot reaches READY.
- **What must be one block.** The consensus text, about 3.63 MB, read from the store, decoded from a
  download (first reservation 4 MiB) or built from a diff; the router list, about 1.2 MB. Keep a free
  block of about 4.2 MB for Tor's start and its hourly refresh, or expect BLOCKED (memory). The block of
  1.97 MB and the second 3.6 MB block that aborted in the first integration are gone (router list growth
  fallible, `realloc` in place).
- **Console.** A failed write to stdout or stderr (the USB console without a host) is dropped; no Tor
  thread panics on it.
- **Threads.** Tor's threads are named `tor-*`. `SIMPLEGO_TOR_TASK_PRIORITY` (default 3) and
  `SIMPLEGO_TOR_TASK_CORE` (default -1, no affinity) set their priority and core; long directory loops yield
  at least every 200 ms (measured longest: 733 ms of CPU on the desk board).
- **The task that ends the core at a lock must run above Tor's threads too** (above `SIMPLEGO_TOR_TASK_PRIORITY`,
  default 3), like the task that connects (36.2). On the Phone it had a lower priority and did not run for up to
  13 s while Tor unpacked a consensus (#182, seen with 0.175.0).
- **Guard state.** `simplego_tor_start_cold` twice in one boot (start, stop, start) works; a state that
  was there before the boot is still not replaced.
- **Integration.** One more C file in the component (`sg_tor_threads.c`, built by its CMake list). A
  device with its own platform layer must also provide `lab_realloc` and `lab_largest_free`.

## 14. The arena (#113)

> #114 (archive 0.114.0): the region's size, layout, save rule and ceiling below are #113's; section
> 15 has the fixed layout, 7 MiB, the save rule and the total budget that replace them.

The Phone reserves one contiguous PSRAM region for Tor at boot, before its heap fragments, and hands
it over once. From then on every Tor allocation of 1 MiB or more (Kconfig
`SIMPLEGO_TOR_ARENA_THRESHOLD_KB`, default 1024) is made in the region and nowhere else; smaller ones
stay in the normal PSRAM heap. Without the call Tor allocates as archive 0.112.0.

```c
/* at boot, before anything fragments PSRAM, before simplego_tor_start() */
#include "simplego_tor_start.h"
static void *tor_region;
tor_region = heap_caps_aligned_alloc(16, SIMPLEGO_TOR_ARENA_MIN_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
ESP_ERROR_CHECK(simplego_tor_set_arena(tor_region, SIMPLEGO_TOR_ARENA_MIN_BYTES));
sgtor_set_start_ceiling(11534336);   /* Tor's normal heap only, see below */
```

- **Size:** `SIMPLEGO_TOR_ARENA_MIN_BYTES` = **12,582,912 B (12 MiB)**. It is not the sum
  of what is used at once (at most 6,071,696 B measured) but the span the region's heap needs: the
  router list (about 1.2 MB) lives in the region from the start on and sits right after the first large
  block, so a later block larger than the hole in front of it (a downloaded consensus: 4 MiB first,
  a diff result: up to 3.83 MB) has to fit above it. The 8 MiB first tried was refused for exactly that
  (section 9 of the results). Details and margin: [#113 results](engineering/113-tor-arena-results.md).
- **Ceiling:** with a region the start ceiling (`sgtor_set_start_ceiling`,
  `SIMPLEGO_TOR_START_CEILING_KB`) counts **only Tor's normal heap** (outside the region); the region
  is bounded by its own size. Set **11,264 KiB** with the region above.
- **Refused:** a block that does not fit the region ends the start with BLOCKED, reason MEMORY
  (6), never an abort and never the normal heap; `simplego_tor_start()` again is the retry.
- **Lifetime:** the region is empty at every start (Tor lays its heap out again then). After
  `simplego_tor_stop()` or `sgtor_start_cancel()` has returned 0 nothing of Tor points into it
  (measured: 0 bytes, 0 blocks after a stop and after a cancel that ran while 1.2 MB were in it). The
  Phone may zero it after a stop, but must not use it for anything else: it is Tor's until the restart.
- **At rest after READY:** one block of the region is in use (the router list, 1,214,040 to
  1,214,280 B); the rest is free for the hourly refresh.
- **Figures:** `simplego_tor_arena_stats()` (len, used, peak since the start, largest free block,
  refusals, blocks, last refused size, largest request).
- **Normal heap outside the region** (desk board, Phone-like heap: 16.5 MB free in blocks of at most
  1.0 MB): Tor's normal heap peaked at 8.88 MB (warm start) and 10.17 MB (cold start); at rest
  7.3 MB (warm) and 9.4 MB (cold, before the first save).
- **The first save after a cold start needs 5 MiB of free PSRAM** (the save thread waits below that).
  On the Phone-like heap the cold start left 4.97 MB free outside the region, so the directory was not
  saved and the next start would be cold again: keep at least 5.3 MB of PSRAM free outside the
  region after a cold start, or see the follow-up in the results.
- **Integration:** one more C file in the component (`sg_tor_arena.c`, in its CMake list, always built,
  also with `SIMPLEGO_TOR_PLATFORM=n`), the Kconfig option above, and the archive imports
  `sgtor_arena_*` from it.

## 15. The arena's fixed layout, 7 MiB, and the total budget (#114)

Archive 0.114.0 replaces section 14's sizes (section 14 stays as the record of #113). The region is
no longer one heap: it has a **fixed layout**, so it is the plain sum of what Tor holds in it at once.
Details: [#114 results](engineering/114-arena-layout-results.md).

```c
/* at boot, before anything fragments PSRAM, before simplego_tor_start() */
tor_region = heap_caps_aligned_alloc(16, SIMPLEGO_TOR_ARENA_MIN_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
ESP_ERROR_CHECK(simplego_tor_set_arena(tor_region, SIMPLEGO_TOR_ARENA_MIN_BYTES));   /* 7 MiB */
sgtor_set_start_ceiling(11927552);   /* 11,648 KiB: Tor's normal heap only */
```

- **Layout:** one **text place** (the region minus the two list places: 4,456,448 B at 7 MiB) for
  requests of 2 MiB or more (the one large text of the directory at a time: a download's decoded
  body, the stored consensus text read at the start, a diff's result), and **two list places** of
  `SIMPLEGO_TOR_ARENA_LIST_BYTES` = 1,441,792 B each for requests from the threshold (1 MiB) to
  2 MiB (the router lists: the old and the new one during a refresh). Each place holds one block; a
  block grows and shrinks in place (no copy). A request that does not fit its place, or finds it
  taken, is refused: BLOCKED, reason MEMORY (6), never an abort, never the normal heap.
- **Size:** `SIMPLEGO_TOR_ARENA_MIN_BYTES` = **7,340,032 B (7 MiB)** = text place 4 MiB (largest text
  block measured 3,670,016 B) + list places 2 x 1,441,792 B (largest list 1,216,920 B) + 262,144 B
  margin (given to the text place). A larger region only enlarges the text place.
- **Downloads without a first guess:** the 4 MiB first reservation is gone with a region; a body of
  unknown decoded size (Tor's LZMA streams declare none) grows by 25 % up to 256 KiB, then opens at
  2 MiB in the text place and grows there in 64 KiB steps; a declared size is reserved exactly. A diff
  result is reserved at its base's size plus 64 KiB and grows in steps. Without a region: as 0.113.0.
- **Small blocks leave:** a region block that shrinks below the threshold (a small diff's decoded
  text) moves to the normal heap if that has room, so it never holds a place.
- **Save rule:** the directory is saved when PSRAM outside the region has **2 MiB free and a free
  block of 768 KiB** (was: 5 MiB free). Measured need of a save: 1,561,852 to 1,595,103 B above Tor's
  heap; its two largest blocks are 64 B per stored microdescriptor each (0.73 MB now). After a cold
  start on the Phone-like heap the save ran 18 s after READY and the next start was warm.
- **Total budget** (Phone-like heap outside the region: 16,712,012 B free, largest block 983,040 B):

| Case | Region | Tor's normal heap, peak | Archive C heap, peak | Tor's thread stacks | Total to keep for Tor |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cold start, with its first save | 7,340,032 | 10,858,616 | 96,528 | 1,130,496 | **19,425,672** |
| Warm start | 7,340,032 | 9,239,657 | 248 | 1,130,496 | **17,710,433** |
| Start from an older directory (2 h) | 7,340,032 | 9,233,930 | 248 | 1,130,496 | **17,704,706** |
| Refresh (a diff while READY, with its save) | 7,340,032 | 10,079,714 | 96,112 | 950,272 | **18,466,130** |
| At rest after READY | 7,340,032 | 7,636,326 | 0 | 917,504 | **15,893,862** |

  The region is reserved for good; outside it the Phone must leave Tor **12,085,640 B** at a cold
  start (normal heap + C heap + stacks), 10,370,401 B at a warm start, 11,126,098 B for a refresh,
  8,553,830 B at rest. Stacks are the threads' configured sizes, not measured use: at a start all of
  Tor's threads counted at once (4 x 200 KiB runtime, 48 KiB main, 48 KiB snapshot, the start's load
  threads 2 x 48 KiB and 64 KiB, the decoder 32 KiB, 16 KiB hashing: 1,104 KiB), for a refresh the
  runtime, main, snapshot and decoder (928 KiB), at rest the runtime, main and snapshot (896 KiB).
- **Start ceiling: 11,648 KiB (11,927,552 B)**, Tor's normal heap only: the highest start peak
  measured (10,810,046 B, cold) plus 10 %, rounded to 64 KiB. The ceiling ends at READY; the first
  save after a cold start then takes the normal heap to 10,858,616 B.
- **API change against 0.113.0 (not merged):** `SIMPLEGO_TOR_ARENA_MIN_BYTES` 12 MiB -> 7 MiB; new
  `SIMPLEGO_TOR_ARENA_LIST_BYTES`; `simplego_tor_arena_stats_t` gained `text_len`, `list_len`,
  `text_peak`, `list_peak`, `busy_refused` (appended; `largest_free` is now the largest free place);
  the smallest accepted region is two list places plus 2 MiB (4,980,736 B). The archive imports one
  more function, `sgtor_arena_text_min`, from `sg_tor_arena.c`, which no longer uses `multi_heap`.

### 15.1 Archive 0.114.1: the save cannot abort (#114 follow-up)

0.114.1 replaces 0.114.0 (same API, same sizes, same rule). The save's one large block, the
snapshot vector (64 B per stored microdescriptor, 0.73 MB now), is asked for **fallibly**, and the
snapshot is sorted **in place** (the stable sort's scratch copy of the same size is gone; the keys are
unique, so the order is the same). If the block cannot be had, the save is **deferred** to the snapshot
thread's next check (every 60 s, or right after a directory update) and Tor keeps running; the 2 MiB /
768 KiB rule stays as the first filter. Nothing changes for the Phone's code. Details and board proof:
[#114 results, addendum](engineering/114-arena-layout-results.md#addendum-114-follow-up-the-save-cannot-abort-archive-01141).

| | |
| --- | --- |
| Archive 0.114.1 | 63,755,454 B, SHA-256 `6c80b9286f79e60dd60e52791b4548b609cc3cb2cddc5aad07d026bec2e0745d`; Phone link check **PASS** (build only) |

## 16. Tor's runtime at the Tor priority, the progress-based timeout (#115)

Archive 0.115.0 replaces 0.114.1 (same API, same region, same sizes, same save rule, same thread
stacks). Details: [#115 results](engineering/115-load-download-results.md).

- **Why a busy screen stopped the cold start:** Tor's runtime workers (TLS, cells, circuits, the
  directory downloads) set themselves to the **idle priority** at thread start, so
  `SIMPLEGO_TOR_TASK_PRIORITY` never reached them (that is why 19u failed at priority 2 and at 5 alike).
  Under a display-like load on the desk board they got 8 % of the CPU, the TCP window stayed nearly closed
  and the consensus came at 3.5 KiB/s: each try was cut at 60 s, BLOCKED 2. The decoder was not the cause
  (it waited for input half the time; the reader never waits on it).
- **Now** the runtime's workers and the consensus decoder run at their own Kconfig priorities, both
  capped at `SIMPLEGO_TOR_TASK_PRIORITY`:

| Kconfig | Default | What runs there |
| --- | --- | --- |
| `SIMPLEGO_TOR_RUNTIME_PRIORITY` (new) | 3 | the runtime's workers and their blocking threads; 0 = idle (as before) |
| `SIMPLEGO_TOR_DECODE_PRIORITY` (new) | 3 | the LZMA decoder of a consensus while it arrives; 0 = idle (as before) |

  With the Phone's `SIMPLEGO_TOR_TASK_PRIORITY=3` both run at 3, beside LVGL's draw units (3) and below
  LVGL (4). Under the desk's load (heavier than the start screen) the same cold start then reached READY;
  consensus 19.2 KiB/s instead of 3.5. The long directory work (stored directory, parse ahead, the save)
  stays at 1 or idle; long loops yield every 200 ms, no watchdog event was seen. Nothing to change in the
  Phone's code; the two new options appear in menuconfig with their defaults.
- **Progress-based body timeout:** a directory body is no longer cut after a fixed 60 s (stock Arti's
  timer in `tor-dirclient`). It is cut when **less than 16 KiB arrive in a 20 s window** (a stall times out
  after 20 to 40 s) and after **300 s in all**. Request headers are byte-identical; only the client's read
  loop changed.
- **Thread stacks: unchanged.** A reduction from FreeRTOS's high-water marks failed on the desk board
  (`tor-dirpre` hit the stack guard at 16 KiB); the marks count touched bytes, not depth. The measure
  showed threads that section 15 did not count: the store's deflate (`dirpack`, 96 KiB, at a cold start
  and at each save) and two 12 KiB threads. **All of Tor's thread stacks: 1,253,376 B** (section 15 counted
  1,130,496 B).
- **Total budget** against the Phone's 18,830,000 B free after its own use:

| Case | Region | Normal heap, peak | C heap, peak | Thread stacks | Total | Spare (+) / gap (-) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold start, with its first save | 7,340,032 | 10,887,052 | 96,528 | 1,253,376 | **19,576,988** | **-746,988** |
| Cold start, to READY | 7,340,032 | 10,810,046 | 96,528 | 1,253,376 | **19,499,982** | **-669,982** |
| Warm start | 7,340,032 | 9,239,657 | 368 | 1,253,376 | **17,833,433** | **+996,567** |
| Refresh (a diff while READY, with its save) | 7,340,032 | 10,079,714 | 96,112 | 1,073,152 | **18,589,010** | **+240,990** |
| At rest after READY | 7,340,032 | 7,636,326 | 368 | 942,080 | **15,918,806** | **+2,911,194** |

  A cold start does not fit yet: about 0.75 MB short with its first save. On a busy screen the save runs
  minutes after READY (it is background work at the idle priority); until then Tor's normal heap stays
  near its start peak.
- **Start ceiling:** unchanged, 11,648 KiB (11,927,552 B); the highest start peak to READY measured in
  #115 was 10,445,564 B.

| | |
| --- | --- |
| Archive 0.115.0 | 63,782,034 B, SHA-256 `b6fc3d1cfc463f89894677050e7a471dbb6442fcecef45f45e84ecf98de23eba`; Phone link check **PASS** (build only) |

## 17. The compact directory, step 1 (#117)

Archive 0.117.0 replaces 0.115.0: same API, same Kconfig, same region (7 MiB, fixed layout of section 15),
same start ceiling, same thread stacks, same save rule. Details:
[#117 results](engineering/117-compact-netdir-results.md).

- **What changed:** inside Tor's directory (tor-netdir) every relay is now one compact row (80 B for the
  consensus entry, 76 B for its microdescriptor) instead of the parsed documents; the parsed router list
  and the parsed microdescriptors are dropped right after conversion. Same answers for every question the
  path code asks (a permanent host test compares it with stock Arti on a real directory: 0 differences in
  2.2 million checks, every weighted pick the same).
- **Directory in memory:** 2.15 MB instead of 5.19 MB (host, board pointer size), in 525 heap blocks
  instead of 19,887. A batch of new microdescriptors no longer copies the whole directory while circuits
  hold it (740 B instead of 0.8 MB).
- **Measured on the desk board** (Phone-like heap, 7 MiB region, priority 3, the display load of #115 in
  the cold start and the refresh):

| Case | Tor's heap outside the region, peak (#115) | Total with region, C heap, stacks | Spare against 18,830,000 B (#115) |
| --- | ---: | ---: | ---: |
| Cold start, with its first save | 9,512,326 (10,887,052) | 18,202,134 | **+627,866** (-746,988) |
| Cold start, to READY | 8,796,466 (10,810,046) | 17,486,274 | +1,343,726 (-669,982) |
| Warm start | 8,120,295 (9,239,657) | 16,714,099 | +2,115,901 (+996,567) |
| Refresh (a diff while READY, with its save) | 8,402,219 (10,079,714) | 16,911,523 | +1,918,477 (+240,990) |
| At rest after READY | 6,095,617 (7,636,326) | 14,378,125 | +4,451,875 (+2,911,194) |

  **Every case fits now**, the cold start with its save by 0.63 MB. One run per case on the desk board;
  not yet the Phone's 100 of 100. The start ceiling of section 15 (11,648 KiB for Tor's heap outside the
  region) keeps 2.4 MB of headroom over the highest peak measured here (9,512,326 B).
- **Still open for the Phone's targets:** Tor's PSRAM is not yet in one region of at most 8 MB (it uses
  14.2 to 15.7 MB at its peaks with the region reserved whole); the next steps of the compact directory
  (#116) address that. Internal RAM went down to 91,928 B in the desk's cold start under its display load.

- **Not changed by this step:** the region still holds the consensus text (3.6 MB) and, while it is parsed,
  the router list (1.2 MB) at a cold start; the region is reserved whole. Section 15's region and ceiling
  stay as they are.

| | |
| --- | --- |
| Archive 0.117.0 | 63,866,664 B, SHA-256 `e1000a3c67ad73592769b8c68846f1ff082e59420cb8ff7b5f78f923af6a12bf`; Phone link check **PASS** (build only) |

## 18. The compact store on the SD card (#118)

Archive 0.118.0 replaces 0.117.0: same API, same region (7 MiB, fixed layout of section 15), same start ceiling,
same thread stacks, same save rule. Details: [#118 results](engineering/118-compact-store-results.md).

- **What changed:** after each directory save Tor also writes `compact0.bin` / `compact1.bin` next to
  `slot0.bin` / `slot1.bin` in its folder on the card (about 1.1 to 1.4 MB each; at most two). It holds the
  microdescriptors in their compact form, bound to the slot it belongs to, with a SHA-256 per 64 KiB block. A warm
  start takes them from there instead of parsing about 10,000 texts; the texts stay stored and fill whatever the
  file does not cover. A missing, torn or damaged file only means the texts are used, as before. The consensus is
  still loaded and fully checked from its stored text at every start.
- **Card space:** plan about 3 MB more on the card for Tor's folder (two compact files).
- **Do not edit or copy these files by hand.** A file from another card or another save is refused (it names its
  slot, generation and index digest). Formatting the card removes them with the slots (a cold start).
- **Measured on the desk board** (Phone-like heap, 7 MiB region, priority 3):

| Case | Tor's heap outside the region, peak (#117) | Total with region, C heap, stacks | Spare against 18,830,000 B (#117) |
| --- | ---: | ---: | ---: |
| Warm start (from the compact file) | 5,403,613 (8,120,295) | 14,003,517 | **+4,826,483** (+2,115,901) |
| Cold start, with its first save | 8,624,826 (9,512,326) | 17,320,798 | **+1,509,202** (+627,866) |
| Refresh (a diff while READY, with its save) | 7,746,298 (8,402,219) | 16,261,842 | **+2,568,158** (+1,918,477) |
| At rest after READY | 4,720,307 (6,095,617) | 13,008,915 | **+5,821,085** (+4,451,875) |

  The warm start reached READY 18.0 s after boot (#117: 23.3 s). The cold starts on the desk were slower than
  #117's (334 and 449 s after `torgo`, against 262 s); the cause is not established. A second cold start differed
  by about 1 MB in its peak, so read the cold figures with that spread.
- **Internal RAM:** the desk's low point in a cold start under load was received network frames waiting for Tor
  in internal RAM. The Phone's esp_hosted path already copies received frames into PSRAM (#083), which is what
  the desk now does too: its lowest free internal RAM rose from 91,928 B to 198,900 B. Check on the Phone that
  esp_hosted's RX copies stay in PSRAM.
- **New Kconfig option `SIMPLEGO_TOR_STATUS_STACK_PSRAM`** (default off): puts the status task's 6 KiB stack in
  PSRAM (6 KiB less internal RAM). Only turn it on if your phase callback
  (`simplego_tor_status_set_callback`) never writes flash or NVS.
- **Still open for the Phone's targets:** Tor's PSRAM is not yet in one region of at most 8 MB (11.5 MB in use
  at a warm start, 14.8 MB in a cold start with its save, counting the region's peak).

| | |
| --- | --- |
| Archive 0.118.0 | 64,033,762 B, SHA-256 `2a375a203313c07fbe1acede5635320a901e441ba1775da040abbd8b9a047480`; Phone link check **PASS** (build only) |

## 19. The compact file and its key (#119)

Archive 0.119.0 replaces 0.118.0: same API, same region (7 MiB, fixed layout of section 15), same start ceiling,
same thread stacks, same save rule, same card layout (`compact0.bin` / `compact1.bin` next to the slots).
Details: [#119 results](engineering/119-compact-mac-results.md).

- **Why:** the compact file of #118 was protected by SHA-256 digests only. Anyone who can write the card could
  replace a row (for example a relay's ntor key or its family) and recompute the digests; stock Arti instead
  re-hashes every stored microdescriptor against the digest in the signed consensus. The compact file now carries
  a **keyed MAC** (HMAC-SHA256) under a key that never leaves the device.
- **The key:** 32 bytes from the hardware RNG (`esp_fill_random`), made by Tor at the first compact save of a
  device and stored **only in Tor's durable state** (the `tor_state` NVS partition in internal flash, next to the
  Guards), committed before the first file is signed with it. It is never written to the card, never printed in a
  row or log (the `guards_loaded` row says only whether a key is present). Nothing to configure.
- **What the MAC covers:** the whole header (magic, slot, slot generation, the slot's index digest, payload length,
  the SHA-256 of every 64 KiB block and of the whole payload, the CRC), so every byte of every block. It is checked
  before the first row is used; a file that fails (`compact: mac`), was made under another key, belongs to #118's
  unkeyed format (`compact: old format`) or is read while the state has no key (`compact: no key`) is ignored: the
  warm start takes the stored texts, which are checked as in stock Arti (each against the signed consensus), and
  the file is overwritten once per session by a new one.
- **Removing Tor, or resetting its Guard state, removes the key** (it is one entry of that state). Erase the
  `tor_state` partition as you do for a Guard state reset; nothing on the card needs to be deleted for safety: the
  old compact files are refused without the key and rewritten under the new one after the next start.
- **First start after the update:** the card's 0.118.0 files are refused (`compact: old format`), that start
  parses the stored texts (as 0.117.0 did), and Tor writes the keyed file after READY. From the next start on the rows are taken again.
- **Smaller files:** the file now carries only the family lists and exit policies its rows use, each value
  once: about 1.14 MB instead of 1.37 MB for a full directory (about 3 MB of card space for Tor's folder is still
  a safe plan).
- **Measured on the desk board** (r119d, Phone-like heap, 7 MiB region): a warm start with a good file took all
  its rows and reached READY 18.0 s after boot; a start with a file whose row was altered and whose unkeyed
  digests were recomputed refused it (`compact: mac`), parsed all stored texts and reached READY 31.2 s after
  boot.
- **Cold starts on the desk are still slower than 0.117.0's** (same hour: 415 s after `torgo` against 240 s);
  the cause is not established. Read the cold-start times of 0.118.0 and later with that spread.

| | |
| --- | --- |
| Archive 0.119.0 | 64,098,264 B, SHA-256 `9c1e9cc36a6284232fa821222a4dd02e17ac4c03899957d1463cbfd4dd82b32b`; Phone link check **PASS** (build only) |

## 20. The save in the region's idle text place, and the stored consensus streamed (#120)

Archive **0.120.1** replaces 0.119.0: same API, same region (7 MiB, fixed layout of section 15), same start
ceiling, same thread stacks, same card layout. Details: [#120 results](engineering/120-stream-consensus-results.md).
**Do not use 0.120.0**: in it a save or a policy check after a refresh could leave a block in the region's text
place, which then stayed held for a long time (at least 28 minutes on the desk: saves waited, and a refresh needing the
text place would have been refused); 0.120.1 fixes that.

- **The save no longer needs free memory outside the region.** On the Phone the save rule of 0.114.0 to 0.119.0
  (2 MiB free and a 768 KiB block outside the region) was rarely met after use (the heap fragments), so the
  directory was seldom saved and warm starts fetched a whole consensus. With a region, the save now takes its
  working memory (the snapshot, the slot's chunks and index, the deflate state, the compact file export) from the
  region's **text place** while it is idle, and gives it back as one block when the save ends. It waits only while
  a start or a refresh holds that place (checked every 0.5 s) and runs right after. What the save keeps (the
  store's entries, the slot's block table, the durable state's values) stays on the normal heap. Nothing the save
  writes or checks changed. Without a region (`simplego_tor_set_arena` not called) the old rule applies.
- **Rows** (`dir_saved`, `dir_compact_saved`) now carry `place` (the save's peak inside the place, the bytes used,
  blocks, `overflow` blocks that went to the normal heap because the place was full, blocks alive at the end,
  Tor's heap outside at the save's start and its peak) and `waited_text_place`.
- **A warm start no longer holds the stored consensus in RAM.** Tor reads it twice from the card as a stream: the
  first read computes its digests (SHA3-256 of the whole and of the signed part, and the SHA-1 and SHA-256 its
  signatures are checked over); its header and footer are parsed by Arti's own parser and its signatures,
  certificates and lifetime are checked by Arti's own code with those digests; the second read parses the router
  entries in batches of about 64 KiB straight into the compact rows. The text must not change between the two
  reads. The region is not used by a warm start any more (the stored text took its text place, 3.6 MB, and the
  parsed router list a list place, 1.2 MB). A stored consensus that fails any check is refused as before and Tor
  fetches one. Row: `tor_ready.stream_load`.
- **Cost:** the two reads and the batch parse take about 15 s on the desk board, so a warm start reaches READY
  about 32 s after boot instead of 18 to 20 s.
- **Not yet streamed:** a refresh still applies a consensus diff into the region's text place (the base is
  streamed from the card, the result is held whole), and a cold start still downloads the whole consensus into it.
- **Measured on the desk board** (r120b, Phone-like heap with the largest free block outside the region at
  983,040 B, 7 MiB region): the save right after a cold start used at most **1.39 MB inside** the text place and
  raised Tor's heap outside by 0.39 MB (all threads; 1.09 MB before); the warm start from it reached READY 31.8 s
  after boot with the region empty. Tor's actual use (region in use, heap outside at its peak, C heap, all thread
  stacks): **warm start 6.82 MB, at rest 5.84 MB**; a refresh 14.05 MB and a cold start 14.52 MB (the whole text and
  its parse are still in the region there).
- **Region size:** kept at 7 MiB. The measured blocks would fit 6.25 MiB with the current layout; do not shrink it
  before the refresh and the cold download are streamed too.

| | |
| --- | --- |
| Archive 0.120.0 | 64,338,448 B, SHA-256 `4b060844a7e0c8ad091b2a7fa7f73bfea311ce66f6ddbfbeb2bf594081bf8b08`; Phone link check PASS; **withdrawn** (the text place could stay held after a refresh) |
| Archive 0.120.1 | 64,340,976 B, SHA-256 `f56158b01abcd42071cab633c7f1eeaa5acb36e9bbe58942a25cbb0edc05959f`, pinned; no lab symbol; Phone link check **PASS** (build only); the save fix with the fix of section 4.1 and the streamed warm start |

## 21. The refresh through the card, and the save check decides first (#121)

Archive **0.121.0** replaces 0.120.1: same API, same region (7 MiB, fixed layout of section 15), same start
ceiling, same thread stacks. Details: [#121 results](engineering/121-stream-refresh-results.md).

- **A refresh no longer holds the consensus in RAM.** When a directory cache answers with a consensus diff, Tor
  streams the base from the card, writes the result to a new file in the store's folder (`/sdcard/tor/cnsN.txt`,
  about 3.6 MB) and computes its SHA3-256 while writing (it must be the digest the diff names, as Arti checks it).
  The new consensus is then checked and parsed from that file exactly as a stored one at a warm start (section 20:
  two reads, Arti's own parser and signature checks, router entries in batches of about 64 KiB into the compact
  rows). The directory in use stays in use until the new one has passed every check; a result that fails is
  refused as before (Tor asks another cache) and its file is removed. The next save copies the file into a slot
  (its digest checked again) and the file is removed afterwards; files left by a reset are removed at the next
  boot. **The card needs about 3.7 MB free in the store's folder** beside the two slots.
- **The region is not used by a refresh any more** (it held the diff's result, 3.6 MB, and the parsed router
  list, 1.2 MB). Without a card store (the flash store) the refresh works as in 0.120.1.
- **The save check takes the region's text place only for a save.** The 60 s check decides first, from the
  store's newest usable consensus and the save policy; only an actual save (and the compact check once per
  session) takes the place. Between saves the place stays free, so a refresh never meets a check holding it.
- **Rows:** `update` gains `to_file`, `refresh_stream` (the streamed check's figures or its error) and
  `leftovers`; `dir_saved` gains `checks` ([checks, decided without the place, saves, compact checks]).
- **Cost:** a refresh now takes longer: on the desk board 36.5 s from request to the new directory without load
  and **124 s under the display load** (13.9 s in 0.120.1 with the text in the region): writing the result to the
  card and reading it twice at Tor's priority. The directory in use stays in use meanwhile; the new one only
  arrives later.
- **Measured on the desk board** (r121a, Phone-like heap with the largest free block outside the region at
  983,040 B, 7 MiB region): two refreshes went through the card (one during a start, one under the load), the
  region stayed at **0 B** in both, and both were saved (the save in the text place: at most 1.41 MB used; Tor's
  heap outside +0.13 / +0.21 MB). The warm start from the save after the refresh reached READY 34.0 s after boot
  with the region empty. Tor's actual use (region in use, heap outside at its peak, C heap, all thread stacks):
  **refresh under load 7.89 MB**, warm start 6.67 MB, a save 7.20 MB, at rest 5.46 MB: **under 8 MB in every case
  but the cold start** (14.52 MB, unchanged: the cold download still holds the whole text in the region).
- **Region size:** kept at 7 MiB. Only a cold start still needs the text place at full size; the measurements
  allow 6.25 MiB with the current layout. Do not shrink it before the cold download is streamed too.

| | |
| --- | --- |
| Archive 0.121.0 | 64,766,000 B, SHA-256 `62da452d050fa6e7d00eb9122731a6469d979e1fca02602f7df17770f79a5bf0`, pinned; no lab symbol; Phone link check **PASS** (build only); the refresh through the card and the save check that decides first |

## 22. The cold download through the card, card I/O, the compact check decides first (#122)

Archive **0.122.0** replaces 0.121.0: same API, same region (7 MiB, fixed layout of section 15), same start
ceiling, same thread stacks. Details: [#122 results](engineering/122-stream-cold-results.md).

- **A cold start no longer holds the consensus in RAM.** The downloaded consensus (`x-tor-lzma`, about 0.76 MB on
  the wire, 3.6 MB of text) is decoded while it arrives straight into a new file in the store's folder
  (`/sdcard/tor/cnsdN.txt`), its SHA3-256 computed while writing; then checked and parsed from that file exactly
  as a refresh's result (section 21: two reads, Arti's own parser and signature checks, router entries into the
  compact rows). The decoder keeps 2 x 64 KiB of its window in RAM and reads older bytes back from the file in
  4 KiB blocks, 2 MiB of them cached. A download that fails or is cut leaves no file (removed at once; a reset's
  leftover is removed at the next boot). Request headers and the progress-based timeout are unchanged. **The card
  needs about 3.7 MB more free space** in the store's folder during a cold start (the same as a refresh).
- **The region is not used by a cold start any more** (it held the downloaded text, 3.6 MB, and the parsed router
  list, 1.2 MB). Its only user left is the save (the text place, about 1.4 MB used).
- **The card's format decides Tor's card time.** FatFs moves at most one cluster per card command: on a card
  formatted with 1 KiB clusters writing 3.6 MB takes about 10 s and a 4 KiB read-back about 28 ms under load; with
  16 KiB clusters 2.5 s and 1.1 ms. **Format the Phone's card with clusters of 16 KiB or more** (SDHC cards as the SD
  Association's formatter leaves them have 32 KiB; an operating system's formatter may choose 4 KiB: check, and
  ask for 16 or 32 KiB). Tor's reads and writes are whole 64 KiB
  buffers, one sync per file.
- **The compact check decides first:** the once-per-session check of the compact file runs outside the region's
  text place; the place is taken only to write a missing compact file.
- **Rows:** `update` gains `bodies_to_file` and `card` (per phase: total and card time of writing and of the
  streamed check and parse, the base's read time, the decoder's read-backs); `dir_saved.checks` has a fifth
  counter (compact checks that found nothing); a `dir_compact_checked` row when the check found nothing.
- **Measured on the desk board** (r122a, Phone-like heap, 7 MiB region, card FAT16 with 16 KiB clusters): two
  cold starts through the card (no load: READY 82.9 s after `torgo`; under the display load: 309.6 s), **the region
  at 0 B during both**, both saved; the warm start from the second save READY 33.9 s after boot. Tor's actual use:
  **cold start 9.61 MB (no load) and 9.93 MB (load): still over 8 MB** (was 14.52 MB): the peak is now the
  microdescriptor phase, outside the region; warm start 6.90 MB, at rest under the load 6.19 MB. A refresh under the
  load could not be measured this time (no new consensus at the caches in the window).
- **Region size:** kept at 7 MiB. Only the save uses it now (at most 2.49 MB of its text place); the measurements
  allow about 5.25 MiB with the current layout.

| | |
| --- | --- |
| Archive 0.122.0 | 64,933,268 B, SHA-256 `5754580303635bfcaddc388b15f30b2ba98aa6ec49412179bb8216c458513e81`, pinned; no lab symbol; Phone link check **PASS** (build only); the cold download through the card, card I/O in whole 64 KiB buffers, the compact check that decides first |

## 23. Microdescriptors through the card at a cold start, the idle gate (#123)

Archive **0.123.0** replaces 0.122.0: same API, same region (7 MiB, fixed layout of section 15), same start
ceiling, same thread stacks. Details: [#123 results](engineering/123-stream-microdescs-results.md).

- **A cold start no longer keeps the microdescriptor texts in RAM.** After Arti's own checks (stock's parser; each
  document's SHA-256 must be a digest that was asked for) the store appends each text to a file in the store's
  folder (`/sdcard/tor/mdsN.txt`, 64 KiB writes) and keeps only its place; every read, and the save, checks the
  text's SHA-256 against its digest again. The save copies the texts from the card into the slot; the file is
  removed once no text refers to it (a reset's leftover at the next start). **The card needs about 4.9 MB more
  free space** in the store's folder until the first save after a cold start (in addition to section 22's 3.7 MB
  for the consensus file, which is gone by then).
- **The idle gate:** each core's idle task stamps when it last ran; Tor's yield points sleep their thread a tick
  at a time (at most 5, at most once per thread every 100 ms) while an idle task has not run for 1 s. Thread
  priorities are unchanged. It needs nothing from the device (`sg_tor_threads.c` registers the idle hooks when Tor
  starts). On the desk under the display model it did **not** bring the task watchdog's IDLE0 reports to zero
  (6 in a cold start, #122: 14): while the display's frames are late, they take core 0 when Tor steps back.
  The Phone's watchdog timeout decides how many reports the same load gives there; the desk uses 20 s.
- **Rows:** the `bootstrap` row's `res` gains `mdcard` (texts and bytes to the card, card writes and their time,
  texts read back, card reads and their time, texts refused by their digest, files made, texts kept in RAM after a
  card error) and `gate` (ticks slept, sleeps).
- **Measured on the desk board** (Phone-like heap, 7 MiB region, card FAT16 with 16 KiB clusters): cold starts
  with **the region at 0 B**; Tor's actual use **cold under the display load 7.42 / 7.33 MB (met)**, **without
  load 8.48 MB (not met)**, **the save right after a cold start 9.63 to 10.04 MB (not met)**; warm start 6.96 MB.
  Cold start READY after `torgo`: 86.6 s without load, 304.9 s under the load (#122: 82.9 / 309.6 s). A refresh
  under the load (a diff, through the card) took 119.9 s, 5.1 s of it on the card, and was saved; **Tor's total
  during it 9.47 MB: not met** (the swap of the old and the new directory; #121: 7.89 MB).
- **Region size:** kept at 7 MiB. The save, its only user, now spans at most 1.53 MB of the text place; the
  measurements allow about 4.25 MiB with the current layout.

| | |
| --- | --- |
| Archive 0.123.0 | 64,955,316 B, SHA-256 `a0f5574975711e39b64dcf3abe30a75cf79fd0b1ea650f4f61e701a4b49b47a8`, pinned; no lab symbol; Phone link check **PASS** (build only); microdescriptor texts through the card, the idle gate at the archive's yield points |

## 24. The save after a cold start, the refresh and the cold peak under 8 MB (#124)

Archive **0.124.1** replaces 0.123.0 (0.124.0 was pinned and withdrawn in #124: its save wait could hold a save
for as long as microdescriptors stayed missing). Same API, same region (7 MiB, fixed layout of section 15), same
start ceiling, same thread stacks, the same idle gate (section 23; no gate in the cell reactors). Details:
[#124 results](engineering/124-save-under-8-results.md).

- **The directory's policy table holds each exit policy once.** A directory built from downloaded texts (every
  cold start) kept one table entry and one allocation per parsed microdescriptor (about 14,700 for 185 values,
  about 0.8 MB of Tor's heap), and a refresh after it copied that table while both directories lived. The table
  now finds a policy by its value (stock's equality); every answer is unchanged (side-by-side against stock,
  0 differences).
- **A due save waits for the missing microdescriptors**, at most 300 s from its first check: right after a
  cold start (or a refresh) the save otherwise ran while the last microdescriptor responses were still arriving
  and being parsed beside it. When Arti cannot get the rest (it gives up after its download attempts and tries
  again later), the save goes ahead after the 300 s. Nothing for the device to do.
- **Rows:** `dir_saved` gains `md_wait`: [checks that held the save, the last wait in ms, microdescriptors still
  missing when the save went ahead, saves that went ahead at the limit]. `dir_saved.compact.tables` now shows
  each policy once.
- **Measured on the desk board** (Phone-like heap, 7 MiB region, card FAT16 with 16 KiB clusters; Tor's total =
  region in use + heap outside at its peak + C heap + stacks): cold start without load **7.17 MB (met**, #123:
  8.48 MB), the save right after it **7.37 MB (met)**; cold start under the display load **6.31 MB (met)** with
  slow directory connections, **8.12 MB (not met)** with a fast network (microdescriptor responses arriving
  together), the save right after the latter **8.10 MB (not met)**; a refresh under the load could not be measured in #124 (no newer consensus reached the board in two waits). The region is 0 B during every
  start; the save spans at most 1.53 MB of the text place. #123's save totals counted the place twice (corrected:
  8.36 to 8.82 MB).
- **Region size:** kept at 7 MiB; the measurements allow about 4.25 MiB with the current layout (unchanged).

| | |
| --- | --- |
| Archive 0.124.1 | 64,978,508 B, SHA-256 `cdd62012fd3d1a547d5d8d4be62c982f08c34e911acc45a576d06290bbab7d9f`, pinned; no lab symbol; Phone link check **PASS** (build only) |
| Archive 0.124.0 (withdrawn) | 64,978,164 B, SHA-256 `430291985c4a1b7bdd640e4a92b63e666524d63fa368d0cd499dc083396d7f9b`; do not use (the save wait above, before its fix) |

## 25. Card files and microdescriptor responses (#125, lab only so far)

No new archive: **0.124.1 stays the pinned archive** until the board series of #125 has measured the lab
image r125a. What the lab changes, and what the device must provide once an archive carries it. Details:
[#125 results](engineering/125-md-inflight-results.md).

- **Tor holds at most 2 files open on the card at any time.** Every card file of Tor is opened under one of two
  permits; the slot files and the microdescriptor file are opened per operation and closed again, so nothing
  stays open between phases (an unsaved cold start leaves none open, and a refresh after it can always open its
  files). The most Tor needs at once: **2** (a consensus diff applied from one card file into another; a save
  reading a text file while writing a slot); every other phase needs 1. **Device requirement:** the card mount's
  `max_files` must leave Tor 2 files beside the app's own (the desk mount has 4).
- **Microdescriptor responses wait on the card, not in RAM.** Each response is read into a file in Tor's card
  folder (`mdrN.txt`), decoded there one response at a time with the same decoders and limits, and read back
  (digest checked) when it is applied; Arti's parallel requests are unchanged. At most one response body is in
  RAM beyond the one being parsed (#124 saw seven of about 240 KB at once). Files are removed after use and at
  start.
- **The directory in use gets the microdescriptors that arrive after it became usable.** Arti handed them over
  only when there were none (an inverted condition in stock Arti); the directory in use stayed incomplete until
  the next consensus, and #124's save wait ran to its 300 s limit. Fixed; a save after a cold start now waits for
  completion.
- **Rows:** `res.mdspool` [bodies spooled, wire bytes, text bytes, card writes, permit waits, most bodies decoded
  at once, bodies read back, refused on read]; `res.cardfiles` and `dir_saved.cardfiles` [Tor's card files open
  now, peak, waits, waits that ran out (30 s), refused tries, reservations].

**#127 (lab r127a, not yet measured on the board):**

- **No wait goes past two files.** A wait for a card file that reaches its limit (now 120 s) refuses the file (an
  error the phase handles: a refresh fails and Arti retries it, a save is tried again later) instead of opening a
  third. A miscount in #125 made every refused try give back a permit another file still held; fixed.
- **A save never runs beside a refresh.** A save and a refresh (diff applied into its result file, then that file
  parsed) hold one card phase: a due save is put off while a refresh runs (row `dir_save_waiting`, reason
  `refresh running`), and a refresh waits for a running save. Row `cardphase` [saves, refreshes, saves put off,
  refreshes that waited, longest refresh wait ms, holder now].
- **A microdescriptor text that no longer matches its digest leaves the store.** The save leaves it out (never
  saved), the store drops it, and it counts as missing, so Arti fetches it again as stock does for a document its
  store lacks. One bad text no longer blocks every later save (#126 E). The store's card file is synced on every
  write and checked against its written length first; a file the card did not keep as written is given up (its
  later texts go to a new file). Row `mdfault` [flushes that found the file not as written, texts dropped];
  `dir_saved.md_dropped`, `dir_saved.saved.left_out`.
- **Cancel and stop do no flash or NVS work on the calling thread.** `simplego_tor_stop` /
  `sgtor_start_cancel` set flags, end the streams, wait for Tor's thread and free memory. Every NVS call and every
  `tor_dir` partition read, erase or write runs on the flash owner task `sgtorflash` (`platform/sg_tor_platform.c`
  `run()`), never on the caller.

## 26. Archive 0.127.0: card files, microdescriptor responses and the card faults, measured (#128)

Archive **0.127.0** replaces 0.124.1. It carries everything of section 25 (#125 and #127), built from the lab state of
the desk image r127a. Same region (7 MiB, fixed layout of section 15), same start ceiling. **Device requirement** from
section 25: the card mount's `max_files` must leave Tor 2 files beside the app's own. Details:
[#128 results](engineering/128-board-r127a-results.md).

- **Measured on the desk board with r127a** (the lab image of the same state; Phone-like heap, 7 MiB region, card FAT16
  with 16 KiB clusters; Tor's total as in section 24): cold start without load **7.20 MB (met)**, its save **7.85 MB
  (met)**; cold start under the display load **7.12 / 6.79 MB (met)**, their saves **7.75 MB (met)** and **8.08 MB (not
  met)**; a refresh under the load (a diff, 111 s) **7.68 MB (met)**, its save **7.15 MB (met)**; warm starts **6.68 /
  6.77 MB (met)**, READY 32.9 / 32.0 s after boot.
- **Card:** Tor's open card files peaked at 2 in every case and no wait was refused. Not exercised on the board: a save
  falling due during a refresh, and the recovery from a lost card write (both covered by #127's host tests).

| | |
| --- | --- |
| Archive 0.127.0 | 65,186,582 B, SHA-256 `bb76df66d4a1853bfa228049da9c966ff19524e619cbcdae75ab555946c35863`, pinned; no lab symbol; Phone link check **PASS** (build only) |

## 27. One region for all of Tor (#130)

**Lab only so far** (desk image r130a, no archive yet; 0.127.0 stays pinned and keeps section 26). This section is
for the archive that will carry #130. Details: [#130 results](engineering/130-one-region-results.md).

The region becomes Tor's **whole** memory: its Rust heap of every size, its C heap and the stacks of its threads. The
#114 places are gone. The call is the same; only the size and the rules around it change.

```c
/* at boot, before simplego_tor_start() and before anything of Tor allocates */
#include "simplego_tor_start.h"
static void *tor_region;
tor_region = heap_caps_aligned_alloc(16, SIMPLEGO_TOR_ARENA_MIN_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
ESP_ERROR_CHECK(simplego_tor_set_arena(tor_region, SIMPLEGO_TOR_ARENA_MIN_BYTES));   /* 8,000,000 B */
sgtor_set_start_ceiling(0);   /* the region bounds Tor; no ceiling needed */
```

- **Size:** `SIMPLEGO_TOR_ARENA_MIN_BYTES` = **8,000,000 B** (Kconfig `SIMPLEGO_TOR_REGION_BYTES`, the same value).
  #128's board figures in one heap: about 7.8 to 8.0 MB at the worst case (a save after a cold start under load); the
  margin is small and the board series of r130a decides it.
- **What the Phone no longer reserves outside the region:** Tor's heap outside the region (4.7 to 7.2 MB peak in
  #128), its C heap (about 0.1 MB) and its thread stacks (1,253,376 B). Tor's PSRAM need is the region and nothing
  else: about **7.0 MB less PSRAM at Tor's peak** than with 0.127.0 (7 MiB region plus up to about 7.7 MB outside:
  heap 6.33 MB, C heap 0.1 MB, stacks 1.25 MB),
  and the Phone's own heap can no longer abort a Tor request (comm-045's 114,480 B abort outside the region).
- **Broker and admission values:**
  - Tor's admission needs only `simplego_tor_set_arena()` to have returned `ESP_OK`; no free-PSRAM check for Tor's sake
    (Tor never takes from the Phone's heap). The start ceiling is not needed (0); a ceiling at or above 8 MB has no
    effect.
  - **PSRAM figures keep their meaning (#131):** the region carries Tor's capability alone (`MALLOC_CAP_PID7`), not
    `MALLOC_CAP_SPIRAM`: `heap_caps_get_free_size(MALLOC_CAP_SPIRAM)` and every other figure of the Phone's heaps
    leave the region out, as before #130.
  - **The Phone's own requests need no change (#131):** no request without `MALLOC_CAP_PID7` can land in the region,
    whatever its caps (plain `MALLOC_CAP_SPIRAM`, `8BIT`, `32BIT`, `DEFAULT`, `malloc`) and however full the Phone's
    heaps are. #130's advice to add `MALLOC_CAP_DEFAULT` to the Phone's PSRAM requests is withdrawn.
  - **Never ask for `MALLOC_CAP_PID7`**: it is Tor's.
  - Do not free the region, and do not zero it with `memset`: it holds the heap's own records. To clear Tor's data
    after a stop, call `simplego_tor_region_wipe()` (#131, below).
  - Tor's resource rows (`psram` in `res`) and the save's gate now read the region.
- **BLOCKED, reason MEMORY (6):** a start stops when the region's free part falls below its 256 KiB reserve or a
  request of 1 MiB or more does not fit; never an abort. `simplego_tor_start()` again is the retry; the region serves
  again after the stop. A small request past the reserve is served outside and counted (`escaped`, expected 0).
- **Internal RAM effect expected: none from #130.** Tor's own allocations already asked for PSRAM explicitly and
  never fell under `SPIRAM_MALLOC_ALWAYSINTERNAL`. The internal RAM Tor causes is ESP-IDF's and the drivers': lwIP
  sockets and buffers, esp_hosted and Ethernet DMA buffers, FATFS file objects of Tor's card files (at most 2, about
  4.6 KB each), FreeRTOS task control blocks of Tor's threads (about 0.4 KB each), esp_pthread's small records, the
  `torstat` and `sgtorflash` stacks, and the region's heap record. If the Phone's 67 KB low point at a cold start must
  rise, those are the places (lowering `ALWAYSINTERNAL` moves the FATFS and pthread records to PSRAM).
- **Figures:** `simplego_tor_region_stats()` (new, additive): length, in use, peak since the start and since boot,
  largest free block, blocks and free blocks, refusals, reserve events, escapes, starts and what was in use at the
  last start. `simplego_tor_arena_stats()` stays and reports the one heap in its first fields.
- **Integration:** no new file; `sg_tor_arena.c` grows, the archive imports `sgtor_heap_*` and `sgtor_region_*` from
  it, the platform file's `lab_free` is new. `CONFIG_SIMPLEGO_TOR_ARENA_THRESHOLD_KB` has no effect any more.

### 27.1 The region closed to the device, and the secure wipe (#131)

**Lab only so far** (desk image r131a, no archive). Details: [#131 results](engineering/131-region-closed-results.md).

- **Closed by construction.** The region is registered with Tor's capability alone (`{MALLOC_CAP_PID7, 0, 0}`).
  ESP-IDF serves a request from a heap only if the heap has all of the request's bits (`heap_caps_base.c`), so no
  request of the Phone or the SimpleGo core can be served from the region. Tor's thread stacks still come from it:
  `simplego_tor` links the image with `-Wl,--wrap=heap_caps_malloc`; the wrapper changes exactly one request,
  Tor's stack request (`MALLOC_CAP_PID7 | SPIRAM | 8BIT`, which esp_pthread and FreeRTOS insist on), into
  `MALLOC_CAP_PID7`, and passes every other request unchanged (one compare). Nothing to do for the Phone; if the
  Phone's build itself wraps `heap_caps_malloc` (it does not today), tell us.
- **The Deactivated lock: call `simplego_tor_region_wipe()` instead of zeroing the region.**

  ```c
  /* Deactivated lock: after Tor's stop has returned */
  if (simplego_tor_stop(15000) == 0) {
      simplego_tor_region_wipe_t w;
      esp_err_t rc = simplego_tor_region_wipe(&w);
      /* ESP_OK: every free byte of the region is 0 (checked), the heap is intact.
       * ESP_ERR_INVALID_STATE: something of Tor still runs; nothing wiped: ask simplego_tor_stopped() and
       * call again, for up to 3 s. */
  }
  ```

  - Overwrites every free byte of the region with 0 and keeps the heap's own words (the free list and neighbour
    pointers, 12 B per free block on the P4: `metadata_free`), so the next `simplego_tor_start()` in the same boot
    works as before. Then checks itself: every free data byte read back as 0 (`not_wiped` = 0) and ESP-IDF's
    integrity check of the region's heap (`intact` = 1); otherwise `ESP_FAIL`.
  - Refuses while any thread of Tor is still there (running, or ended and waiting for its stack to be freed):
    `ESP_ERR_INVALID_STATE`, `threads_alive` > 0, nothing written. Needs `CONFIG_FREERTOS_USE_TRACE_FACILITY` for that
    check (without it the wipe trusts that `simplego_tor_stop()` returned 0).
  - Refuses also while a call of the device into Tor (an open, a close, a link change) has not returned. **After
    0.175.0 (#182)** it waits up to 500 ms for such a call first; a thread or the session's work is refused at once.
    A refusal is logged with its reason (`region wipe refused: thread`, `session work` or `call`). All figures of a
    refused wipe are 0, `intact` too: **that is no damaged heap**, nothing was looked at.
  - Does **not** touch what is still allocated: Tor's boot-time statics (`left_blocks`, `left_bytes`; list in the
    #131 results, section 3). Some of them hold data until the next start or the restart (the compact store's key,
    the warm-up target); see there.
  - Takes the region heap's lock while it writes (about 8 MB of PSRAM; the board run measures `took_ms`). Not from
    an ISR.
  - A block of Tor's that ever had to be served outside the region (`escaped`, expected 0) is zeroed when Tor frees
    it, so the wipe needs nothing outside the region; `escaped_live` > 0 means some of it is still allocated.

### 27.2 The region clean: call order, large requests, the estimate (#133)

**Lab only so far** (desk image r133a, no archive). Details: [#133 results](engineering/133-region-clean-results.md).

- **Call `simplego_tor_set_arena()` before `simplego_tor_init()`.** `simplego_tor_init()` does allocate Tor's
  first Rust blocks (the service record, its link and counters, the status text, the logger: 10 blocks, about
  200 B). Made before the region exists they stay in the Phone's heap for the whole boot (#132: `rust_outside` 200 B
  on every boot). The region can be set at any point before `simplego_tor_init()`; nothing else changes.
- **Large requests during saves and refreshes no longer need one large free block.** The save's index is written in
  pieces, the save's list of microdescriptors and the directory's row table are kept in chunks of at most about
  80 KB, the HSDir ring is made at its exact size. Nothing to do for the Phone.
- **Estimate (`eta_s`) revised during a phase.** `simplego_tor_status_public_v2()` keeps its fields; its `eta_s` is
  now revised from the phase's real progress (consensus kilobytes received, microdescriptors fetched against
  needed) and grows when a phase runs past its measured time, so it never stands still. New additive call
  `simplego_tor_status_eta(sg_tor_eta_t *)` (PUBLIC): the same `eta_s`, the basis (`SG_TOR_ETA_PROGRESS` when it
  comes from progress), the phase's progress in per mille and **`uncertain`** (1: past the measured time, or an
  early rate under 20 %): show "about" or no number then.
- **Lab switches, off by default** (not in the archive's default path until a board series has proven them):
  `CONFIG_SIMPLEGO_TOR_REGION_LARGE_BYTES` (a place at the region's start for requests of 256 KiB or more; 0 = none)
  and `CONFIG_SIMPLEGO_TOR_STACKS_133` (smaller stacks for three of Tor's threads). The Phone leaves both off.

### 27.3 The save after a refresh, the estimate under load (#135)

**Lab only so far** (desk image r135a, no archive). Details: [#135 results](engineering/135-save-eta-stack-results.md).

- **A save follows a refresh again.** With one region the save thread's memory filter asked for a free block of
  768 KiB (the single large requests of the save before #133). After a refresh the region is fragmented (#134: largest
  free block 0.39 to 0.64 MB for 26 min), so the save was put off at every check, without a row. Since #133 the save
  makes no request of 256 KiB or more; the filter now asks for 256 KiB with one region (the free figure unchanged,
  without a region nothing changed). A due save that the filter puts off now writes `dir_save_deferred`
  (`reason` "low memory"). Nothing to do for the Phone.
- **`eta_s` at a cold start comes from cold starts under load** (#134: about 345 s on the desk board), no longer
  from #105's quiet cold starts (47 s), and it moves at every reading: a phase that runs late adds half its delay;
  the consensus phase's byte count (which counts the Phone's own traffic too) can only lengthen the estimate. A cold
  start without load is then shown too long (up to 4 times in the consensus phase); `uncertain` is set where the
  estimate is not from the phase's own progress.
- **`CONFIG_SIMPLEGO_TOR_STACKS_133`**: tor-main is 20 KiB (was 16 KiB; #134's mark x 2.62 was 2 % under 16 KiB).
  Still off by default.
- **`foreign` in `mem_tor.region`**: judge it as "0 in every row with `foreign_exact` 1"; rows with `foreign_exact`
  0 (Tor was allocating in all 64 tries) are counted, not judged. No foreign allocation can reach the region by
  construction (section 27.1: the region's heap has only Tor's capability).

## 28. Archive 0.142.0: one region for all of Tor, for measurement on the Phone (#144)

Archive **0.142.0** replaces 0.127.0. It is built from the lab state r142b (lab commit 5569934) without lab features:
zones off, caller tags off, lab rows off. Released **for measurement on the Phone** although the desk board's archive
gate is not fully met (open points below). Details: [#143 board series](engineering/143-board-r142b-results.md) and
sections 27.x above.

| | |
| --- | --- |
| Archive 0.142.0 | 65,324,002 B, SHA-256 `618c96c2a1123980687806e4bd7276440ebe88d2c308949d422ed348a59f3820`, pinned in `prebuilt/archive.cmake`; no lab symbol (no `sgtor_lab_*`, no lab service rows, no tag or zone rows); Phone link check **PASS** (build only) |

**What the Phone does**

- **One region of 8,000,000 B for all of Tor**: Rust heap, C heap, thread stacks, sync objects (mutexes, condvars) and
  the SD bounce buffer (DMA). Allocate it in PSRAM (16-byte aligned) and call `simplego_tor_set_arena()` **before**
  `simplego_tor_init()` (and before anything of Tor allocates). `SIMPLEGO_TOR_ARENA_MIN_BYTES` = 8,000,000.
- **After a stop call `simplego_tor_region_wipe()`** to clear Tor's data. Do not zero the region with `memset`: it
  holds the heap's own records. Never free the region.
- **Link wraps** (added by the component's `CMakeLists.txt`, do not remove): `heap_caps_malloc`, `heap_caps_free`,
  `pthread_mutex_init/destroy`, `pthread_cond_init/destroy`, and the pthread TLS calls (`pthread_key_create/delete`,
  `pthread_getspecific/setspecific`). **ESP-IDF heap tracing cannot be combined with these wraps**; leave it off.
- **On-card formats:** new files are written as **SGTDIR05** (microdescriptor blocks) and **SGTCMP20** (compact
  store), 32 KiB blocks. Files in the older formats are still read.
- **`SIMPLEGO_TOR_STACKS_133`** stays at its default, **off**. Leave it off.
- **New call `simplego_tor_status_eta(sg_tor_eta_t *)`**: estimated seconds to READY revised from the phase's progress,
  its basis (`SG_TOR_ETA_PROGRESS`), progress in per mille and `uncertain` (show "about" or no number then).
  `simplego_tor_status_public_v2()` is unchanged.

**Known open points** (the archive gate of the desk board is not fully met; measure these on the Phone):

1. **Refused requests after a refresh under load.** After a refresh under load a few requests can be refused by the
   region (#143: 5 requests of 36,864 B) and are served outside it. Never an abort; they are counted (`escaped`).
2. **Small region leak.** About 16 blocks per stop/start cycle stay in the region (internal RAM stays flat). A
   `simplego_tor_region_wipe()` after the stop clears them.
3. **Caller tags do not resolve on this chip.** The tags of #141 (a lab feature, off in this archive) could not
   name their callers on the esp32p4, so the leak's owner is still not named.

## 29. Archive 0.145.0: save gate and activity tables in pieces (#147)

Archive **0.145.0** replaces 0.142.0. Built from the lab state r145a (lab commit 5e0a492), labels off. Desk series for r145a
([#147 results](engineering/147-board-r145a-results.md)): L, A, C, B all with refused 0, escapes 0, region peak 7.15 to 7.41 MB of 8,000,000 B,
every save done (after a refresh under load 9.3 min after READY), no stack overflow; the four host tests pass in release.

| | |
| --- | --- |
| Archive 0.145.0 | 65,392,514 B, SHA-256 `070bbbcdc7b12c668613f35509b14a8fbf881c1882378d83145f187764c0ef26`, pinned in `prebuilt/archive.cmake`; no `SG145` rows; Phone link check **PASS** (build only) |

- **No change for the Phone's calls** (same region, wipe, wraps and formats as section 28).
- Directory tables (rows, per-relay indexes, export table) are allocated in pieces of at most 30,720 B; a save starts only when one directory
  is alive and the region has at least 1,048,576 B free with a 131,072 B block (row `dir_save_deferred` with the reason otherwise).
- The archive calls `sgtor_label_set` (provided by `sg_tor_arena.c`, a no-op with labels off).
- **Open points of section 28:** point 1 (refused after a refresh under load) did not occur (0 of 1 under load, 0 of 1 cold under load);
  point 2 (small leak) remains: about 19 blocks and 1.4 KB per stop/start cycle, internal RAM flat, cleared by the wipe; its owner is still
  not named. Debug host builds of `pack_109` and `cons_round_trip` still overflow the `dirpack` stack (release passes).


## 30. Archive 0.150.0: channel log dropped at a session's end (#152)

Archive **0.150.0** replaces 0.145.0. Built from the lab state r150a (lab commit 04a6ad3) with `build-archive.ps1 -Version 0.150.0`,
production profile: activity labels, generation tags and lab rows off. Approved by the project owner although the leak check of #151 was not flat.

| | |
| --- | --- |
| Archive 0.150.0 | 65,393,592 B, SHA-256 `3913deff2e01931332a99b2eaa38256e1467fc3b712efb228e58496ff9a8764c`, pinned in `prebuilt/archive.cmake`; Phone link check **PASS** (build only) |
| Symbol check | no `sgtor_lab_*` exports, no `SG150`/`SG145`/`SG141` rows; `tor_chanmgr::lab::end_session` is in the archive and called from `p4_tor`; the only open label name is `sgtor_label_set` (no-op with labels off, as in 0.145.0) |

- **Changed against 0.145.0:** at a session's end the `tor-chanmgr` channel log (`Weak<Channel>` entries) is dropped (`end_session`, #150).
  0.145.0 carries that log without ever dropping it. No change for the Phone's calls (same region, wipe, wraps and formats as section 29).
- **Known small leak (open):** each start leaves about 10 small blocks in the region under the circuit activity, about 124 B each, sometimes
  more, once one block of about 10 KB. Internal RAM stays flat. `region_left` still grows by one circuit group per start (#151, 15 cycles in
  case L). `simplego_tor_region_wipe()` after the stop clears them. The owner of the blocks is not named yet.
- **Not covered:** no board series was run on this exact archive; the desk series is r150a (#151, case A cold ok).

## 31. Admission inside the region, first save after a cold start (#154, next archive)

**Not in an archive yet** (code and host tests, desk image r154a). Details: [#154 results](engineering/154-region-admission-results.md).

- **New, additive:** `simplego_tor_need(kind, tor_running, &out)` in `simplego_tor_start.h`. With a region it answers whether the region
  holds what a phase needs (`SG_TOR_NEED_COLD` for a cold start and a start's consensus download, `WARM`, `REFRESH`, `IDENTITY`):
  `met`, `need`, `have`, `short_by`, `largest`, `block_need`. Without a region it returns `ESP_ERR_INVALID_STATE` (`region` 0).
- **Phone change needed:** `p4_tor.c` `tor_need()` and the 3 s retry compare the free PSRAM *outside* the region with Tor's totals from
  before #130 (10.5 MiB cold, 8.3 warm, 3.5 refresh, 2.0 identity). With the region reserved Tor uses nothing outside it, so these block
  a start that has all it needs (comm-054: "needs 10752 KB, free 10706 KB"). With a region set, admit by `simplego_tor_need()` alone;
  keep the broker rule only for `tor region off`. Code sketch in the results, section 1.3.
- **Start ceiling:** ignored while the region is on (the devtor defaults' 11,648 KiB has no effect then).
- **A restart during a save:** the stored directory stays. During the first save after a cold start or after Remove there is none to
  keep; the half-written one is never used, and the next start is a cold start.

## 32. Archive 0.161.0: stop, save and directory fixes of #156 to #161 (#163)

Archive **0.161.0** replaces 0.150.0. Built from the lab state r163a (the r161b code with the lab rows gated behind `lab`, #163; lab commit in `experiments/arti-p4-desk/lab/lab163.patch`) with
`build-archive.ps1 -Version 0.161.0`, production profile (feature `board`, no `lab`). Sascha accepted it on 2026-12-21 although one stop
under full load is slow (known points below).

| | |
| --- | --- |
| Archive 0.161.0 | 65,595,450 B, SHA-256 `754ad01d079a607cae286b3170b4186c62f49510c253fa0b26b021bdc94bf36f`, pinned in `prebuilt/archive.cmake`; Phone link check **PASS** (build only): no duplicate and no missing symbol, `sgtor_`-prefixed libzstd included |
| Exports | `simplego_tor_need` and `simplego_tor_stopped` (and `simplego_tor_region_wipe`) are defined; no `sgtor_lab_*` export |
| Out of the archive | `torsavenow`, `zstdtest` and its frame, the `dir_body` row, the `tor_stop` keys `steps`, `raised_prio` and `save_gaps`, the gap meter, the priority read-back, activity labels, generation tags, every lab-only row |

### 32.1 What the Phone changes

- **`simplego_tor_need(kind, tor_running, &out)`:** whenever the region is set, call it instead of the fixed need in `p4_tor.c`
  (`tor_need()` and the 3 s retry). With the region, a cold start or a refresh needs about **7.3 MB** and a warm start or the identity about
  **6.9 MB**, plus a **1 MiB block** (`block_need`). Without a region the call returns `ESP_ERR_INVALID_STATE`; the broker rule stays only for
  `tor region off` (section 31).
- **`simplego_tor_stopped(&out)`:** poll it before showing "stopped" and before `simplego_tor_region_wipe()`. The wipe refuses until
  `tor_stopped` says nothing of Tor still runs (running, tasks, threads, directory work all 0). `simplego_tor_stop()` returning 0 is not
  enough: the stop returns before the last threads end (345 to 359 ms later in #162).

### 32.2 Stop behaviour and measured times

- **The rule (Sascha's):** a stop never waits for a save. A save ends at its next chunk and writes nothing it could not finish; the
  restart then loads the **older complete slot** (with its compact file) or, with none, starts cold. A stop during the first save after a
  cold start leaves no slot, so the next start is cold (section 31). No start is BLOCKED by an interrupted save.
- **Measured (desk board, #162):** without load a stop returns in **0.5 to 1.0 s** (`tor_stopped` 0.5 to 1.3 s). Under the #115 load a stop
  took **1.4 to 1.9 s** in most cases (`tor_stopped` 1.6 to 1.9 s). One stop under full load took longer, see the known points.
- The save and load threads, lowered to the idle priority, are raised at the stop so that they reach their next chunk; the save looks at the
  stop in every part (the slot, the index, the read-back, the compact file).

### 32.3 Fixed since 0.150.0, in plain words

- **#156:** the "BLOCKED" after a stop in the middle of a save is gone: a slot counts only with its compact file, otherwise the older
  slot loads; a refresh is held back until the start's work is done; `simplego_tor_stopped()` tells when everything ended.
- **#158:** a consensus of any encoding is decoded to a file on the card and read back by row index, not held in RAM (a refresh keeps a
  512 KiB read-back cache); the stop raises the save and load threads; the guard state is flushed while the save ends.
- **#160:** the microdescriptor index is sized exactly (no 256 KiB spare vector); the save sees a stop in every part, not only between
  slot and compact file; a refresh right after a cold start fits the region.
- **#161:** an `x-zstd` consensus or diff is decoded block by block into the card file, with the history beyond one block kept on the card;
  `x-zstd` microdescriptor batches are decoded in 64 KiB pieces. The local `zstd-sys` carries a patch of about 60 lines for that.

**Correction (#168):** two statements above are wrong. "Read back by row index" (#158) is not about the consensus: picking by row index is
**relay selection** (`NetDir::pick_relay` and `pick_n_relays` choose among row numbers instead of collecting every relay). The consensus file
is read back through the 512 KiB cache. And the 256 KiB spare vector was that relay selection's; it was removed in **#158**, not in #160.
#160 made the microdescriptor index exactly sized (about 0.4 MB less at every peak).

### 32.4 Known points

- **One stop under full #115 load took 2.3 s, `tor_stopped` 2.7 s** (#162 case B: cold start under load, stop 90 s after READY, save thread
  joined 1.1 s after the loop was left). Not examined; to be fixed later. The Phone should allow about 3 s before it treats a stop as late.
- **An `x-zstd` or uncompressed consensus has only been proven by the #161 self test and the host tests (33 of 33).** No real cache has sent
  one in any board series (#158 to #162: every consensus was `x-tor-lzma`). Certificates and microdescriptor batches arrive as `x-zstd`.
- **Places that still need one block** (the table of #161 step 1, [#161 results](engineering/161-zstd-consensus-through-card.md)): the
  certificate decode (about 14 KB on the wire, one-shot `x-zstd`), a consensus when no card is present, the microdescriptor wire block
  (51.6 to 57.6 KB measured, up to 4 MB in theory) and a batch's text (about 240 KB, read whole by the stock parser), the diff text, and the
  stock fallbacks that apply a diff (consensus size; not taken on the board). The consensus itself has no block of its size when a body
  folder is set. `block_need` (1 MiB) covers the measured ones.
- **After a stop about 450 to 590 small blocks stay** in the region (largest free block after stop and wipe about 2.6 MB, 2,621,440 to
  2,686,976 B). `simplego_tor_region_wipe()` clears their contents.
- **Small per-start leak** as in section 30 (about 59.7 to 145.9 KB left at a wipe in #162); internal RAM stays flat (234,272 B over five
  cycles).
- **Not covered:** the board series (#162) ran on lab image r161b; this archive was link-checked, and the gated lab image r163a started warm
  once to READY. No board series ran on the production archive itself.

### 32.5 Licences

- **zstd-sys 2.1.2** (`2.1.2+zstd.1.5.7`): **BSD-3-Clause** (the Rust bindings; local patch with the notices unchanged).
- **libzstd 1.5.7** (bundled in zstd-sys, Meta Platforms, Inc.): **BSD-3-Clause OR GPL-2.0-only**, at the user's option. SimpleGo uses it
  under **BSD-3-Clause**.

## 33. A stop is seen everywhere (#167, next archive)

Not in archive 0.161.0. Report: [#167](engineering/167-stop-everywhere.md). Nothing in the transport API changed.

- **Stop:** `sgtor_start_cancel` and `simplego_tor_stop` also end a start that waits for a newer consensus (stored directory past
  valid-until, link down) and one that is reading the stored directory. Desk: at most 0.5 s in both.
- **Start right after a stop:** a start waits up to 2 s for the old run to end and returns -1 if it has not. Call
  `simplego_tor_stopped()` first, as before, and this does not happen.
- **After a stop** `simplego_tor_network_changed()` may be called at any time, also during `simplego_tor_region_wipe()`. The link state is
  kept and applied at the next start.
- **`sgtor_open` after a stop** returns not ready at once.
- **`sgtor_close` during a wipe** waits for the wipe (about 0.2 s). Close all streams before the wipe, as before: open streams keep blocks.
- **New bit** `SG_TOR_RUN_CALL` (0x10) in `simplego_tor_stopped_t.running`: a device call is still inside Tor. Treat it like the others: ask
  again shortly.

## 34. Known faults of 0.161.0 and the next archive (#167 to #171)

No archive 0.171.0: three of its conditions failed on the desk. **0.161.0 stays pinned.** Report: [#171](engineering/171-guard-state-and-archive.md).

**Known in 0.161.0:**

- **A stop during a start can lose a late change of the Guard state** (for example that a Guard was confirmed). The Guards in use themselves are always
  in flash before they are used. Fixed in the branch (#170, #171), measured on the desk: the same Guards after every restart.
- **BLOCKED after a stop in the last seconds of a directory save.** If the directory being saved is newer than the stored one, and the stop comes after
  its slot and before its compact file is done (about 5 s), the next start loads the older directory and its clock check refuses it:
  `simplego_tor_status` says blocked, directory expired. By the source it ends with Arti's next refresh, up to nearly three hours after the older directory's
  valid-after. Seen on the desk with the branch's code; 0.161.0 has the same rules. **Not fixed yet.** Until then: do not stop Tor while a directory save runs, if it can wait.

**Coming with the next archive** (what the Phone has to change):

- `simplego_tor_stopped_t.running` can have the bit `SG_TOR_RUN_CALL` (0x10): a call of the device into Tor has not returned. Ask again shortly.
- A start may wait for the old run, up to about 4 s by the source, and returns -1 if it has not ended. Try again after `simplego_tor_stopped()` says stopped.
- The pthread wraps come with the component's `CMakeLists.txt`. Without that file, add:

  ```
  -Wl,--wrap=pthread_create -Wl,--wrap=pthread_join -Wl,--wrap=pthread_detach
  -u __wrap_pthread_create -u __wrap_pthread_join -u __wrap_pthread_detach
  -u sgtor_threads_reap -u sgtor_threads_unreaped
  ```

**Stop times on the desk with the branch's code** (image r171a, stop call to stopped): without load at most 0.9 s. Under the #115 load at most 1.8 s, except
`first_circuit` (2.3 s) and `relay_connect` (2.1 s), when the Guard state has to be written twice.

## 35. Archive 0.172.0: relays without an onion address, and the stop faults fixed (#167 to #172)

Archive **0.172.0** replaces 0.161.0. Built with `build-archive.ps1 -Version 0.172.0`, production profile (feature `board`, no `lab`, exits on).
Report: [#172](engineering/172-archive.md). The transport API is unchanged; the public headers only got additions.

| | |
| --- | --- |
| Archive 0.172.0 | 65,772,228 B, SHA-256 `5037790243106259f3c9ce5f547a79f3a0040687b68994efc99ce87c606fccde`, pinned in `prebuilt/archive.cmake` |
| Phone link check | **PASS** (build only): no missing and no duplicate symbol; `simplego_tor_need`, `simplego_tor_stopped`, `simplego_tor_region_wipe` and `simplego_tor_set_exits` linked; the three pthread wraps in place |

### 35.1 Exits: relays without an onion address

- **What goes where.** A name that ends in `.onion` goes only to the onion client. Every other name goes to a Tor exit, as text. No name is resolved on the device,
  and there is never a direct connection. Isolation is per group, as before: two groups never share a circuit.
- **The rule for the core and the Phone: a relay that has an onion host is always opened by its onion host, never by its DNS name.** Also not as a second try when the onion open failed.
  The archive cannot check this: it sees only the name it is given.
- **New call:** `simplego_tor_set_exits(bool on)` in `simplego_tor_start.h`, usable before a start and at run time. Exits are **on** by default. The choice is not stored: call it after each boot.
  Off refuses every new exit open at once with `SG_STREAM_ERR_UNREACHABLE`. Streams that are open stay open. Onion opens are not affected.
- **Status:** `exit_path` is `SG_TOR_EXIT_ON` by default and `SG_TOR_EXIT_OFF_ASKED` after `simplego_tor_set_exits(false)`. The enum values are unchanged.
- **One open tries up to three circuits** within the caller's timeout, each a new one. It ends at a stop, like an onion open. A relay that is down does not switch exits off for the others any more.

| What happened | Result |
| --- | --- |
| the name does not exist | `SG_STREAM_ERR_RESOLVE` |
| refused by the relay, or by every exit's policy | `SG_STREAM_ERR_REFUSED` |
| no usable exit, or exits switched off | `SG_STREAM_ERR_UNREACHABLE` |
| the exit reported a timeout or a network failure; **also a port that exits do not serve**, if the open ends in a timeout at the exit instead of a refusal (seen on the desk: 30.9 s, three tries) | `SG_STREAM_ERR_IO` |
| the caller's own timeout ran out | `SG_STREAM_TIMEOUT` |
| a local or private address (Arti's own refusal, unchanged) | `SG_STREAM_ERR_ARG` |
| Tor is not ready yet | `SG_STREAM_NOT_READY`, also while exits are off |

### 35.2 What the Phone changes

- **`simplego_tor_stopped_t.running` can have the bit `SG_TOR_RUN_CALL` (0x10):** a call of the device into Tor has not returned. Treat it like the others and ask again shortly.
- **A start may wait for the old run**, up to about 4 s by the source, and returns -1 if it has not ended. Try again after `simplego_tor_stopped()` says stopped.
- **The pthread wraps come with the component's `CMakeLists.txt`.** Without that file, add:

  ```
  -Wl,--wrap=pthread_create -Wl,--wrap=pthread_join -Wl,--wrap=pthread_detach
  -u __wrap_pthread_create -u __wrap_pthread_join -u __wrap_pthread_detach
  -u sgtor_threads_reap -u sgtor_threads_unreaped
  ```

- **A setting for exits**, if the user shall have one: `simplego_tor_set_exits()`.

### 35.3 Stop times (desk, stop call to `simplego_tor_stopped`)

Image r172e, 53 stops.

| Phase | Without load | Under the #115 load |
| --- | --- | --- |
| directory from flash or card (`dir_stored`) | 0.4 s | 0.5 to 0.8 s |
| directory download, cold (`dir_consensus`, `dir_certs`, `dir_microdescs`) | | 0.6 to 1.1 s |
| `first_circuit` | | 0.7 to 1.3 s, once **2.7 s** |
| `relay_connect` | 0.9 s | 1.2 to 2.0 s |
| READY | 0.4 to 0.9 s | 1.1 to 1.3 s |
| while an exit open waits | | 1.3 s |
| while a directory save runs | 0.7 to 1.2 s | 1.4 to 1.7 s |

Plan for 3 s. Ask `simplego_tor_stopped()` instead of a fixed wait.

### 35.4 Faults of 0.161.0 that are fixed

- **A stop could take up to 590 s** when it fell into a wait of the start (stored directory past valid-until, no newer one yet) or the loading of the stored directory. Every wait and every long loop looks at the stop now.
- **A stop during a start could lose a late change of the Guard state**, for example that a Guard was confirmed. The last write of a session takes everything in, after the runtime has ended. It is now the only
  write of a stop. A Guard is in flash before it is used, as before.
- **BLOCKED after a stop at the end of a directory save.** The clock floor rose before the save was complete, and the next start refused its own stored directory. Now the floor rises only when the slot and its compact file
  are complete. A device that 0.161.0 left in this state gets out by itself: it asks for a newer directory at once (on the desk READY after 61 s).
- **Up to 8 s in a stop when a relay did not answer.** The connect wait ends at the stop.
- **A refresh could run beside a save.** The two filled the region (blocks refused on the desk in #171). They now take turns. A directory that is about to become unusable goes first.
- **An expired directory at a start could end Arti's vanguard task for good.** Then no onion relay could be opened until the next start. Found in #172, also in stock Arti.

### 35.5 Known points

- **BLOCKED (clock) for about a minute after the network was away.** The clock check needs three relays that agree. If fewer answer, Tor refuses to go on, says BLOCKED with the reason `SG_TOR_BLOCKED_CLOCK_UNTRUSTED`, and tries again by itself after 60 s.
  Seen once on the desk: the plan had cut the network for 40 s and started Tor in that gap; two of three relays answered, the second try was accepted, and Tor was READY 171 s after the start. This is the security check at work. The Phone should show "waiting", not an error.
- **`SG_STREAM_ERR_REFUSED` was not seen on the board**, only in the host tests: no exit and no relay sent a refusal during the desk runs.
- **A save can wait up to 15 minutes behind a refresh.** While a refresh runs, no save begins. If the caches have nothing newer yet, Arti asks again and again, and that counts as one refresh. After 900 s the save goes ahead. Seen twice on the desk.
  No directory is lost; until the save is done, a restart loads the older complete one and asks for a newer one.
- **The region is nearly full in the worst case:** 7.3 MB of 8.0 MB at a full refresh with its save, three exit streams and one onion stream open. More streams at that moment were not measured.
- **The choice "exits off" is not stored**, and the archive cannot tell a relay that also has an onion host: both are the caller's task (35.1).
- Section 34 described what was open in 0.161.0. All of it is fixed here.

## 36. Archive 0.175.0: the first connection after a start, and more room in the region (#175, #176)

Archive **0.175.0** replaces 0.172.0. Built with `build-archive.ps1 -Version 0.175.0`, production profile (feature `board`, no `lab`, exits on).
Reports: [#175](engineering/175-first-connection.md) (what changed and why), [#176](engineering/176-night-run.md) (the night run that decided). The transport API is unchanged; the public headers did not change.

| | |
| --- | --- |
| Archive 0.175.0 | 65,872,368 B, SHA-256 `e5595cc79901abd44ee8d7d4c36f0c7efcc9a46b5007defb88c852224c97adb4`, pinned in `prebuilt/archive.cmake` |
| Phone link check | **PASS** (build only, repeated on 2026-12-27 with the pinned file): no missing and no duplicate symbol; `simplego_tor_need`, `simplego_tor_stopped`, `simplego_tor_region_wipe`, `simplego_tor_set_exits` and the three pthread wraps linked, no lab symbol |

### 36.1 What changed since 0.172.0

- **After a start, a refresh of the directory lets the first connection go first.** It waits until the relay has answered three times (or twice and 10 s have passed), at most until 118 s after READY. A directory that cannot be used, or that ends within 600 s, is refreshed at once as before.
- **A save asks for the blocks it really needs:** a free block of 96 KiB instead of 256 KiB, and a place for each of its blocks at the same time. Its large blocks are taken once, not anew for every stream.
- **A refresh takes much less memory:** the new directory shares the rows of microdescriptors with the old one, instead of a copy of about 800 KB.
- **A lost answer of an onion service no longer uses up the whole open** on a device that has not learned its circuit times: 32 to 35 s instead of 195 s until Arti's second try. Once the times are learned nothing changes.
- **Rows:** `stream_open` has `steps` (descriptor, rendezvous, introduction, answer: tries, ms, of that waiting for a circuit), and after a failure `at` and `at_ms`: the step it was waiting in, and for how long. New: `first_connection` and `refresh_hold`. Counts and times only, no names.

### 36.2 What the Phone has to do

- **In the use of the archive: nothing.** No new call, no changed value.
- **In the core or its caller: the first connection and every reconnect run at priority 1.** `simplego_core_run()` connects on the task that calls it, which is `main` (priority 1, CPU 0), below Tor's threads and below a busy display. The relay closes the stream 60 s after it opened if the TLS handshake is not done.
  Raise the calling task above Tor while it connects, or connect on the network task. The hold above protects only the first connection after a start, not a reconnect.
- **If an open fails with a timeout, log the `stream_open` row.** `at: answer` means that the relay's service did not answer.

### 36.3 Stop times (desk, stop call to `simplego_tor_stopped`)

Image r175f: 86 stops under load, 81 within 2 s, slowest 2.13 s; without load 16 of 16, slowest 1.27 s. Plan for 3 s, as before, and ask `simplego_tor_stopped()` instead of a fixed wait.

### 36.4 Known points

- **A reconnect beside a refresh can still break its TLS handshake** as long as the connecting task has priority 1 (36.2).
- **A new device needs about 39 minutes connected before Arti has its own circuit times.** The count is kept over a stop and a restart. Until then most waits inside Arti are long (a circuit: 60 s).
- **A refresh can stay away longer after a start**, by up to two minutes, while no relay answers. The directory in use stays valid far longer.
- **Under load a newer directory can be stored late:** up to 19.5 minutes after it began to arrive, seen once. A save waits up to 5 minutes for relay descriptors that no cache has, and takes 5 minutes itself. Until it is done, a restart loads the older directory and asks for a newer one.
- **A directory in use that is due does not fetch its last missing relay descriptors any more**; its replacement brings its own list. This was shown in a host test; on the desk only once, in a case that did not count.
- **The region in the worst case:** 7.0 MB of 8.0 MB at a full refresh with three more onion streams open (0.172.0: 7.3 MB, with other streams).
- The other points of 35.5 still hold.

## 37. NVS: a fix the application's build needs (#179)

Whoever links our archive on **ESP-IDF 5.5.6 or 6.1.1** needs this fix in the build of `nvs_flash`. NVS is not part of the archive, so the archive cannot bring it.

**The fault.** When the power goes while NVS is replacing a blob, the next start can take the old version's data for a duplicate, erase it, and then drop the new data because its index is not written yet. The record is then gone, neither old nor new (`nvs_page.cpp`, `mLoadEntryTable`: the duplicate check leaves out the chunk's number). Tor's Guard state is one blob of about 23 KB in the partition `tor_state`. A device that loses it starts without its Guards and chooses new ones.

**The fix.** `tools/cmake/nvs_page_fix.cmake` of this repository (taken from IT-and-MORE-Systems/simplego-phone, main f2495d9c). It compiles a copy of `nvs_page.cpp` with one argument added; ESP-IDF is not changed. In the project's `CMakeLists.txt`:

```cmake
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
include("<arti-esp32p4>/tools/cmake/nvs_page_fix.cmake")
project(my_app)
sg_nvs_page_fix()
```

The SimpleGo Phone has this fix already; it must not be applied twice. If an ESP-IDF's file differs, the build stops with a message.

**Shown by** `components/simplego_tor/test/host_nvs/run.sh`, with ESP-IDF's own NVS sources, a 22,969 B blob in a 256 KiB partition, replaced 60 times, the power cut before, half way through and after every flash write and erase (25,203 cuts). The counts were the same on 6.1.1 and 5.5.6:

| Build | State gone |
| --- | --- |
| ESP-IDF's file as it is | 114 |
| with the fix | 0 |

The fix is in the desk image's build for the next image; r175f does not have it.
