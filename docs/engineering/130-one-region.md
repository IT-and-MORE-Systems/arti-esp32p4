# #130 - Code only: all of Tor in one fixed region of at most 8 MB (criterion 1)

Time limit: 2 hours 30 minutes wall clock. When reached, stop, commit what you have and report.
This session writes code and runs host tests only. No board, no COM8, no COM14. A separate Sonnet session runs the board series afterwards.

Branch feat/one-region from main (a7a4740e); draft PR. No merge.

## Context

- main = a7a4740e, archive 0.127.0. Desk board (#128): Tor's total 6.68 to 7.85 MB in every case except one save after a cold start under load at 8.08 MB. Today the region (7 MiB, simplego_tor_set_arena) holds only the save's text place and list places; Tor's other heap (about 4.7 to 7.2 MB), its C heap (about 0.10 MB) and its thread stacks (1,253,376 B) live outside it, in the Phone's normal heap.
- Phone (comm-045, archive 0.122.0): one cold start aborted outside the region (114,480 B request, largest block 88 KB) while the region was empty; internal RAM 67 KB at a cold start, partly Tor's small allocations kept internal by the Phone's SPIRAM_MALLOC_ALWAYSINTERNAL=16384.
- Sascha's criterion 1, word for word: all of Tor's PSRAM, stacks included, at most 8 MB in one fixed region, in every case (rest, warm, refresh, cold). 8 MB means 8,000,000 B. Criteria 2 to 4 (100 of 100 clean, 60 fps never below 50, internal RAM never below 100 KB) must not get worse.

## Goal

While Tor runs, every allocation Tor makes comes from the one region the device gives it: Rust heap of every size, Tor's own C heap, and Tor's thread stacks. Nothing of Tor's goes to the device's normal PSRAM heap, and Tor's small allocations no longer take internal RAM. Buffers that lwIP, esp_hosted or the Ethernet driver allocate for Tor's traffic stay theirs; list them.

## Steps

1. Design first, short, in the results doc before coding: how the region becomes Tor's heap (for example a heap instance over the region with the save's places inside it or beside it), how fragmentation inside the region is kept in check, how thread stacks come from the region (static tasks or pthread stack hooks), what happens on the first and last allocation (start, stop, cancel, restart in the same boot), and what stays outside and why.
2. Build it. A request the region cannot serve ends in BLOCKED reason 6, never an abort; Tor recovers after a stop and start in the same boot. Every security check exactly as stock Arti; request headers byte-identical.
3. Region size: measure Tor's peak inside the region on the host (cold, warm, refresh, saves, with the #115-like concurrency where the host allows) and propose the region size with its margin, at most 8,000,000 B. Make it the default through the existing Kconfig and SIMPLEGO_TOR_ARENA_MIN_BYTES; public headers only additive.
4. Instrumentation for the board session: rows that show the region's use, its largest free block, allocations refused, and anything of Tor's still allocated outside the region (PSRAM and internal), so the board run can prove "nothing outside".
5. Host tests: side-by-side suite against stock (0 differences), the mutation, cut and fault cases of #121 to #127, regression suite #103 to #127, tor-dirmgr, tor-consdiff, tor-dirclient, plus new tests: region exhausted gives BLOCKED 6 and recovers; stop and start in the same boot leave the region empty; no allocation of Tor's escapes the region during a full host run.
6. Build the desk lab image r130a with the same settings as r127a except the region size from step 3, and stop. Do not flash it. Do not build an archive.
7. docs/integration-phone.md: a new section for the Phone (region size, what the Phone no longer needs to reserve outside, what changes for its broker and admission values, internal RAM effect expected).

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the repo, logs, reports or prompts.
- Lab features never in the archive's default path.
- experiments/arti-p4-warm/upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch stays at that path on main; never move, rename or delete it.
- Privacy check on the diff before every push.

## Report back, short

The design, what stays outside and why, the proposed region size with its host measurements, host test results, r130a image path and settings, time used, PR link.
