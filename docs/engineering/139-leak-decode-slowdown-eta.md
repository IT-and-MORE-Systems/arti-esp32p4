# #139 - Code only: leak via per-thread data, large requests in the decode path, cold start slowdown, ETA under load

Time limit: 1 hour 45 minutes wall clock. When reached, stop, commit what you have and report.
This session writes code and runs host tests only. No board, no COM8, no COM14. No archive.

Branch feat/one-region (draft PR #42, head 933063d or later); commit there. No merge.

## Context

- #138 (desk board, r137a; [results](138-board-r137a-results.md)): internal RAM lowest 30 to 43 KB better than #136 in
  every case; saves done, region peak below 8,000,000 B, foreign PASS.
- C (refresh under load): 5 refused, 5 escaped; the last refused request 262,144 B with the region's largest free
  block 98,292 B.
- Requests of 128 KiB or more still in the rows (262,144 to 671,744 B). #137's census covered warm, refresh parse,
  save and cold parse, not the download decode path (LZMA/xz decoders, the window and read-back cache of #122, diff
  decompression).
- B (cold under load): READY 656 s after `torgo` (#136: 345 s), 9 task-watchdog reports; the ETA had 27 equal rows
  and was about 240 s short in the consensus phase.
- Leak trace L (10 cycles): live mutexes flat at 57, condvars +9 per cycle (17 to 102), internal RAM about -1,036 B
  per cycle, region leftovers 440 to 813 blocks with a +83 KB step in cycle 10.

## Steps

1. Leak: test the lead that Rust std's per-thread data (thread handle, parker condvar, thread locals) is not freed
   when Tor's threads end on ESP-IDF (pthread key destructors and FreeRTOS task deletion in ESP-IDF 6.1.1; cite the
   source). Fix it (run the destructors, or keep Tor's threads across stop and start). Explain the +83 KB step.
   Goal: condvars, mutexes, internal RAM and region leftovers flat over cycles. A host test as close as the host
   allows; say what only the board can prove.
2. Decode path census at 128 KiB over the cold download and the refresh diff download with real bodies, through the
   decoders and the window read-back cache. Chunk every request of 128 KiB or more. Goal: 0 in every path.
3. Cold start slowdown: B's phases against #136 B and #134 B/E; did #137 cost time (mutexes and condvars in PSRAM,
   the SD bounce in PSRAM, chunked structures)? Measure on the host where possible. Fix what is ours; report what is
   network.
4. ETA under load: replay #138 B; no run of more than 2 equal values; error per phase for #134, #136 and #138 starts.
5. Host tests: #130 to #137 tests, the new ones, side-by-side (0 differences), regression #103 to #138 serially,
   tor-netdir, tor-dirmgr, tor-consdiff, tor-dirclient.
6. Build the desk lab image r139a (settings as r137a) and stop. Do not flash.

## Rules

Every security check as in stock Arti; request headers byte-identical. Public headers only additive; the SimpleGo
core read only. No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the
repo, logs, reports or prompts. Lab features never in the archive's default path. The upstream dirmgr patch stays
where it is. No software installs without asking. Privacy check on the diff before every push.
