# #105 results: the Tor package for SimpleGo Phone

Assignment: [#105](105-phone-package.md). Guide: [integration-phone.md](../integration-phone.md).
COM8, core `2b814e1` (read only). Runs:
[`evidence/runs-105.json`](../../experiments/arti-p4-desk/evidence/runs-105.json). 4 of the 4 granted
bootstraps (ledger 61 to 64), plus uncounted restarts (see FAIL 2).

**Step 0**: PR #22 merged with merge commit `044156cc` (parents `4c8c3c33`, main before, and
`4dcfccdd`, the PR head).

## Summary

The package builds and links the Phone way (PASS), the status v2 and the lend contract are in
place, and the block is never returned while Tor uses it. **The lent block does not close the
Phone's memory gap**: by the contract only start buffers may go into it, and they are not where
Tor's heap peaks. With a 9 MB block kept reserved, as on the Phone, Tor's warm start ran out of PSRAM
on the desk board (FAIL 2).

## 1. Package (PASS)

- `components/simplego_tor` links in two ways: a **prebuilt** archive pinned by version and SHA-256
  in `prebuilt/archive.cmake` (any other file is refused at configure time; no Rust toolchain), or a
  **source** build (`experiments/phone-package/build-archive.ps1`, or `SIMPLEGO_TOR_ARCHIVE`).
- The production archive is built with p4-tor feature `board` only. The laboratory hooks are behind
  a new feature `lab`, and the build fails if a `sgtor_lab_*` or lab-row export is in the archive.
  The desk image keeps `lab`. The #104 SD hold lives in the desk app only.
- Archive `0.105.0`: 63,291,210 bytes, SHA-256 `112e2f7f…0d9c`. Debug sections and the embedded
  LLVM bitcode are removed (170 MB before). Source paths are remapped, and no path of this machine is
  in it. The file is not in git.
- New in the component: a platform layer (`platform/sg_tor_platform.c`, Kconfig
  `SIMPLEGO_TOR_PLATFORM`) that provides the 37 C services the archive imports. The Guard state is
  NVS on the partition `tor_state`, of any subtype, initialised by pointer (the Phone uses 0x43).
  Kconfig chooses the directory store (SD by default) and a start ceiling.
- **Phone link check (PASS, build only)**: `experiments/phone-package/link-check` builds with the
  pinned archive, the Phone's chip settings (P4 rev ≥ 3.01, 400 MHz, PSRAM 250 MHz with XIP, 16 MB
  flash), the Phone's partition table and Wi-Fi through esp_hosted 3.1.0. Image 5.02 MB (Tor and the
  core, no UI) in the 10.25 MB slot. Not run: the desk board is a v1.3 chip.

## 2. Board profile

Use `profiles/phone.defaults` (Kconfig) with the Wi-Fi path (`simplego_tor_status_link(…, WIFI)`,
`simplego_tor_network_changed`). The directory lives in `/sdcard/tor` as v4. If the card is missing or
unreadable, the start goes cold from the network, never a hold (#103 code, SD card #104). The Wi-Fi
path ran only in the link check, not on a board: INCONCLUSIVE.

## 3. The lent block

**Rule as built.** Only named start buffers go into the block: the preload's consensus text and the
index, directory download bodies, and downloaded microdescriptor text. Frees and growth are
recognised by address. At ready the block is closed and returned as soon as it is empty. On reclaim,
Tor cancels the start and returns the block when it is empty, never earlier.

**Host test** (`p4-tor/tests/lend_105.rs`, PASS) covers the block rules, the load's buffers, and a
cancelled load leaving nothing in the block.

**Host twin with real data:**
- Warm start: 3.57 MB in the block at its peak, empty at ready.
- Cold start: 0.52 MB still in flight at ready, empty 26 ms later; 2.55 MB in the block at its peak.
- Reclaim at 0 ms (warm) and at 2.5 s (cold): empty at once.

**Board.**

| Run | Result |
| --- | --- |
| t105w1 (r105a) | **FAIL**: the block held 3.60 MB at Tor ready, so it went back only 24.0 s later. Arti reads the stored consensus a second time during the bootstrap and keeps that text for about 24 s; r105a had placed it in the block. Fixed: that read goes to the normal heap. Normal heap peak 11.78 MB. |
| t105w2 (r105b) | Block empty at Tor ready, back after **65 ms** (zeroing 47 ms). Normal heap peak **12.04 MB**. Then FAIL 2. |
| t105w3 (r105c) | No block (baseline): peak 12.05 MB, ready 33.6 s. Stable. |
| t105rc (r105c) | Reclaim at 5.0 s: the block was empty and went back after **2.50 s** (within 3 s). But the cancel timed out after 2.43 s: **FAIL 3**. Lent again at 12.5 s, then FAIL 2. |

**Normal heap peak with the block in use:** warm 11.78 MB (r105a) and 12.04 MB (r105b, three starts),
against 12.05 MB without the block. The block takes only about 0.0 to 0.3 MB off the warm peak. Cold
on the host: 18.69 MB with the block against 18.79 MB without it. The cold start was **not run on the
board**: with the block reserved it cannot fit (peak 17 MB plus 9.4 MB block on top of the image), and
by the stop rule a third run of the same cause was not spent.

- **FAIL 2: PSRAM exhausted with the block reserved.**
  - Message: "memory allocation of 1966080 bytes failed", then an abort, 3 times (t105w2 at 30.7 s,
    twice; t105rc during the restarted start).
  - Cause: the block stays reserved, and Tor's normal heap peaks at 12 MB with Arti still holding the
    3.6 MB text. The next 1.9 MB block (seen as `warmup_end` in #102 and #103) found no room.
  - The aborts became a restart loop. That meant about 8 to 12 warm starts beyond the ledger, without
    exits (`-ExitOff`), until I held the board in its bootloader (esptool `--after no-reset`, no write).
    Opening the port to check the board caused 3 more resets.
  - The board now runs r105c, which reserves the block only in a reclaim run, and is stable.
- **FAIL 3: the cancel did not stop the start.** `sgtor_start_cancel` returned TIMEOUT: the session
  kept bootstrapping (dir_certs at 8.2 s), so the restart found it still running. The block was
  returned correctly because it was empty, but "cancel the start cleanly" is not met.
  - Two fixes are possible, neither built nor run: return at once when the closed block is empty, and
    a stop that cancels Arti's bootstrap.

## 4. Status v2 (PASS, host)

v1 is unchanged. Compared with `4c8c3c3`: the PUBLIC and UNLOCKED structs and the phase, exit and
link enums are identical; `SG_TOR_BLOCKED_MEMORY = 6` was appended in #103.

`sg_tor_status_public_v2_t` (24 bytes) is v1 in place plus `eta_s`, `eta_basis` and a reserved byte.
The estimate is the median time from each phase to READY, measured on the board (warm n = 4, cold
n = 2). It subtracts the time already spent in the phase and never falls below the next phase's
value. It is unknown while waiting for the network, while BLOCKED and while OFF.

`test_status_header.py` passes (9 tests): v2's allow list, the v1-unchanged check, and the
forbidden-name check over v2. The estimate was not checked against a board run: INCONCLUSIVE.

## Other checks

Host suites pass: sgtor 22, store_103, lend_105, xz_099 2, sha3_098, tor-dirmgr 53.
`tor-dirclient --lib` fails `decomp_xz_bad` with and without the #105 changes. The failure is older
and was not in the usual suite: INCONCLUSIVE, not looked into.

## What this means for the Phone (measured numbers, desk board)

Tor's normal heap needs about 12 MB at the warm peak and 7.8 MB at rest, whether or not the block is
lent. The Phone has about 4.35 MB of PSRAM free during the start once Tor's 4.3 MB code is in
(Phone 19d: 8.65 MB). It is short by about 7.7 MB at the peak and 3.5 MB at rest. The 9.4 MB block
could close the peak gap only if Tor's long-lived allocations of the start could go there. That is
not possible while the block must come back at ready.

The numbers suggest three ways forward, each a decision for the Phone and Native Tor:
- the block stays with Tor until about 30 s after ready (t105w1 behaviour);
- the 32 MB board;
- a smaller Tor at rest, for example dropping Arti's second consensus read (3.6 MB, identified here).

## Addition (Phone chat questions, comm-019)

- **a) Vanguards, b) Guards (PASS, host).** UNLOCKED v2 (`sg_tor_status_unlocked_v2_t`, 32 bytes)
  is v1 in place plus `vanguards_mode` and `guards_primary`, read from the running client: Arti's
  vanguard manager's mode and its guard parameters (`guard-n-primary-guards`, 3 by default). Two
  spare raw fields carry them (`pad0`, `pad1` renamed), so the raw copy keeps its 72 bytes.
- **c) New circuits (PASS, host; board run OPEN).** `sgtor_new_circuits()` retires every general
  and onion-service circuit (Arti's own retire), forgets onion service connections and descriptors
  (new hook in tor-hsclient), and ends every stream so the core reconnects. Guards are untouched.
  The status task does not count the following RECONNECTING in `reconnects` (a 120 s window, closed
  by the next READY). Host test `lab_forget_gives_new_circuit` (tor-hsclient, mock connector) shows
  a new connection with fresh data after the call and reuse before it. The bootstrap budget of #105
  was used up, so **the COM8 run of c) is open**: the phase sequence READY, RECONNECTING, READY and
  the relay reconnect on the board are not measured.
- **d)** The NEVER test now also covers UNLOCKED v2, the renamed raw fields, the exact function list
  of simplego_tor_start.h (controls only) and its lend counters (12 tests, PASS). It caught one name:
  the lend counter `last_return_ms` was renamed to `return_ms`.
- The archive was rebuilt with these changes and pinned as **0.105.1** (63,329,740 bytes, SHA-256
  `29748471…2d7c`); the Phone link check passes with it. The desk image builds with the console
  command `tornewcirc` for the open board run.
