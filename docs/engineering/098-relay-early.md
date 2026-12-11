# Engineering Communication #098: Merge PR #16, then cut the time between Tor ready and the relay online

Archived as received. Results: [#098 results](098-relay-early-results.md).

Sascha approved on 2026-12-11: merge PR #16, and a new bootstrap budget of 6 for this task (ledger may go past 30; keep counting).

Step 0: merge
Mark PR #16 ready and merge it into main with a merge commit. Report the merge commit and its parents.

1. Start the core on the status READY event instead of its timer (the desk app is ours; the core stays read only). Expected about -3 s; measure.
2. Warm up the relay path early: as soon as the first circuit exists, let the Tor side start the onion connection to the home relay (descriptor fetch, introduction, rendezvous), so the core's first connect finds it ready or in progress. No change to the core, no change to what is checked; the stream isolation the core asks for must stay the same. Measure the onion stream time before and after.
3. Compute the consensus SHA3 in parallel with parsing (estimated -2 to -3 s).
4. Fix the status phase that shows CLOCK between about 6 and 13 s while the device waits for the preloaded directory; add the right phase.
5. Measure two warm starts against #097 (same table, plus core start, onion stream, handshake and subscription time). Budget: 6 bootstraps. Normal flash through the runner only, no erase-flash.

Report #098 (two pages at most): each change with its saving, the new timing table, FAIL and INCONCLUSIVE kept as they are.

Privacy as before; privacy check before every push. Git: new branch feat/relay-early from the new main, Conventional Commits split by module, push allowed, draft PR. main is touched only by the merge in step 0.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Core b329744 read only. Frozen transport API v1 unchanged. Write in English.
