# #163: lab rows gated behind `lab`, archive 0.161.0 pinned

2026-12-21, about 1 h wall clock. Branch `feat/phone-19z5` (draft PR #45) on 155c70c. Desk board COM8 only, one warm start. No merge.
Sascha's decision: build 0.161.0 now; B of #162 (stop under full #115 load 2,331 ms, `tor_stopped` 2,740 ms) is a known point, not worked on.

## 1. Gating (the only code change)
Everything #162 section 3 found is behind `lab` now; behaviour in both profiles is otherwise unchanged (the priority raise on stop, the save's
stop looks and the fixes of #156 to #161 stay active in both).

| Item | Where | Production |
| --- | --- | --- |
| `dir_body` row (`set_body_row` registration in `session()`) | `board_smp.rs`, `#[cfg(feature = "lab")]` | out |
| `tor_dirclient::lab::set_body_row`, `BODY_ROW`, `body_row` | Arti `tor-dirclient`, new feature `lab-obs` (`body_row` is an empty inline function without it) | out |
| `tor_stop` keys `steps`, `raised_prio`, `save_gaps` | `board_smp.rs`, added to the row only under `lab` | out |
| `STOP_STEPS`, `STOP_AT`, `stop_steps`, `RAISED_PRIO`, `save_gaps`, `stop_step` (no-op without `lab`) | `board_smp.rs` | out |
| `dir_saved` row key `save_gaps` | `board_smp.rs`, under `lab` | out |
| `tor_llcrypto::lab_prof::savegap` meter (T0, LAST, PHASE, MAX, LOOKS, STOP_*, `NAMES`, `stats`) | Arti `tor-llcrypto`, feature `lab-obs` | out |

`savegap::look`, `look_same`, `begin` and `end` stay in the production archive: `look` is the save's check of the stop flag (it returns
the cancel error); without `lab-obs` it does only that. Features: `p4-tor/lab` enables `arti-client/lab-obs`, which enables
`tor-dirmgr/lab-obs`, `tor-dirclient/lab-obs` and `tor-llcrypto/lab-obs`. Lab diff: [`lab163.patch`](../../experiments/arti-p4-desk/lab/lab163.patch)
(lab commit 2667e2a). The host test `stop_160` reads `savegap::stats` and needs `--features lab-obs` (not run here).

**Other ungated lab rows:** none found that is new. Method: the event names in the lab sources against the strings of the new archive and of
0.150.0. The only names that differ are `dir_save_cancelled`, `start_work_released` and `tor_stop` (production rows of #156 to #160). The
rows `exit_path`, `exit_stream`, `exit_try`, `stale_test`, `clock_probe` and similar are in both archives unchanged (0.150.0 was approved
with them); they were not changed here.

## 2. Lab check, image r163a
Built with the r161b settings (`-Out D:/t163/desk-r163a -Core 2b814e1 -Relay relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288
-ArenaBytes 8000000 -TorPriority 3 -Stacks133 -Labels145 -Gens150`), app SHA-256
`9b4bcc1a63667793baa5df671d3d1b10a8fc0071b665bae9b688213d2e4862a4`, installed with `--hold`, `comreset`, first boot watched to READY
(367 s by the runner), no panic, no stack overflow, 0 task-watchdog reports, no boot loop. Plan `first163` (`series163.py`, copy of `series162.py`).
- `dir_body` rows appear (4 in the capture: `card_lzma` consensus, `spool_zstd_pieces`, `spool_read`).
- `tor_stop.steps`, `raised_prio`, `save_gaps`: the keys are in the image ELF; **the row itself was not seen on the board**: a stop (`torarenastop`)
  restarts Tor and would have been a second warm start, over the budget. Budget used: 1 warm start, no cold start. Ledger 250 -> 251 (the install
  boots twice, see #107). COM8 runs r163a now (not held, not back on r113a).

## 3. Archive 0.161.0 (production profile, feature `board`)
`build-archive.ps1 -Version 0.161.0 -SimpleGo D:/t101/simplego -EspHosted D:/n68/p4-image/managed_components/espressif__esp_hosted` (pwsh 7).
**65,595,450 B, SHA-256 `754ad01d079a607cae286b3170b4186c62f49510c253fa0b26b021bdc94bf36f`**, pinned in `prebuilt/archive.cmake`
(the #162 candidate was 65,664,410 B and had the lab rows; its folder `D:/t162/candidate` is deleted).

| Item | Result (`nm -C`, `strings` of the archive) |
| --- | --- |
| Out: `torsavenow`, `zstdtest`, `zstd_selftest`, its frame | none (0 / 0) |
| Out: `dir_body`, `set_body_row`, `body_row`, `raised_prio`, `save_gaps`, `STOP_STEPS`, `stop_steps`, `RAISED_PRIO` | none |
| Out: gap meter | only `savegap::look` and `look_same` (the save's stop looks); no `stats`, `NAMES`, counters |
| Out: `SG150`, `SG145`, `SG141` rows, activity labels, `arena_stop` | none (as 0.150.0: only `sgtor_label_set`) |
| In: x-zstd decoder with card-backed history | `ZstdThread`, `sgtor_ZSTD_lab_setHook`, `sgtor_ZSTD_decompressContinue`, `spool_zstd_pieces`, `card_zstd` |
| In: #156 to #160 | stopped signal, slot-with-compact rule, refresh hold (`start_work_released`), `dir_save_cancelled`, 512 KiB refresh cache, save/load stop raising (symbol `sgtor_task_raise`), exact md index (code; not separately named in symbols) |
| Phone link check (build only) | PASS: ELF links, 33 `sgtor_ZSTD_*` symbols, no unprefixed `ZSTD_decompress`, no duplicate or missing symbol, no `sgtor_lab_*` or `dir_body` in the ELF |
| Exports | `simplego_tor_need`, `simplego_tor_stopped`, `simplego_tor_region_wipe` defined (`T`) in the component's `libsimplego_tor.a` of the link-check build |

Corrected after the first report: pick by row index and the exact md index **are** named in the archive's symbols (section 6); only the guard flush has no symbol of its own (proved by source, section 6).

## 4. docs/integration-phone.md
New section 32 (extend only): `simplego_tor_need`, `simplego_tor_stopped`, stop behaviour and times, Sascha's stop rule, the fixes since 0.150.0,
the known points, licences (zstd-sys 2.1.2 BSD-3-Clause; libzstd 1.5.7 BSD-3-Clause OR GPL-2.0-only, used under BSD-3-Clause).

## Not covered
No board series on the production archive; the `tor_stop` row with `steps` not seen on the board (sections 5 and 6 below were added after the first report).

## 5. Host tests after the gating
Lab Arti `D:/t82` at commit 2667e2a, `cargo test --release`, nightly-2026-10-19, separate target dirs `D:/t163/tgt-host-lab` (with `lab-obs`) and
`D:/t163/tgt-host-prod` (without), `--test-threads=1` where the suite says so. "prod" = the production feature set without `lab`/`lab-obs`.

| Suite | lab (`lab-obs`) | production (no `lab-obs`) |
| --- | --- | --- |
| tor-dirclient `--lib` | 33 passed, 1 ignored (twice) | 33 passed, 1 ignored (twice) |
| tor-dirmgr `--lib` (`lab-compact-cache rusqlite/bundled`) | 68 passed | 68 passed |
| tor-netdir `--lib` | 37 passed | 37 passed |
| p4-tor `stop_160` | 2 passed | **skipped: does not compile without `lab-obs`** (`savegap::stats` gated) |
| p4-tor `stopped_156` / `interrupted_save_156` / `stop_153` / `blocked_153` | 4 / 2 / 3 / 2 passed | 4 / 2 / 3 / 2 passed |
| p4-tor `save_check_121` / `census_156` / `first_save_154` / `save_wait_124` / `chunks_142` | 1 / 1 / 3 / 1 / 1 passed | 1 / 1 / 3 / 1 / 1 passed |
| p4-tor `md_123` (`host-compact`) | 4 passed | 4 passed |
| p4-tor `refresh_121`, `stream_120` (`host-compact`, `SG_DIR_117` = the private #116 copy) | 1 / 1 passed | 1 / 1 passed |

Notes: (1) the first, parallel run of tor-dirclient failed `test_download_truncated` in both profiles (32 passed, 1 failed); it passes alone and
the full suite passes twice per profile with `--test-threads=1` (a timing race between parallel tests; it was not run on the pre-gating commit, so
"not caused by the gating" rests on it failing the same way in the profile with no gating effect on that code, not on a baseline run).
(2) `md_123`, `refresh_121` need `host-compact` (optional dependencies); the first run without it did not compile and is not counted.
(3) `refresh_121` and `stream_120` need the private directory copy (`SG_DIR_117`, folder with `dir-copy.bin`); never in the repo.
Total with the pass counts above, lab: 33 + 68 + 37 + 2 + 4 + 2 + 3 + 2 + 1 + 1 + 3 + 1 + 1 + 4 + 1 + 1 = 164; production: 162 (without `stop_160`'s 2).

## 6. Proof that the three fixes are in the production archive
The production archive build resolved these features (from `cargo build --unit-graph` with the archive's command line, `--features board`):
`p4-tor` [board, durable, lab-live]; `arti-client` [... lab-durable, lab-live, ... no `lab-obs`]; `tor-dirclient` [hs-client, tor-hscrypto, xz,
zstd]; `tor-dirmgr` [compression, **lab-compact-cache**, static]; `tor-llcrypto` [... no `lab-obs`]; `tor-netdir` [default, hex, hs-client,
hs-common, time, tor-hscrypto]. With `--features "board lab"` the only additions are `lab`, `lab-obs` (arti-client, tor-dirclient, tor-dirmgr,
tor-llcrypto). The sources compiled are `D:/t82/crates/*/src/lib.rs` and the files below, not copies.

| Fix | Source (lab HEAD 2667e2a) | cfg around the change | In the archive |
| --- | --- | --- | --- |
| Pick by row index | `crates/tor-netdir/src/lib.rs`: `pick_relay` (line 1751), `usable_rs_idx` (1829), `pick_n_relays` (1921) | none: the nearest `#[cfg]` lines are 1616 and 2023 (`hs-common`, other items); `tor-netdir` has no `lab` feature | symbols `NetDir::usable_rs_idx::<...select_relay...>`, `...select_n_relays...`, `NetDir::relay_by_rs_idx` (T) |
| Exactly sized md index | `crates/tor-dirmgr/src/storage/ram.rs`: `MdIndex` (59), `MdShard`, `merge` (100, `reserve_exact`), `RamStore.microdescs: MdIndex` (174); module `ram` is `#[cfg(feature = "lab-compact-cache")]` (`storage.rs` line 30) | only `lab-compact-cache`, which the archive build has on (the compact store is the Phone's store); `#[cfg(test)]` on the test helper `capacity` (139) | symbols `<[MdShard; 16] as Default>::default`, `MdShard::iter`, `MdIndex::get` |
| Guard flush during the save's end | `components/simplego_tor/rust/board_smp.rs` stop path: `raise_lowered(); let flush = owner.flush()...; ... snap.join()` (about 1648 to 1661) | the file's 35 `#[cfg(feature = "lab")]` attributes each guard a single item or statement; none covers lines 1640 to 1670 (the nearest are the `save_gaps` key at 1589 and `sgtor_lab_yield` at 1687); `stop_step(n)` calls inside the path are no-ops without `lab` | no symbol of its own (inline in the session closure); the row `tor_stopping` with `flush_ok` is in the archive's strings (2 hits), and `sgtor_task_raise` is called by `raise_lowered` |

The guard-flush order (flush, then join) is therefore shown by the source and the cfg layout, not by a symbol; the board proof is the r161b series (#162: slot-part stops end at their next chunk, restarts load the older slot).
