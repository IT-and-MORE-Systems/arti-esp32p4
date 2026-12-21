# #154 results: start admission inside the one region, first save after a cold start

Code and host tests only, 2026-12-20, branch `feat/phone-19z5` (draft PR #45) on top of #153. No board, no COM8, no COM14,
no archive. Lab (Arti tree `D:/t82`): `49e2c3a` on top of `773e303` (r153a state), diff in
[`lab154.patch`](../../experiments/arti-p4-desk/lab/lab154.patch). Input: Phone comm-054 (archive 0.150.0, region
8,000,000 B, after Remove of the Tor App). 1 KB = 1024 B where the Phone's log uses KB.

| Step | Result |
| --- | --- |
| 1. Admission | **The blocking check is the Phone's own `tor_need()` (`p4_tor.c`), not Tor's.** It compares the device's free PSRAM *outside* the region with totals measured before #130 (cold 10.5 MiB = 10,752 KB). With the region reserved that can never fit well: the region is not free PSRAM, and Tor no longer uses anything outside it. New public call `simplego_tor_need()` judges a phase inside the region only. Tor's own checks already read the region (list below); the start ceiling is now off whenever the region is on. The Phone must call the new function (section 1.3; the Phone's code is outside this repo and was not changed) |
| 2. First save after a cold start | **A restart during any save keeps the previous slot. With no previous slot, the next start is a cold start.** One gap fixed: when no slot was in use at the save, a slot refused at load could later win over the new save. Section 2 |
| 3. Host tests | All pass. Section 3 |
| 4. r154a | Built, **not flashed**. Section 4 |

## 1. Admission

### 1.1 Every check found

| Where | Check | Before | Now |
| --- | --- | --- | --- |
| Phone `p4_tor.c` `tor_need(COLD/WARM)` before a start | free PSRAM outside the region + Tor's held heap ≥ 10.5 / 8.3 MiB, block ≥ 1 MiB (broker) | device PSRAM | **must call `simplego_tor_need()` when a region is set** (Phone change, 1.3) |
| Phone `tor_need(COLD)` when the phase becomes `dir_consensus` | same, 10.5 MiB. **This is comm-054's "needs 10752 KB, free 10706 KB: short by 45 KB"** | device PSRAM | same |
| Phone `tor_need(REFRESH)` at `dir_update` | free PSRAM ≥ 3.5 MiB | device PSRAM | same |
| Phone `tor_need(IDENTITY)` before a new identity | free PSRAM ≥ 2.0 MiB | device PSRAM | same |
| Phone `mem_retry_cb` every 3 s while BLOCKED (memory) | `p4_broker_met(10.5 / 8.3 MiB, 1 MiB)`; the "every 60 s short by 36 KB" lines are its 20th tries | device PSRAM | same: retry by `simplego_tor_need()` |
| Start ceiling (`CONFIG_SIMPLEGO_TOR_START_CEILING_KB`, the Phone's devtor defaults 11,648 KiB; lab `alloc.rs` `CEILING`) | Tor's normal heap above the ceiling stops the start | Tor's heap | **off while the region is on** (`alloc::ceiling()` reports none, `note()` records no hit). #130 made it obsolete: the region bounds all of Tor. Without a region unchanged |
| `board_smp.rs` runtime room (#106) | region free ≥ 4 stacks + 512 KiB, largest ≥ one stack | only with a ceiling | off with the region (follows the ceiling). It reads the region anyway (`board::psram()` → `tor_resources` → `sgtor_heap_info`) |
| Lab `alloc.rs` `fits()` (≥ 1 MiB requests) | largest free block | region (`lab_largest_free` → `sgtor_heap_largest_free`) | unchanged; #153's transient rule |
| Save gate #145, save filter #135 (`warm.rs`) | free / largest | region (`board::psram()`) | unchanged |

No check in Tor's start or download path reads the device's PSRAM outside the region.

### 1.2 The rule (`sg_tor_need.c`)

The phase's peak in the region must fit in what the region can give: its free bytes, plus, while Tor runs, the bytes Tor
already holds (they are part of the peak). A start also needs one free block of 1 MiB + 64 B (Rust's largest single
request rule). The peaks come from #130's one-heap sums of #128's board figures plus heap overhead:

| Kind | Need in the region |
| --- | ---: |
| `SG_TOR_NEED_COLD` (a cold start, a start's consensus download) | 7,300,000 B |
| `SG_TOR_NEED_WARM` | 6,900,000 B |
| `SG_TOR_NEED_REFRESH` | 7,300,000 B |
| `SG_TOR_NEED_IDENTITY` | 6,900,000 B |

In a region of 8,000,000 B every phase passes; Tor's own rules inside the region (the 256 KiB reserve, #153's transient
refusals, the refresh hold) still stop a real shortage while it runs. The admission blocks: a region smaller than the
need, a start in a region that still holds an earlier start's bytes, a start without a 1 MiB block. Without a region the
call returns `ESP_ERR_INVALID_STATE` with `region = 0`: the device keeps its old rule (lab path, `tor region off`).

### 1.3 What the Phone has to change (not done here)

In `p4_tor.c` `tor_need()` and `mem_retry_cb()`, when the region is set (`s_arena_set && s_region`):

```c
simplego_tor_need_t n;
if (simplego_tor_need(kind, s_tor_started, &n) == ESP_OK) {   /* kind: SG_TOR_NEED_COLD / WARM / REFRESH / IDENTITY */
    s_mem_short_kb = n.short_by / 1024;
    ESP_LOGI(TAG, "memory for %s: Tor needs %u KB in its region, has %u KB, block %u KB of %u KB: %s",
             why, n.need / 1024, n.have / 1024, n.largest / 1024, n.block_need / 1024, n.met ? "met" : "SHORT");
    return n.met;
}
/* no region: the broker as before */
```

The Phone's chat and image needs outside the region stay the Phone's own business (the broker), but no longer with Tor's
pre-#130 totals.

## 2. First save after a cold start

### 2.1 Behaviour (by code, `dirflash.rs` `save`, `load_inner`)

- Only `slotN.bin` and `compactN.bin` belong to a slot. The card files `cnsN.txt`, `cnsdN.txt`, `mdsN.txt` are working
  files (N counts per session); no slot header points at them, and each load removes the leftovers.
- A save writes the slot *not* in use. It first marks that slot unused and erases its header (on the card: 0xff, synced),
  then writes the body, and writes the header last, synced before and after, then reads it back. The compact file comes
  after the save and has its own header written last.
- Load takes the newest slot whose header passes its CRC and bounds, whose block table and index digest check out; else
  the other one; else none (a cold start).

**For the Phone, in plain words:**

- A restart during a save, when a directory was already stored: the stored directory stays and the next start is warm.
- A restart during the **first** save after a cold start or after Remove: there is no earlier directory to keep, and the
  half-written one has no header, so it is never used. The next start is a **cold start** again (comm-054's "next start
  was cold" is this case). Nothing half-written is ever loaded.

### 2.2 Fixed

With no slot in use (the first save, or a load that refused or skipped a slot), the save wrote generation 1. A slot that
load had refused (a damaged body, a passing read fault) or skipped (a stopped load) kept its higher generation, so once
readable it would win over the newer save and an older directory would be loaded. Now the new generation is above every
header that decodes. Host test: the old rule loads the older directory (generation tie lost), the new one the new save.

## 3. Host tests

| Suite | Result |
| --- | --- |
| `host_need/test_need_154.c` (new, any gcc): comm-054 replay (old rule short, new rule met), running consensus download, refresh, identity; real shortages (6 MB region, 7 MB region for a refresh, 1.5 MB held at a start, no 1 MiB block) | **14 checks, 0 failures** |
| `host_region/test_need_154_region.c` (new, WSL gcc -m32 on ESP-IDF 6.1.1's heap): no region → `INVALID_STATE`; region 8,000,000 B with the device's PSRAM outside it at **948 B free**: cold start met (have 7,997,700), consensus download met; 3 MB held at a start short by 2,349,736; region in pieces (largest 180,224) blocked | **17 checks, PASS** |
| `host_region/run.sh` whole (#131 region, #137 sync/refusal, #133 region, #133–#153 ETA, #139 TLS, #150 keys, #141 zones, #142/#145/#153 replays, #150 gens) | **PASS**, replays 0 of 20 each |
| p4-tor `first_save_154` (new): restart at 7 points of the first save (70 writes) → no slot, load picks none, the next whole save is generation 1; restart at 4 points of a later save → previous generation intact; a refused slot never wins over the next save | **3 passed** (with the old generation rule the third fails) |
| `stop_153`, `blocked_153` | passed |
| Suite (`D:/t154/suite154.sh`, release): tor-chanmgr lab, side-by-side, tor-netdir, tor-dirmgr, tor-consdiff, tor-dirclient, p4-tor #103 to #154 | see 3.1 |
| `test_status_header.py` | 11 of 12; `test_start_header_exact` fails **before this change too** (it rejects any `struct` in `simplego_tor_start.h`, which holds the region's structs since #113); `simplego_tor_need` added to its allow list |

### 3.1 Suite

`D:/t154/suite154.sh` (as #150's, own target dir), 12:42 to 13:14: **42 of 42 runs rc 0, 274 tests passed, 0 failed.**
Side by side: 13 case rows, all `"fails":0` (0 differences). tor-chanmgr lab, tor-netdir (`lab_live_145`), tor-dirmgr
(release, 66), tor-consdiff, tor-dirclient, and every p4-tor test file #090 to #154 (release), `first_save_154` included.

## 4. r154a

Settings as r153a: `build-desk.ps1 -Out D:/t154/desk-r154a -SimpleGo D:/t101/simplego -Core 2b814e1 -Relay
relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3 -Stacks133 -Labels145 -Gens150`
(pwsh 7, started from PowerShell).

- `D:/t154/desk-r154a/build/sg_desk_device.bin`, 6,064,016 B, SHA-256
  `ab973f1165b21162a4eca1e2109afe10899d27af349a22291119bbee2f53be4e`. Lab tree at `49e2c3a`.
- `sdkconfig`: `CONFIG_SIMPLEGO_TOR_LABELS_145=y`, `CONFIG_SIMPLEGO_TOR_GENS_150=y`, `CONFIG_SIMPLEGO_TOR_STACKS_133=y`,
  `CONFIG_SIMPLEGO_TOR_TASK_PRIORITY=3`, `CONFIG_SIMPLEGO_TOR_START_CEILING_KB=0`, tags and zones off,
  `CONFIG_SIMPLEGO_TOR_ETA_PROFILE_DESK=y`.
- `simplego_tor_need` is in the image's map; the desk's own C does not call it (the Phone's admission is the Phone's).
  What r154a changes on the board: the save's generation rule and the ceiling off under the region.

Not flashed.

## Rules

- Security checks and request headers: untouched (the admission and the save's generation number only).
- Public headers: additive only (`sg_tor_need_kind_t`, `simplego_tor_need_t`, `simplego_tor_need()` in
  `simplego_tor_start.h`). The SimpleGo core and the Phone's code: read only, not changed.
- Lab features stay off in the archive's default path; the admission and the save fix are not lab switches.
- No stored directory, compact file, key, guard state, relay id, address or capture in this change or its logs.

## Time

12:26 to about 13:20 by the PC clock: about 55 min of 1 h.
