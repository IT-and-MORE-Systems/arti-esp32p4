# #128 results: board series for r127a (#127) against 8 MB

COM8 only (COM14 not touched), 2026-12-17, local time UTC+1. Image **r127a** of [#127](127-card-faults-results.md)
(SHA-256 `cb559740bcb986692a1ed47f13fee778eb182782ab7c16531304de9ec94c6738`, checked before the install; settings as
r125a). No code changes: runner [`series128.py`](../../experiments/arti-p4-desk/series128.py), summarizer
[`sum128.py`](../../experiments/arti-p4-desk/sum128.py), the boot ledger's cap raised in `run092.py`. Evidence:
[`board-128.json`](../../experiments/arti-p4-desk/evidence/board-128.json) (sizes, counts and times only).
1 MB = 10^6 bytes.

## Result

| | |
| --- | --- |
| Cases | **All six ran** (A, D, C, B, F, E), no panic, no unexpected boot |
| Saves | **4 of 4 saved** (A, C, B, E), no `dir_save_error` |
| Within 8 MB | Every start, both warm starts, the refresh and the saves of A, C and B **met**. **E's save 8.08 MB: not met** (78 KB over, section 1) |
| Refresh under load | **Applied** (diff) in **111 s**, first wait, saved |
| Warm start against r124b's 31.1 s | **D 32.9 s** (+1.8 s), **F 32.0 s** (+0.9 s), both after boot |
| #127's expected values | **Met**: card files at most 2, no wait refused, no changed microdescriptor. No save beside a refresh, but the two never fell due together, so the put-off itself was not exercised (section 2) |
| Archive **0.127.0** | **Built and pinned**: 65,186,582 B, SHA-256 `bb76df66d4a1853bfa228049da9c966ff19524e619cbcdae75ab555946c35863`; Phone link check PASS (build only) |

## 1. The cases

Order as assigned. Tor's total as in #124 and #126: a start or the refresh = region in use (0) + Tor's heap outside
the region at its peak since boot + C heap at its peak + stacks (1,253,376 B); a save = the place's peak + the heap
outside at its peak during the save + C heap peak of the boot + stacks. Peaks are summed and need not fall at the same
moment. C ran on the boot D left; its outside peak was 5,423,259 B before the request, so the figure is the refresh's.

| Case | Run | READY / refresh time | Saved | Region in use | Heap outside, peak | C heap | Stacks | **Tor's total** | 8 MB | Internal RAM lowest | `task_wdt` |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| **A** cold, no load | t128b | **93.7 s** after `torgo` | **yes** | 0 | 5,854,416 | 96,576 | 1,253,376 | **7,204,368** | **met** | 215,876 | 0 |
| A's save | t128b | 26 s after READY | yes, no wait | 1,392,896 | 5,102,976 | 96,576 | 1,253,376 | **7,845,824** | **met** | | |
| **D** warm from A's save | t128c | **32.9 s** after boot | - | 0 | 5,423,259 | 320 | 1,253,376 | **6,676,955** | **met** | 225,260 | 0 |
| **C** refresh, load | t128d | **111.4 s** request to READY, diff 31,056 B | **yes** | 0 | 6,332,993 | 96,444 | 1,253,376 | **7,682,813** | **met** | 198,840 | 3 ¹ |
| C's save | t128d | 320 s after the request | yes, no wait (the save itself 181 s) | 1,394,352 | 4,409,946 | 96,444 | 1,253,376 | **7,154,118** | **met** | | |
| **B** cold, load | t128e | **329.1 s** after `torgo` | **yes** | 0 | 5,771,655 | 96,520 | 1,253,376 | **7,121,551** | **met** | 188,840 | 5 ¹ |
| B's save | t128e | 508 s after READY | yes, after the 300 s wait ² | 1,391,104 | 5,005,635 | 96,520 | 1,253,376 | **7,746,635** | **met** | | |
| **F** warm from B's save | t128f | **32.0 s** after boot | - | 0 | 5,419,468 | 96,572 | 1,253,376 | **6,769,416** | **met** | 221,228 | 0 |
| **E** cold, load, second | t128g | **345.8 s** after `torgo` | **yes** | 0 | 5,443,593 | 96,324 | 1,253,376 | **6,793,293** | **met** | 184,540 | 4 ¹ |
| E's save | t128g | 238 s after READY | yes, no wait | 1,391,552 | 5,336,982 | 96,324 | 1,253,376 | **8,078,234** | **not met** ³ | | |

¹ Internal RAM and `task_wdt` are per case, start and save together; they stand in the start's or the refresh's row.

² `md_wait` [10, 304704, 4, 1]: 4 microdescriptors had not arrived after 304.7 s and the save went ahead at #124's
limit. Designed behaviour, but #126's cold starts on r125a had no such wait.

³ By #124's method, with the boot's C heap peak. Without the C heap it is 7,981,910 B. The same case as #126's B save
on r125a (8,043,149 B); B's save in this series is 7,746,635 B.

## 2. #127's expected values

| Expected | A | D | C | B | F | E | |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Card-file peak, `cardfiles[1]` <= 2 | 2 | 2 | 2 | 2 | 2 | 2 | **met** |
| Permit waits refused, `cardfiles[3]` = 0 | 0 | 0 | 0 | 0 | 0 | 0 | **met** |
| `microdescriptor changed on the card` | 0 | 0 | 0 | 0 | 0 | 0 | **met** |
| `mdfault` [file not as written, texts dropped] | [0, 0] | [0, 0] | [0, 0] | [0, 0] | [0, 0] | [0, 0] | no card write lost |
| `md_dropped` / `left_out` at the save | 0 / 0 | no save | 0 / 0 | 0 / 0 | no save | 0 / 0 | |
| `cardphase` [saves, refreshes, saves put off, refreshes that waited] | 1, 0, 0, 0 | 0, 0, 0, 0 | 1, 1, 0, 0 | 1, 0, 0, 0 | 0, 0, 0, 0 | 1, 0, 0, 0 | no overlap |
| `dir_save_waiting` | 0 | 0 | 0 | 0 | 0 | 0 | |

- **A save never beside a refresh: held, but not exercised.** In C the save started after the refresh had ended; no
  save fell due while the refresh ran, so there was no `dir_save_waiting` with `refresh running`. The put-off stands on
  #127's host test.
- **The recovery path was not exercised either**: with `mdfault` [0, 0] the card lost no write in this series. That
  r125a's fault did not recur is consistent with the fix and does not by itself prove it.

## 3. Boots (budget 3 cold, 3 warm)

| Ledger | Run | What | Booked |
| --- | --- | --- | --- |
| 191 | t128a | r127a's first boot (`comreset` after the `--hold` install); no READY in 60 s, Tor stopped | warm 1 |
| 192 | t128b | A: `sdformat16`, `torphone warm 12288`, `torgo` | cold 1 |
| 193 | t128c | D: warm start from A's save | warm 2 |
| - | t128d | C: console session on the running board, requested 11:05 | - |
| 194 | t128e | B: as A, under the load | cold 2 |
| 195 | t128f | F: warm start from B's save | warm 3 |
| 196 | t128g | E: as B | cold 3 |
| - | - | r113a installed with `--hold` (no boot) | - |

**3 of 3 cold, 3 of 3 warm**, no boot loop. The first boot found no save on the card (#126 left none), so Tor began a
network bootstrap by itself; it had reached the microdescriptor phase when the 60 s watch ended and was stopped there
(`torcancelat 0`). It is booked as the install's boot, but it was the beginning of a cold bootstrap in addition to the
three cold starts.

## 4. Archive 0.127.0

Every case that ran a save saved and no case failed on a Tor fault, so the archive was built from the lab state of
r127a (lab commit `3c4def2`) with `build-archive.ps1`, unchanged. No laboratory export (the script's check); Phone link
check **PASS** (build only, not run on a Phone). Pinned in `components/simplego_tor/prebuilt/archive.cmake`; guide:
[integration-phone.md, section 26](../integration-phone.md). The build ran while E was on the board and would have
been discarded had E failed.

## Checks

| Check | Result |
| --- | --- |
| Image SHA-256 before the install | PASS |
| Cold starts to READY, warm starts to READY | PASS, 3 of 3 and 2 of 2 |
| Saves (A, C, B, E) | PASS |
| Tor's total within 8 MB | PASS for 9 of 10 figures; **FAIL** for E's save (8.08) |
| #127: card files at most two, no wait refused, no save blocked by a changed microdescriptor | PASS |
| #127: a save is put off while a refresh runs | **INCONCLUSIVE** on the board (they never met) |
| #127: recovery from a lost card write | **INCONCLUSIVE** on the board (no write lost) |
| Internal RAM never below 100 KB | PASS (lowest 184,540 B) |
| Privacy check on the diff before the push | PASS (`privacy092.py`, base `b1ace39`, private folders 086, 088, 090, 092, 095, 101, 116 and 122): 7 files, 104,979 needles, 0 failures |

## Follow-ups (named, not done)

- E's save is 78 KB over 8 MB by #124's method (#126's B save was 43 KB over).

**COM8:** r113a (main's normal image) written and verified with `--hold`; it runs at its next reset or power-on.

Time: 09:58 to 11:46 (about 1 h 48 min, of it about 55 min waiting for the refresh window) of the 2 h 30 min.
