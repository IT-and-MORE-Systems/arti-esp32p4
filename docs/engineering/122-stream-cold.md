# #122 - Merge #36; cold download streamed to the card; faster card I/O

Time limit: 2 hours 30 minutes wall clock. When reached, stop, commit what you have and report. Never wait for a network event longer than 20 minutes.

## Step 0 - merge (Sascha approved)

PR #36 (feat/stream-refresh, head 9e8008a0) into main (05adee61): check both heads, mark ready, merge with a merge commit, report hash and parents. If a head moved, stop and report. Keep the branch.

## Context

- After #121 (archive 0.121.0): refresh, saves, warm start and rest use none of the region; Tor total 7.89 MB at most (refresh under load). Only the cold start still needs the region's text place: Tor total 14.52 MB (#120).
- Cost found in #121: a refresh under load takes 124.2 s instead of 13.9 s; writing the 3.6 MB result to the card took 42 s (about 86 KB/s) and the two reads with the parse 75 s. On the Phone the UI also loads theme images from the same card, so Tor's card I/O must be short.
- Sascha's acceptance criteria (not to be lowered): (1) all of Tor's PSRAM, stacks included, at most 8 MB in one region in every case; (2) cold start and refresh clean 100 of 100 on the Phone; (3) UI 60 fps, never below 50; (4) internal RAM never below 100 KB.

## Steps

1. Card I/O first: measure where the time of #121's refresh goes (card write, each read, parse, waits), alone and under the #115 load. Then make the card writes and reads fast (for example large buffered writes, one sync at the end, larger read chunks), without a new RAM peak above 64 KiB per buffer. Report before and after per phase.
2. Cold download through the card: the consensus body is decompressed as it arrives and written to a new card file in the store's folder, its digest computed while writing; then the stored file is checked and parsed through #120's streamed path. Every check exactly as stock; the progress-based body timeout stays as it is. An interrupted or failed download leaves no file (removed at once, or at the next boot). Microdescriptor downloads keep going straight into compact rows; report what still lands in the region during a cold start.
3. Compact check decides first: like the save check in #121, the once-per-session compact check takes the text place only when it really has work.
4. Host tests: side-by-side cold start against stock (0 differences), a changed byte in the downloaded body rejected as stock rejects it, a download cut in the middle leaves no usable file, a file changed between write and read refused. Regression suite #103 to #121.
5. Board on COM8, Phone-like heap, 7 MiB region, #115 load: one cold start without and one with the load, each with its save, then a warm start from the second save; plus one refresh under load (natural or requested; at most two 20-minute waits). Report per case: region contents, peak outside the region, Tor's total against 8 MB, READY or refresh time against #120/#121, card time per phase, internal RAM lowest.
6. Report the region size the measurements now allow (do not change it).
7. Archive 0.122.0, pin version and SHA-256, Phone link check (build only). Extend docs/integration-phone.md.

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- Live directory data only through the board or through Tor or a directory cache, never a directory authority directly.
- No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the repo, logs, reports or prompts.
- Never rebuild an archive under a version that already has a pinned SHA-256.
- Watch the first boot of every new image until READY or 60 s; on a boot loop stop at once and hold the board.
- A cold start clears only the stored directory, never guard state.

## Budget

At most 3 cold starts and 4 warm starts on COM8.

## Hard rules

- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state.
- Lab features never in the archive's default path. Preserve every FAIL and INCONCLUSIVE as measured.
- Leave COM8 on a normal image at the end.
- Branch feat/stream-cold from main after step 0, draft PR, report docs/engineering/122-stream-cold-results.md, assignment archived as 122-stream-cold.md, privacy check on the diff. Do not merge to main.

## Report back

Merge hash, card time per phase before and after, the cold download design, host test results, each board case with Tor's total against 8 MB, the region size allowed, time used, boot count, archive 0.122.0 hash, PR link.
