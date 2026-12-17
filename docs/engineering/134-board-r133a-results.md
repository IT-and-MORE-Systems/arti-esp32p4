# #134 results: board series for r133a (#133), one region clean

COM8 only (COM14 not touched), 2026-12-17, local time UTC+1, 20:56 to 22:59. Image **r133a** of
[#133](133-region-clean-results.md) (SHA-256 `56566e2ac5114d79eb47b25b621f542b262e79f0cd011321c5da1eba9bf3701c`,
checked before staging and the install; region 8,000,000 B, `SIMPLEGO_TOR_STACKS_133` on, large place off). No code
changes: runner [`series134.py`](../../experiments/arti-p4-desk/series134.py), summarizer
[`sum134.py`](../../experiments/arti-p4-desk/sum134.py), the boot ledger's cap raised by 6 in `run092.py`. Evidence:
[`board-134.json`](../../experiments/arti-p4-desk/evidence/board-134.json) (sizes, counts, times and Tor's thread names
only). 1 MB = 10^6 bytes.

## Result

| | |
| --- | --- |
| Cases | O, A, D, C, B, W, E all ran. No panic, no stack overflow, no unexpected boot, no boot loop |
| Region peak | **Below 8,000,000 B in every case**, highest **7,538,660 B** (C's boot: idle capture and refresh), margin 461,340 B |
| Refused, reserve crossings, escapes | **0 in every case** (#132: 1 to 3 in A, C, E and the first boot) |
| `rust_outside` | **0 in every row of every case** (#132: 200 B in 10 blocks) |
| Tor stacks outside the region | **0** |
| `foreign` 0 with `foreign_exact` 1 in every row | **Not met.** Every exact reading is 0 (0 of the exact rows are not 0), but **some rows in every case have `foreign_exact` 0** (no consistent moment in 64 tries); those rows read from -176 to +192 B and are INCONCLUSIVE |
| Stack overflow | None. Marks in section 4 |
| O reaches READY | **Met**: 55.4 s after boot, from a save about 2 h 05 min old (#132: BLOCKED 6) |
| Every save done | **Not met**: A, B, E saved; **C's refresh did not save in 26 min** (applied, READY again, no `dir_saved`); O showed no save in the 2.5 min after READY |
| ETA moves every row | **Not met** in the cold starts: it stood still for 5 steps (A), 20 steps (B), 19 steps (E) at 34 s (section 5) |
| W: stop, wipe, start in the same boot, `torwipe` refused | **Met** |
| Archive 0.133.0 | **Not built** (expected values not met). 0.127.0 stays pinned |

## 1. The cases

Region peak is `peak_boot` (per boot: C shares D's boot, W shares B's). Largest free block is the lowest value in any
row of the run. Overhead: highest `heap_meta` (TLSF) / highest `frag_permille`. Refused, reserve crossings, escapes,
`rust_outside`: boot counters at the end of the case, all 0. `task_wdt` counts task-watchdog reports.

| Case | Run | READY / refresh | Saved | Region peak | **Margin** | Largest free, lowest | Overhead meta / frag | Internal RAM lowest | `task_wdt` | Card files, peak |
| --- | --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| **O** warm from the 2 h 05 min old save | t134a | **55.4 s** after boot (dir update at 33 s) | not seen in 2.5 min after READY | 7,308,888 | **691,112** | 524,288 | 20,972 B / 827 | 210,444 | 0 | 2 |
| **A** cold, no load | t134b | **99.1 s** after `torgo` | yes, 42 s after READY | 6,952,352 | **1,047,648** | 868,352 | 19,964 B / 670 | 205,296 | 0 | 2 |
| **D** warm from A's save | t134c | **33.0 s** after boot | - | 5,895,020 | **2,104,980** | 1,867,776 | 16,024 B / 313 | 216,600 | 0 | 2 |
| **C** refresh, load, 1st wait (21:07) | t134d | no newer consensus in 20 min: **INCONCLUSIVE** | - | 5,895,020 | 2,104,980 | 1,867,776 | 18,464 B / 378 | 196,352 | 0 | 2 |
| **C** idle capture, 21:29 to 22:04 | t134e | (Tor's own work, no request) | - | 7,460,764 | 539,236 | 393,216 | 20,304 B / 864 | 187,416 | 0 | 2 |
| **C** refresh, load, 2nd wait | t134f, t134g | 2 diff updates; dir update began at the request, **READY again 822 s** later | **no, none in 26 min** (20 min wait plus 5 min look) | 7,538,660 | **461,340** | 393,216 | 19,944 B / 865 | 187,416 | 0 | 2 |
| **B** cold, load | t134h | **365.4 s** after `torgo` | yes, 252 s after READY | 7,307,620 | **692,380** | 352,256 | 22,436 B / 812 | 175,556 | 6 | 2 |
| **W** stop, wipe, start | t134i | **34.0 s** after `torarenastop` | - | 7,307,620 (B's boot) | 692,380 | 458,752 | 21,972 B / 812 | 175,556 | 0 | 2 |
| **E** cold, load, second | t134j | **349.3 s** after `torgo` | yes, 251 s after READY | 7,206,632 | **793,368** | 368,640 | 23,836 B / 821 | 178,792 | 6 | 2 |

Notes:

- **C's second wait started at 22:03:53, 1 min 07 s before the window "5 to 25 minutes past the hour"** (the plan chained
  right after the idle capture; the request itself went out at about 22:04:15). The first wait's request (21:07:50 plus 10 s)
  was inside the window. The refresh was applied (two `diff` updates, 150 requests), so the early request did not stop it.
- C's save: no `dir_saved`, `dir_save_*` or `md_wait` row in t134f or t134g. #132's C saved about 20.5 min after the request
  after a 301 s microdescriptor wait; here 26 min passed. Not examined further (no code change); recorded as **not saved**.
- O's capture ended 2.5 min after READY (the plan watched the start, not the save).
- C's peak (7,538,660 B) is in the boot shared with D; it was reached before the second request (the idle capture shows
  7,460,764 B while Tor ran alone) and grew a little in the refresh. Largest free block 393,216 B lowest, but no request was refused.
- B's and E's `task_wdt` reports (6 each) are in the same count #132 had for E (6) and B (3): the idle task starved under the load.

## 2. Expected values

| Expected | O | A | D | C | B | W | E |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Refused 0 | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| Escapes 0 | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `rust_outside` 0 | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| Stacks outside 0 | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| `foreign` 0 and `foreign_exact` 1, every row | **FAIL** (3 of 11 rows inexact) | **FAIL** (2 of 9) | **FAIL** (2 of 8) | **FAIL** (idle 15 of 84, refresh 10 of 48, 14 of 47 in the 1st wait) | **FAIL** (6 of 27) | **FAIL** (1 of 11) | **FAIL** (10 of 26) |
| `foreign` 0 in exact rows | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| No stack overflow | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| Save done | not seen | PASS | no save due | **FAIL** | PASS | no save | PASS |
| Region peak < 8,000,000 B | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| READY | PASS | PASS | PASS | refresh READY | PASS | PASS | PASS |

Rows are the `SG133 region133` rows of the desk (counted per boot; the archive's `foreign_exact` array in `mem_tor.region`
agrees: no exact row is not 0, and inexact rows occur in every case, 5 to 27 per run). An inexact row is one where
`sgtor_region_foreign()` found Tor's threads allocating in all 64 tries. Its `foreign` then is a reading at
different moments (-176 B to +192 B in this series, 4,096 B once in C's first wait), as in #132's note, and cannot say
whether a foreign block existed. The exact rows (about three quarters) were all 0, including while Tor ran. Inexact rows
cluster where Tor is busy (a sample every 30 s: the start's download phases, updates, saves). This is a measured result
of #133's design, not examined further.

## 3. O: the warm start from an old save

The card still held #132's last save (E's, written about 18:51; the first boot was at about 20:58). Dir loaded with
`stored` 2,277,057 B and compact blocks offered, consensus `valid_after` 18:00 (nearly expired at the start), certificates at 22 s,
the update (newer consensus applied) from 33 s, **READY at 55.4 s**; region peak 7,308,888 B, largest free block lowest 524,288 B,
nothing refused, no escape, no `BLOCKED`. #132 failed this start with `BLOCKED 6` (806,320 B row table of the newer consensus
in one block); the rows' `large_last` now list **only 496,617 B (the slot index read at the start) and 262,144 B** in Tor's
paths, as #133 expected (section 9.1). The assignment said "several hours old"; this save was about 2 h 05 min old, a shorter age than asked for.

## 4. Stack high-water marks against the new sizes

The fewest bytes ever free per Tor thread over the series (`SG131 tor_stacks`; fill pattern = touched bytes, report
only). "x2.62" is #115's ratio (the stack pointer reached 2.62 times the mark once).

| Thread | Stack | Fewest bytes free | Most used | Used x 2.62 | Margin |
| --- | ---: | ---: | ---: | ---: | --- |
| `tor-main` | **16,384** (was 49,152) | 10,272 | 6,112 | 16,013 | **2 % under the stack: the tightest** |
| `tor-dirpre` | **36,864** (was 49,152) | 29,248 | 7,616 | 19,954 | fine |
| `tor-dirsnap` | **36,864** (was 49,152) | 26,576 | 10,288 | 26,954 | fine |
| `tor-dirsnap` | 12,288 | 9,952 | 2,336 | | unchanged |
| `tor-dirsnap` | 204,800 | 189,380 | 15,420 | | unchanged (runtime worker) |
| `tor-rt` | 204,800 | 42,576 | 162,224 | | unchanged |
| `tor-rt` | 32,768 | 25,812 | 6,956 | | unchanged |
| `tor-rt` | 12,288 | 9,908 | 2,380 | | unchanged |

No stack overflow, no stack-guard panic and no boot loop with the three smaller stacks. `tor-main`'s marks are the
same as #132's (6,092 B then, 6,112 B now); its 16 KiB leaves 2.62 x its mark within 2 % of the stack, so no more
cut there. `tor-dirpre` and `tor-dirsnap` marks are **lower** than #132's (13,976 and 13,820 B used then, 7,616 and
10,288 B now); the series ran 5 starts, 3 saves and a refresh without an overflow, which is no proof for other loads.

## 5. ETA (`SG133 eta`, every 5 s while a start runs)

`eta_s` against the real time left to that start's READY row (`SG96 phase ready`, same clock). "Unchanged" is the
longest run of consecutive rows with the same `eta_s`. Rows are in `board-134.json`.

| Start | Rows | Unchanged | What the estimate did |
| --- | ---: | ---: | --- |
| O warm (old save) | 5 | 0 | 26 s at 46 s left, 30 at 41, 32 at 36, 22 at 31, 16 at 26: **too low by 20, 11, 4, 9 and 10 s**; rows 2 and 3 `uncertain` |
| A cold, no load | 18 | **5** | 42 s at 90 s left (50 % too low), 34 s **unchanged for 6 rows** (left 80 to 55 s, 30 s of plateau), 123 s at 44 s left, then 53, 48, 31, 27 and 20 vs 39 to 18 left: a jump above, then close; last rows 7 s at 8 left, 2 s at 3 left |
| D warm | 5 | 0 | 26, 30, 32, 22, 17 s vs 24, 19, 14, 9, 4 s left: too high by 2, 11, 18, 13 and 13 s |
| B cold, load | 63 | **20** | 47 s at 353 s left; **34 s for 20 rows (100 s) while 300 to 208 s were left**, 482 s at 173 s left (3 times too high), then falling to 45 at 58 left and 84 at 48 left; the relay-connect rows grow (5, 5, 9, 12, 14, 17, 19, 22 s) while the real time left falls 42 to 3 s: the "overrun" rule |
| W second start (warm, same boot) | 6 | 0 | as D |
| E cold, load | 61 | **19** | as B: 34 s plateau for 19 rows, 336 s left at the first row |

Judged against "never stands still" and "follows within -20 % / +25 %": **not met in the cold starts**. The
consensus download phase shows a flat 34 s (about #105's measured cold phase time) once its progress rate is no longer
usable; the host test (`test_eta_133`) covered a consensus phase that really takes 120 s, here it took 150 to 300 s.
Warm starts move every row but start 10 to 20 s low. Not changed (Tor's code is not touched in this assignment).

## 6. W: stop, wipe, start in the same boot

On B's running boot (t134i): `torarenastop`, then `torwipe`.

| | |
| --- | --- |
| Wipe after the stop | rc 0, **7,953,644 B wiped in 207 ms**, `not_wiped` 0, `intact` 1, `threads_alive` 0, `escaped_live` 0; 3,876 B of heap words kept (323 free blocks); `region_left` 416 blocks, 37,220 B |
| Next start | **READY 34.0 s** after the command, the same boot |
| `torwipe` while Tor runs | **refused**: rc 259, `threads_alive` 8, 0 B wiped, 10 ms; Tor stayed READY |

## 7. Escapes, refusals and the large requests

0 refused, 0 reserve crossings, 0 escapes, in every case, including B and E's saves (#132: 549,328 B, 539,968 B and
551,920 B requests escaped in A, E and C). `large_last` (the last 8 requests of 256 KiB or more, per row) lists in B and E
requests of 318,016, 335,872 and 671,744 B and many of 401,016 to 459,240 B during the cold download (the decoder window
and consensus buffers, #133's section 1.2 "still asks for"), none refused. The region's lowest largest-free block over
the series was 352,256 B (B); the three largest figures above were served inside the region.

## 8. Boots (budget 3 cold, 4 warm)

| Ledger | Run | What | Booked |
| --- | --- | --- | --- |
| 202 | t134a | O: r133a's first boot after the `--hold` install (`comreset`), warm from #132's save | warm 1 |
| 203 | t134b | A: `sdformat16`, `torphone warm 12288`, `torgo` | cold 1 |
| 204 | t134c | D: warm start from A's save | warm 2 |
| - | t134d, t134e, t134f, t134g | C: console sessions on the running board (request 21:07, idle capture, request 22:04, a 5 min look) | - |
| 205 | t134h | B: as A under the load | cold 2 |
| - | t134i | W: restart of Tor in the same boot | - |
| 206 | t134j | E: as B | cold 3 |
| - | - | r113a installed with `--hold` (no boot) | - |

**5 boots on r133a: 3 of 3 cold, 2 of 4 warm.**

## 9. Archive, and the stacks option

Not built: expected values not met ("`foreign_exact` 1 in every row", "every save done", the ETA). 0.127.0 stays pinned.
`SIMPLEGO_TOR_STACKS_133` reaches the archive as `CONFIG_SIMPLEGO_TOR_STACKS_133` in
`components/simplego_tor/Kconfig` (C function `sgtor_stacks_133()` in `sg_tor_arena.c` read by `rust/board_smp.rs`); its
**default in the archive is off** (n), so a Phone build keeps 48 KiB for each of the three threads; the desk lab's
`build-desk.ps1 -Stacks133` is what turned it on for r133a (integration-phone already says the Phone leaves it off).

## Checks

| Check | Result |
| --- | --- |
| Image SHA-256 before the install | PASS |
| O: first boot from an old save to READY | PASS (55.4 s) |
| Cold starts to READY | PASS, 3 of 3 |
| Saves | A, B, E PASS; **C FAIL** (applied, not saved in 26 min); O not seen |
| Region peak below 8,000,000 B | PASS, every case (highest 7,538,660 B) |
| Refused 0, escapes 0, `rust_outside` 0, stacks outside 0 | PASS, every case |
| `foreign` 0, `foreign_exact` 1 in every row | **FAIL** (inexact rows in every case); exact rows all 0 |
| No stack overflow | PASS |
| ETA never stands still | **FAIL** in A, B, E |
| W: wipe, start, refusal while running | PASS |
| Internal RAM never below 100 KB | PASS (lowest 175,556 B) |
| C's request in the window of 5 to 25 min past | first wait PASS; **second wait 1 min early** (22:04) |
| Privacy check on the diff before the push | see the commit |

## Follow-ups (named, not done)

- C's save after a refresh did not happen within 26 min (and #132's took 20.5 min): find what the save waits for
  (`md_wait`, the 300 s limit, card gate) in a refresh with a diff that leaves few missing microdescriptors.
- `foreign_exact` is 0 in 9 to 38 % of the desk's rows: the read needs a moment without a Tor allocation in flight; give it
  more tries, or a pause of Tor's threads for the reading, or accept "0 in every exact row".
- ETA in cold starts: the consensus phase plateau of 34 s and the first-phase estimate far too low; the progress figure
  does not reach the estimate while the download is slow under load.
- `tor-main` at 16 KiB is within 2 % of #115's 2.62 ratio; do not reduce it.

**COM8:** r113a (main's normal image) written and verified with `--hold`; it runs at its next reset or power-on.

Time: 20:55 to 23:00 (about 2 h 05 min) of the 2 h 30 min, of it about 1 h 15 min waiting for the second refresh window and its save.
