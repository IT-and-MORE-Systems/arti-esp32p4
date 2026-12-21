# #159 results: board series for r158b (cold room, full refresh, stop under load), no archive

Desk board COM8 only, 2026-12-20, 21:35 to about 22:45 by the PC clock (about 1 h 13 min of 2.5 h). Image r158b
(`D:/t158/desk-r158b/build/sg_desk_device.bin`, SHA-256 `96b854c444686e308869206dfc69afa206f19c29366c23f43f24c4a4fb35e51c`, checked before
installing), installed with `--hold`, first boot watched to READY (41 s), no panic, no stack overflow. No code changes except scripts:
[`series159.py`](../../experiments/arti-p4-desk/series159.py), [`sum159.py`](../../experiments/arti-p4-desk/sum159.py) (copies of the #158 and #157
ones; sum159 adds per start the region used / blocks / largest free before `dir_consensus`, every wipe, the stop rows with their steps and the
consensus encodings; plans `savestop159`, `savestop159b`, `probe159`, `c1`). Captures stay private. 1 KB = 1000 B.
COM8 is back on r113a with `--hold` (install PASS, not booted). COM14 not touched.
**No archive** (expected values not all met); 0.150.0 stays pinned on main.

Boots: **2 cold starts** by `sdformat16` (C1, B; the restart inside B is a second cold start of the same boot, not counted), **1 warm first boot**
(O). S, L, P and S159b ran on that warm boot; their restarts happen inside the boot.

## Cases

| Case | Region peak (margin to 8,000,000) | Refused | Escapes | `rust_outside` | Foreign | READY | Saved | Stop (ms, rc) | `tor_stopped` (ms from stop start) | Largest free after stop/wipe | Internal RAM lowest | Task-wdt |
| --- | --- | --- | ---: | --- | --- | --- | --- | --- | --- | ---: | ---: | ---: |
| O warm first boot | 7,365,908 (634,092) | 0 | 0 | 0/0/0 | PASS | 38.4 s | yes (generation 2, compact 4.96 s) | none | n/a | | 235,364 | 0 |
| S1 `torsavenow`, stop 8 s later (slot part) | same boot | 0 | 0 | 0/0/0 | PASS | restart warm, READY about 35 s | `dir_save_cancelled` | **1,278, rc 0** | **1,312** (14 after return) | | 235,364 | 0 |
| S2 save done before the stop (27 s too late: save takes 22.4 s) | same boot | 0 | 0 | 0/0/0 | PASS | | yes, generation 3 (22.4 s, compact 4.5 s) | 955, rc 0 | 981 | | | |
| S3 `torsavenow`, stop 19 s later (slot part) | 7,414,048 (585,952) | 0 | 0 | 0/0/0 | PASS | restart warm about 35 s | `dir_save_cancelled` | 1,058, rc 0 | 1,090 | | 234,908 | 0 |
| S4 `torsavenow`, stop 21 s later (**compact part**) | same boot | 0 | 0 | 0/0/0 | PASS | restart warm | slot 0 generation 5, compact `{"error":"stopped"}` | 1,781, rc 0 | 1,802 (8 after return) | | | |
| L, 5 cycles stop/wipe/start | 7,365,908 (same boot) | 0 | 0 | 0/0/0 | PASS | 5 of 5, about 33 s | | 641 / 998 / 751 / 769 / 733, rc 0 | 652 / 1,024 / 784 / 797 / 764 | **2,818,048 each** (used 48,224 / 41,052 / 43,328 / 42,636 / 44,800; blocks 483 / 482 / 508 / 510 / 514) | 235,364 (flat) | 0 |
| P `torupdatefull`, 10 min | 7,414,048 (585,952) | **0** | **0** | 0/0/0 | PASS | refresh 777 to 843 s of the boot (66 s) | no (nothing newer, no `dir_saved`) | none | n/a | lowest 557,056 during the refresh | 234,908 | 0 |
| C1 cold, refresh right after READY | 7,758,328 (241,672) | **1** (27,860 B, `circuit`) | **1** (28,160 B) | 0/0/27,860 | PASS | 105.2 s (READY 138.3 s of the boot); refresh asked at 139.1 s, ran 214 to 244 s | yes, 53.1 s after READY (generation 1, compact 5.3 s) | none | n/a | 688,128 at the refusal | 233,768 | 0 |
| B cold under load, stop 90 s after READY, cold restart | 6,969,456 (1,030,544) | 0 | 0 | 0/0/0 | PASS | start 1 READY at 423.7 s, restart READY 389.2 s (runner) | restart saved: generation 1 (320.6 s after READY, compact 30.6 s); first save `dir_save_cancelled` | **3,800, rc 0** | **4,285** (473 after return) | **2,686,976** (used 41,000, 451 blocks) | 212,332 | 11 |

Region before `dir_consensus` (the `dir_loaded` row): O warm start used 1,358,724 B in 1,364 blocks (heap), the row before it showed largest
free 5,767,168; the S restarts (older slot loaded) 2,056,792 B used before; L cycles 2 to 5 largest free 1,835,008 to 1,900,544 at the
starts (the leak: 482 to 514 small blocks survive each stop, as in #158); B first cold start (fresh boot) 271,857 B used, 1,303 blocks, largest
free 6,815,744; B cold restart after the stop and wipe 295,824 B used, 1,612 blocks, largest free after the wipe 2,686,976.

### What each was
- **O**: warm start loaded generation 1 with its compact file (slot 1 rejected "no valid header", as usual), READY 38 s; the first save ran after
  the start (`dir_saved`, generation 2). 0 refused, 0 escapes.
- **S** (stops on the warm board): stop 1 in the slot part: restart loaded the **older generation 2 slot with its compact file**, READY, no BLOCKED.
  The first S2 stop came after the save was done (a save lasts 22 s, my 27 s stop was late); restart loaded generation 3. The second try (S159b,
  stops 19 s and 21 s after `torsavenow`): stop 19 s = `dir_save_cancelled`, restart loaded generation 4 slot 1; stop 21 s = **the compact
  part** (`dir_saved` generation 5 slot 0, compact `stopped`): the restart **loaded the older complete slot (generation 4, slot 1) with its
  compact file; slot 0 was rejected as "no compact file (older slot with one first)"**. Never BLOCKED in four restarts. Stop rc 0 in all six stops,
  955 to 1,781 ms, `tor_stopped` 981 to 1,802 ms (within 2 s). `tor_stop.steps` of the compact-part stop (ms): 20, 20, 21, 1,341, 1,480,
  1,480, 1,481, 1,483, 1,629, 1,681 (the save joined at 1,341 ms, 1.3 s after it was told).
- **L**: stops 641 to 998 ms, `tor_stopped` 652 to 1,024 ms; the wipe only after `tor_stopped` (`running/tasks/threads` 0 in every row, rc 0,
  `intact` 1, `not_wiped` 0); largest free after every wipe 2,818,048; internal RAM flat.
- **P**: full refresh 0 refused, 0 escapes, `rust_outside` 0 / 0 / 0, 10 min watched, no save (nothing newer than the loaded directory).
  The consensus encoding of the refresh's decode row: x-tor-lzma; one x-zstd decode of a microdescriptor batch (5,229 B in, 18,729 out,
  `consensus` false).
- **C1**: the refresh was asked at 139.1 s, 0.8 s after READY; `start_work_released` `refresh_waiting` true, `refresh_held [1,0,0]`: **one hold
  counted**, the refresh ran after the start's work (`dir_update` 214 to 244 s). **One refusal, 27,860 B labelled `circuit`, at the refresh's
  peak (7,758,328 B, largest free 688,128 B), first seen in the tick at 252 s of the boot**, the escape 28,160 B. It is not the known
  circuit escape of about 71 KB shortly after READY: 27.9 KB, 114 s after READY and during the refresh's decode. Recorded as measured, case
  stopped there; not examined. The cold start itself, its save and the refresh completed.
- **B**: cold start under load (CPU rows, `task_wdt` 11 reports), `dir_save_cancelled` by the stop 90 s after READY (the first save);
  **stop 3,800 ms, rc 0, `tor_stopped` 4,285 ms: not within 2 s.** `steps`: loop left 779, raised 781, flushed 781, **save joined 3,026**,
  stopping row 3,216, owner dropped 3,216, client dropped 3,217, task done 3,221, runtime shut down 3,429, thread end 3,624. The save thread
  needed 2.2 s from being raised to the join (#158's B158b: 0.5 s). Measured, not examined. The restart was a cold start (no slot after a
  first save was stopped), READY, saved (generation 1). 0 refused, 0 escapes, peak 6,969,456.

### Consensus encodings and STREAM_BODIES_TO_FILE
Every consensus of this series came as **x-tor-lzma** (O, C1 cold start, C1 refresh, P, B x2); x-zstd appears only on microdescriptor
decodes (`consensus` false). No uncompressed or deflate consensus: the stream path (`STREAM_BODIES_TO_FILE`, #158 fault A) was **not
exercised on the board; INCONCLUSIVE**, as in #158. The counter has no board row of its own (the `bodies_to_file` of the download rows is the
LZMA path's body file count, 1 per download).

## Expected values

| Expected | Result |
| --- | --- |
| no BLOCKED | **met** (4 restarts after interrupted saves, older slot with its compact file loaded; the cold restart in B) |
| every stop rc 0, `tor_stopped` within 2 s, with and without load | rc 0 in all stops; **not met under load in B** (3,800 / 4,285 ms); met without load (641 to 1,781 ms, `tor_stopped` 652 to 1,802 ms) |
| wipe only after `tor_stopped` | met (L, B) |
| refused 0, escapes 0 in every case | **not met in C1** (1 / 1, 27,860 B, `circuit`, during the refresh peak; not the tolerated 71 KB kind); met in O, S, L, P, B |
| every save that was not stopped on purpose done | met (O, C1, B restart) |
| region peak below 8,000,000 | met (7,758,328 at most) |
| internal RAM flat over L | met (235,364) |
| consensus uncompressed/deflate to the card file | **INCONCLUSIVE on the board** (all consensuses x-tor-lzma) |
| C1 refresh hold counted | **met** (`refresh_held [1,0,0]`, refresh waited for the start's work) |

Not all expected values hold (C1's refusal, B's stop under load): **no archive 0.158.0**. 0.150.0 stays pinned. `docs/integration-phone.md` is
unchanged (it extends only with the archive).

## Follow-ups
- C1: a 27,860 B request refused at the refresh's peak (7,758,328 B): the refresh after a cold start decodes into a region already at
  7.2 MB from the start's own work; the `circuit` label is where a path request lands, not necessarily its owner. A smaller decoder cache
  right after a cold start, or a release of the start's work before a refresh, are the candidates; not examined.
- B: the save thread needs 2.2 s after being raised to end under the load (the first save's slot part); #158's three stops under load ended
  it in 0.2 to 0.5 s. Repeat B once before concluding it is a regression.
- Largest free after a stop is 2.69 to 2.82 MB, about 450 to 514 blocks (the known leak) stay: nothing new.
