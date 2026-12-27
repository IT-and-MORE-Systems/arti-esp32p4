# #176: the night run on r175f, archive 0.175.0

**Archive 0.175.0 is pinned.** All three points of the decision hold, as fixed before the first case ([plan](176-plan.md)). Judged again from the raw log on 2026-12-27; the main figures were also counted without the reader and agree.

| Point | Result |
| --- | --- |
| 1. Stops under load, #175's 26 and the 60 of the night: at least 78 of 86 within 2 s, none later than 3 s | **holds: 81 of 86** (94 %), slowest 2.13 s |
| 2. In every case nothing refused or escaped, region peak below 8,000,000 B, no panic, no BLOCKED, last state write good, Guards the same, wipe whole, leak counters 0 | **holds** in all 75 cases: 0, 0, at most 6,813,372 B, 74 of 74 writes and wipes good |
| 3. Case 9 of r175e reached 3 times and clean | **holds: 3 of 3** |

| What is not shown | |
| --- | --- |
| A directory that lacks microdescriptors when its replacement is due (point c) | not made: the six cold starts were used up before. Still only a host test, and one case of #175 that did not count |
| A reconnect beside a refresh | can still break until the core connects above Tor's priority ([#175](175-first-connection.md), section 1) |

## 1. The run

r175f exactly as in #175 (app SHA-256 `91f023a02c4ce41fba1e8d186409a09c623470ba0b8fb75be67d18096a259340`), from 22:27 to 07:30, one process, one boot, nobody at it. 75 cases. The runner ended by itself: Tor stopped and wiped, load off.

| Cases | Clean | Not due | Not clean, invalid |
| --- | --- | --- | --- |
| a) the limit of 300 s | **3** | 3 | 0 |
| b) stop with the relay online | **40** | | 0 |
| b) stop at a drawn moment | **20** | | 0 |
| c) lacking microdescriptors | not made | | |
| d) start with the hold, refresh due at once | **7** | | 0 |
| the first boot's start and its stop, no load | 2 | | 0 |

## 2. a) Case 9 of r175e on purpose

A cold start under load, a full refresh asked for within 0.8 s after READY. **In all six the refresh waited 300 s and went on by the limit while the start's save was still running**, also in the three that do not count.

| Case | Began | Wait | The start's save ended, after READY | Decoder's live memory | Region peak | Refused, escaped | Newer directory | Its save | Saved after the body came |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **3** | 23:03 | 300.0 s | 424 s | 613,068 B | 6,760,432 B | 0, 0 | yes | 298 s | 1,167 s |
| 13 | 00:03 | 300.2 s | 425 s | 613,084 B | 6,768,544 B | 0, 0 | no: NOT DUE | | |
| 24 | 01:04 | 300.9 s | 388 s | 613,056 B | 6,433,972 B | 0, 0 | no: NOT DUE | | |
| **32** | 02:04 | 300.5 s | 405 s | 613,084 B | 6,759,528 B | 0, 0 | yes | 287 s | 882 s |
| 45 | 03:03 | 300.3 s | 448 s | 613,096 B | 6,813,372 B | 0, 0 | no: NOT DUE | | |
| **58** | 04:04 | 300.3 s | 423 s | 613,052 B | 6,800,416 B | 0, 0 | yes | 294 s | 866 s |
| r175e, 9 | | 300.5 s | | **2,121,000 B** | **7,980,140 B** | **71, 71** | yes | | |

- **The repair works on the board:** the refresh was decoded with its own cache of 512 KiB each time. In case 3 the start's work was released only 144 s after the refresh had begun, so without the repair the start's 2 MiB cache would have been in use.
- After the limit the refresh still waits for the running save (#172's turns), so it began at 388 to 448 s, not at 300 s.
- **Three were not due because my timing was not safe enough.** The refresh asked at minute 16 to 18. From #174's data I had expected nearly every cache to have the new directory by then; three of six did not.
- **Case 3's save was late,** inside the 20 minutes by 33 s. 13 microdescriptors were at no cache that was asked; a save waits up to 300 s for such ones (304 s here). The decoding and applying before it took 330 s, the save itself 298 s.
- In case 32 the first cache sent a directory one hour older; Arti did not use it and got the newer one from another cache.

## 3. b) The stops under load

| | Stops | Within 2 s | Median | Slowest |
| --- | --- | --- | --- | --- |
| #175, 2026-12-26 | 26 | 23 (88.5 %) | 1.62 s | 2.13 s |
| night, relay online | 40 | 38 | 1.55 s | 2.05 s |
| night, drawn moments | 20 | 20 | 1.18 s | 1.98 s |
| **night, together** | **60** | **58 (96.7 %)** | | 2.05 s |
| **all of r175f** | **86** | **81 (94.2 %)** | | **2.13 s** |

- The drawn moments fell into: loading the stored directory (12), waiting for the relay (5), certificates, microdescriptors, relay online (1 each).
- **The two late ones** (both with the relay online), steps in ms after the stop:

| Case | Whole | Tor's own part | Steps | After it |
| --- | --- | --- | --- | --- |
| 7 | 2,046 | 1,563 | 37, 38, 381, 382, 608, 608, 614, 618, 1300, 1398 | 439 |
| 57 | 2,036 | 1,627 | 99, 101, 631, 632, 764, 764, 781, 786, 1410, 1483 | 364 |

  An ordinary one has 24, 178, 266, 270, 937, 1007. The time is lost early in both, by the third step: 0.2 to 0.45 s; the rest is as always. In case 57 a Guard update was running at the stop.
- The other 14 stops of the night, not counted here as planned: a) 1.20 to 1.71 s, d) 1.13 to 1.92 s, the first one without load 1.18 s.
- Two broken TLS handshakes in the log (cases 10 and 64) are the test's own: the drawn stop fell into the handshake.

## 4. c) and d)

- **c) Possible with this image, but not made.** The plan was a cold start whose save is forced at READY, while microdescriptors are missing. a) needed all six cold starts, because three were not due.
- **d) 7 of 7 clean:** relay online after 32 to 57 s, no broken handshake, the refresh saved after 440 to 748 s. With #175's ten, 17 of 17 starts under load with the hold on r175f.

## 5. Archive 0.175.0

| | |
| --- | --- |
| File | `libsimplego_tor-0.175.0-esp32p4-idf6.1.1.a`, 65,872,368 B |
| SHA-256 | `e5595cc79901abd44ee8d7d4c36f0c7efcc9a46b5007defb88c852224c97adb4`, pinned in `prebuilt/archive.cmake` |
| Built | 2026-12-26 with `build-archive.ps1 -Version 0.175.0`, production profile; not built again |
| Phone link check | **PASS** (build only, repeated on 2026-12-27 with the pinned file): no missing and no duplicate symbol; `simplego_tor_need`, `simplego_tor_stopped`, `simplego_tor_region_wipe`, `simplego_tor_set_exits` and the three pthread wraps linked, no lab symbol |

**From the sources of r175f:** the component's Rust files are identical in the repository and in the lab, and the component has not changed since r175f's commit. The archive was built one lab commit after the image. That commit changes three lines inside a `#[cfg(test)]` module of tor-hsclient, which is not compiled into an archive.

| Lab item | In the archive |
| --- | --- |
| **In, #175:** the hold before the first connection, shared rows of microdescriptors, the save's gate and its one deflate state, a refresh's own cache (`refresh_begins`), a due directory in use replaced by the loop, the shorter wait for a service's answer | yes |
| **In, rows:** `steps`, `at`, `at_ms` in `stream_open`; `first_connection`; `refresh_hold` | yes |
| **Out:** every `sgtor_lab_*` function and console word, the switches of the lost-answer test, the rows `cons_answer` and `circ_times`, the activity labels | no |

## 6. Where things are

- COM8: r113a, installed with `--hold` after the identity check. The Phone's ports and checkouts were not touched.
- Runner, reader and the drawn moments: `experiments/arti-p4-desk/series176.py`, `moments176.json`. Raw logs stay private.
