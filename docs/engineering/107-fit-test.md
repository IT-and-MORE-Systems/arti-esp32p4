# Engineering Communication #107: Merge PR #24, then the repaired fit test

Archived as received. Results: [#107 results](107-fit-test-results.md).

Sascha approved on 2026-12-12 15:16: merge PR #24, and a bootstrap budget of 4 (ledger continues past 69; count every boot including restarts after a crash; stop at once on a restart loop).

Step 0: merge
Mark PR #24 ready and merge it into main with a merge commit. Report the merge commit and its parents.

1. Install r106b (the fix that counts Tor's thread stacks against the ceiling and stops before the runtime starts) on COM8.
2. Fit test with today's Phone numbers (XIP on, Phone 19f): 8.35 MB for Tor during the start, 6.2 MB at rest. Warm start. Expected: a clean BLOCKED (reason memory), no abort, no restart, Tor's memory back afterwards. This proves the repair.
3. Fit test with the estimated XIP-off Phone numbers: 16.8 MB for Tor during the start, 14.7 MB at rest. Mark these numbers as an estimate in the report (the Phone chat is measuring the real ones, claude/phone-tor-comm-022.md). Run a warm start and a cold start (torcolddir) with the reserve set accordingly and the ceiling matching. Report whether each fits and the margin, including the first save after the cold start.
4. Board run of the start cancel from #106 (host only so far): cancel in the middle of a warm start, measure until Arti has stopped and the memory is back.

Report #107 (one page if possible), update docs/engineering/102-phone-budget.md and docs/integration-phone.md (extend, do not shorten). FAIL and INCONCLUSIVE kept as they are. Budget: 4 bootstraps.

Privacy as before; privacy check before every push. Git: new branch feat/fit-test from the new main, Conventional Commits split by module, push allowed, draft PR. main is touched only by the merge in step 0.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Core read only. Frozen transport API v1 unchanged. Write in English.

## Addition (2026-12-12, after the first grant was used up)

Asked for 5 more boots (the fixed image's install counts two, then the 8.35 MB run and the two XIP-off
runs). Answer, as received: "Ja, 5 Boots frei".

