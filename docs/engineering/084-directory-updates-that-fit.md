# Engineering Communication #084 — Directory updates that fit: working diffs and less PSRAM

Archived as received. Results: [#085](085-directory-updates-results.md).

Talk to Sascha in German. Code, docs and commits in English. No em dashes.

Worktree: C:\Projects\SimpleGo\arti-esp32p4-bootstrap
Branch: feat/tor-bootstrap, from a668e4f, draft PR #9
Lab: D:/t82. Board: Waveshare on COM8 only. Never open COM14.
Read first: docs/engineering/083-protected-warm-start-results.md and
experiments/arti-p4-warm/README.md. Archive this text as
docs/engineering/084-directory-updates-that-fit.md. Report is #085.

GOAL
The board starts warm, updates its directory while running, and streams
keep working for 4 hours. PSRAM use drops as far as possible without
weakening Tor.

REVIEW OF #083 (accepted, with these additions)
- The diff digest defect is confirmed in source and against dir-spec.
  It is new in tor-dirmgr 0.49.0. 0.48.0 does not use unsigned_body_len.
- Correct #083: the 81 s onion connection in F4 has phase counters. The
  descriptor was freshly fetched, six introduction attempts failed, and
  one introduction circuit cost a 60 s timeout. So the cause is not only
  a descriptor cached on the board.
- Correct #083 section G: SPIRAM_XIP_FROM_PSRAM copies code and constants
  into PSRAM, so Tor costs about 3.9 MB on top of its heap. The Phone's
  "about 20 MB free" is outdated, its current build has almost no PSRAM
  reserve left.
- F4b restart: the CH343 is a separate chip and panics halt this build,
  so USB or power is more likely than firmware. Not proven.
Add corrections as dated notes. Do not shorten the report.

A. WORKING CONSENSUS DIFFS
1. Compute the digest of the signed part through "directory-signature "
   including the trailing space. Keep the digest of the whole document
   correct. Add a test with a fixed vector that fails on the old code.
2. The flash slots store the old wrong digest. Recompute it from the text
   on load, do not trust the stored value.
3. Prove it on the PC twin first: a real diff is received, applied and
   verified by Arti's unchanged checks. Record diff size and peak heap.
4. Prepare an upstream bug report for the Tor Project (short text, minimal
   patch, test). Check first whether it is already reported or fixed.
   Do not submit anything. Sascha decides.

B. DOCUMENT TEXT OUT OF PSRAM
1. Microdescriptor text: after a committed snapshot keep only what is
   needed to find it again in flash.
2. Consensus text: do the same. Load it from flash only as the base for a
   diff, then free it. The base in flash must always match the metadata
   in use. If it does not, request a full consensus.
3. Warm start: do not hold all 8.3 MB of text at once. Arti already loads
   stored microdescriptors in chunks of 256, so the store can serve them
   from flash chunk by chunk.
4. Keep two-slot safety: a reset at any point leaves one valid directory.
   All stored text still passes Arti's normal validation.
5. Report flash wear again, snapshots will be more frequent.
My estimate after this step is 9 to 10 MB settled heap. Measure it.

C. NO LARGE CONTIGUOUS BLOCK AT RUNTIME
1. A full consensus must still work on a warm, running board, for example
   after days offline. Avoid the doubling download buffer and needless
   copies of the text. Choose the simplest solution and explain it.
2. A failed or oversized download must end as an error that Arti retries,
   not as an abort, wherever the code allows it.
3. Read flash in 2 KB pieces where the target is PSRAM, to remove the
   16 KB internal bounce buffer.

D. SMALL ITEMS
1. Print and record esp_reset_reason at every boot, before provisioning.
2. After the serial port is lost, the runner reconnects by itself and
   keeps recording, without moving DTR or RTS.
3. Using the host twin, break the settled heap down by type: relay
   entries, microdescriptors, circuits, buffers, other. List what could
   shrink without changing path selection or validation. Do not build it.

E. BOARD RUNS, LIVE TOR
At most 30 board bootstraps in total, at least 60 s apart.
Stop and analyse after two failures with the same cause.
E1. Warm start from the directory now stored on COM8. It is hours old, so
    Arti updates at once. Expected: a diff is applied, streams work.
    If its age no longer allows a diff, say so and prepare a newer one.
E2. Force one full consensus download on a warm, running board with a lab
    switch. Streams keep working during and after it.
E3. One cold start, then five warm starts, same Guards each time.
E4. Reset during a directory write, three times, then a correct start.
E5. Soak: 4 hours from a WARM start, a stream every 5 minutes alternating
    exit and onion, two WLAN losses, at least two directory updates.
    Pass: both updates succeed, no abort, no unexplained restart, every
    stream passes or recovers through Arti's normal retry.
    If the board loses USB or power, record it and repeat once.
For every update record: diff or full, bytes, duration, PSRAM free and
largest block before, lowest and after, failed allocations, streams.

TARGETS (report the real numbers, a miss is a valid result)
- Settled Tor heap: 11 MB or less
- Peak during warm start: 16 MB or less
- Peak during a diff update: 19 MB or less
- Internal RAM above idle Wi-Fi: 45 KB or less, warm and cold
- Warm start not slower than 35 s

LIMITS
- No weakening of Tor: path rules, Guards, vanguards-lite, padding,
  signature, lifetime and digest checks stay as in Arti.
- No eFuse, Secure Boot or flash encryption changes.
- Normal app flash, no full chip erase. Keep nvs and phy_init. The lab
  partitions tor_state and tor_dir may be erased where a test needs it.
- Use Wi-Fi credentials by file path only. No SSIDs, MAC addresses,
  private IPs, Guard data or raw captures in the repository or in chat.
- No changes to SimpleGo or Phone branches. Frozen transport API stays.
- Preserve failed results. Fix forward, no reverts.

GIT
Conventional Commits, split by module. Privacy check before every push.
Pushing to feat/tor-bootstrap is approved. Push finished work before E5.
PR #9 stays a draft. Do not merge and do not touch main.

REPORT
docs/engineering/085-directory-updates-results.md, two pages at most.
Start with: does the 4-hour warm soak pass, yes or no. Then a before and
after table for PSRAM and internal RAM, the update table, what is still
open, and the flash method used. End with a short German summary here.
