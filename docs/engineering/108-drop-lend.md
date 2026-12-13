# Engineering Communication #108: Merge PR #25 and drop the lend path

Archived as received. Results: [#108 results](108-drop-lend-results.md).

Sascha approved on 2026-12-12 16:05: merge PR #25, and drop the lent 9 MB block (it took only 0.0 to 0.3 MB off the peak, #105; the Phone keeps its block, claude/phone-tor-comm-023.md).

1. Mark PR #25 ready and merge it into main with a merge commit. Report the merge commit and its parents.
2. On a new branch feat/drop-lend from the new main: remove the lend path from the production package (arena, reclaim callback, lend counters, the lend part of the start API) or compile it out by default, whichever keeps the code simpler and the NEVER test and status v2 intact. Keep sgtor_start_cancel and the start ceiling. Update docs/integration-phone.md and docs/engineering/102-phone-budget.md (mark the lend sections as withdrawn with the date and reason; do not delete history).
3. Host tests green, rebuild the archive with a new version, Phone link check green. No board run, no bootstrap.

Short report #108. Privacy check before the push. Conventional Commits, push allowed, draft PR. main is touched only by the merge in step 1.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Core read only. Frozen transport API v1 unchanged. Write in English.
