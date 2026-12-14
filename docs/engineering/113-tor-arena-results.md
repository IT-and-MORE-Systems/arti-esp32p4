# #113 results: Tor's region (arena) for the Phone

Assignment: [#113](113-tor-arena.md). COM8 only (COM14 not touched), core `2b814e1` (read only), desk
images r113a (main, step 0), r113b (arena, 8 MiB region, priority 3) and r113e (arena, 12 MiB region,
priority 2, the snapshot fix), all with r110a's settings (XIP off, exit path off, the home relay's onion).
Numbers: [`evidence/runs-113.json`](../../experiments/arti-p4-desk/evidence/runs-113.json). Lab changes:
`lab113.patch` against "lab112 state (start of #113)". 1 MB = 10^6 bytes, 1 MiB = 1,048,576 bytes.

## Result

| | |
| --- | --- |
| API | `simplego_tor_set_arena`, `simplego_tor_arena_stats`, `SIMPLEGO_TOR_ARENA_MIN_BYTES`, Kconfig `SIMPLEGO_TOR_ARENA_THRESHOLD_KB` (1024); additive in `simplego_tor_start.h`; without the call 0.112.0's behaviour |
| Region used after `simplego_tor_stop` / `sgtor_start_cancel` | **0 B, 0 blocks** each time (4 stops, 1 cancel with 1.2 MB in the region) |
| The 1.26 to 1.28 MB block | the save thread's snapshot vector (`Snapshot::of`), over-reserved by doubling to 2x; **reserved exactly now (0.64 MB, below 1 MiB)** |
| Warm start, Phone-like heap, 8 MiB region | **READY** 27.9 s; region peak 4,849,600 B; normal heap peak 8,883,097 B |
| Cold start, Phone-like heap, 8 MiB region | **READY** 87.4 s after Tor's start; region peak 4,850,656 B; normal heap peak 10,173,060 B; the first save **deferred** (4.97 MB free < 5 MiB) |
| Start from an old (61 h) stored directory, 8 MiB region | **BLOCKED (memory)** at 17.4 s: the 4 MiB decoder block refused, largest free block in the region 3,604,480 B with only 1.2 MB used (fragmentation) |
| Same start, 12 MiB region | **READY** 69.6 s; region peak 6,064,576 B; the cache sent the full consensus (no diff for a 61 h base): **INCONCLUSIVE for "a start that applies a diff"** |
| Hourly refresh while READY | **not run**: none came within 20 minutes |
| A diff applied while READY (`torupdate`, requested), 12 MiB region | **applied** (33,059 B diff); region peak **6,071,696 B** |
| Final region size | **12 MiB = 12,582,912 B** (peak 6,071,696 B + 6,511,216 B fragmentation margin, section 9) |
| Start ceiling (normal heap only) | **11,264 KiB** (measured max 10,173,060 B) |
| Region in use at rest after READY | **1,214,040 to 1,215,960 B** (one block: the router list) |
| Priority 2 against 3 (warm starts in one boot, n = 2 each) | READY after 28.28 s against 27.39 s (+0.89 s, inside the spread of 25.14 to 31.41 s); first circuit 15.19 against 15.16 s |
| Archive 0.113.0 | 63,746,504 B, SHA-256 `9321e32c202e93e152bc93f6d8a3320000342b357b0a5ba01e4691c40e38e06b`; Phone link check **PASS** (build only) |

## 1. The API (step 1)

Additive, in `simplego_tor_start.h` (the frozen transport API and `simplego_tor_status.h` are unchanged):

```c
#define SIMPLEGO_TOR_ARENA_MIN_BYTES 12582912u   /* 12 MiB, section 9 */
esp_err_t simplego_tor_set_arena(void *base, size_t len);
typedef struct { size_t len, used, peak, largest_free, refused, blocks, refused_size, biggest; } simplego_tor_arena_stats_t;
esp_err_t simplego_tor_arena_stats(simplego_tor_arena_stats_t *out);
```

- `simplego_tor_set_arena`: once per boot, before the first start (or the start's preload); `base` PSRAM
  (`esp_ptr_external_ram` at both ends), 16-byte aligned. Returns `ESP_ERR_INVALID_ARG` (null, not aligned,
  not PSRAM), `ESP_ERR_INVALID_SIZE` (below the threshold plus 64 KiB), `ESP_ERR_INVALID_STATE` (set
  already, or a start has begun), `ESP_FAIL`. A region smaller than `SIMPLEGO_TOR_ARENA_MIN_BYTES` is
  accepted (a start may then end BLOCKED, memory).
- `simplego_tor_arena_stats`: `len`, `used` (heap block sizes in use), `peak` (since the current start
  began), `largest_free`, `refused` (since boot), and `blocks`, `refused_size`, `biggest` (largest request).
  `ESP_ERR_INVALID_STATE` and all zero without a region.
- Kconfig `SIMPLEGO_TOR_ARENA_THRESHOLD_KB` (256 to 16384, default 1024).
- Without `simplego_tor_set_arena` nothing changes: the archive's allocator asks the threshold only for
  requests of 256 KiB or more and gets 0 (no region); the ceiling counts all of Tor's heap as in 0.112.0.

## 2. The allocator (step 2)

- **C side** (`components/simplego_tor/sg_tor_arena.c`, always built, also with
  `SIMPLEGO_TOR_PLATFORM=n`): `multi_heap_register` (TLSF) over the region, one FreeRTOS mutex (static,
  no allocation; no interrupts are masked, so a resize that copies does not hold off the system).
- **Rust side** (lab `p4-tor/src/alloc.rs`, the archive's global allocator): a request at or above the
  threshold goes to the region (`sgtor_arena_alloc`) and nowhere else; a null is a refusal: recorded like
  #112's short blocks, so the start's watchers stop it with **BLOCKED reason 6** (row
  `start_ceiling_exceeded`, new field `arena_refused`); every such site asks fallibly (#112), so no abort.
- **Resizing:** a block of the region stays in the region (`multi_heap_realloc`: a shrink is in place, a
  growth may move inside the region; over-aligned blocks are moved inside the region by the archive);
  even when it shrinks below the threshold. A normal block that grows to the threshold moves into the
  region (copy, then the old block is freed). A pointer is a region block by the region's bounds.
- Smaller requests stay on the normal PSRAM heap with #112's check (a request of 1 MiB or more that is
  below the threshold still has to fit the largest free block).
- Host test `p4-tor/tests/arena_113.rs` (a pretended region, `alloc::region::sim`): routing at the
  threshold, shrink in place (contents kept), a region block shrunk below the threshold stays, a normal
  block growing to the threshold moves, a refusal never reaches the normal heap and sets the stop, a
  refused growth keeps the old block, the ceiling ignores the region, and the region is empty after the
  drop and at the next start. PASS.

## 3. Lifetime (step 3)

The heap is laid out again over the whole region at every start (`start_mark`, the start's first
step, calls `sgtor_arena_begin`), if no block lives in it; a block that survived would be counted
(`not_empty_at_start`) and the heap kept. Nothing of the region is read between a stop and the next
start (the figures come from counters then), so the device may zero it.

Proof on the board (r113b, the warm boot t113w, lab console, no reboot):

| Moment | Region used | Blocks |
| --- | --- | --- |
| READY, at rest | 1,214,040 | 1 |
| after `simplego_tor_stop` returned (`torarenastop`, 873 and 1,052 ms) | **0** | **0** |
| `sgtor_start_cancel` asked during a start (dir certificates stage) | 1,214,040 | 1 |
| after `sgtor_start_cancel` returned (4,107 ms) | **0** | **0** |
| starts in that boot / starts that found a block left | 3 / **0** | |

Each time a new start reached READY afterwards in the same boot.

## 4. Start ceiling (step 4)

**Decision: with a region the ceiling counts only Tor's normal heap** (Tor's Rust heap minus the bytes
it holds in the region); the region is bounded by its own size, and a block it refuses stops the start
the same way. Without a region it counts all of Tor's heap, as before. `mem_tor` rows carry
`normal` (now, peak since the start) and `arena` (bytes live, refusals).

Measured normal-heap peaks (Phone-like heap): warm 8,883,097 B, start from an old store 10,053,421 B,
cold 10,173,060 B. **The Phone sets 11,264 KiB** (11,534,336 B, section 9). The lab ran with
12,288 KiB; no run crossed it.

## 5. The 1.26 to 1.28 MB block (step 5)

- **Site:** `tor-dirmgr` `storage/lab_snapshot.rs`, `Snapshot::of`: the vector of the stored
  microdescriptors (`Vec<SnapMd>`, 64 B each on the board), called by the save thread (`tor-dirsnap`,
  `warm::maybe_save` -> `dirflash::current()`) at every save check: 20 s after READY, then every 60 s and
  after each directory update, whether a save follows or not.
- **Why that size:** the vector was collected from the sharded index's iterator (`MdIndex::iter`, a
  `flat_map` over 16 maps), which gives no length, so it grew by doubling from the first shard's count:
  619 -> 1,238 -> ... -> 9,904 -> **19,808 entries x 64 B = 1,267,712 B** for about 10,100
  microdescriptors. All three sizes seen are 32 x a shard count (1,263,616 = 617 x 2,048 B; 1,267,712;
  1,284,096 = 627 x 2,048 B); the 633,856 B block live beside it at the peak (#112, and this run's
  `peak_top`) is the vector before its last growth.
- **Lifetime:** 133 to 144 ms when no save is due (t113w: made at 36,473 ms, freed 36,606 ms; again at
  96,781 to 96,925 ms; thread `tor-dirsnap`, step `warmup_end`), the whole save when one is due.
- **Fix (no chunking needed):** reserved exactly (`Vec::with_capacity(store.microdescs.len())`, then
  the same entries in the same order): about 0.64 MB, below the threshold. Content, order and every
  save and load are unchanged (tor-dirmgr's 62 lib tests and p4-tor's store and pack tests pass). On the
  board with the fix (r113e) no region block of that kind was made while saves ran (t113e: four region
  blocks, all texts and router lists).

## 6. The lab: Phone-like heap and region (step 6)

Desk app only (`lab113.c`, `app.c`; `build-desk.ps1 -PhoneHeapKB 12288 -ArenaKB KB`): at every
power-on or external reset of such an image (and after the console's `torphone warm|cold KB`) the
region is taken first as **one separate block** (`heap_caps_aligned_alloc(16, KB)`, largest free block
before: 33,030,144 B) and handed to Tor with the product call, then #112's Phone-like heap is made
outside it with blocks of at most **1.0 MB**: free PSRAM **16,712,012 B** (#112's Phone figure, 16.5 MB),
largest free block **983,040 B**. Start ceiling 12,288 KiB (normal heap). Rows `SG113 arena` (with every
30 s memory row: region figures and the largest free block and free bytes outside it), `arena_block`
(the last 32 region blocks: size, session step, task name, made and freed ms; no addresses). Console:
`torarena`, `torarenastop`. Not in the archive or the component's default path.

## 7. Restoring an older stored directory (step 7)

- **Tool:** `board092.py dirsave` (tor_dir into the private lab area, no reset) and `dirrestore`
  (`run092.py PRIVATE dirrestore FILE`: a 16 MiB copy from the private lab area written to tor_dir only;
  the board's own partition table must name tor_dir at its offset; tor_state, the core's NVS, nvs_keep
  and phy_init are checked unchanged by MD5 before and after).
- **What the run showed:** the desk image's directory store is **the SD card** (`/sdcard/tor`,
  `SIMPLEGO_TOR_DIR_STORE_SDCARD`, the component default since #104/#105), not the tor_dir partition. So
  (a) `erase --dir` (the existing store tool for the flash store) cleared an unused partition and the
  run meant as cold (t113c) was a warm start: kept as measured, booked as cold; (b) the copy saved from
  tor_dir in step 0 was the last flash store, from 2026-12-12 09:00 (about 61 h old). The restore path
  for the card is: `dirrestore` the copy into tor_dir, then the existing console command `sdseed` (copies
  tor_dir's two slots into the card's slot files), then a restart.
- **Cold start on the card store:** `sdformat` (the existing card tool) with Tor stopped, then
  `torphone warm 12288`; the boot holds for the console (`torgo`) because the format removes the boot
  marker; Tor then finds no stored directory ("no valid header") and runs cold.

## 8. Board runs (step 8)

Phone-like heap outside the region in every run below: 16,712,012 B free, largest free block 983,040 B
at boot (section 6). Times are since boot for boot starts, since `guards_load` for starts in a running
boot. "Outside" = PSRAM outside the region (30 s samples).

| Run | Image, region | Start | Result | Region peak (at once) | Normal heap peak | Lowest largest free block outside | Lowest free outside | Largest single request | First circuit / READY |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| t113a | r113a (main), none | install boot, normal heap (step 0) | READY | - | - (Tor heap 14.61 MB) | 15,204,352 (no Phone heap) | - | 4,194,304 | 15.9 / 45.0 s (a directory update in the start) |
| t113w | r113b, 8 MiB | warm (COM-open boot after the install) | **READY** | 4,849,600 | 8,883,097 | 983,040 | 7,007,804 | 3,635,557 | 16.0 / 27.9 s |
| t113c | r113b, 8 MiB | meant as cold, was warm (section 7) | READY (**INCONCLUSIVE as cold**) | 4,849,600 | 8,879,406 | 983,040 | 6,960,696 | 3,635,557 | 16.1 / 32.8 s |
| t113k | r113b, 8 MiB | **cold** (card store formatted, soft restart) | **READY** | 4,850,656 | 10,173,060 | 983,040 | 4,766,180 | 4,194,304 | 76.2 / 87.4 s after Tor's start (boot held 52 s for the console) |
| t113d | r113b, 8 MiB | old store (2026-12-12 09:00, 61 h) | **BLOCKED (memory)**, reason 6, no abort | 4,844,600 | 8,982,699 | 983,040 | - | 4,194,304 (refused) | blocked at 17.4 s |
| t113e | r113e, 12 MiB, priority 2 | the same old store | **READY**; full consensus (the cache sent no diff) | 6,064,576 | 10,053,421 | 983,040 | 4,347,120 | 4,194,304 | 15.6 / 69.6 s (READY waits for the new consensus) |
| t113r2 | r113e, 12 MiB | hourly refresh, watched 20 min | **not run** (none came) | | | | | | |
| t113u | r113e, 12 MiB | a diff while READY, requested (`torupdate`) | **applied** (33,059 B, 26.2 s) | **6,071,696** | (Tor heap 14.41 MB in the window) | 983,040 | 4,132,156 | 4,194,304 | - |

- **Region blocks seen** (`arena_block` rows; size after the last resize): the stored consensus text
  read at the start (3,630,677 to 3,641,456 B, task `tor-dirpre`, freed after the parse, 6 to 9 s), the
  router list (1,213,920 to 1,215,960 B, lives until the next consensus replaces it), the decoder of a
  download (4,194,304 B reserved, shrunk in place to the text 3,636,374 B or to the diff 33,059 B), the
  diff result (about 3.66 MB reserved, shrunk in place to 3,641,456 B, task `tor-dirsnap`). Nothing else
  of 1 MiB or more after the snapshot fix.
- **Why 8 MiB failed (t113d):** at the start the text (3.63 MB) is the region's first block, the router
  list the second, right after it; when the text is freed the router list stays at about 3.64 MB into
  the region. A block larger than the hole in front of it (TLSF also rounds a request up to its size
  class, so a 3.6 to 4.2 MB block never reuses a 3.64 MB hole) has to go above the router list: 3.64 +
  1.21 + 4.19 = 9.04 MB of span for the decoder of a full download. 8 MiB gives 8,257,536 B to the heap.
- **The cold start's save:** after READY Tor's normal heap stayed at 9.4 MB (the new directory's texts
  wait in RAM for the first save), PSRAM outside the region at 4.97 MB, and the save thread waits while
  less than 5 MiB is free (`SAVE_MIN_PSRAM`, #088): no save in 5 minutes, so the next start on that
  heap would be cold again. Unchanged in this assignment (follow-ups).
- **The diff start:** the restored store was the only older copy (the card's own store is refreshed
  while the board runs). Arti asked for a diff (`x-or-diff-from-consensus` among the request headers,
  unchanged); for a 61-hour-old base the cache answered with the full consensus. A diff was then
  measured while READY by request (t113u: base 1 hour old).
- **No run** had a panic, an abort line, an unexplained restart or a task watchdog line. Every BLOCKED
  ended as BLOCKED reason 6 (memory).

## 9. Region size, ceiling, use at rest (step 9)

| | Bytes |
| --- | --- |
| Most in the region at once (all runs) | **6,071,696** (t113u, a diff while READY); 6,064,576 (t113e, start from an old store); 4,850,656 (cold); 4,849,600 (warm) |
| Span the heap needs for the measured sequences | at least 9.04 MB (t113d's refusal: 3.64 + 1.21 + 4.19 MB, plus the heap's own 131 KB) |
| Region tried, refused | 8 MiB (8,388,608; 8,257,536 for blocks) |
| Region passed every run | 12 MiB (12,582,912), the smallest contiguous room left beside a live router list when a 4 MiB request could come: 6,422,528 B (after the diff) |
| **Final size** | **12,582,912 B (12 MiB, a multiple of 64 KiB)** = 6,071,696 B peak + **6,511,216 B margin** |

**The margin** is for the region's own fragmentation, not for more data: the router list (about 1.2
MB) lives in the region the whole time and splits it into two holes; a download still needs one hole
of 4 MiB plus TLSF's rounding (128 KiB at that size), and a diff needs that hole first and then the
result (about 3.7 MB) in what is left. With the router list anywhere in the region, two holes of at
least 4.3 MB each guarantee that: 1.22 + 2 x 4.32 = 9.87 MB as the lower bound; 12 MiB is the size
measured to pass, with at least 2.23 MB to spare above the 4 MiB request in the worst layout seen.
Between 9.87 MB and 12 MiB was not run (no boots left); a smaller region needs a run first.

**Start ceiling to set with it: 11,264 KiB (11,534,336 B)**, counting only Tor's normal heap: the
highest measured normal-heap peak (10,173,060 B, cold start) plus 1,361,276 B (13 %), rounded to 64 KiB.
The Phone's PSRAM outside the region must hold that, Tor's thread stacks (about 1.2 MB) and, after a
cold start, 5 MiB free for the first save (section 8).

**In use at rest after READY: 1,214,040 to 1,215,960 B** in one block (the current router list); the
rest of the region is free for the hourly refresh (largest free block 11,272,192 B after a start,
6,422,528 B after a diff).

## 10. Archive 0.113.0 (step 10)

- **0.113.0**: 63,746,504 B, SHA-256 `9321e32c202e93e152bc93f6d8a3320000342b357b0a5ba01e4691c40e38e06b`,
  pinned in `components/simplego_tor/prebuilt/archive.cmake`. Production profile (`board`, no `lab`): no
  `sgtor_lab_*` export; it imports the seven `sgtor_arena_*` functions of `sg_tor_arena.c`.
- **Phone link check (build only): PASS** ("pinned archive 0.113.0 (SHA-256 checked)", build complete).
  `build-archive.ps1` must run under `pwsh` (its header says so): under Windows PowerShell 5 here
  `Get-FileHash` was not found after the IDF export, after the archive itself was built (rerun with pwsh).
- **For the Phone:** `simplego_tor_start.h` gained the arena API (additive); the frozen transport API and
  `simplego_tor_status.h` are unchanged. One more C file in the component (`sg_tor_arena.c`, built
  always), the Kconfig option `SIMPLEGO_TOR_ARENA_THRESHOLD_KB`, `heap` among its private requirements.
- **Docs:** `docs/integration-phone.md` section 14 (the arena), and its Kconfig line corrected:
  `SPIRAM_USE_MALLOC` works too (Tor allocates PSRAM explicitly with `heap_caps_*`); `phone.defaults`
  has the same note.

## Checks

| Check | Result |
| --- | --- |
| p4-tor `arena_113` (new) | PASS |
| tor-dirmgr lib (lab-compact-cache) | 62 pass |
| p4-tor store_103, pack_109, stop_load_107, sgtor (22) | PASS |
| Board: region empty after stop and cancel | PASS (section 3) |
| Phone link check with 0.113.0 | PASS (build only) |
| Privacy check on the diff (`privacy092.py`, base `a68d274`) | PASS: 20 published files, 7,055 needles, 0 failures (private folders 086 to 095 and 101) |

Unchanged: certificates, consensus signatures, lifetime and the device floor, the SHA3 of a stored
consensus, each microdescriptor's SHA-256, relay selection, the clock rule, request headers (no request
code changed; the snapshot change only sizes a vector).

## Boots (budget 10 warm, 4 cold)

| Ledger | What | Booked |
| --- | --- | --- |
| 104, 105 | install r113a, its COM-open reset (step 0, t113a) | warm 1, 2 |
| 106, 107 | install r113b, its COM-open reset (t113w) | warm 3, 4 |
| 108, 109 | `erase --dir`, its COM-open reset (t113c: meant as cold, was warm) | cold 1, 2 |
| 110 | `sdformat`, `torphone warm` (t113k, cold) | cold 3 |
| 111, 112 | `dirrestore` of the old copy, its COM-open reset | warm 5, 6 |
| 113 | `sdseed`, `torphone warm` (t113d) | warm 7 |
| 114, 115 | install r113e, its COM-open reset (t113e) | warm 8, 9 |
| 116 | install r113a (main) at the end, port not opened | warm 10 |

**10 of 10 warm, 3 of 4 cold** (108 and 109 were warm starts in fact). No boot loop, no panic. Not
boots: the stops, cancels and starts inside a running boot (`torarenastop`, `torcancelat`, `torstart`),
the step-0 `dirsave` (the board waited in its ROM bootloader until the install). COM8 is left on
**r113a** (main, normal heap, no region); tor_dir holds the same copy it held before (saved, erased,
restored); the card's store holds a current directory saved by r113e.

## Follow-ups

- **The first save after a cold start on a tight heap.** The save waits for 5 MiB of free PSRAM; on the
  Phone-like heap 4.97 MB were free outside the region and the directory was never saved. Either the
  Phone keeps about 0.3 MB more free outside the region, or the save's own need is measured now that
  the large blocks are in the region and the threshold lowered (or counted with the region's free space).
- **A smaller region:** between 9.87 MB (the bound above) and 12 MiB was not run. Two sub-heaps in the
  region (the router lists apart from the texts and decoders) would make the span the plain sum
  of what is used at once (about 6.1 MB plus one hole of 4.3 MB), and could take the size down to about
  10 MiB; it needs board runs.
- **The diff from an older stored directory at the start** stays unmeasured on the board: it needs a
  store copy from within the cache's diff window (a few hours), for example `dirsave` of tor_dir right
  after `sdseed`, or a card copy, taken a few hours before the run.

Time: 21:40 to 23:35 (1 h 55 min) of the 3 hours.
