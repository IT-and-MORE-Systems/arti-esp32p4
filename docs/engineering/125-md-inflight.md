# #125 - Code only: microdescriptor responses through the card, netdir completeness, card file handles

Time limit: 1 hour 30 minutes wall clock. When reached, stop, commit what you have and report.
This session writes code and runs host tests only. No board, no COM8, no COM14. A separate Sonnet session runs the board series afterwards.

Branch feat/md-inflight from feat/save-under-8 (head 72fbde02); draft PR with base feat/save-under-8. No merge.

## Context (#124, archive 0.124.1, draft PR #39)

- Under 8 MB now: cold without load 7.17 MB and its save 7.37 MB, warm 6.92 MB.
- Over: cold under load with a fast network 8.12 MB and its save 8.10 MB, because seven ~240 KB microdescriptor responses were held in RAM at once.
- After cold C the directory in use missed 1,093 microdescriptors the store already had; the save wait ended at its 300 s limit.
- The desk card mount allows 4 open files; cold B's unsaved files stayed open and the next refresh failed with "could not create the refresh file".
- The private push in #124 went out before the privacy check. Run the check before every push, no exception.

## Steps

1. Microdescriptor responses: keep at most one response body in RAM at a time beyond what is being parsed. Prefer writing each response body to the card as it arrives (as the consensus in #122) over lowering the number of parallel requests. If you change the parallelism, report it against stock. Request headers stay byte-identical; every check exactly as stock.
2. Netdir completeness: find why the directory in use lacked 1,093 microdescriptors the store held, and fix it so the save after a cold start waits for completion, not for the 300 s limit.
3. Card file handles: Tor never holds more than 2 card files open at once in any phase; files of an unsaved start are closed (and removed if unusable) before a refresh. A refresh after an unsaved cold start must work. Document the most open files Tor needs in docs/integration-phone.md.
4. Host tests: side-by-side suite against stock (0 differences), the mutation and cut cases of #121 to #124, a test for step 2, a test that opens a refresh right after an unsaved cold start, regression suite #103 to #124, tor-dirmgr and tor-consdiff.
5. Build the desk lab image r125a with the same settings as r124b and stop. Do not flash it. Do not build an archive.

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the repo, logs, reports or prompts.
- Lab features never in the archive's default path.
- Privacy check on the diff before every push.

## Report back

Design of each step, host test results, the r125a image path and build settings, time used, PR link. Keep it short.
