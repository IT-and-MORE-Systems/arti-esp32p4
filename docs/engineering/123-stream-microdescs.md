# #123 - Merge #37; microdescriptors through the card at cold start; core 0 watchdog

Time limit: 2 hours 30 minutes wall clock. When reached, stop, commit what you have and report. Never wait for a network event longer than 20 minutes.

## Step 0 - merge (Sascha approved)

PR #37 (feat/stream-cold, head 49fee46d) into main (d34effee): check both heads, mark ready, merge with a merge commit, report hash and parents. If a head moved, stop and report. Keep the branch.

## Context

- After #122 (archive 0.122.0): the cold start uses none of the region; Tor total 9.61 MB without load, 9.93 MB under load; the save right after it 10.42 to 10.69 MB. Warm 6.90 MB, rest under load 6.19 MB. The cold peak is now the microdescriptor phase: the store keeps all microdescriptor texts in RAM until the save.
- Cold start under load: READY 309.6 s (#120: 263.5 s), 14 task-watchdog reports (IDLE0 starved, no reset; #120: 7). On the Phone, Wi-Fi and system tasks share core 0.
- Refresh under load in #122: INCONCLUSIVE, the caches had no new consensus between 13:01 and 13:12.
- The desk card is FAT16 with 16 KiB clusters since #122.
- Sascha's acceptance criteria (not to be lowered): (1) all of Tor's PSRAM, stacks included, at most 8 MB in one region in every case; (2) cold start and refresh clean 100 of 100 on the Phone; (3) UI 60 fps, never below 50; (4) internal RAM never below 100 KB.

## Steps

1. Microdescriptors through the card: during a cold start the downloaded microdescriptor texts go to the card (a store file, digest per document checked as stock checks it) instead of staying in RAM until the save; compact rows are built as today; the save takes the texts from the card. Every check exactly as stock. Goal: Tor's total at most 8 MB during the cold start and during the save right after it.
2. Core 0 watchdog: find which Tor task keeps IDLE0 from running during the cold start under load (decode, card read-backs, parse, compact build) and let it yield at batch boundaries without changing the default priorities. Goal: 0 task-watchdog reports. Report the cold start under load per phase against #120 and #122.
3. Refresh under load, repeated from #122: request the update between 5 and 25 minutes past the hour; at most two 20-minute waits. Report Tor's total against 8 MB, refresh time, card time, saved yes or no.
4. Host tests: side-by-side cold start against stock (0 differences), a changed byte in a microdescriptor file refused as stock refuses the document, a cut microdescriptor download leaves no usable entry, a file changed between write and read refused. Regression suite #103 to #122, tor-dirmgr and tor-consdiff tests.
5. Board on COM8, Phone-like heap, 7 MiB region, #115 load: one cold start without and one with the load, each with its save, then a warm start from the second save, plus step 3. Report per case: region contents, peak outside the region, Tor's total against 8 MB, READY time, watchdog reports, internal RAM lowest.
6. Report the region size the measurements now allow (do not change it).
7. Archive 0.123.0, pin version and SHA-256, Phone link check (build only). Extend docs/integration-phone.md.

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- Live directory data only through the board or through Tor or a directory cache, never a directory authority directly.
- No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the repo, logs, reports or prompts.
- Never rebuild an archive under a version that already has a pinned SHA-256.
- Watch the first boot of every new image until READY or 60 s; on a boot loop stop at once and hold the board.
- A cold start clears only the stored directory on the desk card, never guard state.

## Budget

At most 3 cold starts and 4 warm starts on COM8.

## Hard rules

- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state.
- Lab features never in the archive's default path. Preserve every FAIL and INCONCLUSIVE as measured.
- Leave COM8 on a normal image at the end.
- Branch feat/stream-microdescs from main after step 0, draft PR, report docs/engineering/123-stream-microdescs-results.md, assignment archived as 123-stream-microdescs.md, privacy check on the diff. Do not merge to main.

## Report back

Merge hash, the microdescriptor design, the watchdog cause and fix, each board case with Tor's total against 8 MB, the refresh under load, host test results, the region size allowed, time used, boot count, archive 0.123.0 hash, PR link.
