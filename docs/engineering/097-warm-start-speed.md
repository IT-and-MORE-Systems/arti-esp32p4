# Engineering Communication #097: Merge PR #15, then find and cut the 30 s of local directory work at a warm start

Archived as received. Results: [#097 results](097-warm-start-speed-results.md).

Sascha approved on 2026-12-11 12:03: merge PR #15. Then this.

Step 0: merge
Mark PR #15 ready and merge it into main with a merge commit. Report the merge commit and its parents.

Context
#096 measured a warm start: ready at 74 to 77 s. About 30 s of it (10.9 s to about 40 s) is local work on the stored directory (load, certificates, microdescriptors), no download. Sascha does not accept these times. Goal for the Tor side: a warm start's Tor-ready time as low as possible without removing or weakening any check Arti makes.

1. Profile the warm start on COM8: split the 30 s into parsing the consensus text, signature checks (which algorithms, how many), digest computation for microdescriptors, reading flash, memory copies, and anything else. Use timing probes, not guesses. One table with seconds per part.
2. Hardware acceleration: the ESP32-P4 has SHA, RSA (big number) and ECC accelerators. Find which of the measured costs can move to them (for example SHA-256 digests and RSA signature verification) and build it behind the existing crypto interfaces of the Arti dependencies (lab patch), with known-answer tests on the host and on the board proving identical results. ed25519 has no hardware support; report its share.
3. Other gains that keep every check: avoid double parsing or double copies, start independent work in parallel, check whether certificate and microdescriptor work can overlap. Anything that would skip or cache a verification instead of doing it is out of scope: describe it with its security trade-off, do not build it.
4. Earlier messenger start: check whether the core can start connecting to its relay as soon as the first circuit exists, instead of waiting for later status steps. Measure, do not change the core (it is read only); describe what the core or the app would change.
5. Measure the result with two warm starts against #096 (same table). Bootstrap budget: 8 of 30 left, use at most 4. Normal flash through the runner only, no erase-flash.

Report #097 (two pages at most): the profile table, each change with its saving in seconds, the new phase timing table, the trade-offs not built, FAIL and INCONCLUSIVE kept as they are.

Privacy as before; privacy check before every push. Git: new branch feat/warm-start-speed from the new main, Conventional Commits split by module, push allowed, draft PR. main is touched only by the merge in step 0.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Core b329744 read only. Frozen transport API v1 unchanged. Write in English.
