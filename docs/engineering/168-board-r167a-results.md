# #168 results: board series for r167a (a stop is seen everywhere)

Desk board COM8 only, 2026-12-23, from 12:54 by the PC clock. Branch `feat/phone-30-stops` (draft PR #46) on 3414224. No merge. Image r167a,
SHA-256 `68f14e15ecc4c81648066243f63b6f7d8a1464ff4c7a5a12e94d8fd72660449b` (checked in `D:/t167/r167a` and in the private copy that was
installed), installed with `--hold`, first boot watched past READY (64 s after boot): no panic, no stack overflow, no boot loop.

No code changes except scripts: [`series168.py`](../../experiments/arti-p4-desk/series168.py) (plans, waits on the raw capture),
[`sum168.py`](../../experiments/arti-p4-desk/sum168.py) (figures), and the boot cap of `run092.py`. Captures stay private.
1 KB = 1000 B. Times of stops are from the call.

## Choices made before the run

- **Seven cold starts, not eight.** C needs four and "B twice" four more (each B is a cold start and a cold restart). The budget is seven.
  B therefore ran as a chain of three: start, stop 90 s after READY; cold restart, stop 90 s after READY; cold restart with its save. Both
  were followed by a cold restart to READY. **The first of the two restarts did not get to finish its
  save**; the assignment asked for that twice. As it turned out, the second stop came before that start's save had begun (section 2).
- **W** uses the way a device has: the core's mode switch (`simplego_tor_stop(400)`, then at once `simplego_tor_start()`). For a moment the
  mode is direct, so the Ethernet PHY was powered down for 40 s around it: nothing can leave the board.
- **C and R** use `torstopcase` (the Phone's `sgtor_start_cancel`, with network changes during and after the stop and beside the wipe); **L, S
  and B** use `torarenastop` (`simplego_tor_stop`) as in #162.

## Result

**No archive 0.167.0.** `simplego_tor_stopped` within 2 s is an expected value, and it did not hold under the #115 load: **5 of 8 stops under load
were later than 2 s** (2,044 to 6,350 ms). Without load all 10 were within 2 s (0.65 to 1.49 s). 0.161.0 stays pinned; nothing was built. The other
expected values held for what was measured. Two stops missed the place they were meant for and leave gaps: `first_circuit` (C) and the second
stop inside a first save (B).

## 1. Stops

Every stop returned rc 0. Every wipe: rc 0, `not_wiped` 0, `intact` 1, `threads_alive` 0. "Free" is the largest free block after the wipe.

| Case | Stopped in | Load | Stop (ms) | `tor_stopped` (ms) | Within 2 s | Free (B) |
| --- | --- | --- | ---: | ---: | --- | ---: |
| R | READY (meant for the download, see 2) | off | 842 | 855 | yes | 2,162,688 |
| R | `dir_update`, download | off | 638 | 651 | yes | 2,162,688 |
| R | `dir_update`, download (8 s after its start) | off | 1,349 | 1,488 | yes | 2,162,688 |
| R | `dir_update`, apply (a parse was running) | off | 820 | 833 | yes | 2,162,688 |
| L1 | READY | off | 864 | 872 | yes | 2,162,688 |
| L2 | READY | off | 839 | 950 | yes | 2,162,688 |
| L3 | READY | off | 1,074 | 1,111 | yes | 2,162,688 |
| L4 | READY | off | 1,089 | 1,150 | yes | 2,162,688 |
| L5 | READY | off | 930 | 987 | yes | 2,162,688 |
| S | forced save, slot part | #115 | 2,067 | **2,100** | **no** | 2,162,688 |
| S | forced save, compact part | #115 | 1,768 | **2,044** | **no** | 1,146,880 |
| C | `dir_consensus` | #115 | 541 | 739 | yes | 5,898,240 |
| C | `dir_certs` | #115 | 491 | **6,350** | **no** | 5,898,240 |
| C | `dir_microdescs` | #115 | 3,031 | **3,042** | **no** | 3,866,624 |
| C | `relay_connect` (meant for `first_circuit`) | #115 | 3,671 | **3,761** | **no** | 3,080,192 |
| B1 | READY + 90 s, first save running | #115 | 1,644 | 1,767 | yes | 3,080,192 |
| B2 | READY + 90 s, **no save running yet** | #115 | 1,328 | 1,361 | yes | 3,080,192 |

W's two stops are in section 2: they ran into their 400 ms limit on purpose, so they have no `tor_stopped` time. One more stop, made to clear the
card before the cold boot (no load), took 1,052 ms, `tor_stopped` 1,345 ms.

### What the rows show about the late ones (not examined further, nothing fixed)
- **`dir_certs`, 6.35 s:** the stop itself returned after 0.49 s. For the 5.9 s after it the only bit still set was 0x8, the FreeRTOS tasks; no
  session, no Tor thread, no directory work. An ended task counts until the idle task has freed it. That fits an idle task that gets no time
  under the load, but it is **not proven**.
- **`dir_microdescs`, 3.04 s:** the session noticed the stop only after about 2.4 s; the rest took 0.4 s. #167's audit names one parse of a downloaded
  microdescriptor batch as a stretch without a look ("about 1 s, more under load"). Fits, **not proven**.
- **`relay_connect`, 3.76 s:** 2.2 s of it lie between the end of the guard state's flush and the end of the save thread's join.
- **S, slot part, 2.10 s:** the save saw the stop after 27 ms; the session's own loop left only after 912 ms.
- **S, compact part, 2.04 s:** the stop returned after 1.77 s, the last tasks were gone 0.28 s later.

## 2. Cases

| Case | Region peak (margin to 8,000,000) | Refused / escapes | Foreign | READY or refresh | Saved | Internal RAM lowest | Watchdog reports |
| --- | --- | --- | --- | --- | --- | ---: | ---: |
| P | 7,121,712 (878,288) | 0 / 0 | PASS | READY 64 s after boot; full refresh 67.7 s | yes, both newer directories (generations 2 and 3) | 242,668 | 0 |
| R | 7,121,712 (same boot) | 0 / 0 | PASS | restarts READY 30 to 32 s after the start | none due | 241,004 | 0 |
| L | 7,121,712 (same boot) | 0 / 0 | PASS | 5 of 5 READY | none due | 241,004 in every cycle | 0 |
| S | 7,121,712 (same boot; 6,876,432 since a start at most) | 0 / 0 | PASS | restarts READY 155 to 164 s after the start | both stopped on purpose | 223,684 | 3 |
| W | 7,121,712 (same boot) | 0 / 0 | PASS | both second starts READY | none due | 223,684 | see S |
| C | 5,793,084 (2,206,916) | 0 / 0 | PASS | stopped on purpose | none due | 217,452 | 4 |
| B | 6,793,644 (1,206,356) | 0 / 0 | PASS | READY 393 / 395 / 390 s after each start | yes, the last start's (generation 1) | 216,940 | 11 |

"Foreign PASS": every exact reading 0. No BLOCKED, no `tor_failed`, no panic, no unexpected boot in any case. `rust_outside` 0 / 0 / 0. Peaks are
since boot; P, R, L, S and W share one boot.

- **P.** The refresh was asked 18 s before READY (the runner's wait matched another row; fixed) and #153's hold kept it for 82 s, until the start's own work
  was done. The first request then ran into two 10 s header timeouts at the
  caches. The lab switch asks for the whole document once only, so the retries were ordinary ones, nothing newer existed, and Arti's pauses grew
  to 5.4 min. The watch was therefore extended on the same boot. Three whole documents were downloaded and applied (none newer, so no save was
  due), then a fourth, asked at 13:26, brought a newer consensus: response 47.2 s, parsed 64.3 s, replaced 67.1 s, complete 67.7 s, **saved** (slot
  30.6 s, compact rows 4.9 s). This answers what #167 left open.
- **R.** The first stop fell on READY because the refresh before it had just ended. The stop meant for the apply fell on the body's decode. Both are
  kept as measured; two more stops hit the download and the apply (`active_at_stop` 1). Every restart was warm.
- **S.** Slot part: save cancelled, the restart loaded generation 3, slot 0. Compact part: generation 4's slot was complete, its compact file
  stopped; the restart rejected it ("no compact file (older slot with one first)") and loaded generation 3, slot 0. **The older complete slot
  loaded both times.**
- **W.** Both times the first stop had not ended when the second start was asked (stop -1 at its 400 ms limit).

  | | Load | The start waited | Returned | Old session's end before the new one's begin | Then |
  | --- | --- | ---: | ---: | --- | --- |
  | W1 | off | 373 ms | 0 | yes | READY |
  | W2 | #115 | 807 ms | 0 | yes | READY |

  The new run never ran beside the old one and did not inherit its stop. The other allowed answer, -1, did not occur. Leak counters 0 / 0 / 0.
- **C.** `first_circuit` lasted 0.7 s and the stop came about 0.3 s after it: **`first_circuit` is INCONCLUSIVE**. The cold budget left no repeat.
- **B.** The first stop hit the running first save (seen by the save after 102 ms, `dir_save_cancelled`): `tor_stopped` 1,767 ms, where #162 had 2,740 ms.
  One run does not show that #162's miss is gone. **The second stop is INCONCLUSIVE as a stop inside a first save:** 92 s after READY no save had
  begun (0 saves, no save part, no cancelled save). It stands as a stop at READY under load, 1,361 ms. After both stops no slot was left and
  the restart was cold, as designed.
- **B, a long stretch without a look:** in the first save before the B1 stop, the gap meter's longest stretch between two looks was **37,983 ms** in the part
  `snapshot` (5,432 ms in `consensus`); #162 had 5,157 ms at most. No stop fell into it, so what it would do to one is not measured.
  The last cold restart saved: slot 304.2 s, compact rows 33.3 s, 319 s after READY by the runner.

## 3. Expected values

| Expected | Result |
| --- | --- |
| every stop rc 0 | **met** (W's two stops had a 400 ms limit and returned -1, as intended) |
| `tor_stopped` within 2 s without load | **met** (10 of 10, at most 1,488 ms) |
| `tor_stopped` within 2 s with load | **not met**: 5 of 8 later (2,044 / 2,100 / 3,042 / 3,761 / 6,350 ms) |
| no BLOCKED | **met** |
| refused 0, escapes 0 | **met** |
| every wipe intact | **met** (17 of 17) |
| every save not stopped on purpose done | **met** (3 of 3: P's start, P's refresh, B's last start) |
| internal RAM flat over L | **met** (241,004 B in every cycle) |
| region peak below 8,000,000 | **met** (7,121,712 at most) |

Not covered: a stop in `first_circuit`; a second stop inside a first save; B's first restart with its save (cold budget); the -1 answer of W; the
Phone itself. An `x-zstd` consensus did not occur either: every consensus body came as `x-tor-lzma`, certificates and microdescriptor
batches as `x-zstd`.

## 4. Archive

Not built, so there is no in/out table and no link check. Two things were looked at beforehand, by reading the source only: the lab's copies of the
component's seven Rust files equal the repo's, and the only row #167 added outside `lab` is `start_stopped` with more places in `at`
(`session`, `dir_index`, `dir_load`, `consensus`). That row name is already in the strings of the pinned 0.161.0. **The search of a production
build has not been done**; it belongs to the next archive.

`docs/integration-phone.md`: no section for 0.167.0. The correction note to section 32.3 is added, because it corrects the text about 0.161.0. For the
section to come: a start waits up to 2 s for the old run at each of two places (the load, then the session), so by the source -1 may take about 4 s,
not 2 s. Measured here: 0.4 and 0.8 s, both returned 0.

## 5. Budget and housekeeping

- Boots: **2** (ledger 254 to 256). Starts: **7 cold of 7**; **5 warm of 6** (the first boot and R's four restarts). Restarts in L, S and W are not counted.
- COM8 is back on **r113a with `--hold`** (install PASS, not booted). COM14 not touched. No eFuse, Secure Boot, flash encryption or erase-flash
  action; guard state not cleared (a cold start clears only the stored directory on the card).
- D:/SimpleGo: only its Python environment (and the toolchain's `nm` and `strings` on the pinned 0.161.0) was used.
- This run built nothing, so there is no build output. A scratch folder with symbol lists of 0.161.0 (`D:/t168`) is left: its removal was refused by a
  safety check of the tool.
- W stored the mode direct and at once Tor again in the core's settings; it ended on Tor only, leak counters 0.

## 6. Follow-ups

- The waits after a stop under load, in the order of their size: ended tasks not freed (`dir_certs`, 5.9 s), the session seeing the stop late
  (`dir_microdescs`, 2.4 s; S, 0.9 s), the join of the save thread (`relay_connect`, 2.2 s).
- The 38 s stretch without a look in `snapshot` at a first save under load.
- `first_circuit` lasts 0.7 to 8 s: a stop there needs a trigger on the board (`torstopcase` knows only `dir_stored` and "now").
