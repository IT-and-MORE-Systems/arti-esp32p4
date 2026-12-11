# Engineering Communication #102: Merge PR #20, then the Tor side's memory and flash budget for SimpleGo Phone

Archived as received. Results: [#102 results](102-tor-budget-results.md); the one-page table: [102-phone-budget.md](102-phone-budget.md).

Sascha approved on 2026-12-11 22:23: merge PR #20, and a bootstrap budget of 4 (ledger continues past 48; raise the runner limit).

Step 0: merge
Mark PR #20 ready and merge it into main with a merge commit. Report the merge commit and its parents.

Goal
Tor (Arti) and the messenger core must later run together with the full Phone UI on one ESP32-P4 (32 MB PSRAM, 16 MB flash on the Phone board, ESP32-P4 v3.2). Build the Tor side's budget sheet so the Phone chat and this chat can make a joint plan. Measure, do not guess.

1. On COM8 with the current main and core 2b814e1, measure over one warm start, one cold start and a 30-minute run with one directory update and a link loss: per phase and at the peak, PSRAM used by Tor (heap), by the core, and by everything else; largest free PSRAM block; internal RAM used and lowest free; stack high-water marks of every Tor and core task; the 10 largest allocations of the Tor side at the peak.
2. Static budget: flash size of the Tor code and data (app image share of Arti, rustls/ring, hardware crypto, status), the directory slots (size each, how many), Guard state, and what the code costs in PSRAM when run with SPIRAM_XIP_FROM_PSRAM as the Phone does.
3. Options to shrink, each with its saving and its cost, measured where possible and never at the price of a check: for example a smaller memquota, fewer preloaded structures after ready, freeing the preload buffers, one directory slot plus a recovery path, compressed slots, moving the directory slots to the SD card (the Phone has one). Mark each option measured or estimated.
4. A one-page budget table for the Phone chat: Tor and core at rest, at a directory update, at a cold start; flash; internal RAM; and the shrink options.

Report #102 (two pages at most) plus the one-page table as a separate file docs/engineering/102-phone-budget.md. FAIL and INCONCLUSIVE kept as they are. Budget: 4 bootstraps. Normal flash through the runner only, no erase-flash.

Privacy as before; privacy check before every push. Git: new branch feat/phone-budget from the new main, Conventional Commits split by module, push allowed, draft PR. main is touched only by the merge in step 0.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Core read only. Frozen transport API v1 unchanged. Write in English.
