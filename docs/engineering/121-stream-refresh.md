# #121 - Merge #35; refresh streamed through the card; save check decides first

Time limit: 2 hours 30 minutes wall clock. When reached, stop, commit what you have and report. Never wait for a network event longer than 20 minutes.

## Step 0 - merge (Sascha approved)

PR #35 (feat/stream-consensus, head 52b25672) into main (49b6e35f): check both heads, mark ready, merge with a merge commit, report hash and parents. If a head moved, stop and report. Keep the branch.

## Context

- After #120 (archive 0.120.1): save from the idle region proven on the board after a cold start; warm start streams the stored consensus (region empty, Tor total 6.82 MB, READY about 32 s); at rest 5.84 MB. Refresh still uses the region's text place: region 4.85 MB, Tor total 14.05 MB. The save after a refresh is proven on the host only.
- Sascha's acceptance criteria (not to be lowered): (1) all of Tor's PSRAM, stacks included, at most 8 MB in one region in every case; (2) cold start and refresh clean 100 of 100 on the Phone; (3) UI 60 fps, never below 50; (4) internal RAM never below 100 KB.

## Steps

1. Save check decides first: the 60 s save check decides whether a save is due before it takes the text place; it takes the place only for an actual save. Host test plus a board check that the place stays free between saves.
2. Refresh through the card: apply a consensus diff by streaming the base from the SD file and writing the result to a new SD file, the result digest computed while writing and checked as stock Arti does; then load the new consensus through the streamed path from #120 (verify by streaming, parse in batches into compact rows). The base stays in use until the new one has passed every check. The whole consensus is never in RAM during a refresh.
3. Side-by-side and mutation: the refreshed NetDir must answer exactly like stock Arti's for the same base and diff; a changed byte in the diff, the base or the result must be rejected as stock rejects it.
4. Board on COM8, Phone-like heap, 7 MiB region, #115 load: a refresh under load (natural or requested; at most two 20-minute waits), with its save, then a warm start from that save. Report region contents, peak outside the region, Tor's total against 8 MB, refresh time, saved yes or no. This also proves the save after a refresh on the board.
5. Report the region size the measurements now allow (do not change it).
6. Archive 0.121.0, pin version and SHA-256, Phone link check (build only). Extend docs/integration-phone.md.

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- Live directory data only through the board or through Tor or a directory cache, never a directory authority directly.
- No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the repo, logs, reports or prompts.
- Never rebuild an archive under a version that already has a pinned SHA-256.
- Watch the first boot of every new image until READY or 60 s; on a boot loop stop at once and hold the board.

## Budget

At most 1 cold start and 5 warm starts on COM8.

## Hard rules

- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state.
- Lab features never in the archive's default path. Preserve every FAIL and INCONCLUSIVE as measured.
- Leave COM8 on a normal image at the end.
- Branch feat/stream-refresh from main after step 0, draft PR, report docs/engineering/121-stream-refresh-results.md, assignment archived as 121-stream-refresh.md, privacy check on the diff. Do not merge to main.

## Report back

Merge hash, the save check change, the refresh design, side-by-side and mutation results, the board refresh with its save and the warm start after it, Tor's total per case against 8 MB, the region size allowed, time used, boot count, archive 0.121.0 hash, PR link.
