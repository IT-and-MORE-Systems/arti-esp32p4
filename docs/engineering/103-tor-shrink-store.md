# Engineering Communication #103: Merge PR #21, then shrink Tor's memory and move the directory slots to a pluggable store (SD card)

Archived as received. Results: [#103 results](103-tor-shrink-store-results.md).

Sascha approved on 2026-12-11 23:38: merge PR #21, and a bootstrap budget of 6 (ledger continues past 52; raise the runner limit).

Step 0: merge
Mark PR #21 ready and merge it into main with a merge commit. Report the merge commit and its parents.

Context (joint plan with the Phone chat, numbers from #102 and Phone 19c)
On the Phone, Tor will start behind a locked full-screen start screen: the UI is built only after Tor is ready, and the Phone lends Tor its idle 9 MB block during the start. The current Phone board has 16 MB flash, fully allocated; the directory slots go to the SD card there. A board with 32 MB flash comes later. Goal of this task: make Tor smaller and its storage pluggable, without dropping or weakening any check.

1. Warm start peak: keep one consensus text copy instead of two (about -3.5 MB at the peak, from #102). Same checks, same order.
2. After ready: free the preload tables and every start-only buffer (up to about -2.3 MB). Expose one call `sgtor_release_start_memory()` (or do it automatically at ready) and report what it frees.
3. A memory ceiling for the start: a setting that bounds Tor's heap during the start (fail with a clear BLOCKED reason instead of an allocation abort if it cannot fit), so the Phone can plan with a hard number. Measure the lowest ceiling at which a warm and a cold start still succeed.
4. Pluggable directory store: an interface behind which the directory slots can live in a flash partition (as today) or in files on an SD card (FAT, a fixed folder, two slots, same power-loss safety as today: a torn write leaves the other slot valid). Compress the microdescriptor part block by block so random access stays possible (deflate measured at 4.26 to 0.77 MB in #102). Guard state never goes to the removable card: it stays in flash or NVS. If the card is missing or unreadable, Tor does a cold start from the network and keeps the directory in memory only; report the cost.
5. Test the SD backend: check whether the desk board has a usable microSD slot. If yes, run it there; if not, test the backend on the host with a FAT image and simulated torn writes, and say plainly that the board run is open.
6. Measure: two warm starts and one cold start with the flash backend (compressed), against #102 (Tor heap peak, rest, lowest free PSRAM, flash use per slot, timing); plus the ceiling from step 3. Budget: 6 bootstraps. Cold starts only through torcolddir. Normal flash through the runner only, no erase-flash.

Report #103 (two pages at most), and update docs/engineering/102-phone-budget.md with the new numbers (extend, do not shorten). FAIL and INCONCLUSIVE kept as they are.

Privacy as before; privacy check before every push. Git: new branch feat/tor-shrink-store from the new main, Conventional Commits split by module, push allowed, draft PR. main is touched only by the merge in step 0.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Core read only. Frozen transport API v1 unchanged. Write in English.
