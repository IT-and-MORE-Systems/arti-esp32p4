# Engineering Communication #110: Warm start with an old stored directory, and large blocks

Archived as received. Results: [#110 results](110-warm-old-dir-results.md).

Time limit: 2 hours wall clock for the whole assignment. When it is reached, stop, commit what you have and report. Never wait for a network event (scheduled consensus fetch, next hour, midnight) longer than 20 minutes; if you would need to, stop and ask.

Step 0 - merge
Sascha approved merging PR #27. Check that its head is still bb454d1e and main is still abcb905b; if either moved, stop and report. Mark it ready, merge with a merge commit, report the merge hash and both parents. Do not delete feat/cold-fit.

Context
- New Phone ceiling: 17.3 MB of PSRAM for Tor during the start (XIP off is now the Phone default, Sascha's decision; the Phone loads its chat state only after READY). Use 17.3 MB as the ceiling from now on.
- From #109: a warm start with a day-old stored directory peaked at 16.35 MB while the new directory replaced the old one. That is the everyday case (Phone off overnight). Under 17.3 MB the margin is under 1 MB: too thin.
- From #109: cold run 1 aborted because no free PSRAM block was large enough (2.3 MB free, largest block 1.28 MB, a 1.06 MB allocation failed). On the Phone, contiguous free PSRAM matters more than the total.

Goal
A warm start from an old stored directory with a peak of at most 13.5 MB, and no single Tor allocation during the start larger than 512 KB, where that is achievable without weakening anything. Report honestly where it is not.

Steps
1. Reproduce on the host twin first, not on the board: use a stored directory that is older than the current consensus (the board's current store from last night is old enough; copy it to the private lab area only, never into the repo). Name the top 3 holders at the peak while the new directory replaces the old one.
2. Lower that peak. The #109 packing is the model: the old directory and its texts should not be held whole next to the new one if they can be released, packed or streamed earlier. Every check stays (signatures, digests, consensus validity, relay selection). Request headers stay byte-identical to stock Arti.
3. List every Tor allocation of 512 KB or more during a cold and a warm start (size and allocation site, from the host twin with line tables). Split or reuse the ones that can be split without risk. Report the ones you leave, with the reason.
4. Confirm on COM8 at the 17.3 MB ceiling: one warm start from an old stored directory, one fresh warm start, one cold start. Report peak, largest free PSRAM block at the peak, time to first circuit.
5. Build archive 0.110.0, pin version and SHA-256, run the Phone link-check (build only).

Budget
At most 4 warm starts and 2 cold starts on COM8. Count them in the report. A boot loop twice: stop and report.

Hard rules
- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state; cold start means clearing the directory cache with the existing store tool.
- No raw packet captures, WLAN credentials, MAC addresses, SSIDs, private IPs, server endpoints, TLS material, guard state or stored directory files in the repo, logs, reports or prompts. WLAN credentials file only by path.
- No change to the frozen transport API or the public status header except additive fields.
- Preserve every FAIL and INCONCLUSIVE result as measured.
- Branch feat/warm-old-dir, draft PR, report docs/engineering/110-warm-old-dir-results.md, assignment archived as 110-warm-old-dir.md, privacy check on the diff. Do not merge to main.

Report back
Merge hash, peak before and after for the old-directory warm start, the large-allocation list (fixed and left), the three board runs, time used, boot count, archive 0.110.0 hash, PR link.
