# Engineering Communication #109: Cold start fit at the Phone ceiling (15.5 MB) and lower the cold start peak

Archived as received. Results: [#109 results](109-cold-fit-results.md).

Context
- main is abcb905b (PR #26 merged, archive 0.108.0, no lend path).
- The Phone chat measured the real Phone with XIP from PSRAM off: Tor may use about 15.5 MB of PSRAM during its start (free PSRAM on the Tor start screen 16.7 MB, minus 1.2 MB for Tor's thread stacks). With XIP on only about 7.0 MB remain, so XIP off is the working assumption.
- Emoji savings on the Phone side do not exist (already on demand since Phone 17b). There is no other Phone saving to count on yet.
- From #107 (simulated): warm start peak about 11.8 MB fits; cold start peak about 17 to 18 MB does not.
- Not included in the Phone's figures: Tor's own static data (.data/.bss placed in PSRAM), because the Phone measured without Tor linked.

Goal
A cold start (no directory cache, guard state kept) that finishes BLOCKED-free under a 15.5 MB ceiling, with a target peak of at most 14.0 MB, without weakening any security check.

Steps
1. Measure Tor's static PSRAM footprint (.data/.bss and any static buffers placed in PSRAM) from the 0.108.0 archive linked into the Phone link-check, and report it. If it is not zero, it reduces the 15.5 MB: state the corrected ceiling and use it for everything below.
2. On COM8 (XIP off desk config), run one cold start with the start ceiling set to the corrected ceiling and record: result (READY or BLOCKED reason), peak, time, and a peak breakdown by phase (consensus fetch and decompress, consensus parse and verify, microdescriptor fetch, microdescriptor parse and store, first circuits). Name the top 3 contributors at the peak moment.
3. Lower the cold start peak in Tor's own code. Candidates to check and measure, not a fixed list: stream microdescriptors straight into the directory store instead of holding batches in RAM; fewer parallel microdescriptor requests during the cold start only; free the consensus text and decompress buffers as soon as they are parsed; shrink or reuse parse buffers. Each change: measured peak and time before and after.
4. Rules for step 3: no check may be skipped or weakened (signatures, digests, consensus validity, relay selection). Request headers stay byte-identical to stock Arti. No change to the frozen transport API or the public status header except additive fields, and only if needed. Warm start must not get slower by more than 2 s; report the warm start once at the end.
5. Look at the failing host test tor-dirclient decomp_xz_bad: find out why it fails since #105 and fix it or explain it. Do not delete or skip the test.
6. Build archive 0.109.0, pin version and SHA-256, run the Phone link-check (build only).

Budget and stop rules
- At most 8 cold starts and 6 warm starts on COM8 for the whole assignment. Count them in the report. If the budget runs out, stop and report what you have.
- A cold start means clearing the directory cache only, with the existing store tool. Never erase-flash, never clear guard state.
- If a run boot-loops twice, stop and report.

Hard rules
- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption.
- No raw packet captures, WLAN credentials, MAC addresses, SSIDs, private IPs, server endpoints, TLS material or guard state in the repo, logs, reports or prompts. WLAN credentials file only by path.
- Preserve every FAIL and INCONCLUSIVE result as measured.
- Branch feat/cold-fit, draft PR, report docs/engineering/109-cold-fit-results.md, assignment archived as 109-cold-fit.md, privacy check on the diff. Do not merge to main.

Report back
Corrected ceiling, cold start peak and time before and after, what changed and what each change saved, warm start check, boot count, decomp_xz_bad outcome, archive 0.109.0 hash, PR link.
