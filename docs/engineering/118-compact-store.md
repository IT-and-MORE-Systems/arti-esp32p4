# #118 - Merge #32 and #33, compact store on SD (warm start loads compact rows), upstream tests, internal RAM

Time limit: 3 hours wall clock. When reached, stop, commit what you have and report. Never wait for a network event longer than 20 minutes.

## Step 0 - merges (Sascha approved)

1. PR #32 (docs/116-compact-directory, head be3b7084) into main (c6e37beb): check both heads, mark ready, merge with a merge commit, report hash and parents.
2. Retarget PR #33 (feat/compact-netdir, head 9c01c06a) to main, check that its diff is unchanged apart from the #32 files, mark ready, merge with a merge commit, report hash and parents.

If any head moved, stop and report. Keep both branches.

## Context

- Archive 0.117.0: compact rows behind NetDir (#117). Board against the Phone's 18.83 MB (#115 accounting): cold +0.63 MB, warm +2.1, refresh +1.9, at rest +4.5. Region peak still about 4.84 MB (consensus text and router list during parsing).
- Sascha's acceptance criteria (not to be lowered): (1) all of Tor's PSRAM, stacks included, at most 8 MB in one region in every case; (2) cold start and refresh clean 100 of 100 on the Phone; (3) UI 60 fps, never below 50, during Tor's heavy phases; (4) internal RAM never below 100 KB with Tor running. #117 measured internal RAM down to 91,928 B in the cold start under load.
- #116 plan, step 3: compact store on SD; a warm start loads the compact form directly.

## Steps

1. Compact store: after a directory passes all checks, also store its compact form on SD (next to the texts, same atomic slot rules, same integrity checks as the store today, plus a digest over the compact file). A warm start loads the compact rows directly and only falls back to parsing the stored texts if the compact file is missing or fails its check. The texts stay stored (diffs need them). No check is skipped: the compact file is only written from a directory that passed every check, and its integrity is verified at load.
2. Side-by-side: extend the permanent test so a NetDir loaded from the compact file gives identical answers to one built from the texts.
3. Upstream tests: get Arti's own tests of tor-circmgr and tor-dirmgr running in the lab host setup (fix the feature gating and the link problem, without changing product code for it) and run them against the compact tor-netdir. Report pass counts.
4. Internal RAM: list the top internal RAM consumers during a cold start under load (task control blocks, stacks in internal RAM, lwIP, Tor's own internal allocations) and say which of Tor's can move to PSRAM. Implement only safe moves; report the lowest internal RAM again.
5. Board on COM8, Phone-like heap, 7 MiB region, #115 load: warm start from the compact file (time to READY, peak), cold start with save, one requested update, at rest. Compare with #117 and against the four criteria. Watch the first boot of every new image until READY or 60 s; on a boot loop stop at once and hold the board.
6. Archive 0.118.0, pin version and SHA-256, Phone link check (build only). Extend docs/integration-phone.md.

## Rules

- Every security check stays exactly as in stock Arti. Request headers byte-identical.
- Live directory data only through the board or through Tor or a directory cache, never a directory authority directly.
- No stored directory files, compact files, guard state, relay ids, addresses, keys or captures in the repo, logs, reports or prompts.
- Never rebuild an archive under a version that already has a pinned SHA-256.

## Budget

At most 3 cold starts and 8 warm starts on COM8.

## Hard rules

- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state.
- Lab features never in the archive's default path. Preserve every FAIL and INCONCLUSIVE as measured.
- Leave COM8 on a normal image at the end.
- Branch feat/compact-store from main after step 0, draft PR, report docs/engineering/118-compact-store-results.md, assignment archived as 118-compact-store.md, privacy check on the diff. Do not merge to main.

## Report back

Merge hashes, what changed, the side-by-side result, upstream test counts, internal RAM consumers and changes, the board table against #117 and the four criteria, time used, boot count, archive 0.118.0 hash, PR link.
