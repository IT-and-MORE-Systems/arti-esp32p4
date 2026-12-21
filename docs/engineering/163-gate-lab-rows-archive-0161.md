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

Not separately named by symbol: "guard flush during the save's end" and "pick by row index" (inlined; evidence is the source, r161b board series).

## 4. docs/integration-phone.md
New section 32 (extend only): `simplego_tor_need`, `simplego_tor_stopped`, stop behaviour and times, Sascha's stop rule, the fixes since 0.150.0,
the known points, licences (zstd-sys 2.1.2 BSD-3-Clause; libzstd 1.5.7 BSD-3-Clause OR GPL-2.0-only, used under BSD-3-Clause).

## Not covered
No board series on the production archive; the host tests were not run after the gating; the `tor_stop` row with `steps` not seen on the board.
