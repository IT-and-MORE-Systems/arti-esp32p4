# #127 - Code only: save fault "microdescriptor changed on the card", hard card-file limit, no save beside a refresh

Time limit: 1 hour 45 minutes wall clock. When reached, stop, commit what you have and report.
This session writes code and runs host tests only. No board, no COM8, no COM14. A separate Sonnet session runs the board series afterwards.

Branch feat/card-faults from feat/md-inflight (head 4336e13e); draft PR with base feat/md-inflight. No merge.

## Context (#126 on the desk board, image r125a; report docs/engineering/126-board-r125a-results.md)

- Fault 1: after case E (cold start under load) every save, 20 of 20, ended in "microdescriptor changed on the card", also after the refresh. The check refusing it is right; the store never recovers, so the device keeps no stored directory and every boot becomes a cold start. Cases A and B saved fine.
- Fault 2: in the refresh under load Tor held 3 card files, and two 30 s permit waits ran out and went ahead while a save overlapped the diff apply.
- Refresh under load: 9.83 MB total, with a save retry running alongside.
- Cold start under load: READY 500.3 s (B) and 363.9 s (E); #124: 426 s, #123 r123b: 304.9 s. B's save 8.04 MB (43 KB over).
- Warm start not measured (no stored directory).

## Steps

1. Fault 1: reproduce on the host first (cold start under load pattern: several responses spooled, decode, append to the md file, save, refresh, a file reformat between sessions), then find the cause and fix it. Add a stress test that fails on r125a's code and passes on the fix.
2. Recovery: a microdescriptor text that fails its digest on read is dropped from the store and counts as missing, so Arti fetches it again as stock would; it never blocks saves for the rest of the session. Never accept a text that does not match its digest.
3. Hard card-file limit: no wait ever goes ahead past the limit. A save never runs beside a refresh or a diff apply; a due save waits until the refresh is done (and the other way round, a refresh waits for a running save). Test with the strict two-file mode under concurrent load.
4. Cold start under load: from the r125a captures (B, E) and #124's, attribute where READY time goes (permit waits, the one-at-a-time decode, gate sleeps, network). Fix what is our own queueing; report the rest.
5. Answer for the Phone (read only, no change): does Tor's cancel or stop path (simplego_tor_cancel, simplego_tor_stop or the archive's equivalent) do any flash or NVS operation on the calling thread, or is all NVS and tor_dir work on sgtorflash? Cite the code.
6. Host tests: side-by-side suite against stock (0 differences), the mutation and cut cases of #121 to #125, the new tests, regression suite #103 to #125, tor-dirmgr, tor-consdiff, tor-dirclient.
7. Build the desk lab image r127a with the same settings as r125a and stop. Do not flash it. Do not build an archive.

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the repo, logs, reports or prompts.
- Lab features never in the archive's default path.
- experiments/arti-p4-warm/upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch stays at that path on main (linked from Arti issue #2953); never move, rename or delete it.
- Privacy check on the diff before every push.

## Report back, short

Cause and fix of fault 1, the recovery, the card-file and save/refresh rules, the cold start time attribution, the Phone answer with code references, host test results, r127a image path and settings, time used, PR link.
