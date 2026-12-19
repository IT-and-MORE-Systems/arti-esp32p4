# #138 results: board series for r137a (#137)

COM8 only (COM14 not touched), 2026-12-18, local time UTC+1, 11:59 to 13:03 (about 1 h 04 min of the 2 h). Image **r137a**
of [#137](137-leak-large-sync-eta-results.md) (SHA-256 `43a53c6eb85cb2c5bbff26d33d34e7d656598bde78eed19d057818c4a9927d4f`,
checked before staging and the install; settings as r135a). No code changes: runner
[`series138.py`](../../experiments/arti-p4-desk/series138.py) (from `series136.py`: label r137a, leak plan with ten cycles,
the console's raw-capture fallback now also finds a `ready` row cut by another task's print after `torgo`, `torupdate`
or `torarenastop`), summarizer [`sum138.py`](../../experiments/arti-p4-desk/sum138.py) (region row's new keys `dma`, `refusal`,
`sync`), boot ledger cap 214 in `run092.py`. 1 MB = 10^6 bytes. Captures stay private.

## Result

| | |
| --- | --- |
| Cases | O (first boot), A, C, B, D, L all ran in order. No panic, no stack overflow, no unexpected boot, no boot loop. Boots: 2 cold (A, B), 2 warm (O, D); L's ten restarts are in D's boot |
| Region peak | **Below 8,000,000 B in every case**, highest **7,410,268 B** (B), margin 589,732 B |
| Refused, escapes, `rust_outside` | 0 in O, A, B, D, L. **FAIL in C: 5 refused, 5 escaped (625,664 B in all, 335,872 B live at most), `rust_outside` max [73,728, 2, 335,872]**; last refused request 262,144 B with the region's largest free block at that moment **98,292 B** (raw); class-miss events 0, refusals a free block could hold 0 |
| Stacks outside | 0 in every case |
| Foreign verdict | **PASS in every case** (0 in every exact row: O 28, A 58, C 35, B 70, D 18; L see section 5) |
| No stack overflow | Met |
| Every save done | **Met**: A about 45 s after READY, C **349 s after the request** (inside 15 min after the refresh), B about 261 s after READY. D: no save due |
| Region peak < 8,000,000 B | Met |
| Internal RAM lowest above #136's in A and B | **Met in every case**, A +34.5 KB, B +43.2 KB (table) |
| Internal RAM flat over L's cycles (within 2 KB after cycle 1) | **FAIL**: lowest 241,852 (cycle 2) to 233,436 (cycle 10) B, free after each stop 253,800 to 244,480 B: **-1,036 B per cycle, -9,320 B over cycles 1 to 10** (#136: -2.1 KB per cycle) |
| Region leftovers over L | **Growing** (known open leak): 440 to 813 blocks left; condvars +9 per cycle (section 5) |
| Request of 128 KiB or more in the rows | **Seen** in A, B, C, D, O (section 1) |
| `torwipe` while Tor runs | **Refused** (rc 259, 8 threads alive, 0 B wiped), Tor stayed running |
| Archive 0.137.0 | **Not built** (C's refusals and escapes, L's internal RAM fall, large requests seen). 0.127.0 stays pinned |

## 1. The cases

Region peak is `peak_boot` (per boot). C shares A's boot, L shares D's. Card files peak 2 in every case.

| Case | Run | READY / refresh | Saved | Region peak | **Margin** | Largest free, lowest | Refused / escapes / `rust_outside` | Internal RAM lowest (#136) | wdt |
| --- | --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| **O** first boot, warm | t138a | READY 63.0 s after boot | not waited | 7,147,344 | **852,656** | 851,968 | 0 / 0 / 0 | 241,256 (210,120) | 0 |
| **A** cold, no load | t138b | READY **96.5 s** after `torgo` (#136: 101.1) | **yes, about 45 s** after READY (rows at 165.6 s and 190.5 s boot time, READY 130.0 s) | 6,758,860 | **1,241,140** | 819,200 | 0 / 0 / 0 | 239,532 (205,008) | 0 |
| **C** refresh, load, request 12:16:19 (16 min past) | t138c | request at boot ms 701,620, **READY again at 823,378 (121.8 s)** | **yes, 349 s after the request** | 7,409,108 | **590,892** | 79,872 | **5 / 5 / [73,728, 2, 335,872] (FAIL)** | 221,896 (186,736) | 0 |
| **B** cold, load | t138d | READY **656 s** after `torgo` (#136: 345.1), 2 blocked rows at ms 352,216 | **yes, about 261 s** after READY | 7,410,268 | **589,732** | 319,488 | 0 / 0 / 0 | 220,796 (177,596) | 9 |
| **D** warm from B's save | t138e | READY **38.0 s** after boot | no save due | 5,943,112 | **2,056,888** | 1,835,008 | 0 / 0 / 0 | 243,300 (216,260) | 0 |
| **L** ten stop/wipe/start cycles on D's boot | t138f | each to READY (first 35.1 s) | - | 5,997,516 | **2,002,484** | 1,769,472 | 0 / 0 / 0 | 232,480 at the end (211,752) | 0 |

- C's window: A's consensus was valid-after 11:00 local, so the 12:00 consensus was the refresh's (one run, no wait).
  READY again came 121.8 s after the request (#136: 352 s). 5 refusals came during the refresh, with the
  region's largest free block down to 79,872 B at its lowest: Tor's code path, recorded as measured, not fixed.
- Requests of 128 KiB or more: the region row's `large_last` (the requests of 256 KiB or more it keeps) showed, per case:
  O/A/D values between 262,144 and 671,744 B (e.g. 335,872, 407,950, 499,785, 524,288, 671,744); A 453,632 to 459,520 B
  nine times; B 25 values from 262,144 to 671,744 B; C 262,144 B (the refused one). `large_refused` 0 everywhere. So
  #137's "no request of 128 KiB" is **not met on the board**; they came from Tor's streaming/decode paths in a cold or warm start.
- Card-file peak 2 in every case. `dir_save_deferred`, `dir_save_error`, `tor_failed`: none.
- B's 9 task-watchdog reports (#136: 8): the idle task under the #115 load. B was slower than in #136 (656 s against
  345 s from `torgo` for the same load); not examined (no code change).
- `region.dma` (made in the region, left to ESP-IDF, bytes live): A 4,443, B 9,024, C 5,082, D 317 made in the region, 0 left
  outside, 0 B live at the reads. `region.refusal` before C: [0, 0, 0, 0].

## 2. Expected values

| Expected | O | A | C | B | D | L |
| --- | --- | --- | --- | --- | --- | --- |
| Refused 0 | PASS | PASS | **FAIL** (5) | PASS | PASS | PASS |
| Escapes 0 | PASS | PASS | **FAIL** (5) | PASS | PASS | PASS |
| `rust_outside` 0 | PASS | PASS | **FAIL** | PASS | PASS | PASS |
| Stacks outside 0 | PASS | PASS | PASS | PASS | PASS | PASS |
| Foreign verdict | PASS | PASS | PASS | PASS | PASS | PASS |
| No stack overflow | PASS | PASS | PASS | PASS | PASS | PASS |
| Save done | not waited | PASS | PASS | PASS | none due | - |
| Region peak < 8,000,000 B | PASS | PASS | PASS | PASS | PASS | PASS |
| Internal RAM lowest above #136 | PASS | PASS | PASS | PASS | PASS | PASS |
| Internal RAM flat over L | | | | | | **FAIL** |

## 3. ETA

Per start: the estimate against the real time to READY, longest run of equal values (`SG133 eta`, every 5 s).

| Start | Rows | Longest equal run | First estimate vs real left | Error by phase (estimate minus real, mean / worst) |
| --- | ---: | ---: | --- | --- |
| O warm | 11 | 1 | 27 s vs 54 | stored -21 / 27, certs -17, first_circuit +4 / 23, relay_connect +13 |
| A cold, no load | 17 | **0** | 342 s vs 87 (first row only; the loaded table) | consensus +36 / 255, certs +4, microdescs +10 / 20, relay_connect +3 |
| B cold, load | 119 | **26** | 346 s vs 644 | clock -298, consensus -238 / 304, **blocked 27 rows at 65,535 (no estimate)**, certs +3, microdescs +54 / 107, first_circuit +6, relay_connect +4 |
| D warm | 5 | 0 | 26 s vs 25 | stored +8 / 15, certs +12, relay_connect +12 |

A's quiet table settled after its first row; the first estimate (342 s) was the loaded table's, 4 times too high.
B's 26 equal values are the 27 `blocked` rows: its start was blocked (2 blocked rows by the phase row) during the
consensus/microdescriptor phases under load, the estimate gave no figure (65,535) for about 130 s and the real time left
was underestimated by about 240 s in the consensus phase. C (a refresh) printed no `eta` rows.

## 4. Stack high-water, watchdog, foreign

No stack overflow or protection fault in any run (`overflow` 0). Stacks outside the region 0. Foreign verdict PASS:
exact rows 28 / 58 / 35 / 70 / 18 with 0 nonzero in O / A / C / B / D (inexact 7 / 30 / 12 / 42 / 6, counted not judged).

## 5. L: the leak trace

Ten times `torarenastop` (stop, wipe, start) on D's boot, each to READY; all rc 0, `intact` 1, `not_wiped` 0, `threads_alive` 0.
After each stop (internal RAM from the `mem` row; `left` from `region_wipe`; `sync` the region's live mutexes and condvars
after the stop, made outside the region 0, busy destroys 0 in every row):

| Cycle | Internal free after stop | Internal lowest | Region left: blocks / bytes | Live mutexes / condvars | Region used after the start | Rust heap |
| ---: | ---: | ---: | ---: | --- | ---: | --- |
| 1 | 253,800 | 243,300 | 440 / 33,288 | 57 / 17 | 99,932 | n/a |
| 2 | 252,764 | 241,852 | 507 / 39,560 | 57 / 26 | 106,040 | n/a |
| 3 | 251,780 | 240,840 | 536 / 41,732 | 57 / 35 | 108,352 | n/a |
| 4 | 250,780 | 239,824 | 563 / 44,116 | 57 / 44 | 110,908 | n/a |
| 5 | 249,780 | 238,692 | 616 / 49,672 | 57 / 53 | 116,532 | n/a |
| 6 | 248,792 | 237,736 | 642 / 51,792 | 57 / 62 | 118,760 | n/a |
| 7 | 247,524 | 237,468 | 685 / 56,372 | 57 / 75 | 123,512 | n/a |
| 8 | 246,520 | 235,400 | 736 / 60,252 | 57 / 84 | 127,596 | n/a |
| 9 | 245,532 | 234,292 | 764 / 63,748 | 57 / 93 | 131,212 | n/a |
| 10 | 244,480 | 233,436 | 813 / 146,740 | 57 / 102 | 132,652 | n/a |

(Rust heap blocks were not separately printed by this runner: the region row's used bytes after each start stand for them.
Over cycles 2 to 10 the region-used figure grows by 26,612 B, 3.3 KB per cycle, 30 blocks to 60 blocks per cycle.)

- **Internal RAM falls 1,036 B per cycle on average** (-9,320 B from cycle 1 to cycle 10), half #136's 2.1 KB. Mutexes and
  condvars are no longer in internal RAM (`mutex_outside` / `cond_outside` 0), so the fall is another internal user: not pinned.
- **Mutexes after a stop stay at 57; condvars grow by 9 per cycle** (13 in cycle 7): the condvar leak is the one #137's
  reading suspected; now in the region (104 B each, about 0.94 KB per cycle), where it shows as left blocks.
- Left blocks grow by 27 to 67 per cycle (cycle 10: +49 blocks and **+83 KB** in one step, 146,740 B). The size histogram of the
  first 64 left blocks (the row keeps 64) stays within 3,012 to 4,532 B: 26 to 30 blocks of 12 B, 4 to 7 of 16 B, 3 to 9 of
  20 B, 7 to 13 of 100 B, 3 to 8 of 104 B, one 548 B, a 1,024 B block in cycles 3, 5, 7, 9, a 128 B or 136 B block now and
  then. The growth is in blocks past the sample, so the histogram does not show their sizes. After cycle 10, the second
  `region_left` read with Tor running (the `torwipe` ask, rc 259) lists 3,790 blocks (live Tor data, 25,600 B largest).
- `torwipe` while Tor runs: refused, 8 threads alive, `intact` 0, 0 B wiped, Tor stayed READY.

## 6. Archive

Not built. The expectations not met besides the known region leak: C refused 5 and escaped 5 requests (a Tor-code fault,
recorded, not fixed), internal RAM falls 1,036 B per cycle over L (limit 2 KB over cycles 1 to 10: 9.3 KB), requests of 128 KiB
or more still occur. 0.127.0 stays pinned.

## 7. Boots and ledger

| Ledger | Run | Boot |
| --- | --- | --- |
| 211 | t138a | O: install r137a `--hold`, `comreset`, warm from the card (warm 1) |
| 212 | t138b | A: `sdformat16`, `torphone warm 12288`, `torgo` (cold 1) |
| - | t138c | C: refresh on A's boot |
| 213 | t138d | B: as A under the load (cold 2) |
| 214 | t138e | D: warm from B's save (warm 2) |
| - | t138f | L: ten restarts on D's boot |

COM8 was left on **main's normal image (r113a), installed with `--hold`** (identity, 32 MiB flash, `nvs_keep`, phy_init and
the core NVS unchanged). Guard state and eFuses untouched. Cold starts cleared only the desk card's stored directory.
Time used: 1 h 04 min.
