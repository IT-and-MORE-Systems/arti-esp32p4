# #133 - Code only: one region clean (540 KB requests, old-save warm start, rest outside, stacks), internal RAM, ETA

Time limit: 2 hours wall clock. When reached, stop, commit what you have and report.
This session writes code and runs host tests only. No board, no COM8, no COM14. No archive.

Branch feat/one-region (draft PR #42); commit there. No merge.

## Context (#132 on the desk board with r131a, region 8,000,000 B; report docs/engineering/132-board-r131a-results.md)

- Peak below 8,000,000 B in every case (margin 0.31 to 1.84 MB); wipe passed.
- Refusals and escapes: single requests of about 540 to 550 KB did not fit the fragmented region during saves (A, E) and the refresh (C). 540,676 B was the save list in #114.
- The first boot, a warm start from a 5-hour-old save, ended BLOCKED 6 after 55 s.
- rust_outside: 200 B in 10 blocks outside the region on every boot.
- foreign: 0 when Tor is idle, fluctuates both ways while Tor allocates.
- Stack high-water marks (stack / used): tor-rt 204,800 / 162,220; tor-rt 32,768 / 6,880; tor-rt 12,288 / 2,416; tor-main 49,152 / 6,092; tor-dirpre 49,152 / 13,976; tor-dirsnap 204,800 / 15,392; tor-dirsnap 49,152 / 13,820; tor-dirsnap 12,288 / 2,332. In #115 a stack cut caused a boot loop.
- Phone 19z (archive 0.127.0, comm-048-result): internal RAM lowest 92.6 KB at a cold start (target 100 KB; about 600 more internal blocks than warm); the eta_s estimate is far too low at a cold start and not revised inside a phase (dir_consensus estimates 48 s, 114 to 173 s left; dir_microdescs 30 s, 59 to 116 s left).

## Steps

1. Large requests: find every request of 256 KiB or more Tor makes during save, refresh, cold and warm start; split them into chunks or give them a reserved place at the region's start, so no request of 256 KiB or more remains while the region is fragmented. Goal: escapes 0.
2. Warm start from an old save: reproduce on the host (a stored directory several hours old, the diff or full consensus that follows) and find the peak; fix so it fits the region.
3. Rest outside: make rust_outside 0 (for example register the region before Tor's first allocation), or show exactly what the 200 B are and why they cannot move.
4. foreign: explain the fluctuation and make the row exact.
5. Stacks: propose new sizes at no less than twice the measured high-water mark, rounded up to 4 KiB, never below 12 KiB; tor-rt 204,800 stays. Apply them in the lab image only, behind a Kconfig, default unchanged in the archive path until the board has proven them.
6. Internal RAM: list Tor-caused internal allocations at a cold start (mbedTLS/PSA buffers, FATFS objects for Tor's card files, task control blocks, anything else), with sizes. Move what is Tor's to the region where ESP-IDF allows it; report what cannot move and why.
7. ETA: revise eta_s during a phase from real progress (consensus bytes received against expected size, microdescriptors fetched against needed, circuits built) and add an "uncertain" flag to the status, additively. Never show a countdown that stands still.
8. Host tests: the #130/#131 tests, new tests for steps 1 to 4 and 7, side-by-side suite (0 differences), regression suite #103 to #131 run serially, tor-dirmgr, tor-consdiff, tor-dirclient.
9. Build the desk lab image r133a (region 8,000,000 B, the new stack sizes on) and stop. Do not flash.

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- Public headers only additive. The SimpleGo core stays read only.
- No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the repo, logs, reports or prompts.
- Lab features never in the archive's default path.
- experiments/arti-p4-warm/upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch stays where it is.
- No software installs on the PC without asking Sascha first.
- Privacy check on the diff before every push.

## Report back, short

For each step what was done and its host evidence, the stack sizes proposed, the internal RAM list, the ETA design, r133a path and hash, time used.
