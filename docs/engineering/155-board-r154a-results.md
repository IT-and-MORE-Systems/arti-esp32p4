# #155 results: board series for r154a (stop during refresh and save, refresh after a cold start), no archive

Desk board COM8 only, 2026-12-20, 14:04 to 15:20 (about 1 h 17 min of 2 h). Image r154a
(`D:/t154/desk-r154a/build/sg_desk_device.bin`, SHA-256 `ab973f11...2f53be4e`, checked before staging and installing), installed
with `--hold`, settings as r153a. First boot to READY in 368 s (warm, see O), no panic, no stack overflow. No code changes except
scripts: [`series155.py`](../../experiments/arti-p4-desk/series155.py), [`sum155.py`](../../experiments/arti-p4-desk/sum155.py)
(copies of the #151 ones, label r154a, plans `stopref`, `stopsave`, `colda_c1`, `cyc5`; rows `tor_stop`, `arena_stop`,
`start_work_released`, `dir_saved`, the whole `start_ceiling_exceeded` row), [`tab155.py`](../../experiments/arti-p4-desk/tab155.py)
(one line per boot); `run092.py` boot budget 228 -> 234 (229 used: 2 cold starts, 1 warm start, the first install boot is not booked).
Captures stay private. COM8 is back on r113a with `--hold`. 1 KB = 1000 B.

**Order.** The refresh cases need the 5 to 25 minutes past the hour window, so the series ran O, S (during O's boot, window 14:05 to
14:25), B, then A with C1 (READY 15:06, window 15:05 to 15:25), then L. Counters in the rows below are per boot and cumulative
(O, S refresh and S save are one boot).

## Cases

| Case | Region peak (margin to 8,000,000) | Refused (size, activity) | Escapes | `rust_outside` | Foreign | READY | Saved | Stop (ms, rc) | Internal RAM lowest | Task-wdt | ETA first vs real |
| --- | --- | --- | ---: | ---: | --- | --- | --- | --- | ---: | ---: | --- |
| O warm first boot | 7,013,420 (986,580) | **1** (70,968 B, `start`) | **1** (70,968 B) | 70,968 | PASS | 368 s (relay connect 27 s to 359 s) | yes, 32.9 s | none | 237,552 | 0 | 27 s at 9 s, real 357 s: **far off** (relays slow, not a Tor phase) |
| S refresh stops, 3 in the O boot | same boot, no new peak | none new | none new | | PASS | 32 s each | | **1,288 / 936 / 920 ms, rc 0, 0, 0**; `tor_stop` active at stop 1, 1, 0, left 0 | 236,496 | 0 | 30 s at READY-26 s |
| S save stop, same boot, 3 stops | 7,503,376 (496,624) | **16** (540,676 B largest, `start`) | **16** | 1,802,952 | PASS | stop 1: warm from the slot, READY in 21.7 s; later starts **BLOCKED** | save cancelled once; one save complete (29,966 ms) | 1,395 / 2 / 1,439, rc 0 | 234,844 | 0 | 27 s |
| B cold, #115 load | 7,215,028 (784,972) | 0 | 0 | 0 | PASS | 417.7 s (runner wait 378.7 s) | yes, `dir_saved` 322 s after READY wait began; save 289.8 s under load (compact part 33.2 s, save heap peak 6,405,482) | none | 212,260 | **6** | 346 s at 51.5 s (clock phase, uncertain), real 366 s: **good** |
| A cold, no load, C1 (refresh asked 1 s after READY) | 7,128,680 (871,320) | 0 | 0 | 0 | PASS | 137.3 s (clock from relays) | yes, about 53 s after READY (compact part 5.0 s, save heap peak 6,313,368); **no second save** | none | 233,616 | 0 | 342 s at 42.7 s (uncertain), real 95 s left: **3.6 x too high** |
| L 5 cycles stop/wipe/start | 7,128,680 (A's boot) | 0 | 0 | 0 | PASS | 37 s, 5 of 5 | | **1,244 / 864 / 891 / 866 / 816 ms, rc 0 in all** | 233,616 | 0 | 30 s at 32 s left |

L: `region_left` blocks per cycle 436, 466, 468, 494, 498 (about +15 per start, the known open leak); internal RAM lowest 233,616 flat.

### A and C1: the hold
On A's boot the refresh was asked 1.2 s after READY, before the start's save. Result: 0 refused, 0 escaped, peak 7.13 MB (the replay without
the hold refused 1,404 to 1,686 requests), the start's save done (53 s after READY), `dir_update` phase at 214 s. But the row
`start_work_released` says `refresh_held [0, 0, 0]`: **the hold counter did not register a held refresh**, so the hold row the case expects is
not there. No second save followed the refresh in the 4 minutes watched (the refresh probably found nothing new; not shown by a row).
Held refreshes (`refresh_held [1, 300166, 1]`) were registered on the stop/restart starts of O and S (`start_work_released` 0.5 to 63 s).

### S: stop during a refresh and during a save
- **Refresh (3 stops, 3, 8 and 15 s after the request):** all rc 0 in 0.9 to 1.3 s (under 2 s), two with `active_at_stop` 1. Every restart
  was warm from the stored directory (READY 32 s). **Met.**
- **Save:** the stop 60 s after a refresh request hit the running save (row `dir_saved` with `compact.error "stopped"`, `tor_stop` 1,382 ms,
  rc 0). The restart was **warm from the previous slot** (`dir_stored`, 10,006 microdescs, READY in 21.7 s), so that part is met.
  **Then the boot went wrong:** after READY the start ended with `tor_failed` "the start needs a larger free memory block"
  (`start_ceiling_exceeded`: `card` true, `card_open_failed` 0, `body_to_card` true, `refused` 45, `refused_size` 0, `refused_largest_free` 0,
  `transient` 0, `heap_now` 4,200,488, `ceiling` 0). A restart after it ran again from the card and reached `dir_update`, the next
  stop (rc 0, 1,439 ms) and restart reached READY in 22 s and failed the same way; the READY wait of the plan timed out at 400 s. The region
  counters rose to refused 16 / escaped 16 (requests of 270 to 671 KB, activity `start`, served outside the region). Per the rules this is
  **recorded as measured, the case stopped, not fixed**. Only this one save interruption was done, so it is one data point; the stops
  before it (refresh only) did not do this.

## Expected values

| Expected | Result |
| --- | --- |
| every stop rc 0 within 2 s, during a refresh and a save | **PASS**: 10 stops of a running Tor, 816 to 1,439 ms, rc 0 (one more, of a Tor that had already failed: 2 ms) |
| after an interrupted save the next start is warm from the previous slot | **PASS** for the start (READY 21.7 s), **FAIL** for what followed (BLOCKED, see S) |
| refused 0, escapes 0 in every case including C1 | **FAIL**: O 1 / 1 (70,968 B); S save boot 16 / 16. A (C1), B, L: 0 / 0 |
| C1: the refresh waits (hold row), both saves done | **FAIL as stated**: 0 refused, start's save done, but `refresh_held` 0 and no second save |
| no BLOCKED in A and B | PASS (BLOCKED only in S's save boot) |
| every save done | **FAIL**: the save cancelled by the stop (expected by design), O, A, B saved |
| region peak below 8,000,000 B | PASS (highest 7,503,376, margin 496,624) |
| internal RAM flat over L | PASS (233,616) |
| ETA first value against real time | O, A: **far off** (27 s against 357 s; 342 s against 95 s); B good |

Not an expected value, but measured: B has 6 task-watchdog reports under the #115 load; O's warm READY took 368 s because the relay connect phase
stalled (27 s to 359 s, network).

## Archive

**Not built.** Refused/escaped are not 0 in O and in S's save boot, a start after an interrupted save is BLOCKED, and the C1 hold was not seen.
0.150.0 stays pinned on main.

## Time and boots

14:04 to 15:20, about 1 h 17 min of 2 h. Boots on COM8: O (comreset after the install) 1, B cold 1, A cold 1; stops and restarts in the same boot are not boots.
COM14 untouched. Temporary target dirs: none made.
