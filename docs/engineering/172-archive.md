# #172: four changes, the series on r172e, archive 0.172.0

2026-12-24, 14:14 to 20:45 (the limit moved from 20:14 to 22:45). Branch `feat/phone-30-stops` (draft PR #46) from 43bf6f4. Desk board COM8 only, checked by its identity before every flash. No merge.

**Archive 0.172.0 is built and pinned.** All conditions hold on r172e, by the wording corrected during the run (section 3). One stop of 53 took longer than 2 s (2.73 s, under load).

## 1. The four changes

Every test below was also run **without** its fix (a second tree with the fix taken out) and failed there.

| Change | Test | Without the fix |
| --- | --- | --- |
| 1. The clock floor follows the complete slot | `floor_172` (2) | "a slot alone raises nothing" |
| 1. A stored directory below the floor is replaced at once | `a_stored_directory_below_the_floor_is_replaced_at_once_172` | the old one counts as usable |
| 2. One Guard state write per stop | `stop_172` (2) | "the early write is back" |
| 3. No refresh beside a save | `phase_172` (5), `an_urgent_refresh_172` | "a save and a refresh at work together", "a new save began before the refresh that waits", an urgent one does not go first |
| 4. Exits | `exits_172` (6) | "a new try after the stop"; the open after a few failures refused; the switch without effect |
| found here: an expired directory ends the vanguard task | `an_expired_directory_does_not_end_the_task_172` | "the task had ended: no onion open works any more" |
| found here: large blocks at a refresh | `lab137_chunked_ring_as_contiguous` (now with a limit of 10 KB), `the_ring_takes_the_last_ones_values_172`, `pick_by_index_same_as_stock_158` | the ring's pieces were 36,864 B |

### 1.1 The clock floor and BLOCKED

- **Order now:** slot, then its compact file (synced and read back), then the floor. The floor is raised only if the loader's own rule says that this slot loads. After a power cut at any point the floor is
  never above what the next start can load. The other places: the catch-up after a start raises after its compact file too; the wait for the consensus raises only in RAM.
- **A start begins at the stored floor.** What only RAM knew of a session that was stopped does not refuse the stored directory now, just as it does not after a power cut.
- **A device already in the bad state gets out by itself:** a stored directory older than the floor counts as expired. No circuit is built with it (also no test circuit), a newer one is asked for at once, and it may be the base of a diff.
  The clock check and the request are unchanged.

### 1.2 One Guard state write

The write at the moment of the stop is gone. The one at the session's end stays and is always asked for; it writes 0 bytes only if nothing changed since the last one. A Guard is still in flash before it is used.
**Tests changed:** `stop_169` (`the_state_is_written_first_...`) and `stop_171` (`the_last_write_takes_in...`) no longer expect the early write. Nothing else in them changed.

### 1.3 Save and refresh take turns

- A save never waits: it asks whether it may begin, and if not it comes back later. Only a refresh waits, and it holds nothing while it does. So the two cannot wait for each other. `they_never_wait_for_each_other` tries this with threads.
- The refresh waits at most 300 s. The wait ends at a stop.
- If the directory is unusable, below the floor, or has less than 600 s left, the refresh goes first: a running save's slot part ends as at a stop. Its compact part (about 5 s) is finished.

### 1.4 Exits

- Gone from the product and the lab: `EXIT_BUDGET`, `EXIT_WINDOW`, `EXIT_STALL`. `build-archive.ps1` does not set `SGTOR_EXIT_OFF` any more and clears it if it is set outside.
- Up to three tries in one open, each on a new circuit, within the caller's timeout. Between two tries it looks at the stop and at the switch. A timeout reported by the exit was not tried again before; it is now.
- `simplego_tor_set_exits(bool on)`, before a start and at run time.
- **Result codes.** By `sg_transport.h`, `SG_STREAM_TIMEOUT` is only the caller's own deadline. So a timeout *at the exit* returns `SG_STREAM_ERR_IO`. This is in `docs/integration-phone.md`, section 35.
- Unchanged and tested: `.onion` goes only to the onion client, everything else to an exit as text, nothing is resolved on the device, no direct connection, isolation per group, Arti's refusal of local addresses.

### 1.5 Three more faults, found by the first images

- **r172a: every onion open failed after a restart** (`attempted to use unbootstrapped client`, 32 times in run O172). Arti's vanguard task ends for good when it meets an expired directory. That is stock code; the new rule of 1.1 made it happen.
  The task now waits for the next directory. The start also begins at the stored floor (1.1).
- **r172b: 8 blocks refused** (run M172, full refreshes, the first with three exit streams and one onion stream open). The region's peak was 7,582,748 B and no free block was large enough. Seven were pieces of the onion directory ring (36,864 and 35,208 B), one the list of
  weights of a relay choice (28,488 B). The ring now has pieces of 9 KB and needs no hash map of about 139 KB while it is built. The relay choice needs one bit a relay instead of 4 and 8 B in one block. Both give the same result as before: the relay choice is
  compared with stock's, draw by draw, with the same random numbers.
- **r172d: 1 block refused** (run M172d, right after nine more exit and onion opens): the read-back of a Guard state write, 57,128 B, at a peak of 7,853,916 B. The text the state was made from, a block of 64 KB, was still held although nothing needed it.
  It is given back first now. What is written, read back and compared is the same.

## 2. The series: one image, r172e

App SHA-256 `cd7014b07d261de164c445cbfb11fd79cc6777b5a13914514439e0c64b0d1c52`, 7,207,584 B, sampler off. Runs O172e, M172e, N172e, U172e, W172e, B172e, R172e, C172f, X172e, Y172f (C172e is invalid and Y172e empty, section 6).
Time from the stop call to `simplego_tor_stopped`.

| Case | Stops | Within 2 s | Slowest |
| --- | --- | --- | --- |
| **Without load** | | | |
| stop, wipe, start cycles (N172e) | 5 | 5 | 0.81 s |
| random moments (U172e) | 8 | 8 | 0.95 s |
| save of a newer directory, compact part (B172e) | 4 | 4 | 1.15 s |
| save of a newer directory, slot part (B172e) | 2 | 2 | 1.15 s |
| dir_stored, load not on yet (W172e) | 1 | 1 | 0.37 s |
| save of a newer directory, compact part, 0.161.0's floor order (Y172f) | 1 | 1 | 1.15 s |
| **Under the #115 load** | | | |
| first_circuit (W172e) | 4 | 3 | **2.73 s** |
| relay_connect (W172e) | 4 | 4 | 1.97 s |
| READY (W172e) | 2 | 2 | 1.21 s |
| while an exit open waits (W172e) | 2 | 2 | 1.26 s |
| dir_consensus, cold (C172f) | 1 | 1 | 0.71 s |
| dir_certs, cold (C172f) | 2 | 2 | 0.58 s |
| dir_microdescs, cold (C172f) | 2 | 2 | 1.07 s |
| first save after a cold start (C172f) | 1 | 1 | 1.40 s |
| random moments, 7 of the 10 drawn (R172e) | 7 | 7 | 1.22 s |
| the stop left over from B172e, in a save's compact part (R172e) | 1 | 1 | 1.74 s |
| dir_stored (X172e) | 1 | 1 | 0.54 s |
| random moments, the other 3 drawn (X172e) | 3 | 3 | 1.25 s |
| READY, to begin a run (X172e) | 2 | 2 | 1.21 s |
| **All without load** | **21** | **21 (100 %)** | **1.15 s** |
| **All under the load** | **32** | **31 (97 %)** | **2.73 s** |

- After **every** stop: the state write at the session's end was ok (one stop fell before the state session was opened, so there was none to make; section 6), never more than one write per stop, the wipe left nothing (`not_wiped` 0), and the Guards after the restart were the same (loaded, primary, in use).
- `torupdatefull` asked while a save ran, twice (M172e): both times the refresh waited for the save. One `torupdatefull` with its own save, and one start right after a stop with the network cut (N172e).
- The late one (2.73 s): the stop came as first_circuit ended and the core opened its first onion stream.

### BLOCKED cases

Run B172e, 6 stops in saves of a newer directory (stored: 15:00 UTC; saved: 16:00 or 17:00 UTC). Every next start loaded the last complete directory, the floor stayed at 15:00 UTC, no BLOCKED.
**The six stops made are the six planned ones:** compact part 2, 25, 80 and 10 ms in, slot part 700 and 60 ms in. After the first save that waited 900 s the plan ran one stop ahead of the board, so four rows carry the label of the next stop. The part is taken from the save's own rows (slot done or not).
Two saves waited 900 s behind a refresh that found nothing newer at the caches (see the known points).
**The state of 0.161.0 was not built in B172e:** the save began only after the lab switch was off again, and its stop became the first one of R172e. It was built in Y172f: with the lab switch `torfloor161` a stop in the compact part left the clock floor one hour above the directory that loads. The next start said `consensus_older_than_floor`, asked for a newer directory at once and was **READY 60.6 s after the start, by itself, without BLOCKED**. The save after it was completed.
(On r172b, two such starts took 61 and 62 s.) The real floor was never lowered.

### Exits

25 opens in all, counted over every image of this assignment (exits and onion opens). Leak counters (direct TCP, DNS, UDP): 0 in every run.

| Test | Image | Result |
| --- | --- | --- |
| a public SimpleX relay by its DNS name, port 5223 | r172e, r172d, r172b | open, 0.19 s |
| the same on port 443 | r172e, r172d | open, 2.73 s and 0.23 s |
| three at once, three isolations | r172e | three circuits (0.0, 0.5, 2.6); r172d also three |
| a name that does not exist | r172e, r172d | `ERR_RESOLVE` after 3 tries (3.9 s) |
| a port exits do not serve | r172d | `ERR_IO` after 30.9 s (timeouts at the exit), not `ERR_REFUSED` |
| exits off, then an exit open | r172e, r172d | `ERR_UNREACHABLE` at once; status `SG_TOR_EXIT_OFF_ASKED` |
| exits off: streams already open | r172d | not cut |
| exits off: an onion open | r172d | open |
| exits on again | r172d | open; on r172e the switch and its status |
| a stop while an exit open waits, under load | r172e | 2 of 2: the open ends with `CANCELLED` after 0.37 s |

r172d and r172e differ in one line (the text buffer of a state write is given back earlier); no exit code changed.

### Memory and leaks

- **Three exit streams and one onion stream open during a full refresh with its save (M172e):** 4 streams live, one of them onion, from before the refresh until after the save. The onion stream is the core's own. Peak **7,292,824 B** of 8,000,000, nothing refused, nothing escaped, the save done.
- That is the highest peak of the whole series. Refused 0 and escaped 0 in every run.
- **Internal RAM** at the start of a session: 252,328 B, five cycles in a row the same. Under the test load 232.9 to 233.1 KB over 27 restarts (W172e to R172e): flat.
- C172f shows 10 watchdog hints (CPU 0 had no idle time under the test load in a cold start). No reset. Earlier cold series had more.

## 3. The archive's conditions, one by one

By the conditions as corrected at 18:20 (what "no BLOCKED" means; `ERR_REFUSED` by host test).

| Condition | Result |
| --- | --- |
| last state write ok, Guards the same, wipe intact | **holds**, after every stop |
| no BLOCKED (memory, stored directory, or one that does not end by itself) | **holds**; one BLOCKED for the clock after the plan cut the network, READY 171 s after the start |
| no panic | **holds** |
| refused 0, escaped 0 | **holds** |
| region peak below 8,000,000 B | **holds**, 7,292,824 B |
| internal RAM flat over the cycles | **holds** |
| leak counters 0 | **holds** |
| every save not stopped on purpose done | **holds**; two of them began only after 900 s |
| without load every stop within 2 s | **holds**, 21 of 21, slowest 1.15 s |
| under load at least 90 % within 2 s, none later than 3 s | **holds**, 31 of 32 (97 %), slowest 2.73 s |
| exits: a public relay by name, three circuits for three isolations, result codes | **holds** (`ERR_REFUSED` by host test only) |
| host suites | **hold** (one test switched off since #137, section 4) |

## 4. Host suites on the final code

All pass on the sources of r172e: p4-tor 47 test binaries and the lib tests, tor-persist 32, tor-guardmgr 53 and 61, tor-netdir 51, p4-network 3 and 4, tor-circmgr 75, tor-dirmgr 70, tor-dirclient 33 (`--test-threads=1`), and the tests that have to run alone. C region suite: pass (C code not changed since).
The 48th p4-tor binary, `leak_137`, ran no test: its only one is switched off since #137 as a known failure (+16 B per stop/start cycle on the host, owner not found). Nothing about it changed in #172.

## 5. Archive

`libsimplego_tor-0.172.0-esp32p4-idf6.1.1.a`, **65,772,228 B**, SHA-256 `5037790243106259f3c9ce5f547a79f3a0040687b68994efc99ce87c606fccde`, pinned in `components/simplego_tor/prebuilt/archive.cmake`.
Built from the sources of r172e (lab e2908020, component 2d46c83) with `build-archive.ps1 -Version 0.172.0`. A check build of the same sources in the afternoon (0.172.0-check2, not pinned) gave the same hash.

**Phone link check: PASS** (build only). No undefined and no duplicate symbol. `simplego_tor_need`, `simplego_tor_stopped`, `simplego_tor_region_wipe`, `simplego_tor_set_exits` and the three `__wrap_pthread_*` are in the linked image.

| Searched for (strings and symbols of the archive) | Found |
| --- | --- |
| **Out:** rows `dir_body`, `save_gaps`, `steps`, `raised_prio`, `ran_at_stop`, `start_stages`, `dir_save_asked`, `dir_update_asked`, `stoptrace`, `guards_same`, `lab_same`, `threads_reaped`, `threads_left`, SG141, SG145, SG150, SG169, SG170, SG172 | 0 each |
| **Out:** commands, triggers and flags `torstop*`, `torsavenow`, `zstdtest`, `zstd_selftest`, `torfloor`, `floor_161`, `threads_reap_off`, `xlist`, `sgtor_lab_*`, `LAB_SAVE_NOW`, `LAB_THREADS_170` | 0 each |
| **Out:** meters and the sampler `cpusample`, `sampler`, `idlegap`, `LAB_WRITES`, `since_stop` | 0 each |
| **Out:** exit budget `EXIT_BUDGET`, `EXIT_WINDOW`, `EXIT_STALL`, `exit_budget` | 0 each |
| **In, #167 to #171:** `ManagerDropped`, `until_stopped`, `client_let_go`, `take_back`, `last_write`, `look_same`, `sgtor_threads_reap` | yes |
| **In, #172:** `raise_floor_for_slot`, `newest_slot_loads`, `begin_device_floor` (floor order), `Refreshing`, `refresh_wait`, `give_way` (turns), `sgtor_set_exits`, `choose_row_weighted` (small blocks) | yes |

The product rows `exit_path` (counts only) and `arti_error` stay; they carry no name, address or port.

## 6. Failures and limits

- **The planned wait that timed out after 600 s (W172e):** the stop in `dir_stored` came before the plan began to wait for it, so the plan waited for a second one that was never asked for. The stop itself was done (370 ms).
- **The same stop does not count as one under load:** the load was not on yet (an argument of #170's plan was missing in this one). It was run once more as X172e: 0.54 s, with the load on.
- **A stop before the state session is opened (U172e, 757 ms after a start):** nothing could have changed the Guard state yet, so there is nothing to write; flash still holds the last complete write of the session before, and the next start found the same Guards.
- **One BLOCKED in N172e, reason clock.** The plan cut the network for 40 s and started Tor in that gap. Two of the three relays the clock check needs answered; it refused, tried again after 60 s and accepted. READY 171 s after the start. By the corrected conditions this does not hold the archive back.
- **No save within 400 s in N172e:** the refresh fetched the directory that was already stored (no newer one existed yet), so none was due.
- **The refused port gave `ERR_IO`, not `ERR_REFUSED`** (r172d, 30.9 s, timeouts at the exit). `ERR_REFUSED` is shown by the host tests only.
- Exit opens: 25 of 25 used, 19 of them before r172e (the images r172b and r172d, onion opens counted too).
- **C172e is invalid (a fault of the test, not of the image).** The stop left over from B172e filled the lab console's queue of one. In R172e it hung for 20 minutes with Tor off and swallowed the first three of the ten drawn moments; in C172e it held back the cancel and the card's format, so that was no cold start.
  C172e was ended and run again after a reset as C172f. The three moments (169,847, 61,652 and 93,520 ms) were run in X172e, unchanged.
- **Y172e built no bad state** (the caches had no newer directory yet, so no save came). Ended and repeated as Y172f.
- **A save can wait up to 15 minutes behind a refresh** that finds nothing newer at the caches (B172e, twice). Within the design (limit 900 s), nothing was lost, but the new directory is stored late.
- The full exit list was run on r172d; r172e repeated the part that the budget of 25 opens still allowed.
- FAIL as measured and kept: r172a (every onion open failed after a restart), r172b (8 blocks refused), r172d (1 block refused). r172c was built and never run.

## 7. End state

- COM8: r113a, installed with `--hold` after the identity check. COM14 and every Phone checkout untouched.
- Final image: `D:/t172/r172e` (app, ELF, bootloader, partition table, sdkconfig).
- Lab patch: `experiments/arti-p4-desk/lab/lab172.patch` (from #171's lab state; checked that it applies). The component's own copies are left out of it.
- Backup in the private folder of this assignment: a verified bundle of the lab with all refs, and the archive with its checked SHA-256.
- Boots: 4 installs and 1 reset (warm), 7 cold starts. Stops and starts inside a boot do not count.
- No security check was changed. Request headers, the transport API and the circuit building poll are unchanged. The clock floor was never lowered.
