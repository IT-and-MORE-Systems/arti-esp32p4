# #147 results: board series for r145a, four host tests, archive 0.145.0

Desk board COM8 only, 2026-12-19, 12:15 to 13:48 (1 h 33 min of 2 h 30 min). Image r145a
(`D:/t145/desk-r145a/build/sg_desk_device.bin`, SHA-256 `60e511e4...84cd85`, checked before installing), installed with `--hold`,
settings as r142b, activity labels on, return-address tags off. Runners: [`series147.py`](../../experiments/arti-p4-desk/series147.py)
(from `series143.py`, label r145a), [`sum147.py`](../../experiments/arti-p4-desk/sum147.py), new
[`case147.py`](../../experiments/arti-p4-desk/case147.py) (per-case figures, SG145 act peaks, `dir_save_deferred` rows) and
[`leak147.py`](../../experiments/arti-p4-desk/leak147.py) (case L per cycle); `run092.py`: boot budget 221 to 225 (the budget file was
exhausted; +2 cold, +2 warm as in each series). 1 MB = 10^6 bytes. No code changes except these scripts. Captures stay private.

## Result

| Case | Region peak (margin to 8,000,000) | Largest free, lowest | Refused / escaped | Internal RAM lowest | READY | Save | Task-wdt |
| --- | ---: | ---: | --- | ---: | --- | --- | ---: |
| L (warm boot, 10 stop/wipe/start) | 7,146,388 (853,612) | 802,816 | 0 / 0 | 238,948 (flat) | 1st boot 64 s (warm) | done on that boot (as saved) | 0 |
| A cold, no load | 7,316,880 (683,120) | 376,832 | 0 / 0 | 234,808 | 137 s (runner wait 103.8 s) | **yes**, 36 s save, 173 s after boot | 0 |
| C refresh under load | 7,408,724 (591,276) | 401,408 | **0 / 0** | 218,244 | refresh 284 s (`dir_update` to READY) | **yes, 9.3 min after the refresh's READY** (14.1 min after the request); 221 s save | 0 |
| B cold under load | 7,327,836 (672,164) | 327,680 | 0 / 0 | 213,572 | 373 s | **yes**, 298 s save, 319 s after READY | **5** |

In every case: `rust_outside` 0, stacks outside 0, `foreign` PASS (0 in every row with `foreign_exact` 1; nonzero only in rows with
`foreign_exact` 0: A max 192, C 356, B 8,224), no stack overflow, no panic, no unexplained boot, card-file peak 2.
**`dir_save_deferred`: 0 rows in every case, including C** (longest deferral 0): the gate never put a save off. C's request was
at about 13:08 (between 5 and 25 minutes past the hour; one wait of 24.7 min before it, none after).
B's five task-watchdog reports are counted only (not in the expected list; #143's B was the same kind of load, no Tor fault was named).
Compared with #143 (r142b): C refused 5 / escaped 5 -> **0 / 0**; peaks 7.15 to 7.41 MB (r142b C 7.37 MB).

**Per activity** (peak, live bytes at the region's peak, largest over the rows of the run; B, the worst case; C and A within 5 %):
`circuit` 4,107,848 / 4,107,848; `decode` 2,199,896 / 2,199,840; `netdir_build` 1,356,684 / 1,299,548; `save` 1,222,168 / 1,150,164;
`store` 1,145,496 / 1,106,220; `netdir_swap` 556,548 / 289,580; `parse` 377,188 / 214,276; `compact` 268,212 / 0; `start` 165,980 /
38,592; `none` 54,940 / 42,452. A: `start` peaks at 3,886,464 (the cold start's own tables), C's refresh peak is `circuit` 4.1 MB +
`decode`/`netdir_build`. No refusals by any activity (`act_misc.last` empty in every case).

## L: the leak

Ten cycles (`torarenastop`: stop, wipe, start, to READY, each 33 s), then `torwipe` while Tor runs: **refused** (rc 259).

| Cycle | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Left in region after wipe (blocks) | 445 | 488 | 499 | 506 | 539 | 545 | 554 | 589 | 595 | 602 |
| bytes | 39,480 | 40,088 | 41,012 | 42,080 | 45,392 | 46,284 | 49,228 | 52,584 | 52,384 | 52,220 |
| Internal RAM free | 245,600 | 245,408 | 246,080 | 246,832 | 246,904 | 246,840 | 246,484 | 246,472 | 246,560 | 246,480 |
| `region.sync[2]` | 4,811 | 5,877 | 6,950 | 8,047 | 9,216 | 10,383 | 11,530 | 12,675 | 13,828 | 14,984 |
| `region.tls[2]`, `[3]` | 27, 15 | 38, 26 | 47, 37 | 58, 48 | 69, 59 | 80, 70 | 91, 80 | 102, 91 | 113, 102 | 124, 113 |

Internal RAM is **flat** (245.4 to 246.9 KB free, lowest 238,948 constant). Rust heap blocks after each start: 1,782 to 3,174, no growth.
Region leftovers grow by about **+19 blocks and +1.4 KB per cycle** (445 -> 602 blocks, 39 -> 52 KB).

**Which activity (`SG145 act` after each wipe, live blocks / bytes):** `start` 215 / 12.4 KB (237 in cycle 1), `circuit` 63 to 73 / 4 to 9 KB,
`none` 36 / 3.1 KB, `decode` 0 or 1: each **flat or noisy, none grows**. Their sum is about 315 to 327 blocks from cycle 2 on, while the
region's left count keeps growing: the **growing part is blocks of earlier starts** (`unknown_free` about 300 per start: frees of blocks made
before this start's label table was cleared), which the per-start labels cannot attribute (+11 blocks per cycle in cycles 2 to 10,
about 163 -> 288 unlabelled). The labels therefore **do not name the owner**; they rule out that a block of the current start's `start`,
`circuit`, `decode`, `parse`, `save` or `netdir_*` work is the one that grows. The counters that grow with it are the TLS walk's
(`tls[2]`, `[3]`: +11 per cycle, as #139's Thread-handle leak) and the sync objects' operation count; this is consistent with the
known TLS leak, **not proven**. It does not block the archive (the wipe clears it; internal RAM flat).

## Host tests (release unless noted; own target dir `D:/t147/tgt-rel`, debug in `D:/t82/target-host145` after the disk filled)

| Test | Profile | Result |
| --- | --- | --- |
| p4-tor `region_130` (17 tests, 2 flow-only ignored) | release | **PASS** 17, 299.6 s |
| p4-tor `stream_120` | release | **PASS** 1, 81 s |
| p4-tor `pack_109` | release | **PASS** 1 |
| p4-tor `pack_109` | debug | **overflow** (`dirpack` thread, 96 KiB stack; exit 0xC00000FD) |
| tor-dirmgr `cons_round_trip` | release | **PASS** 1 |
| tor-dirmgr `cons_round_trip` | debug | **overflow** (`dirpack` thread, same) |

Both pass in release and overflow only in debug (the debug build puts `CompressorOxide` on the worker's stack; also on lab142b, not caused
by #145; not fixed here). A first debug attempt with a new target directory failed with "disk full" (D: at 100 %); I deleted my own
`tgt-dbg` and used the old test target. SG_DIR_117/SG_COLD_122 pointed at the private copy.

## Archive 0.145.0

Every expected value holds (the small leak excepted), no case failed on a Tor fault, the four host tests pass in release: archive built
with `build-archive.ps1 -Version 0.145.0` from lab `5e0a492` (r145a state), production profile, labels off.

- `components/simplego_tor/prebuilt/libsimplego_tor-0.145.0-esp32p4-idf6.1.1.a`, 65,392,514 B, SHA-256
  `070bbbcdc7b12c668613f35509b14a8fbf881c1882378d83145f187764c0ef26`, pinned in `prebuilt/archive.cmake` (the file is not in git).
- No `SG145 act` rows in the archive; the label hook stays as a call to `sgtor_label_set`, which `sg_tor_arena.c` defines as a no-op with
  labels off. The save gate (`dir_save_deferred`) is in the archive. Phone link check (build only): **PASS**.
- 0.142.0 is replaced as the pinned archive.

## Boards and time

Boot count: 3 starts (L's first warm boot, A cold, B cold; C and L ran on the running board; the budget file: 221 -> 224 of 225). Install
of r145a ran twice (the first run stopped before any boot at the budget check). COM14 untouched, no eFuse, no erase-flash, guard state
untouched. COM8 left on r113a with `--hold`. Time used: 1 h 33 min.
