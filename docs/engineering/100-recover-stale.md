# Engineering Communication #100: Merge PR #18, then make a refused stale consensus and a slow clock probe recover by themselves

Archived as received. Results: [#100 results](100-recover-stale-results.md).

Sascha approved on 2026-12-11: merge PR #18, and a bootstrap budget of 6 for this task (ledger continues past 37; raise the runner limit accordingly).

Step 0: merge
Mark PR #18 ready and merge it into main with a merge commit. Report the merge commit and its parents.

1. Stale consensus (FAIL t99oc2): when the #090 check refuses a consensus as replayed or stale, the device must not stay blocked. Keep the check exactly as strict. Feed the refusal back into Arti as a failure of that cache, the same way Arti treats an invalid document from a cache, so Arti asks a different cache at once; bounded retries, then the BLOCKED state with its reason as today. Do not lower the floor, do not accept the older consensus. Host test with a cache that serves a stale consensus first and a fresh one second.
2. Clock probe: in t99oc2 two probe rounds failed (only 2 of 3 relays authenticated) and the clock took 35.7 s. Measure how the probe picks its relays and why a round fails, then propose and, if it keeps the rule (at least 3 authenticated relays, strict majority within 30 s, never below the floor, checked against the verified consensus), build a faster recovery, for example a few more candidates in parallel or an immediate next candidate instead of a new round. Every probe connection must still go to relays from the built-in fallback list or the verified consensus, as today.
3. Status phase: on the lab cold start show dir_consensus instead of guards_load while the discarded preload is joined.
4. Measure: two cold starts and one warm start against #099. If a cache happens to serve a stale consensus, report it. Budget: 6 bootstraps. Cold starts only through torcolddir; tor_state and tor_dir stay. Normal flash through the runner only, no erase-flash.

Report #100 (two pages at most): each change, the test results, the timing table, FAIL and INCONCLUSIVE kept as they are.

Privacy as before; privacy check before every push. Git: new branch feat/recover-stale from the new main, Conventional Commits split by module, push allowed, draft PR. main is touched only by the merge in step 0.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Core b329744 read only. Frozen transport API v1 unchanged. Write in English.
