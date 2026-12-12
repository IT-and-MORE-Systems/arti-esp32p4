# Engineering Communication #104: Check and format the microSD card in the desk board

Archived as received. Results: [#104 results](104-sd-card-results.md).

Sascha inserted a microSD card into the desk board (COM8) on 2026-12-12 and asked to format it. He does not know whether the card works. Its contents may be erased.

1. Add two lab console commands to the current desk image (main plus your #103 branch): `sdinfo` (mount at the fixed slot from #103, print card type, capacity, bus width and frequency, file system, free space; on failure print the exact error) and `sdformat` (format the card as FAT32 with a sensible allocation unit, then mount and print the same as `sdinfo`). Nothing runs on its own at boot except the existing mount attempt.
2. Install the image (counts as 1 bootstrap) and run `sdinfo`. If the mount fails with a timeout as in #103, check the slot's pins, power (on-chip LDO channel) and pull-ups against the Waveshare ESP32-P4-WIFI6-POE-ETH schematic or documentation before blaming the card; try 1-bit mode and a lower clock once. Report what you tried.
3. If the card is detected: run `sdformat`, then a short speed test (write and read 4 MB in 32 KB blocks, a test file you delete afterwards).
4. If the card works: one warm start with the directory store on the SD card (the #103 SD backend), to close the open board run of #103; check that a slot is written and read back. Budget: at most 2 bootstraps in total for this task (ledger continues past 58).

Short report #104 (one page): card detected yes or no, details, what was tried, speed, the SD store run, FAIL and INCONCLUSIVE kept as they are.

Privacy as before. Git: commits on the #103 branch feat/tor-shrink-store, Conventional Commits, push allowed, PR #22 stays a draft. main is not touched.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Normal flash through the runner only, no erase-flash. Write in English.
