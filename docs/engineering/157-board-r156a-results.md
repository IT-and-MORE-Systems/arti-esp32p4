# #157 results: board series for r156a (interrupted save, stopped signal, refresh hold), no archive

Desk board COM8 only, 2026-12-20, 16:44 to about 18:30 (clock of the PC; about 1 h 46 min of 2 h). Image r156a
(`D:/t156/desk-r156a/build/sg_desk_device.bin`, SHA-256 `2d9a11b62e22ab49f0fb136042ce81600d6a410f0e4ba31cf213d8a0edc19251`, checked before
staging and installing), installed with `--hold`, settings as r154a (same sdkconfig, partition table). First boot warm, READY in 45 s,
no panic, no stack overflow. No code changes except scripts: [`series157.py`](../../experiments/arti-p4-desk/series157.py),
[`sum157.py`](../../experiments/arti-p4-desk/sum157.py) (copies of the #155 ones; label r156a; rows `SG156 tor_stopped` and
`refresh_waiting`; plans `stopslot`, `stopcompact`, `fullprobe`, `coldstops`). Captures stay private. COM8 is back on r113a with `--hold`.
1 KB = 1000 B. **No archive** (expected values not all met, one case failed on a Tor fault); 0.150.0 stays pinned on main.

Boots: 2 cold starts on COM8 by `sdformat16` (B, C1), 1 warm first boot (O); S and L restarts happen inside boots.

## Cases

| Case | Region peak (margin to 8,000,000) | Refused (size, activity) | Escapes | `rust_outside` | Foreign | READY | Saved | Stop (ms, rc) | `tor_stopped` (ms from stop start) | Internal RAM lowest | Task-wdt |
| --- | --- | --- | ---: | ---: | --- | --- | --- | --- | --- | ---: | ---: |
| O warm first boot | 7,378,416 (621,584) | 0 | 0 | 0 | PASS | 42.7 s (runner 45 s) | yes, 30.2 s, compact part 4.6 s, generation 2 | none | n/a | 235,412 | 0 |
| L, 5 cycles stop/wipe/start | 7,378,416 (same boot) | 0 | 0 | 0 | PASS | 35 s, 5 of 5 | | **1,305 / 1,045 / 656 / 748 / 993, rc 0** | 1,314 / 1,054 / 665 / 848 / 997 (after the stop returned: 8 / 8 / 8 / 100 / 4) | 235,412 (flat) | 0 |
| S warm, refresh stops (25, 35, 45 s after the request) | same | 0 | 0 | 0 | PASS | about 36 s each | **no save was running** | 1,380 / 807 / 851, rc 0 | 1,389 / 811 / 859 | 235,412 | 0 |
| S warm, refresh stops (55, 65, 75 s) | same | 0 | 0 | 0 | PASS | about 36 s each | **no save was running** | 816 / 884 / 909, rc 0 | 824 / 892 / 914 | 235,412 | 0 |
| S cold under load, stop in the first save's slot part (READY + 90 s) | 7,184,244 (815,756) | 0 | 0 | 0 | PASS | | `dir_save_cancelled` | **4,781, rc 0** | **5,327** (546 after return) | 211,788 | 7 (whole boot) |
| S cold under load, stop in the first save's compact part (READY + 305 s) | same boot | 0 | 0 | 0 | PASS | | slot 0 complete (generation 1), compact `stopped` | **4,760, rc 0** | **5,110** (350 after return) | 211,788 | |
| B cold under load, last restart, with its save | 7,184,244 (815,756) | 0 | 0 | 0 | PASS | 388.9 s runner wait | **yes**, 308.3 s | none | n/a | 211,788 | 7 (the three starts of the boot) |
| C1 cold, refresh right after READY | 4,951,912 at the failure | 0 refused by the region | 0 | 0 | PASS | **none: `tor_failed`** | no | none | n/a | 237,536 | 0 |
| Extra probe `torupdatefull` on the warm board | 7,752,760 (247,240) | **11** (262,144 B) | **11** | 100,260 / 3 / 362,404 | PASS | | no save in 420 s | none | n/a | 234,788 | 0 |

### S: interrupted saves
- The warm refreshes of the hour window found nothing newer (as #156 saw), so **no save ran during the 6 warm stops** (no `dir_save_cancelled`,
  no `dir_saved`); a `torupdatefull` did not start one either (extra probe, listed above). Their restarts were warm, READY about 36 s: **met only
  for stop times, not for an interrupted save.** `refresh_waiting` was true at every start's `start_work_released`.
- The save was interrupted instead in the **first save after a cold start**, on the board under the #115 load (cold start 1; its restarts are
  cold starts inside the boot):
  - stop in the **slot part**: `dir_save_cancelled`; restart `dir_loaded` "no valid header" in both slots, so a **cold start** (READY, no BLOCKED).
  - stop in the **compact part**: slot 0 complete (generation 1), compact `{"error":"stopped"}`; restart `dir_loaded` rejected slot 0 with
    **"no compact file (one region)"**, so a **cold start**, no BLOCKED, 0 refused, 0 escaped (#155's fault, 16 escapes, is gone).
  - the last cold start completed and saved (308 s), the stored directory is that one.
  - The case with an older slot present (restart loads it with its compact file) was **not exercised on the board**: no save could be provoked.
- **Stop times: 4.78 s and 4.76 s, rc 0, and `tor_stopped` 5.3 and 5.1 s, outside the expected 2 s.** Both hit a cold start under load (the
  start's work running, a save in progress). Measured, not examined further. Idle and warm stops are 0.66 to 1.38 s.

### L
`region_left` blocks per cycle 483, 487, 497, 501 (the known small leak, about +5 per start); internal RAM lowest 235,412 and flat; wipe only
after `tor_stopped` (each `tor_stopped` row has running/tasks/threads 0; `seen` 10 once with 4 polls, 100 ms after the stop returned).

### C1: FAIL on a Tor fault (recorded as measured, case stopped)
Cold start after `sdformat16`, no load: `tor_failed` "the start needs a larger free memory block" at 54 s, phase `blocked` at the consensus download
(`dir_consensus`), `start_ceiling_exceeded` at `bootstrap`: **one request of 3,606,883 B refused, largest free block 2,883,584 B**, region heap peak
4,951,912 (far below 8,000,000: fragmentation, not exhaustion). Boot count after the earlier cold starts: this was the second cold start of the
series, on a boot that came from `torphone warm`. #155's cold A (same plan, r154a) passed with 0 refused. The refresh (`dir_update_asked` at
634 s of the boot, after the failure) was therefore never held; **`refresh_waiting` / hold counting for C1 was not measured**. The runner was
stopped by me about 25 min in; no restart or retry (no further cold start budget used). Not fixed.

## Expected values

| Expected | Result |
| --- | --- |
| no BLOCKED after an interrupted save | **met** (both cold-start saves; the older-slot case not exercised) |
| every stop rc 0 within 2 s | rc 0 in all 18 stops; **not met**: 4.78 s, 4.76 s under load |
| `tor_stopped` within 2 s of the stop | **not met** twice (5.3, 5.1 s); otherwise 0.7 to 1.4 s |
| wipe only after `tor_stopped` | met in L |
| refused 0, escapes 0 | met in O, L, S, B; **not met** in C1 (one refused 3.6 MB) and the extra probe (11 / 11) |
| every save done | O and B done; C1 none (failed start); S saves interrupted on purpose |
| region peak below 8,000,000 | met everywhere |
| internal RAM flat over L | met |

Not all expected values hold and C1 failed on a Tor fault: **no archive 0.156.0**.

## Follow-ups
- C1's cold-start failure (3.6 MB consensus request refused with 2.88 MB largest free, region peak 4.95 MB): look at the region layout before
  the consensus download after a cold boot following several stop/start cycles; repeat C1 on a clean boot before concluding.
- Stop time under load (4.7 s) and the missing save-interruption case with an older slot need a save trigger on the board (a new consensus).
