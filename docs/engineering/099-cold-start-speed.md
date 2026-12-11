# Engineering Communication #099: Merge PR #17, then cut the cold start

Archived as received. Results: [#099 results](099-cold-start-speed-results.md).

Sascha approved on 2026-12-11 14:59: merge PR #17, and a bootstrap budget of 6 for this task (ledger continues past 31; raise the runner limit accordingly).

Step 0: merge
Mark PR #17 ready and merge it into main with a merge commit. Report the merge commit and its parents.

Context
#096 cold start (directory downloaded fresh): Tor ready at 70.4 s, relay online at 130.5 s. Since then #097 and #098 added hardware SHA/RSA, preloading and parallel hashing. Goal: the cold start's Tor-ready time as low as possible without removing or weakening any check and without changing what the device looks like on the network.

1. Measure a cold start on the current main (torcolddir) and profile it like #097: time for the consensus download, its decompression, parse and checks, certificates, the microdescriptor downloads (how many requests, to how many caches, in parallel or not, bytes, time), their parse, digests and insertion, and idle gaps. One table with seconds per part.
2. Overlap work with the download: parse and hash while bytes arrive, use the second core, start the next requests while the previous ones are being checked. Every signature and digest check stays.
3. Network side: check the lwIP TCP window and buffers for the directory downloads (memory allowed within the measured PSRAM headroom) and the number of parallel microdescriptor requests. The directory requests and their headers must stay byte-identical to stock Arti 2.9.0 (no new fingerprint): if more parallelism would change what a cache sees in a way stock Arti never does, describe it and do not build it.
4. Measure two cold starts and one warm start (to show nothing regressed) against #096 and #098. Budget: 6 bootstraps. Normal flash through the runner only, no erase-flash; cold starts only through torcolddir, tor_state and tor_dir stay.

Report #099 (two pages at most): the profile table, each change with its saving, the new timing table (cold and warm), what was not built and why, FAIL and INCONCLUSIVE kept as they are.

Privacy as before; privacy check before every push. Git: new branch feat/cold-start-speed from the new main, Conventional Commits split by module, push allowed, draft PR. main is touched only by the merge in step 0.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Core b329744 read only. Frozen transport API v1 unchanged. Write in English.
