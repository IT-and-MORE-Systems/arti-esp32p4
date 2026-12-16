# #120 - Merge #34, consensus never whole in RAM on warm start and refresh, cold start A/B series

Time limit: 3 hours wall clock. When reached, stop, commit what you have and report. Never wait for a network event longer than 20 minutes.

## Step 0 - merge (Sascha approved)

PR #34 (feat/compact-store, head 3ed793b4) into main (5b7ad615): check both heads, mark ready, merge with a merge commit, report hash and parents. If a head moved, stop and report. Keep the branch.

## Context

- After #119 (archive 0.119.0): warm start from the keyed compact file READY 18 s, Tor's heap outside the region 5.40 MB at its peak; the region still holds the whole consensus text (about 3.6 MB) during every start and refresh, so Tor's actual use at a warm start is about 11.5 MB.
- Sascha's acceptance criteria (not to be lowered): (1) all of Tor's PSRAM, stacks included, at most 8 MB in one region in every case; (2) cold start and refresh clean 100 of 100 on the Phone; (3) UI 60 fps, never below 50; (4) internal RAM never below 100 KB.
- #116 plan, step 4: the consensus is never held whole in RAM. This assignment covers the warm start and the refresh (stored text on SD); the cold download window is the next assignment.
- Cold start slowdown since #118 reproduced in #119 (r117a 239.5 s, r119a 415.4 s, r119d 343.7 s after torgo, same hour); cause unknown.

## Steps

1. Stored consensus on warm start: verify it from the SD file by streaming (the signed digest computed over the stream, signatures and validity checked exactly as stock Arti does), then parse the router entries in bounded batches straight into the compact consensus rows. At no point is the whole consensus text in RAM. If any check fails, the consensus is rejected exactly as today.
2. Refresh: apply a consensus diff by streaming the base from SD and writing the result to a new SD file, with the result digest computed while writing and checked as today; then step 1 on the new file. The base stays valid until the new one passes.
3. Side-by-side: a NetDir built by the streaming path must answer exactly like stock Arti's from the same documents (accessors, weights, seeded picks, HSDir). Add a mutation check on the streaming verify (a changed byte in the stored consensus must be rejected).
4. Region: with steps 1 and 2 the text place is no longer used on warm start and refresh. Report what the region holds now in each case. Do not change the region size yet; report the size the measurements allow.
5. Board on COM8, Phone-like heap, 7 MiB region, #115 load: warm start, a requested update (diff) under load, at rest. Report Tor's total actual use (region contents + outside + stacks) per case against the 8 MB target.
6. Cold start A/B series: alternate the main image before step 0 (r117a) and the new image, cold each, same load, back to back: A, B, A, B. Report READY time, first circuit, microdescriptor phase, tor-rt and load CPU share. If the series points to a change, name it.
7. Archive 0.120.0, pin version and SHA-256, Phone link check (build only). Extend docs/integration-phone.md.

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- Live directory data only through the board or through Tor or a directory cache, never a directory authority directly.
- No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the repo, logs, reports or prompts.
- Never rebuild an archive under a version that already has a pinned SHA-256.
- Watch the first boot of every new image until READY or 60 s; on a boot loop stop at once and hold the board.

## Budget

At most 4 cold starts and 6 warm starts on COM8.

## Hard rules

- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state.
- Lab features never in the archive's default path. Preserve every FAIL and INCONCLUSIVE as measured.
- Leave COM8 on a normal image at the end.
- Branch feat/stream-consensus from main after step 0, draft PR, report docs/engineering/120-stream-consensus-results.md, assignment archived as 120-stream-consensus.md, privacy check on the diff. Do not merge to main.

## Report back

Merge hash, what changed, the side-by-side and mutation results, region contents per case, the board table against the 8 MB target, the cold start series with its conclusion, time used, boot count, archive 0.120.0 hash, PR link.

## Addendum (higher priority than everything else in #120)

New finding from the Phone (Phone 19w, archive 0.117.0, region 7 MiB): with the region, the directory was saved only twice in all runs. The save rule since #114 needs 2 MiB free and a 768 KiB block outside the region; on the Phone's heap after use (lowest free about 2.4 MB, largest block 1.1 to 1.6 MB, fragmented after lock cycles) the save is deferred forever, so warm starts find "no valid header" and fetch a whole consensus. Meanwhile the region is idle at rest (0 B used since 0.117.0).

Do this first, before the streaming work:

1. The directory save (snapshot, sort, text write, compact file export) takes its working memory from the region's text place while that place is idle: a bump allocation for the duration of the save, released as one block afterwards. The save rule then depends only on the text place being idle, not on free memory outside the region. If a start or refresh holds the text place, the save waits and runs right after. No check changes.
2. Prove it on COM8 with the Phone-like heap (largest free block outside the region about 1.0 MB, fragmented): a save right after a cold start, then a warm start from that save. Report the save's peak inside and outside the region.

Then continue with the streaming steps. If time runs short, drop the cold start A/B series first, not the save fix. Budget: one more warm start allowed for the save proof. The archive 0.120.0 must contain the save fix.
