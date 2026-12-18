# #137 - Code only: stop/start leak, last large request, Tor's internal RAM (mutexes, SD bounce), ETA without load

Time limit: 1 hour 45 minutes wall clock. When reached, stop, commit what you have and report.
This session writes code and runs host tests only. No board, no COM8, no COM14. No archive.

Branch feat/one-region (draft PR #42, head 22009cc or later); commit there. No merge.

## Context

- #136 (desk board, r135a; [results](136-board-r135a-results.md)): region peak below 8,000,000 B everywhere, C saved
  742 s after the refresh's READY, ETA without plateau.
- C: a 244,116 B request right after the refresh's READY was refused and served outside the region (largest free
  249,856 B, below the 262,144 B reserve).
- Leak: over five stop/wipe/start cycles in one boot, internal RAM free fell about 2.1 KB per cycle (222,676 B after
  cycle 1, 214,164 B after cycle 5); leftover region blocks grew from 368 to 508.
- ETA: unloaded cold start A first estimate 343 s with 91 s left (the table is the loaded one; progress counts all
  channel bytes, so load and download cannot be told apart).
- The Phone (comm-050): at a cold start's lowest point Tor holds about 48.6 KB of internal RAM, most of it FreeRTOS
  queues behind Rust's pthread mutexes (231 to 240 x 92 B) and condition variables (36 x 92 B); the sdmmc driver
  allocates an 8 KB internal DMA bounce buffer in tor-dirsnap on every directory card read and write. The Phone
  suspected a leak on stop/start.

## Steps

1. Leak: find what each stop/start cycle leaves in internal RAM and in the region and fix it, so internal RAM and
   region leftovers stay flat over cycles. Host test: 20 cycles, flat within 256 B after the first.
2. Last large request: identify the 244,116 B request, chunk it, run the census with a threshold of 128 KiB over warm,
   refresh, save and cold paths; chunk what is found. Review the refusal rule: a request that fits a free block must
   not be refused only because of the reserve; keep BLOCKED 6 for a real shortage. Host test with #136's figures.
3. Mutexes and condvars to the region (Tor's threads only), after checking with ESP-IDF 6.1.1 that none is used from
   an ISR or while the cache is disabled; report the check. Device code and the core untouched.
4. SD bounce buffer: Tor's card reads and writes without an internal bounce buffer, or why not, with references.
5. ETA without load: consensus progress from the directory response's own bytes, the table from the measured download
   rate. Replay #134 and #136 A, B and E; report the error per phase.
6. Host tests: #130 to #135, the new ones, side-by-side (0 differences), regression #103 to #136 serially, tor-dirmgr,
   tor-consdiff, tor-dirclient.
7. Build the desk lab image r137a (settings as r135a) and stop. Do not flash.

Rules as before: security checks and request headers as stock Arti; public headers only additive; the core read only;
no stored directory, compact files, keys, guard state, relay ids, addresses or captures in the repo; lab features never
in the archive's default path; the 0001 upstream patch stays; no installs; privacy check before every push.
