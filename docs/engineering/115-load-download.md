# #115 - Directory download under CPU load, progress-based timeout, smaller thread stacks

Time limit: 3 hours wall clock. When reached, stop, commit what you have and report. Never wait for a network event longer than 20 minutes; never hold the board for hours without asking.

## Context

- Continue on branch feat/tor-arena (draft PR #31) after the 0.114.1 follow-up (soft save). main is a68d274c.
- Phone chat, 0.112.0, Tor threads at priority 2 (19u): no start reached READY. Each cold start: 3 consensus tries, "Partial response" / "directory timed out" at 60 s each, 2,123,485 B received in the 3 tries (about 12 KB/s), then BLOCKED 2. Same network at the same time: PC Tor 410 KB/s, the Phone's own direct download 108 to 192 KB/s. Also at priority 5 (lab): BLOCKED 2. Decoding the stored directory took 100,267 ms at priority 2 (7,980 ms at priority 5 in 19t). The start screen draws about 53 frames a second meanwhile; LVGL runs at priority 4, draw units at 3.
- Hypothesis (to prove or refute, not to assume): the consensus is decoded while it downloads; when the decoding side gets too little CPU or PSRAM bandwidth, Tor reads slower, the TCP window fills, and the download is throttled to the decode speed until the 60 s directory timeout.
- The Phone will run Tor's threads at priority 3.
- Phone budget: about 18.83 MB free after use without Tor. Tor's total for a cold start is about 19.28 MB (7 MiB region + 10.81 MB outside + 1.13 MB configured thread stacks): about 0.45 MB short.

## Steps

1. Reproduce on COM8: a lab load (lab only, never in the archive) that imitates the Phone's start screen: a task at priority 4 and one or two at priority 3 that keep the CPU busy and stream through PSRAM at about the rate of a 480 x 800 display at 53 frames a second. Optionally limit the uplink to about 150 KB/s (lab). Tor threads at priority 3. Run one cold start with and one without the load.
2. Measure in those runs: consensus bytes per second over time, time spent waiting in the decode path versus the socket, TCP receive window state if visible, CPU share of Tor's threads. Confirm or refute the hypothesis with numbers.
3. Progress-based directory timeout: as long as a directory download keeps making progress (state your threshold, for example at least N KB in every 20 s), it must not be cut at 60 s; a stalled download still times out. Keep the total bounded (state the bound). Request headers stay byte-identical; only the client-side timeout logic changes. If the 60 s comes from Arti's own schedule, say where.
4. If the hypothesis holds, decouple: the socket side must not wait on decoding for long (for example a bounded buffer of compressed input, in the region's text place or within the budget; state the size), and the decode thread gets the priority it needs during the download (Kconfig). Measure the cold start under load again.
5. Thread stacks: measure the high-water mark of every Tor thread in cold, warm and refresh runs, and set each stack to its measured need plus a stated margin. Report the old and new total (now 1,130,496 B configured).
6. New total budget table (cold, warm, refresh, at rest) with the new stacks, against the Phone's 18.83 MB after use. State the spare or the gap per case.
7. Archive 0.115.0, pin version and SHA-256, Phone link check (build only). Extend docs/integration-phone.md (extend, do not delete).

## Rules for all steps

- No check may be skipped or weakened (signatures, digests, consensus validity, relay selection, clock rule). Request headers stay byte-identical to stock Arti.
- No change to the frozen transport API; public headers only additive.
- Never rebuild an archive under a version that already has a pinned SHA-256.

## Budget

At most 4 cold starts and 8 warm starts on COM8. A boot loop twice: stop and report.

## Hard rules

- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state.
- No raw packet captures, WLAN credentials, MAC addresses, SSIDs, private IPs, server endpoints, TLS material, guard state or stored directory files in the repo, logs, reports or prompts.
- Lab features (Phone-like heap, display load, uplink limit, restore tool) never in the archive's default path.
- Preserve every FAIL and INCONCLUSIVE result as measured.
- Leave COM8 on a normal image at the end.
- Commit to feat/tor-arena, update draft PR #31, report docs/engineering/115-load-download-results.md, assignment archived as 115-load-download.md, privacy check on the diff. Do not merge to main.

## Report back

Hypothesis confirmed or refuted with numbers, the timeout rule, the decoupling (if built), the stack sizes old and new, the new budget table, time used, boot count, archive 0.115.0 hash, PR head.
