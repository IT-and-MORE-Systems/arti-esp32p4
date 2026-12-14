# #111 results: the overnight warm start on the board

Assignment: [#111](111-overnight-warm.md). COM8 only, desk image **r110a** (as installed in #110;
nothing flashed, erased or cleared). Numbers:
[`evidence/runs-111.json`](../../experiments/arti-p4-desk/evidence/runs-111.json). 1 MB = 10^6 bytes.

## Step 0: PR #28

Head `3a2697e1` and main `5790d1e5` were both unchanged. Marked ready and merged with a merge commit:
**`e1b7973a743be99f5b5835cb1de0b5aba9230be8`**, parents `5790d1e51506b4c819714d13ed614b9aad4dd899`
(main) and `3a2697e182d7ffdc0d0439c4634ad9f6d537f91a` (feat/warm-old-dir). The branch is kept.

## Step 1: the hold

`esptool chip-id --after no-reset` (read only) at **08:42:51 UTC**; the port was next opened at
**11:43:58 UTC** (3 h 1 min). The start then loaded a stored consensus of valid-after 08:00 UTC, the
one current when the hold began, so nothing had saved a newer one in between.

## Step 2: one warm start

**Result: READY, and the refresh replaced the old directory during the start. Measured without the
ceiling ("no ceiling"), one boot.**

| | |
| --- | --- |
| Stored directory at load | consensus valid-after 08:00 UTC, about 3 h 45 min old, past its valid-until |
| Tor heap peak during the start | **14.32 MB** (14,318,376 bytes), inside the refresh |
| Peak in the step where the new directory replaces the old one | **11.71 MB** (11,705,431 bytes) |
| Peak of the whole refresh (request to complete) | 14.32 MB, at the deflate of the new consensus (stage `packed`) |
| Peak of loading the stored directory | 11.57 MB |
| Peak of the first save after the start | 11.29 MB |
| Lowest largest free PSRAM block (samples every 30 s) | **14,942,208 bytes** (14.9 MB); free at that sample 18.50 MB |
| Time to first circuit (on the old directory) | **14.7 s** |
| READY | 58.8 s after boot |
| Refresh | yes: one request, no failed download, 34.1 s; the directory saved afterwards has valid-after 11:00 UTC |
| Panic, unexplained restart, failed allocation | none |

- **READY waits for the refresh.** The stored consensus had expired, and the transport reports ready
  only once the time estimate lies inside a verified consensus window: it waited 34.6 s for the new one
  after Arti had bootstrapped (7.3 s). So for this kind of start the replace is part of the start, and
  its peak is the start's peak. Circuits existed from 14.7 s. In #110 the same build reached ready in
  about 26 s from a consensus that was still valid.
- **Against 17.3 MB (16,894 KiB = 17.30 MB):** the peak is 2.98 MB below it. The ceiling was **not
  enforced** in this run, so this is not a tested BLOCKED / not BLOCKED result under it.
- **Against #109** (16.35 MB, day-old store, before #110's changes): 2.03 MB lower. The stored
  directories differ in age (a day against under 4 hours), so more had changed there; one run each.
- **Against the twin** of #110: it estimated about 13.8 MB for the board, from 16.21 MB at a ratio of
  0.85. Measured: 14.32 MB. The 13.5 MB target of #110 is **not met**. The peak is at the stage the
  twin named (the deflate of the new consensus).
- **The free-block figure is not comparable with #110's ceiling runs:** without `torfit` no PSRAM was
  reserved, so the board had its whole free PSRAM (23.7 MB at the first sample). It is a sample, not
  the value at the instant of the peak.

## The path taken, and why there was no ceiling

On r110a the ceiling exists only as the console line `torfit`, which the running app accepts and which
restarts it once; a hard reset cannot carry it. The addendum allowed sending it if the first boot had
not yet asked for directory documents. When the console was up, the capture showed no loaded
directory, no set clock and no bootstrap row, so it could not have asked, and `torfit warm 16894 6144`
was sent (11:44:13 UTC).

**The board did not take it.** It logged an unknown console line of 23 bytes; the command has 22. A
stray byte already in the board's line buffer is the likely cause (not verified). The runner
[`warm111.py`](../../experiments/arti-p4-desk/warm111.py) did not first send an empty line, as
`attach110.py` does: **an error in my runner.** It does not send the command again, so the first boot
was measured as it was, which is the path the addendum gives for a start without the ceiling. No
second boot and no retry. The committed runner now sends the empty line first; that change has not
been run on the board.

## Boots and time

| Ledger | Run | Kind |
| --- | --- | --- |
| 93 | t111w, one hard reset after the hold | warm |

**1 of 2 warm boots, no cold start.** Opening the port did not reset the board. The runner had booked a
second entry for the `torfit` restart; no restart happened, and I removed it from the private ledger.
Had it restarted, it would have come less than the runner's usual 60 s after the first boot. The
bootloader hold is not a boot. The board is left running r110a.
