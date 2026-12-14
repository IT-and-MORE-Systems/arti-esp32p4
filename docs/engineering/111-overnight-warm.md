# Engineering Communication #111: Merge PR #28 and measure the overnight warm start on the board

Archived as received. Results: [#111 results](111-overnight-warm-results.md).

Time limit: 4 hours wall clock, of which about 3 hours are a planned hold. Outside the hold, do not wait for any network event longer than 20 minutes.

Step 0 - merge
Sascha approved merging PR #28. Check that its head is still 3a2697e1 and main is still 5790d1e5; if either moved, stop and report. Mark it ready, merge with a merge commit, report the merge hash and both parents. Do not delete feat/warm-old-dir.

Step 1 - age the stored directory
COM8 runs r110a. Hold COM8 in its ROM bootloader the same read-only way as in #110 (esptool chip-id, nothing written, the app does not start) for at least 3 hours, so the stored directory is at least 3 consensus periods old. Do not flash, do not erase, do not touch the store. While holding, do nothing else on the board and spend no effort polling; check back at the end of the hold.

Step 2 - one warm start
Reset COM8 once into the app with the start ceiling at 16,894 KiB (17.3 MB). Capture until READY and until the directory refresh has replaced the old directory, at most 20 minutes after READY. Report: result, Tor peak during start, peak during the replace, lowest largest free PSRAM block, time to first circuit, and whether the refresh happened. If the refresh does not happen within 20 minutes, report INCONCLUSIVE, do not retry.

Budget
At most 2 warm boots (the reset and, if it happens, the port-open reset). No cold start. A crash or boot loop: stop and report.

Hard rules
- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state.
- No raw packet captures, WLAN credentials, MAC addresses, SSIDs, private IPs, server endpoints, TLS material, guard state or stored directory files in the repo, logs, reports or prompts.
- Preserve FAIL and INCONCLUSIVE results as measured.
- Report docs/engineering/111-overnight-warm-results.md, assignment archived as 111-overnight-warm.md, evidence file with sizes, times and counts only. Branch docs/111-overnight-warm, draft PR, privacy check on the diff. Do not merge to main.

Report back
Merge hash, hold start and end time, the warm start figures above, boot count, PR link.

## Addendum, received during the hold

Sent after the finding that r110a takes the ceiling only through the console line `torfit`, which
restarts the app once, and the proposal to send it as the second boot.

Your plan is fine, with one guard:

1. After the reset, watch the first boot. Send "torfit warm 16894 6144" only if the first boot has not yet made any consensus or microdescriptor request when the console is up.
2. If it has already made one (or you cannot tell within a few seconds), do NOT send torfit. Instead measure that first boot as it is, without the ceiling: Tor peak during start, peak while the new directory replaces the old one, lowest largest free PSRAM block, time to first circuit. Label it "no ceiling" in the report. The peak is the number we need; the ceiling only decides BLOCKED or not.
3. If torfit was sent, check in the second boot that the stored directory is still the old one before you count the run. If it is fresh, report that run as INCONCLUSIVE, no retry.

Budget unchanged: at most 2 warm boots. Record in the report which path you took and why.
