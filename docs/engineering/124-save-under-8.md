# #124 - Save after a cold start, refresh regression and cold peak under 8 MB; measure the archive's gate

Time limit: 2 hours 30 minutes wall clock. When reached, stop, commit what you have and report. Never wait for a network event longer than 20 minutes.

No merge in this assignment. PR #38 stays a draft. Branch feat/save-under-8 from feat/stream-microdescs (head 967f6b76); draft PR with base feat/stream-microdescs.

## Context

- After #123 (archive 0.123.0, draft PR #38): cold start under load 7.33 to 7.42 MB (met), cold start without load 8.48 MB, the save right after a cold start 9.63 to 10.04 MB, refresh under load 9.47 MB (#121: 7.89 MB, cause not found), warm 6.96 MB. Region 0 B during starts and refreshes; the save uses at most 1.53 MB of it. Stacks 1,253,376 B are part of every total.
- The watchdog target of #123 (0 reports) is withdrawn by Sascha's master chat: IDLE reports under full load are expected and the Phone has never reset from them; the UI frame rate on the Phone is the measure. Keep the capped C gate; do not chase 0 reports.
- The archive 0.123.0 holds the C gate (1 s, at most once per thread per 100 ms) without the reactor gate. That exact configuration was never measured on the board.
- Sascha's acceptance criteria (not to be lowered): (1) all of Tor's PSRAM, stacks included, at most 8 MB in one region in every case; (2) cold start and refresh clean 100 of 100 on the Phone; (3) UI 60 fps, never below 50; (4) internal RAM never below 100 KB.

## Steps

1. Refresh regression: find why #123's refresh under load needed 9.47 MB where #121's needed 7.89 MB (attribute the largest live blocks at the peak, A/B against the #121 path on the same base and diff on the host). Fix it.
2. Save right after a cold start: attribute what Tor holds at that moment (region, outside heap by holder, stacks) and bring the total to 8 MB or below. Every check exactly as stock.
3. Cold start without load: attribute the 8.48 MB peak (why above the loaded case) and bring it to 8 MB or below.
4. The archive's gate exactly as shipped: measure it in one cold start under load (READY time, gate sleeps, watchdog reports as counted, no target). Report against #122 and #123 (r123a, r123b). Do not add the reactor gate to the archive.
5. Host tests: side-by-side suite against stock (0 differences), the mutation and cut cases of #121 to #123, regression suite #103 to #123, tor-dirmgr and tor-consdiff tests.
6. Board on COM8, Phone-like heap, 7 MiB region, #115 load: one cold start without load with its save, one cold start under load with its save (step 4), a warm start from that save, one refresh under load (request it between 5 and 25 minutes past the hour; at most two 20-minute waits) with its save. Report per case: region contents, peak outside the region, Tor's total against 8 MB, READY or refresh time, internal RAM lowest.
7. Report the region size the measurements now allow (do not change it).
8. Archive 0.124.0, pin version and SHA-256, Phone link check (build only). Extend docs/integration-phone.md.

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
- Report docs/engineering/124-save-under-8-results.md, assignment archived as 124-save-under-8.md, privacy check on the diff. Do not merge anything.

## Report back

The refresh regression cause and fix, the save and cold peak attribution and fixes, each board case with Tor's total against 8 MB, the archive gate measurement, host test results, the region size allowed, time used, boot count, archive 0.124.0 hash, PR link.
