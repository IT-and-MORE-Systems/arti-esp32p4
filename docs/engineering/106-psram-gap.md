# Engineering Communication #106: Merge PR #23, then close Tor's PSRAM gap for the Phone

Archived as received. Results: [#106 results](106-psram-gap-results.md).

Sascha approved: merge PR #23, and a bootstrap budget of 6 (ledger continues past 64; count every boot, also restarts after a crash; stop at once if a restart loop starts).

Step 0: merge
Mark PR #23 ready and merge it into main with a merge commit. Report the merge commit and its parents.

Context (measured)
Phone 19f (claude/phone-tor-comm-020-result.md): 12.65 MB PSRAM free during Tor's start and 10.53 MB at rest, without Tor's 4.3 MB code. Minus that code: 8.35 MB for Tor's heap during the start, 6.2 MB at rest. Tor needs 12 MB (warm peak), 18.7 MB (cold peak, host), 7.8 MB at rest. The lent block does not help (#105). The 32 MB board adds flash, not PSRAM.

1. Arti's second consensus read: during the bootstrap Arti reads the stored consensus a second time and keeps that 3.6 MB text for about 24 s (#105). Remove the second copy or free it as soon as it is used, with every check unchanged. Measure warm and cold peak and rest.
2. Code in PSRAM: measure what SPIRAM_XIP_FROM_PSRAM costs and gives on the desk board. Build one image with Tor's code executing from flash (or only Tor's code kept in flash, if ESP-IDF allows a split), and measure PSRAM freed, Tor ready time, relay online time, and the directory work times against the current image. Report the trade-off; do not decide it.
3. Further peak cuts that keep every check: find the largest allocations at the warm and cold peak after item 1 (top 10 from #102's tooling) and cut what can be cut (for example sizes of hash tables, buffers held across phases).
4. Fit test: simulate the Phone on the desk board by reserving PSRAM so that exactly 8.35 MB is left for Tor's heap during the start and 6.2 MB at rest (plus what item 2 frees, if you use that image), with the start ceiling set to match. Run a warm start and a cold start. Report whether each fits, and by how much it misses if not. Clean BLOCKED, never an abort.
5. Fix FAIL 3 of #105: sgtor_start_cancel must stop Arti's bootstrap (not only return the block). Host test.
6. Board run of sgtor_new_circuits (open from #105): phase READY, RECONNECTING, READY and the relay reconnect, within this budget.

Report #106 (two pages at most), update docs/engineering/102-phone-budget.md and docs/integration-phone.md (extend, do not shorten). FAIL and INCONCLUSIVE kept as they are. Budget: 6 bootstraps.

Privacy as before; privacy check before every push. Git: new branch feat/psram-gap from the new main, Conventional Commits split by module, push allowed, draft PR. main is touched only by the merge in step 0.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Core read only. Frozen transport API v1 unchanged. Write in English.
