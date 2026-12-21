# #162 results: board series for r161b (x-zstd through the card), no archive 0.161.0

Desk board COM8 only, 2026-12-21, 09:43 to about 11:20 by the PC clock (about 1 h 37 min of 2.5 h). Branch `feat/phone-19z5` (draft PR #45)
on top of 52af364. Image r161b, SHA-256 `586f3898217c8b5588b01a2aedc4dc7927ac8c6e631f3964d6cd2a4fc254b9e2` (checked against both the #161
image folder and the private `matched/r161b` copy before installing), installed with `--hold`, first boot watched to READY (42 s), no panic,
no stack overflow, no boot loop. No code changes except scripts: [`series162.py`](../../experiments/arti-p4-desk/series162.py),
[`sum162.py`](../../experiments/arti-p4-desk/sum162.py) (copies of the #161 ones; plan `first162` added, cases use `probe159`, `c1full`,
`cyc5`, `savestop160`, `coldstop158`), [`digest162.py`](../../experiments/arti-p4-desk/digest162.py) (one line per boot and the region
before every `dir_loaded` and after every wipe), and the boot cap of `run092.py` (252 -> 254). Captures stay private (runs `O162`,
`P162`, `C1162`, `L162`, `S162`, `B162`). 1 KB = 1000 B. COM14 not touched. COM8 is back on **r113a with `--hold`** (install PASS, not booted).

**No archive 0.161.0.** Two reasons, both measured: B's `tor_stopped` under load was 2,740 ms (expected within 2 s), and the archive
that the script builds still carries lab rows that the assignment keeps out (section 3). 0.150.0 stays pinned. `docs/integration-phone.md` is
unchanged (it extends only with an archive).

Boots: **3**: O (warm, `comreset` after the install), C1 (cold, `sdformat16` then `torphone warm`), B (cold, same way). Of the budget of 3 cold
and 4 warm that is 2 cold and 1 warm. P, L and S ran on O's and C1's boot; their restarts happen inside the boot. Ledger 247 -> 250.
Order used (to meet the hourly window for C1): O, P (on O's warm boot), C1 (10:02, refresh asked 0.8 s after READY, 10:07 by the PC clock, inside
the 5 to 25 minutes past the hour window), L and S (on C1's boot after warm restarts: every restart in L and S is a warm start from the
card), B.

## 1. Cases

Region peak is the boot's peak counter (it does not reset at a restart): L and S ran on C1's boot, so their peak is C1's 7,383,528 B and the
peak within L or S alone is not separable (no row of it is higher).

| Case | Region peak (margin to 8,000,000) | Refused | Escapes | `rust_outside` | Foreign | READY / refresh | Saved | Stop (ms, rc) | `tor_stopped` (ms from the stop's start) | Largest free after stop and wipe (blocks) | Internal RAM lowest | Task-wdt |
| --- | --- | --- | ---: | --- | --- | --- | --- | --- | --- | --- | ---: | ---: |
| O warm first boot | 5,558,044 (2,441,956) | 0 | 0 | 0/0/0 | PASS | 42.0 s (runner); `tor_ready` 24.5 s after the start | yes, generation 2, slot 1, 30.9 s (compact 4.6 s) | none | n/a | | 237,284 | 0 |
| P `torupdatefull`, 10 min | 7,223,080 (776,920) | 0 | 0 | 0/0/0 | PASS | refresh asked at 92.3 s of the capture, replaced at 56.8 s after its request, `dir_update` complete 57.6 s | no new one (the refresh's directory is not newer; the start's own save above ran during P) | none | n/a | lowest 401,408 during the refresh | 234,880 | 0 |
| C1 cold, `torupdatefull` at READY | **7,383,528 (616,472)** | 0 | 0 | 0/0/0 | PASS | READY 111.6 s after `torgo` (runner), 97.6 s since the start; refresh asked 0.8 s after READY, **complete 92.7 s later** (x-tor-lzma body to the card) | yes, generation 1, slot 0, 34.5 s (the save was put off once, `dir_save_deferred` "low memory", then ran) | the previous boot's stop at the start of C1: **902, rc 0** (no load) | **1,292** (345 after the stop returned) | 1,507,328 after the refresh | 234,272 | 0 |
| L, 5 cycles stop/wipe/start | 7,383,528 (same boot) | 0 | 0 | 0/0/0 | PASS | 5 of 5 READY, about 35 s | | 998 / 857 / 501 / 627 / 523, rc 0 | 1,040 / 892 / 536 / 662 / 558 | **2,686,976 each** (blocks 446 / 469 / 498 / 500 / 503; region used 63,772 to 68,472 B) | 234,272 (flat) | 0 |
| S, `torsavenow` under the #115 load, 4 stops | 7,383,528 (same boot) | 0 | 0 | 0/0/0 | PASS | restarts warm | stops at 5 s (snapshot), 12 s and 20 s (consensus) in the slot part: `dir_save_cancelled` x3; the 4th, 1 s after `save_slot_done`, in the **compact part** (generation 2 slot 1, compact `stopped`); the last forced save done: generation 3, 140.1 s | 1,828 / 1,466 / 1,601 / 1,519, rc 0 | **1,872 / 1,731 / 1,797 / 1,598** | **2,686,976 each** (blocks 547 / 540 / 541 / 590; used 71,252 to 194,020 B) | 217,016 (under load) | 0 |
| B cold under load, stop 90 s after READY, cold restart | 6,767,312 (1,232,688) | 0 | 0 | 0/0/0 | PASS | start 1 READY 311.4 s since its start (runner 398.9 s); restart READY 349.2 s | start 1: first save `dir_save_cancelled` by the stop; restart: generation 1, slot 0, 315.4 s (compact 33.5 s; 342 s after READY by the runner) | **2,331, rc 0** (steps: loop left 520, save joined **1,602**, thread end 2,182) | **2,740 (not within 2 s)** (359 after the stop returned) | **2,621,440** (443 blocks, used 40,384 B) | 211,180 | **7** |

Region before `dir_consensus` of each start (the `dir_loaded` row: region used / blocks / largest free): C1 cold start 794,328 / 1,718 /
7,077,888; B cold start 691,564 / 1,559 / 7,208,960; B cold restart after the stop and wipe 40,384 / 443 / 2,621,440; the L warm
restarts 63,772 / 446 / 2,686,976, then 65,600 / 469, 68,472 / 498, 68,472 / 500, 67,592 / 503 (largest free 2,686,976 each); the S warm
restarts 153,036 / 564, 158,140 / 579, 71,252 / 541, 194,020 / 590 (largest free 2,686,976 each). After each wipe: `rc` 0, `not_wiped` 0,
`intact` 1, `threads_alive` 0; every wipe came after `tor_stopped` (`running/tasks/threads/dir_work` 0 in every row).

### What each was
- **O**: warm start from the card (slot 0, generation 1, its compact file; slot 1 rejected "no valid header"). `dir_body`: one row.
- **P**: a full refresh on the warm board, watched 10 minutes: 0 refused, 0 escapes, refresh peak 7,223,080, `largest_after` 606,208.
- **C1**: #160's case A on r161b: cold start, full refresh at READY held for the start's work, then run. Peak 7,383,528 (#161's O161:
  7,388,120). The rows `start_work_released` (the refresh hold counter) were not in the capture (cut by other tasks' prints): the
  hold is not re-confirmed here; the refresh ran after the start's work (request at 145.2 s of the boot, 0.8 s after READY, response
  after the save was put off).
- **L**: five warm restarts, every stop under 1 s, every `tor_stopped` under 1.1 s, internal RAM flat, the small per-start leak as before
  (446 to 503 blocks left, 59.7 to 61.4 KB at the first two wipes, up to 145.9 KB at the third and fourth).
- **S**: four stops of interrupted saves under load. Every restart loaded the **older complete slot (generation 1, slot 0) with its compact
  file**; after the compact-part stop slot 1 (generation 2) was rejected "no compact file (older slot with one first)" and slot 0 loaded.
  **Never BLOCKED.** Stops under load 1,466 to 1,828 ms, `tor_stopped` 1,598 to 1,872 ms: within 2 s, with a margin of 128 ms at worst.
  The gap meter saw the stop in 253 ms (snapshot), 140, 31 and 25 ms (consensus, compact export); the longest look-to-look stretch in the
  S boots was 5,157 ms (`snapshot`, the first slot part).
- **B**: cold start under the load (7 task-watchdog reports, the load's effect as in #159's 11), stop 90 s after READY: **stop rc 0 in
  2,331 ms, `tor_stopped` 2,740 ms**. The slot save thread joined 1,082 ms after the loop was left (#159: 2.2 s). The restart was a cold
  start (no slot after a stopped first save), READY, saved. Measured, not examined. Expected within 2 s: **not met** (with load);
  without load every stop was 0.5 to 1.0 s (L) and 0.9 s (C1's stop).

## 2. Encodings

| Document | Encoding | Path | Rows |
| --- | --- | --- | ---: |
| Consensus (cold start, refresh, full refresh) | **x-tor-lzma every time** | `card_lzma` | 2 (C1), 2 (B), 1 (P) |
| Certificates | x-zstd | `oneshot_zstd` (13,946 B wire) | 1 (C1), 2 (B) |
| Microdescriptor batches | x-zstd | `spool_zstd_pieces` (51,506 to 57,618 B wire) | 20 per start (C1: 20, B: 43 over two starts) |
| Other | identity | `stream_ram` | 1 per start |

**No cache sent an x-zstd or uncompressed consensus in this series** (as in #158 to #161). The board check of the card body file path for
an x-zstd consensus and of the stream path for an uncompressed one is **INCONCLUSIVE**; the proof of x-zstd stays #161's self test (digest
match on the board, three runs) and the host tests (33 of 33). 0 refused on every microdescriptor batch (the 64 KiB pieces path).

## 3. The archive: not built into the pin

`build-archive.ps1 -Version 0.161.0 -SimpleGo D:/t101/simplego -EspHosted D:/n68/p4-image/managed_components/espressif__esp_hosted` ran
once from the lab state (Arti `D:/t82` HEAD `9aab707`, r161b plus the test-only change; `board_smp.rs` as in the repo) with the production
profile (feature `board`, no `lab`). It was started before B ended, as a candidate; **it was not pinned**: `archive.cmake` was reset
and the archive moved out of the component (`D:/t162/candidate`, not in git), so the version 0.161.0 has no pinned SHA-256 and can still be
built.

| | |
| --- | --- |
| Candidate | 65,664,410 B, SHA-256 `6bfc8f7ae217e623862d958e9f89f9fee209eda61d02af81f84c24fa0119698f` (0.150.0: 65,393,592 B; +270,818 B) |
| Phone link check (build only) | **PASS**: the link-check ELF links with the candidate; the `sgtor_`-prefixed libzstd symbols (33 `sgtor_ZSTD_*` in the ELF, `sgtor_ZSTD_decompressContinue`, `sgtor_ZSTD_lab_setHook`) cause no duplicate and no missing symbol; no unprefixed `ZSTD_decompress` in the ELF |
| Exports | `simplego_tor_need`, `simplego_tor_stopped` and `simplego_tor_region_wipe` are defined (`T`) in the component's `libsimplego_tor.a` of the link-check build; no `sgtor_lab_*` export in the archive |

How in and out were checked (`nm -C` and `strings` of the archive, against the 0.150.0 archive):

| Item | Expected | Found |
| --- | --- | --- |
| zstdtest, its synthetic frame, `torsavenow` | out | **out**: no `zstd_selftest`, `zst161`, `zstdtest`, `torsavenow` symbol or string; the archive grew by 270 KB, not by the frame's 1.0 MB |
| Generation tags, activity labels | out | **out**: no `SG150`/`SG145`/`SG141` rows; only `sgtor_label_set` (a no-op with labels off) as in 0.150.0 |
| Block-by-block x-zstd decoder with card-backed history, patched zstd-sys, md pieces | in | **in**: `ZstdThread`, `sgtor_ZSTD_lab_setHook`, `spool_zstd_pieces`, `card_zstd` |
| Stopped signal, slot-with-compact rule, refresh hold, exactly sized md index, save sees the stop everywhere | in | **in** (code of #156 to #160; the C functions in the component) |
| **`dir_body` row** | **out** | **IN**: `p4_tor::sgtor::board_smp::session::{closure#6}::{closure#9}` (the `set_body_row` closure that prints the `SG82 {"event":"dir_body",...}` row) and `tor_dirclient::lab::set_body_row`/`body_row` are in the archive, registered in `session()` without a `lab` condition |
| **`tor_stop.steps`, gap meter, priority read-back** | **out** | **IN**: `board_smp::save_gaps`, `STOP_STEPS`, `stop_steps`, `RAISED_PRIO`, `tor_llcrypto::lab_prof::savegap::*` are in the archive (the `tor_stop` row is built with `steps`, `raised_prio`, `save_gaps` in `stop`, not behind `lab`) |

So the production archive of this lab state would print a `dir_body` row for every directory response and carry the stop's step
and gap rows. These are in `board_smp.rs` outside `#[cfg(feature = "lab")]` (the `tor_stop` row's keys, line 895 to 897; the `set_body_row`
call in `session()`). That is a gating fault of #158, #160 and #161, **measured and not fixed** (no code change in this task). A
next archive needs those lines under `lab` and a new build.

### Licences (from the crates' own metadata and files, `D:/t82/p4-deps/zstd-sys-2.1.2`)
- **zstd-sys 2.1.2** (`2.1.2+zstd.1.5.7`, `Cargo.toml`: `license = "BSD-3-Clause"`, author Alexandre Bury; its `LICENSE` and
  `LICENSE.BSD-3-Clause`): the Rust bindings are **BSD-3-Clause**.
- **libzstd 1.5.7** (bundled in zstd-sys, `zstd/LICENSE`, Meta Platforms, Inc.; `zstd/lib/zstd.h` header): **BSD-3-Clause OR GPL-2.0-only**,
  at the user's option ("licensed under both the BSD-style license ... and the GPLv2 ... You may select, at your option, one of the
  above-listed licenses"); `zstd/COPYING` holds the GPLv2 text. SimpleGo uses it under BSD-3-Clause. The lab copy carries the hook of
  `zstd-sys-lab161.patch` (about 60 lines) with the notices unchanged.
These findings go into `docs/integration-phone.md` with the archive that ships the decoder.

## 4. Expected values

| Expected | Result |
| --- | --- |
| no BLOCKED | **met** (S: 4 restarts after interrupted saves, older slot with its compact file; B: cold restart; L, O, C1 none) |
| every stop rc 0 | **met** (every stop rc 0: the two stops that ended earlier boots, L's five, S's four, B's one) |
| `tor_stopped` within 2 s of the stop, with and without load | **met without load** (L 536 to 1,040 ms, C1 1,292 ms) and **under load in S** (1,598 to 1,872 ms); **not met under load in B** (2,740 ms) |
| wipe only after `tor_stopped` | met (L, S, B) |
| refused 0 and escapes 0 in every case | **met** (0 / 0 in O, P, C1, L, S, B); the tolerated 71 KB circuit escape did not occur |
| every save not stopped on purpose done | met (O, C1, B restart, S's last forced save) |
| region peak below 8,000,000 | met (7,383,528 at most, margin 616,472) |
| internal RAM flat over L | met (234,272 every cycle) |
| consensus x-zstd or uncompressed to the card file | **INCONCLUSIVE on the board** (all consensuses x-tor-lzma) |
| archive in/out as specified | **not met**: `dir_body` row, `tor_stop` steps, gap meter and priority rows are in the production build (section 3) |

Task-watchdog reports: 7 in B (under load), 0 in the others.

## Rules and housekeeping
- COM8 only; no eFuse, Secure Boot or flash encryption action; no erase-flash; guard state not touched (a cold start clears only the
  stored directory on the desk card). Live directory data only through the board and its caches.
- No stored directory file, compact file, key, guard state, relay id, address or capture is in this change or report.
- `upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch` untouched.
- Temporary dirs: the archive build's `D:/t162/phone` (link-check build) was removed at the end; the lab's `D:/t82/target-phone` is the
  cargo cache of earlier archive builds and stays; `D:/t162/candidate` keeps the unpinned candidate archive (outside the repo).
- Privacy check (`privacy092.py`, base `74cad20`, private folders 086, 088, 090, 092, 095, 101, 116, 122): 55 published files, 2 failures,
  neither from #162: `lab158.patch` (the synthetic `10.0.0.1` of #158's host test text, known and harmless, history not rewritten) and
  `161-zstd-consensus-through-card.md` (one IPv4-like literal in the already published #161 report; not rewritten). None of #162's files fails.

## Follow-ups
- B: the stop under load needs 2.7 s (save thread join 1.1 s after the loop was left; the save is in its slot part at the first save).
  #158's three stops under load were 0.2 to 0.5 s, #159's B 4.3 s, S here 1.6 to 1.9 s: the time depends on where the save is and the load.
  Not examined here.
- Gate `tor_stop`'s extra keys, the `dir_body` row and the gap meter behind `lab`, rebuild the archive, repeat the link check; then
  0.161.0 can be pinned if B's stop is accepted or fixed.
- An x-zstd or uncompressed consensus from a real cache has still not been seen on the board.
