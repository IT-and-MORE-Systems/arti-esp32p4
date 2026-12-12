# Engineering Communication #105: Merge PR #22, then the Tor integration package for SimpleGo Phone

Archived as received. Results: [#105 results](105-phone-package-results.md).

Sascha approved on 2026-12-12 11:49: merge PR #22, and a bootstrap budget of 4 (ledger continues past 60).

Step 0: merge
Mark PR #22 ready and merge it into main with a merge commit. Report the merge commit and its parents.

Read first: claude/phone-tor-comm-017-result.md (copy in the briefings folder as phone-tor-comm-017-result.md). The Phone chat has built: the sequence (unlock, lend the 9 MB block, locked start screen on simplego_tor_status.h, READY, sgtor_release_start_memory() returns the block, UI built), the lend API in components/sg_mem/include/sg_mem.h (sg_mem_lend, sg_mem_lend_return, reclaim callback with a 3 s deadline), and a development partition table (one 10.25 MB app slot, a 256 KB `tor_state` partition, subtype 0x43, for the guard state; directory on /sdcard). Measured on the Phone during the start: about 8.65 MB PSRAM free plus the 9.44 MB lent block, without Tor's 4.3 MB code yet.

1. Package: make components/simplego_tor usable from the SimpleGo repository with one documented way to link it (for example a prebuilt Rust static library pinned by version and SHA-256, plus the source build for us). The Phone build must not need the Rust toolchain unless it chooses to. Production defaults only: no lab commands, no lab hold (the #104 15-minute SD hold and similar stay lab-only, compiled out).
2. Board profile for the Phone: Wi-Fi over the ESP32-C6 (esp_hosted, as on the desk board before Ethernet), Kconfig for the Phone (ESP32-P4 v3.2, XIP from PSRAM, the same TCP settings), guard state in the `tor_state` partition (NVS on that partition), directory store on /sdcard with the v4 format; missing or unreadable card: cold start from the network, never a hold.
3. Lent block: use the block lent through sg_mem_lend only for allocations that are freed before READY (for example the raw consensus text, compressed slot read buffers, xz and parse scratch). Everything that lives after READY goes to the normal heap. On the reclaim callback: stop using the block, cancel the start cleanly, free everything in the block, call sg_mem_lend_return() within 3 s, and restart the start when the Phone lends the block again. Prove with a test that nothing is left in the block at READY and after a reclaim. Measure the normal-heap peak with the block in use (warm and cold).
4. Status interface: add an estimated time to READY to the PUBLIC class (seconds or unknown), derived from measured phase durations, not invented. Keep v1 working (the Phone has a verbatim copy of v1 at 4c8c3c3): add a v2 with a version field, and extend the NEVER test.
5. A short integration guide docs/integration-phone.md: what to link, Kconfig, partitions, the start sequence and its calls, the lend contract, memory numbers (warm and cold, with and without the block), failure modes (no card, ceiling reached, reclaim during start, BLOCKED reasons).
6. Measure on COM8 what can be measured there: a warm and a cold start with the lend path simulated (a 9 MB block reserved and lent as the Phone does, one reclaim in the middle of a start), with the SD store. Budget: 4 bootstraps. Cold starts only through torcolddir.

Report #105 (two pages at most) and the guide. FAIL and INCONCLUSIVE kept as they are.

Privacy as before; privacy check before every push. Git: new branch feat/phone-package from the new main, Conventional Commits split by module, push allowed, draft PR. main is touched only by the merge in step 0. Do not touch the SimpleGo repository; the Phone chat links the package.

Standing rules: COM8 only, COM14 never. No eFuse, Secure Boot or flash encryption changes. Core read only. Frozen transport API v1 unchanged. Write in English.

## Addition (received 2026-12-12, archived as received)

Addition to the running task, from the Phone chat's questions (claude/phone-tor-comm-019.md, copy in the briefings folder):

a) Vanguards: add a field to the UNLOCKED class of status v2: vanguards mode (0 off, 1 lite, 2 full), filled from Arti's actual configuration.
b) Guards: keep guards_usable and add the total of primary guards as a second field, read from Arti's configuration, so the page can show "2 of 3" honestly.
c) New circuits: add sgtor_new_circuits(), callable from any task. It retires all existing circuits and makes later streams use fresh circuits; the guards stay the same (as in Tor Browser's "New identity"). While it runs the PUBLIC phase shows RECONNECTING, never the start phases, so the Phone's locked start screen does not come back. Messages wait in the core's outbox until the relay is reconnected (core unchanged). This user action does not count in the reconnects counter.
d) Extend the NEVER test and the integration guide for a) to c). Test c) once on COM8 within the existing budget if possible; otherwise host test and say the board run is open.
