# #114 results: the region's fixed layout, 7 MiB, the save after a cold start, the total budget

Assignment: [#114](114-arena-layout.md). COM8 only (COM14 not touched), core `2b814e1` (read only), desk
images r114a (first build) and r114b (the save rule fixed, section 4), both with r113e's settings
(XIP off, exit path off, the home relay's onion, Tor's threads at priority 2, Phone-like heap,
region **7 MiB**). Numbers: [`evidence/runs-114.json`](../../experiments/arti-p4-desk/evidence/runs-114.json).
Lab changes: `lab114.patch` against "lab113 state (start of #114)" and `lzma-rs-lab114.patch`.
1 MB = 10^6 bytes, 1 MiB = 1,048,576 bytes. Times of day are UTC.

## Result

| | |
| --- | --- |
| Layout | **one text place** (requests of 2 MiB or more; the region minus the list places: 4,456,448 B) and **two list places** of 1,441,792 B (requests from 1 MiB to 2 MiB); one block per place, growth and shrink in place; routed by size |
| Region size | **7,340,032 B (7 MiB)** = text 4 MiB + lists 2 x 1,441,792 B + 262,144 B margin (12 MiB in #113) |
| One large text at a time | **yes** in every run: 0 refusals because a place was taken (`busy_refused`), text blocks never overlapped (section 1) |
| Download buffer | no 4 MiB first guess with a region: opens at 2 MiB, grows in 64 KiB steps in place; a cold start's consensus took **3,670,016 B** (text 3,639,398 to 3,644,406 B) |
| Save rule | **2 MiB free and a free block of 768 KiB** outside the region (was 5 MiB free); measured need 1,561,852 to 1,595,103 B |
| Save after a cold start (proof) | r114a: **FAIL** (my rule read the wrong field, section 4); r114b: **saved 18 s after READY** (t114k), and **the next start was warm** (t114s: generation 1 loaded, READY 29.3 s) |
| Region peak | 4,854,638 to 4,861,326 B at a start; **6,070,598 B** during a refresh (2 lists + 1 text); refusals **0** in all runs |
| Start ceiling (normal heap only) | **11,648 KiB (11,927,552 B)** = start peak 10,810,046 B + 10 % |
| Total for Tor (cold, worst case) | **19,425,672 B** = region 7,340,032 + normal heap 10,858,616 + C heap 96,528 + stacks 1,130,496 (section 6) |
| Archive 0.114.0 | 63,751,184 B, SHA-256 `80063b3d7d9a258ba1e545195de5e63874f064b40dab6eb6416d798d92929b13`; Phone link check **PASS** (build only) |

## 1. The layout (step 1)

`sg_tor_arena.c` no longer lays a TLSF heap (`multi_heap`) over the region. It cuts it into three
places, each holding one block at a time:

| Place | Size at 7 MiB | Takes | Holds (measured) |
| --- | --- | --- | --- |
| text | region - 2 x list = **4,456,448 B** | requests of **2 MiB or more** | the stored consensus text read at the start (3,641,456 / 3,644,406 B, `tor-dirpre`), a download's decoded body (3,670,016 B while it grows, 3,639,398 to 3,644,406 B after), a diff's result (3,662,308 B reserved, 3,639,398 B after) |
| list A, list B | **1,441,792 B** each (`SIMPLEGO_TOR_ARENA_LIST_BYTES`) | requests from the threshold (1 MiB) to 2 MiB | the router lists (1,215,240 to 1,216,920 B): one at rest, the old and the new one during a refresh (2,431,200 B at once) |

- **Routing is by size**, which is safe here: every text the directory holds is 3.6 MB or more and
  every list is about 1.2 MB, and the growing download text opens at 2 MiB (section 2) so it never
  passes through a list place. A block whose new size belongs to the other kind of place moves there
  when that place is free (copy, inside the region): a 1 to 2 MiB diff decoded into the text place
  would move to a list place; if none is free it stays where it is when it fits, else the request is
  refused. A region block shrunk below the threshold moves to the normal heap if that has room (a
  small diff never keeps the text place). A block grows in place up to its place's size (no copy).
- **A block that does not fit its place, or finds it taken:** refused (null), recorded as a short block,
  the start ends with **BLOCKED reason 6**; the request never goes to the normal heap or to another
  place; every such site asks fallibly (#112), so no abort. Host test `arena_114` (a pretended region
  with the same places): a second text and a third list refused with the normal heap unchanged, growth
  beyond the place refused with the old block kept, a 1.4 MB text moving to a free list place, a
  normal block growing to 2 MiB moving to the text place, a 33,059 B block leaving the region, the
  ceiling ignoring the region, the region empty after the drops and at the next start, and a 3.2 MB
  text decoded with step growth (capacity below text + 64 KiB). PASS.
- **Only one large text at a time: verified.** The text place holds one block, so a second text would
  have been refused (`busy_refused`, and BLOCKED reason 6): **0 in every run** (warm, two cold, the
  older store, the refresh), and the region's block history shows the texts one after the other:
  t114o stored text 1.2 to 7.4 s, diff result 633.1 to 652.5 s; t114k download 38.0 to 63.4 s. In the
  code the texts are (a) the stored consensus text, freed after its parse before any download starts;
  (b) a download's decoded body, which is the text parsed and then handed to the store, whose worker
  deflates it and frees it; (c) a diff's result: the diff itself (26,414 B on the board) stays in the
  normal heap (below 256 KiB it never enters the region, and a larger one leaves the text place when
  it is shrunk), and only one consensus download runs at a time. No moment with two was seen or found.

## 2. The download buffer (step 2)

- **Where Arti knows the size it is reserved exactly:** an LZMA stream that declares its decoded size,
  an identity or deflate body (joined from its 64 KiB pieces into one block of the received size, #084,
  unchanged). Tor's `x-tor-lzma` streams declare none (the encoder streams), and Content-Length is the
  compressed length, so for the consensus there is no known decoded size.
- **Otherwise, with a region:** no first guess (it was 4 MiB); the vector grows by 25 % while small, opens
  at 2 MiB (the text place) once it passes 256 KiB, then grows in **64 KiB steps in place** (no copy,
  `lzma_decompress_into_grow` with `text_place::grow_to`); `shrink_to_fit` at the end stays in place.
  On the board: 3,670,016 B at most for a 3,639,398 to 3,644,406 B consensus.
- **The diff's result** was reserved at the upper bound (base + every inserted line, nothing removed),
  which for a diff over many hours can pass the text place; with a region it is reserved at the base's
  size plus 64 KiB and grows in 64 KiB steps, fallibly (3,662,308 B on the board).
- The one-shot LZMA path (a consensus) does the same; zstd, deflate and identity are unchanged.
- **Without a region** (`text_place` off) every path is as 0.113.0 (the 4 MiB guess, the upper bound).
- **No check changed:** the decoders' limits and errors, the diff's header, base digest, command order,
  line numbers, size rule and result digest, and every later check are the same code. Host tests:
  tor-consdiff 17 (new: the streamed apply with steps, against Arti's own path, also with about 200 KB
  of replaced lines), p4-tor `xz_099`, `lzma_window_112`, `store_103`, `pack_109`, `stop_load_107`. No
  request code changed: the request headers are byte-identical to stock Arti.

## 3. Region size (step 3)

| | Bytes |
| --- | --- |
| Largest text block measured | 3,670,016 (a cold start's download while it grew) |
| Largest list measured | 1,216,920 |
| Text place needed | 4,194,304 (4 MiB: 524,288 B or 14 % above the largest text block) |
| List places | 2 x 1,441,792 = 2,883,584 (each 18 % above the largest list) |
| Margin | 262,144 (256 KiB, given to the text place) |
| **Region** | **7,340,032 (7 MiB, a multiple of 64 KiB)**, `SIMPLEGO_TOR_ARENA_MIN_BYTES` |

- Most in the region at once: **6,070,598 B** (t114o, a diff while READY: 2 lists + the diff result);
  at a start 4,854,638 to 4,861,326 B. The layout needs no room for fragmentation: each place holds one
  block, and the 7 MiB passed every case. #113's 12 MiB was span, not use.
- The smallest region accepted is two list places plus 2 MiB (4,980,736 B); a larger one enlarges only
  the text place.

## 4. The save after a cold start (step 4)

- **What a save needs, measured** (`save_heap`, Tor's heap before the snapshot is taken and at the
  save's peak): **1,561,852 B** (t114o) and **1,595,103 B** (t114k) above Tor's heap before it; after
  the save Tor's heap was 1.8 to 2.6 MB below its level before it (the texts that waited for it). Its largest blocks are the snapshot
  vector and the stable sort's scratch of it, **64 B per stored microdescriptor each** (725,504 B for
  the 11,336 of these stores), the index (64 KiB + 48 B per microdescriptor, about 0.6 MB) and the
  64 KiB chunk and block buffers. Nothing of it reaches the threshold: none of it would go to the region.
- **New rule** (`board_smp.rs`, the snapshot thread): save when PSRAM outside the region has
  **2 MiB free** (the need plus 0.4 MB for the rest of the system meanwhile) **and a free block of
  768 KiB** (the snapshot vector with room). It replaces the fixed 5 MiB of #088.
- **The region's free space is not lent to the save:** a refresh can start while a save runs (the
  snapshot thread saves after each update, the next update can come at any time) and needs the text
  place and a list place; and the save's blocks are below the threshold anyway.
- **First try (r114a): FAIL.** My rule took the second value of `board::psram()` for the largest free
  block; it is the lowest free PSRAM since boot (the Phone-like heap's making brings it near 0), so the
  save waited for ever: t114c (cold) READY, no save in 10 minutes with 4,970,204 B free and a free block
  of 983,040 B outside the region. Kept as measured. Fixed in r114b (the third value, as the start's own
  room check already read it), and the archive was built again with it.
- **Proof (r114b):** t114k, a cold start on the Phone-like heap: READY 94.1 s after `torgo`, **saved 18 s
  later** (generation 1, the 00:00 consensus; before it 4,641,412 B free, largest block 983,040 B;
  lowest free outside the region sampled 3,372,428 B), then **t114s** (soft restart): **loaded generation 1,
  warm start, READY 29.3 s**. t114o also saved after its diff (generation 37) with 5,959,364 B free.

## 5. Board runs (step 5)

Phone-like heap outside the region in every run: 16,712,012 B free, largest free block 983,040 B at
boot. Times since boot; for the cold starts the boot held for `torgo` (marker gone after `sdformat`).

| Run | Image | Start | Result | Region peak | Normal heap peak | Time to READY | Saved |
| --- | --- | --- | --- | --- | --- | --- | --- |
| t114w | r114a | **warm** (store of 22:00, 1 h 21 min old, still valid; no download) | READY | 4,857,416 | 9,239,657 | 26.9 s | no: nothing newer came (watched 7.4 min) |
| t114c | r114a | **cold** | READY | 4,854,638 | 10,400,980 | 93.2 s after `torgo` | **no: FAIL** (the rule's wrong field, section 4) |
| t114o | r114b | **older stored directory** (`sdtodir` copy of 22:00, `sdseed`; 1 h 50 min old) | READY | 4,857,416 at the start | 9,233,930 at the start | 27.6 s | yes, after the diff below (generation 37) |
| t114o | r114b | **refresh**: `torupdate` while READY, 10.5 min after the start | **diff** applied (26,414 B, base 22:00, 23.7 s) | **6,070,598** | 10,079,714 (with its save) | - | yes |
| t114k | r114b | **cold** | READY | 4,861,326 | 10,858,616 (10,810,046 to READY) | 94.1 s after `torgo` | **yes**, 18 s after READY |
| t114s | r114b | **warm from t114k's save** | READY | 4,861,326 | 8,889,081 | 29.3 s | no: nothing newer (the store was minutes old) |

- **The older directory:** the newest older copy I could make was the card's own store, copied into
  tor_dir on the board (`sdtodir`, a new lab command, the reverse of `sdseed`: tor_dir only, never
  tor_state or NVS) at about 23:28 and put back on the card with `sdseed` at about 23:44. At the start nothing was downloaded:
  the stored consensus (22:00) was no longer fresh but still valid, and Arti's own schedule had not
  come in 10.5 minutes. On `torupdate` the cache sent a **diff** (26,414 B, from 22:00 to 23:00), which
  was applied while READY: that is also the refresh case. (#113's 61-hour copy got a full consensus.)
- Every run: lowest largest free block outside the region 983,040 B; no refusal, no BLOCKED, no panic,
  no abort line, no watchdog line, no unexplained restart. The region was empty (0 B, 0 blocks) after
  each of the three cancels before the card operations (t114c, t114x, t114k).
- First circuit: 16.1 to 16.5 s (warm), 107.7 to 108.8 s since boot (cold, about 80 s after `torgo`).

## 6. Total budget for the Phone (step 6)

What the Phone must keep for Tor: the region (reserved for good) plus, outside it, Tor's normal heap at
its peak, the archive's C heap at its peak, and Tor's thread stacks (PSRAM, not heap).

| Case | Run | Region | Normal heap peak | C heap peak | Thread stacks | **Total** | Outside the region |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold start, with its first save | t114k | 7,340,032 | 10,858,616 | 96,528 | 1,130,496 | **19,425,672** | 12,085,640 |
| Warm start | t114w | 7,340,032 | 9,239,657 | 248 | 1,130,496 | **17,710,433** | 10,370,401 |
| Start from an older directory | t114o | 7,340,032 | 9,233,930 | 248 | 1,130,496 | **17,704,706** | 10,364,674 |
| Refresh (a diff while READY, with its save) | t114o | 7,340,032 | 10,079,714 | 96,112 | 950,272 | **18,466,130** | 11,126,098 |
| At rest after READY | t114w | 7,340,032 | 7,636,326 | 0 | 917,504 | **15,893,862** | 8,553,830 |

- **Thread stacks** are the configured sizes (code), not measured use: at a start all of Tor's
  threads at once as an upper bound (runtime 4 x 200 KiB, main 48 KiB, snapshot 48 KiB, the start's
  load threads 48 + 48 + 64 KiB, the LZMA decoder 32 KiB, hashing 16 KiB = 1,104 KiB); for a refresh
  the runtime, main, snapshot and decoder (928 KiB); at rest the runtime, main and snapshot (896 KiB).
- **Normal heap at rest:** 7,046,743 B (after a refresh) to 7,636,326 B (warm).
- **Against #113** (12 MiB region): 5 MiB less reserved; the cold start's normal heap peak was
  10,173,060 B there (no first save, which the region of #113 never let run) and 10,400,980 to
  10,858,616 B here (the higher one includes the first save).
- Cross-check, PSRAM outside the region (30 s samples, includes the desk device's own use): lowest
  free 3,372,428 B (cold, during its save), 6,662,512 to 6,968,128 B (warm), 4,818,344 B (refresh).

**Start ceiling to set (normal heap only): 11,648 KiB (11,927,552 B)** = the highest normal-heap peak
of a start up to READY (10,810,046 B, t114k) plus 1,117,506 B (10 %), rounded to 64 KiB. The ceiling
ends at READY; the first save after a cold start then took the normal heap to 10,858,616 B. The lab
images ran with 12,288 KiB; no run crossed 11,648 KiB.

## 7. Archive 0.114.0 (step 7)

- **0.114.0**: 63,751,184 B, SHA-256 `80063b3d7d9a258ba1e545195de5e63874f064b40dab6eb6416d798d92929b13`,
  pinned in `components/simplego_tor/prebuilt/archive.cmake` (built after the save rule's fix; a first
  0.114.0 built before it, `c6fd6b56...`, was replaced and is not pinned). Production profile (`board`,
  no `lab`): no `sgtor_lab_*` export; it imports eight `sgtor_arena_*` functions of `sg_tor_arena.c`
  (new: `sgtor_arena_text_min`).
- **Phone link check (build only): PASS** ("pinned archive 0.114.0 (SHA-256 checked)", build complete).
- **API changes against #113 (not merged):** `SIMPLEGO_TOR_ARENA_MIN_BYTES` 12 MiB -> 7 MiB; new
  `SIMPLEGO_TOR_ARENA_LIST_BYTES` (1,441,792); `simplego_tor_arena_stats_t` gained `text_len`,
  `list_len`, `text_peak`, `list_peak`, `busy_refused` (appended); `largest_free` is the largest free
  place; the smallest accepted region is 4,980,736 B (was the threshold plus 64 KiB). The frozen
  transport API and `simplego_tor_status.h` are unchanged. `sg_tor_arena.c` no longer uses `multi_heap`.
- **Docs:** `docs/integration-phone.md` section 15 (layout, 7 MiB, save rule, the budget table, the
  ceiling, the API changes); section 14 kept, with a pointer to 15.

## Checks

| Check | Result |
| --- | --- |
| p4-tor `arena_114` (new, replaces `arena_113`) | PASS |
| tor-consdiff lib (with the new step test) | 17 pass |
| p4-tor xz_099, lzma_window_112, store_103, pack_109, stop_load_107 | PASS |
| Board: one text at a time (`busy_refused`) | 0 in every run |
| Board: region empty after a cancel | PASS (3 of 3: 0 B, 0 blocks) |
| Phone link check with 0.114.0 | PASS (build only) |
| Privacy check on the diff (`privacy092.py`, base `a68d274`) | PASS: 29 published files, 7,055 needles, 0 failures (private folders 086 to 095 and 101) |

Unchanged: certificates, consensus signatures, lifetime and the device floor, the SHA3 of a stored
consensus, each microdescriptor's SHA-256, the diff's digests and size rule, relay selection, the clock
rule, request headers (no request code changed).

## Boots (budget 10 warm, 4 cold)

| Ledger | What | Booked |
| --- | --- | --- |
| 117, 118 | install r114a, its COM-open reset (t114w) | warm 1, 2 |
| 119 | `sdformat`, `torphone warm` (t114c, cold) | cold 1 |
| 120, 121 | install r114b, its COM-open reset (t114o, the older store) | warm 3, 4 |
| 122 | `sdformat`, `torphone warm` (t114k, cold) | cold 2 |
| 123 | `torphone warm` (t114s, warm from the save) | warm 5 |
| 124 | install r113a (main, normal heap, no region) at the end, port not opened | warm 6 |

**6 of 10 warm, 2 of 4 cold.** No boot loop, no panic. Not boots: `sdtodir`, `sdseed`, the cancels.
COM8 is left on **r113a** (main, normal heap, no region); tor_dir holds the card store of 22:00 (the
`sdtodir` copy); the card holds the 00:00 consensus saved by t114k.

## Follow-ups

- **The save's two large blocks are reserved infallibly** (`Snapshot::of`: the vector and the stable
  sort's scratch, 64 B per microdescriptor each, 725,504 B now). The rule's 768 KiB covers one such
  block up to 12,288 microdescriptors; it does not check for the second. On the Phone-like heap both
  fitted (many free blocks of 983,040 B). Making the export fallible (a reservation that defers the
  save) and the sort in place would remove the abort risk on a heap with a single 0.7 MB hole.
- **The refresh at Arti's own time** (not requested) was not seen: none came within the watch windows
  (the requested one, t114o, was a diff while READY). A second requested refresh in the warm boot after
  the cold start's save would have needed the next hourly consensus (about 45 minutes): not run.
- **The first capture after an install** begins about 9 s into the COM-open boot (the port comes back
  after the reset), so t114w's and t114o's boot rows (`arena_set`) are missing; their region rows every
  30 s and the later boots' `arena_set` (rc 0, 7,340,032 B) show the same region.

Time: 23:52 to 01:24 (1 h 32 min) of the 3 hours.

## Addendum (#114 follow-up): the save cannot abort, archive 0.114.1

Asked after the report: make both large blocks of the save fallible (defer on failure, retry at the
next check, never abort; an in-place sort if it is safe), prove it on COM8 (one save on the
Phone-like heap; one forced failure by a lab switch that defers, then a save at a later check),
ship as **0.114.1**, 60 minutes, at most 2 warm boots and 1 cold start. Everything above stays as
measured, the FAIL of t114c included.

**Process error in step 7 (recorded):** archive **0.114.0 was built twice** under the same version with
different contents (`c6fd6b56...` first, then `80063b3d...` after the save rule's fix). Only the second
was pinned, but a version must never get a second build once a SHA-256 for it exists: the fix should
have shipped as a new version. This follow-up ships as 0.114.1; 0.114.0 stays as pinned before.

### What changed

- **The snapshot vector is fallible** (`tor-dirmgr` `lab_snapshot.rs`, `Snapshot::try_of`): its one large
  block (64 B per stored microdescriptor) is asked for with `try_reserve_exact`; out of memory gives
  `Err(NoMemory)`, not an abort. `try_current()` tells it apart from "no store"; `current()` is unchanged.
- **The scratch copy is gone:** the snapshot is sorted **in place** (`sort_unstable_by_key`) instead of
  the stable sort, which asked for a scratch copy of the whole vector (the second 64 B per
  microdescriptor block, infallibly). No risk to the order: the keys are unique (a flash offset belongs
  to one document, `seq` is the store's own counter), and the digest is added as the last key, so the
  unstable sort gives exactly the stable sort's order. A host test checks that order against #113's
  stable sort on 5,000 entries.
- **The save defers** (`p4-tor` `warm::maybe_save`): on `NoMemory` it emits `dir_save_deferred` (bytes
  asked for, `forced`, count) and leaves the policy untouched, so the snapshot thread's next check (every
  60 s, and right after each directory update) tries again. New counter `DirPolicy::deferred_no_memory`.
  The 2 MiB / 768 KiB rule stays as the first filter.
- **Lab switch:** `sgtor_lab_save_fail(n)` (the next `n` snapshots fail as out of memory), only with
  p4-tor feature `lab`; desk console command `savefail N`. Not in the production archive (checked: no
  `sgtor_lab_*` symbol in 0.114.1).
- `board092.py install --hold`: no reset at the end (the board stays in the ROM loader; no app boot).
- Lab: `lab114.1.patch` against "lab114 state (start of #114 follow-up)" (lab commit `01c950b`).
- No change to the public headers, the transport API, request code or any check.

Host tests: tor-dirmgr `storage::ram` 4 pass (new `snapshot_fails_softly_and_keeps_its_order`); p4-tor
`store_103`, `pack_109`, `stop_load_107` pass.

### Board proofs (image r114c, COM8, Phone-like heap outside the 7 MiB region)

Numbers: [`evidence/runs-114.1.json`](../../experiments/arti-p4-desk/evidence/runs-114.1.json).

| Step | What happened |
| --- | --- |
| Boot (install's COM-open boot, warm) | `savefail 1` sent at the start; card store (the 06:00 consensus, saved by r113a overnight, still valid): no download; **READY 26.5 s** |
| **Forced failure** (36.6 s since boot) | `dir_save_deferred`: "no memory for the snapshot", `forced: true`, 658,368 B asked for (10,287 microdescriptors x 64 B), `deferred_no_memory: 1`; **no abort**, Tor kept running (PSRAM outside the region then 7,041,844 B free, largest block 983,040 B) |
| Next check (about 97 s) | nothing newer to save (the policy's normal answer, no row) |
| `torupdate` (89 s; console reattached, no reset) | a **diff** of 35,009 B (06:00 to 07:00) applied while READY; region peak 6,099,869 B, 0 refused, 0 busy |
| **Save at a later check** (right after the update) | `dir_saved` **generation 5**, the 07:00 consensus, 28.6 s; before it 6,092,376 B free outside the region, largest block 983,040 B |

- **The save that succeeds on the Phone-like heap** is the same `dir_saved` (generation 5).
- **What a save needs now:** 1,383,220 B above Tor's heap before the snapshot (`save_heap` peak minus
  `pre_snapshot`); #114 measured 1,561,852 and 1,595,103 B with the scratch copy. These are different
  moments, so the difference is not exactly the scratch block.
- Normal-heap peak in the boot 9,877,838 B (below the 11,648 KiB ceiling); no panic, no abort, no
  boot without a reason in either capture.

### Archive 0.114.1

- **0.114.1**: 63,755,454 B, SHA-256 `6c80b9286f79e60dd60e52791b4548b609cc3cb2cddc5aad07d026bec2e0745d`,
  pinned in `components/simplego_tor/prebuilt/archive.cmake`. Production profile (`board`, no `lab`), no
  `sgtor_lab_*` symbol, the deferral in it. Built once.
- **Phone link check (build only): PASS** ("pinned archive 0.114.1 (SHA-256 checked)", build complete).

### Boots (follow-up budget 2 warm, 1 cold)

| Ledger | What | Booked |
| --- | --- | --- |
| 125, 126 | install r114c, its COM-open reset (the proofs, one boot) | warm 1, 2 |

**2 of 2 warm, 0 of 1 cold.** The console's reattach (t114g) was not a boot. **COM8:** r113a (main,
normal heap, no region) is written and verified with `--hold`. To stay within the boot budget it was
**not reset into**: the board waits in the ROM loader and runs r113a at its next reset or power-on.
tor_dir and the card are as the proof left them (the card holds generation 5, the 07:00 consensus).

**Also an error of mine:** the first build pair of this follow-up was started with the change in the
lab's copy of `board_smp.rs`, which the build scripts overwrite from `components/simplego_tor/rust`.
Both builds were stopped and run again from the repo file (about 2 minutes lost); no image or
archive came from it. The archive build was also restarted once to gate the lab switch behind `lab`.

Time: 08:24 to 08:57 (33 min) of the 60 minutes.
