# #151 results: board series for r150a (generation tags), L and A, no archive

Desk board COM8 only, 2026-12-19, 16:35 to about 17:15 (about 40 min of 1 h 30 min). Image r150a
(`D:/t150/desk-r150a/build/sg_desk_device.bin`, SHA-256 `dfef4147...0744198a`, checked before installing), installed with `--hold`,
settings as r145a plus generation tags. First boot to READY in 66 s (warm), no panic, no stack overflow. Runners:
[`series151.py`](../../experiments/arti-p4-desk/series151.py), [`sum151.py`](../../experiments/arti-p4-desk/sum151.py),
[`leak151.py`](../../experiments/arti-p4-desk/leak151.py) (copies of the #147 ones, label r150a, fifteen cycles),
[`gens150.py`](../../experiments/arti-p4-desk/gens150.py) for the `SG150 gen` rows; `run092.py` boot budget 225 -> 228 (224 used; this
series 1 cold and 2 warm starts, all booked). No code changes except scripts. Captures stay private. COM8 is back on r113a with `--hold`.

## L: 15 cycles of stop, wipe, start (one warm boot)

Every cycle reached READY (35 s). Then `torwipe` while Tor runs: **refused** (rc 259).

| Cycle | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| region_left blocks | 439 | 476 | 477 | 479 | 520 | 511 | 515 | 539 | 545 | 545 | 571 | 577 | 577 | 603 | 607 |
| region_left bytes (k) | 55.6 | 37.2 | 36.4 | 36.7 | 120.7 | 40.6 | 40.2 | 42.1 | 41.4 | 40.4 | 42.4 | 46.9 | 45.7 | 47.9 | 47.8 |
| Rust heap blocks | 1669 | 1667 | 418 | 3191 | 2928 | 1974 | 1994 | 1995 | 1876 | 1767 | 1765 | 537 | 3168 | 3382 | 2607 |
| Internal RAM free (k) | 245.5 | 245.6 | 250.6 | 244.7 | 244.5 | 245.9 | 246.0 | 245.9 | 245.5 | 245.5 | 245.5 | 250.7 | 244.6 | 245.3 | 245.9 |
| `chan_log` dropped | 3 | 3 | 3 | 3 | 3 | 3 | 3 | 3 | 3 | 3 | 3 | 3 | 3 | 3 | 3 |

Internal RAM: flat, lowest 236,808 in every row. `chan_log` is dropped at every stop (3 records), so the channel-log fix works;
it was not the (only) leak. Rust heap blocks vary between 418 and 3,382 with no trend (they depend on what Tor holds at that moment).
Region peak 7,068,568 (margin 931,432), largest free lowest 868,352, refused 0, escaped 0, `rust_outside` 0, stacks outside 0, foreign
exact rows 0 (inexact max 544), task-wdt 0, card-file peak 2, no `dir_save_deferred`. L's boot made no save (no refresh).

**Survivors by start and activity (`SG150 gen`, all at cycle 15, live blocks / bytes; "gen" = the start that made them):**

- Every start from 2 to 14 leaves **one group of about 10 blocks / 124 B, activity `circuit`** (gens 6, 9: 14 / 204 and 12 / 152; gen 12:
  13 blocks / 10,400 B, one block of about 10 KB; gen 2 also 1 `none` block of 12 B). Each group is **flat after it forms**, none grows
  later, but one is added per start: this is the growth of `region_left` (about +10 to 12 blocks, +0.12 KB per start; the bytes in the
  table swing with the one-off large groups of cycle 1, 5, 12).
- Gen 1: 137 blocks / 14,700 B (`circuit` 66 / 4,904, `none` 41 / 2,736, `start` 22 / 6,604, `save` 4, `netdir_swap` 2, `decode` 2),
  gen 0: 11 blocks / 244 B (`none`). Both **flat** from their first appearance to cycle 15.
- Old frees (`old_free`): about 290 to 316 per start, `not_listed` 0 every cycle.

So the per-start owner is named by activity, not by cause: a `circuit`-activity set of about 10 small blocks that a stop does not free
(about 12 B each, the size of a Weak/Arc header or a small Vec; not named further here). It is the only surviving group that grows in number.

## A: cold start without load, with its save

READY at ready_ms 137,074 (runner wait 104.4 s). The clock came **from the relays** (`clock_set`: 3 guard sources, no PC time, no fallback).
`dir_saved` 37.1 s after READY (save 37,456 ms, 9,948 microdescs; save heap peak 5,915,707). Region peak 7,057,064 (margin 942,936),
largest free lowest 688,128, refused 0, escaped 0, `rust_outside` 0, stacks outside 0, foreign exact 0 (inexact max 8,192), internal RAM
lowest 234,908, task-wdt 0, card-file peak 2, no stack overflow, no panic, no unexplained boot, no `dir_save_deferred`.
Peaks by activity: `start` 3.89 MB, `circuit` 3.81 MB, `decode` 2.20 MB, `netdir_build` 1.39 MB, `store` 1.19 MB, `save` 1.18 MB.

## Archive check (no build)

The 0.145.0 archive (`libsimplego_tor-0.145.0-esp32p4-idf6.1.1.a`) **contains the tor-chanmgr lab channel log**: symbols
`tor_chanmgr::lab::LOG`, `lab::Log`, `lab::ChanObs` with the VecDeque `push_back`/`pop_front`/`extend` code (28 `ChanObs` symbols in the r150a
ELF, 17+ in the archive). It does **not** contain `tor_chanmgr::lab::end_session` (r150a's ELF has it, with `note`, `built`, `snapshot`). The
Phone's 0.145.0 archive therefore carries the log (64-record cap) but never drops it at a session's end.

## Expected values

| Expected | Result |
| --- | --- |
| `region_left` flat after cycle 2 (256 B, 4 blocks) | **FAIL**: 476 -> 607 blocks, 37.2 -> 47.8 KB |
| Rust heap blocks flat (4 blocks) | **FAIL as stated** (418 to 3,382, noisy, no trend) |
| internal RAM flat | PASS (lowest 236,808) |
| refused 0, escapes 0, `rust_outside` 0, foreign PASS | PASS in L and A |
| no stack overflow | PASS |
| A READY with clock and save | PASS |

## Archive

**Not built.** Two expected values fail; 0.145.0 stays pinned on main. Open: the remaining per-start `circuit` group (about 10 blocks,
124 B) is not freed by a stop; the channel-log drop fixed nothing visible in `region_left`.

## Time and boots

About 40 min of 1 h 30 min. Boots: first (install, `comreset`, warm) 1, A cold 1, r113a restore (no run). Budget 226 of 228.
