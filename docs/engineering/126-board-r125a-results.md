# #126 results: board series for r125a (#125) against 8 MB

COM8 only (COM14 not touched), 2026-12-17, local time UTC+1. Image **r125a** of [#125](125-md-inflight-results.md)
(SHA-256 `a9b38397b9ec6233451e8202e8a66d264d53c017829bbb098a836507d62d72de`, checked before the install; settings
identical to r124b's: Phone-like heap 12,288 KiB, 7 MiB region, Tor at priority 3). No code changes: runner
[`series126.py`](../../experiments/arti-p4-desk/series126.py), summarizer
[`sum126.py`](../../experiments/arti-p4-desk/sum126.py), the boot ledger's cap raised in `run092.py`. Evidence:
[`board-126.json`](../../experiments/arti-p4-desk/evidence/board-126.json) (sizes, counts and times only).
1 MB = 10^6 bytes.

## Result

| | |
| --- | --- |
| Cold starts | **3 of 3 READY**, no panic, no unexpected boot |
| Saves after a cold start | **2 of 3 saved** (A, B). **E: FAIL**, every save attempt ended in `microdescriptor changed on the card` (section 2) |
| Within 8 MB | A and its save met; B met, **its save 8.04 MB not met** (43 KB over); E's start met; **refresh under load 9.83 MB not met** (with a failing save retry running beside it, section 3) |
| Refresh under load | **Applied** (diff, 234 s), first wait. **Its save: FAIL** (the same fault as E) |
| Warm start from the newest save (D) | **NOT RUN**: after E no save existed on the card, and the three cold starts were used (section 4) |
| #125's expected values | One body decoded at once: **met**. No microdescriptors missing at the save, no 300 s wait: **met**. Card files at most two, no wait running out: **met in the starts, FAIL in the refresh** (peak 3, two waits ran out) |
| Archive 0.125.0 | **Not built**: cases failed on Tor faults. 0.124.1 stays pinned |

## 1. The cases

Order as run: first boot, A, B, E (before C, to use the time until the refresh window), C. Tor's total as in #124:
region in use + Tor's heap outside the region at its peak + C heap at its peak + stacks (1,253,376 B); a save: the
place's peak + the heap outside at its peak during the save + C heap peak + stacks. Peaks are summed and need not
fall at the same moment.

| Case | Run | READY / refresh time | Saved | Region in use | Heap outside, peak | C heap | Stacks | **Tor's total** | 8 MB | Internal RAM lowest | `task_wdt` |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| First boot (store from #124, about 13 h old) | t126a | 62.5 s after boot, incl. a consensus diff | yes | 0 | 6,450,754 | 96,660 | 1,253,376 | **7,800,790** | met | 217,832 | 0 |
| its save | t126a | | | 1,428,512 | 4,665,768 | 96,660 | 1,253,376 | **7,444,316** | met | | |
| **A** cold, no load | t126b | **146.5 s** after `torgo` | **yes** | 0 | 5,226,633 | 96,316 | 1,253,376 | **6,576,325** | **met** | 212,772 | 0 |
| A's save | t126b | | yes, no wait | 1,392,672 | 4,665,754 | 96,316 | 1,253,376 | **7,408,118** | **met** | | |
| **B** cold, load | t126c | **500.3 s** after `torgo` | **yes** (239 s) | 0 ¹ | 5,722,446 ¹ | 96,148 | 1,253,376 | **7,071,970** | **met** | 183,264 | 13 |
| B's save | t126c | | yes, no wait | 1,392,672 | 5,300,953 | 96,148 | 1,253,376 | **8,043,149** | **not met** ² | | |
| **E** cold, load, second | t126d | **363.9 s** after `torgo` | **no: FAIL** | 0 | 5,602,610 | 96,540 | 1,253,376 | **6,952,526** | **met** | 183,628 | 6 |
| E's first failed save attempt | t126d | | no | 1,325,734 | 5,287,731 | 96,540 | 1,253,376 | 7,963,381 | (attempt failed) | | |
| **C** refresh, load, with a save attempt beside it | t126e | **234 s** (request to READY), diff applied | **no: FAIL** | 1,325,734 | 7,150,068 | 96,540 | 1,253,376 | **9,825,718** | **not met** ³ | 183,628 | 0 |
| **D** warm from the newest save | - | **not run** | - | - | - | - | - | - | - | - | - |

¹ B's save place was made at 504 s, 36 s before READY: with #125's fix the directory in use is complete before the
relay link is up, so the save starts before READY. Up to the place the region held 0 B and the peak outside was
5,606,949 B; 5,722,446 B is the peak of the whole case.

² By #124's method, with the start's C heap peak. Without the C heap it is 7,947,001 B. #124's cold C save on r124b:
8,100,407 B by the same method.

³ Not a clean refresh figure: the directory was E's, whose save was being retried about every 3 minutes, and one
attempt overlapped the refresh. Whole heap at its peak (region and outside at one moment): 8,287,386 B, which with C
heap and stacks is 9,637,302 B. The heap outside alone at its peak with C heap and stacks, without the region, is
8,499,984 B, also over 8 MB.

## 2. FAIL: a microdescriptor on the card fails its digest check at every save (E, then C)

As measured, not fixed:

- E's cold start reached READY 363.9 s after `torgo`. Its first save attempt began at 380 s and ended in
  `dir_save_error`, `microdescriptor changed on the card` (tor-dirmgr, `storage/lab_snapshot.rs:303`: the text read
  back does not match its digest).
- **Every later attempt on that boot failed the same way**: 20 attempts by the end of C, about 50 minutes. 6 are in
  E's capture and 7 in C's; the 7 between the two sessions were not captured and are counted from `checks`.
- `mdcard`'s "texts refused" counter rose by exactly 1 per attempt, and each attempt before the refresh read back the
  same number of texts (10,014) before it stopped. That fits **one persistently mismatching text**, not random read
  errors.
- At that point: `mdspool` refused on read **0** (all 23 spooled response bodies read back with their digests),
  `cardfiles` peak **2**, no wait run out, `md_wait` [0, 0, 0, 0], no card or FAT error lines in the capture.
- The refresh in C applied a new consensus and new microdescriptors; the saves after it failed the same way.
- The consequence on a device: the board works but has **no stored directory**, so its next boot is a cold start.
- Not seen in A or B on the same image (0 `dir_save_error` in both). Cause not determined. #125 changed how the
  microdescriptor file is written (opened per operation, buffering when no permit is free); that is a place to look,
  not a finding.

## 3. FAIL: card files peaked at 3 in the refresh

`cardfiles` was [0, 2, 0, 0, 0, 0] through the save attempt that ended 29 s after the request, and
[0, 3, 2, 2, 0, 1] at the end of the next attempt, which overlapped the refresh: **peak 3, 2 waits, both ran out**
(30 s, then the file was opened anyway), 1 reservation. So a save running beside a diff apply needs more than the two
permits for longer than 30 s. #125's host test `phases_together_stay_at_two_125` did not show this; on the host no
phase takes as long (here the diff write took 59 s and the parse 71 s under the load).

The refresh itself (`update` row): diff, 39,616 B, `dur_ms` 233,571, no failed downloads, no failed allocations; stage
peaks of the whole heap 6,181,597 B up to "applied", 7,264,715 B at "parsed", 8,287,386 B at "partial".

## 4. D not run, and the warm comparison

E formatted the card (as every cold start does) and never saved, and C's save failed too. A boot in that state would
have been a fourth cold start, over the budget of three, so it was not made.

**The warm READY against r124b's 31.1 s is therefore open.** The only warm start of the series is the first boot,
READY in 62.5 s, and it is not the same case: its stored consensus was about 13 h old and it fetched and applied a
diff before READY (`start_stages`). No conclusion about opening the slot files per call follows from it.

## 5. #125's expected values

| Expected | First | A | B | E | C (refresh) | |
| --- | --- | --- | --- | --- | --- | --- |
| Most bodies decoded at once, `res.mdspool[5]` = 1 | 1 | 1 | 1 | 1 | 1 | **met** |
| Card-file peak, `cardfiles[1]` <= 2 | 2 | 2 | 2 | 2 | **3** | **FAIL** in C |
| Waits that ran out, `cardfiles[3]` = 0 | 0 | 0 | 0 | 0 | **2** | **FAIL** in C |
| Missing at the save after a cold start, `md_wait[2]` = 0 | - | 0 | 0 | 0 (attempts failed) | - | **met** |
| Save without the 300 s limit, `md_wait` | - | no wait | no wait | no wait (attempts failed) | - | **met** |

## 6. Boots (budget 3 cold, 3 warm)

| Ledger | Run | What | Booked |
| --- | --- | --- | --- |
| 187 | t126a | r125a's first boot (`comreset` after the `--hold` install): READY 62.5 s, saved | warm 1 |
| 188 | t126b | A: `sdformat16`, `torphone warm 12288`, `torgo`: READY 146.5 s, saved | cold 1 |
| 189 | t126c | B: the same under the load: READY 500.3 s, saved | cold 2 |
| 190 | t126d | E: the same under the load: READY 363.9 s, save failed | cold 3 |
| - | t126e | C: console session on the running board, requested 08:05: refresh applied, save failed | - |
| - | - | r113a installed with `--hold` (no boot) | - |

**3 of 3 cold, 1 of 3 warm.** No panic, no unexpected boot, no boot loop. The first boot passed the 60 s watch without
READY (READY at 62.5 s) with one boot row and no panic.

## Checks

| Check | Result |
| --- | --- |
| Image SHA-256 before the install | PASS |
| Three cold starts to READY | PASS |
| Saves after the cold starts | A PASS, B PASS, **E FAIL** |
| Refresh under the load | applied; **its save FAIL** |
| Tor's total within 8 MB | PASS: first boot and its save, A, A's save, B, E's start. **FAIL**: B's save (8.04), C (9.83) |
| #125: one body decoded at once; no missing microdescriptors at the save | PASS |
| #125: card files at most two, no wait running out | PASS in the starts, **FAIL** in the refresh |
| Warm start from the newest save, against 31.1 s | **INCONCLUSIVE** (not run) |
| Internal RAM never below 100 KB | PASS (lowest 183,264 B) |
| Privacy check on the diff before the push | PASS (`privacy092.py`, base `afbe130`, private folders 086, 088, 090, 092, 095, 101, 116 and 122): 5 files, 104,979 needles, 0 failures |

## Follow-ups (named, not done)

- The digest mismatch of a microdescriptor text on the card (section 2). It blocks every save for the rest of the
  session.
- The card-file permits when a save overlaps a diff apply (section 3).
- After both: the warm start from a fresh save against 31.1 s, and a refresh under load without a save retry beside it.
- B's save is 43 KB over 8 MB by #124's method.

**COM8:** r113a (main's normal image) written and verified with `--hold`; it runs at its next reset or power-on.
tor_state verified unchanged by both installs.

Time: 07:10 to about 08:35 (about 1 h 25 min) of the 2 h 30 min.
