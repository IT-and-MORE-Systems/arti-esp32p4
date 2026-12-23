# #170: every stop on one image

2026-12-23. Branch `feat/phone-30-stops` (draft PR #46) from cc0abe1. Desk board COM8 only. No merge, no archive, nothing pinned.
Target (Sascha's rule): `simplego_tor_stopped` within 2 s of the stop in every phase, also under the #115 load.

**Result: 58 of 59 counted stops on one image were within 2 s. One was late: 2,140 ms, in `relay_connect` under the load.** So the target is not fully met. Its cause is known
(section 4) and open. #169's late cases are gone: `first_circuit` at most 901 ms (3,533 before), the compact part of a save at most 1,565 ms (2,148 before). `relay_connect` stays
the tightest phase, 1,455 to 2,140 ms under the load.

**The last write of the Guard state had a gap for stops during a start** (section 6). It was found during the series and is fixed in the branch, but **the fix is not in r170a and has
not been on the board.** So the branch's code is one small change ahead of the measured image.

## 1. Fixes, each with a test that fails without it

| Fix | Test | With | Without the fix |
| --- | --- | --- | --- |
| No circuit after a stop: looked at before a path is planned, before a planned circuit is begun and in both refill loops | `no_circuit_begins_after_a_stop_170` (tor-circmgr) | none planned, none begun, a request ends at once | FAIL: "a planned circuit was built", "circuits were planned", "a request waited" |
| No Guard after a stop: looked at before and after the Guard manager's lock | `no_guard_is_chosen_after_a_stop_170` (tor-guardmgr) | 0 chosen, 0 stores | FAIL: 5 whole states stored for 5 circuits of one poll |
| A Guard whose choice the stop overtook is refused (its change is kept) | same test | refused, change stored | part of the same test |
| Changes after the stop are written together, once, as the session's last act | `change_stop_change_end_is_all_in_flash` (p4-tor) | one write at the stop, one at the end, all in flash after a restart | FAIL: every change written alone |
| That last write comes after the runtime has ended, on every way out | `the_last_write_comes_after_the_runtime_has_ended` | pass | FAIL on #169's `board_smp.rs` |
| What was staged before a stop in the start is written too (**after r170a**, section 6) | `a_change_staged_before_a_stop_in_the_start_is_not_lost` (p4-tor) | in flash | FAIL: "a staged change was lost" |
| A stop ends the finishing of a directory (section 2) | `stop_ends_the_directory_170`, `sorted_last_wins` test extended (tor-netdir) | ends, never "complete", finished identically without a stop | FAIL: row indexes, path fractions and ring computed after the stop, a directory finished |

**The Guard state is never skipped.** At the stop everything known is written (#169's early write). What still changes while Tor's tasks end stays staged in RAM and is
written once after the runtime has ended, when no task can change it any more; a thread that outlives even that writes at once. A Guard whose
change is only staged is not used, so "stored before it is used" still holds.

**Without a stop nothing changes.** The looks only read one flag and stand before the first random draw of a plan. The tests above also run the same calls without a
stop, and the existing suites with fixed random numbers pass unchanged.

**#169's two missing proofs are closed.** Guard filter pass: `a_stop_ends_the_filter_pass_170` passes, and FAILS with the looks switched off ("the pass over all
relays went on after the stop"). Faster Guard state store: with the question of urgency asked again during a stop (one line changed in a separate copy),
`the_state_is_written_first_and_no_later_change_is_lost` and `change_stop_change_end_is_all_in_flash` both FAIL.

## 2. The sisters: every blocking wait and every long loop

Longest: measured on r170a with the new meter `torlongest` (longest run of each piece of work, each poll of Arti's tasks from 20 ms on). "Load" is the #115 load.

"Longest run" is without a stop, from W170, V170 and C170 (load on for most of it). "After a stop" is the longest it still ran once the stop was set, over the counted stops
(all 54 aimed and random ones). A dash: it never ran across a stop. The meter does not include waits that are only a sleep.

**Waits for the network, the card or another thread**

| Wait | Longest possible | At a stop |
| --- | --- | --- |
| TCP connect (one thread per connection) | 8 s | looks every 50 ms (#169) |
| Connection thread: read, write | one pass, then a 5 ms class sleep | looks at every pass |
| TLS handshake | no blocking wait: it is a task, polls up to 295 ms | dropped with the runtime at the end of a poll |
| Session's waits (relay answers, directory, clock) | their own time limits, up to minutes | woken by the stop (#167, #169); the test with the list of every wait passes |
| Save thread: pause between two attempts | 500 ms | woken (#169) |
| Session's join of the save thread, forced stop inside a save | the save's own work, over 100 s | the save looks at every step; it still ran at most 1,010 ms |
| A refresh waits for a running save (`gate::phase`, a plain wait) | as long as the save | ends with the save, which looks |
| Waits for the directory read ahead (`PREPARSE_DONE`, `PRELOAD_DONE`, plain waits) | the read, up to 85.6 s under the load | the reader looks; ended after at most 258 ms |
| Packing thread idle (`IDLE.wait`) | one compressed piece | bounded by that piece |
| Join of the parse helper | one group of documents | looks between documents (#169) |
| Card: open, sync, one block of 32 KiB | 1,118 ms for an open under the load | one operation is finished; none ran across a stop |
| Join of Tor's threads (`pthread_join` wrap) | until the thread has ended | the session looks every 10 to 20 ms, the threads as above |
| Guard state write to flash | about 0.45 s, under a load up to 0.75 s with its circuit part | **finished on purpose**, never skipped; at most two at a stop |

**Loops over all relays or all microdescriptors, and long single pieces**

| Work | Longest run | After a stop | State |
| --- | ---: | ---: | --- |
| Finishing a directory: row index sorts, weights, path fractions, rings (`dir_finish`, `dir_rows_index`, `dir_ring_sort`) | 3,864 ms; in #169's captures 4,469 ms | - | **new sister, fixed**: looks per relay, per sorted run and every 256 merges |
| Reading the stored directory (`load_total`) | 85,574 ms | 258 ms | looks (#167, #169) |
| Decoding a downloaded body in one call (`dl_decode_oneshot`) | 102,008 ms | 58 ms | looks (#167) |
| Microdescriptors: prepare, parse, store, apply | 5,203 ms | 242 ms | looks per document (#169) |
| Certificates applied from a download (`apply_certs`) | 3,555 ms | - | looks before each certificate and check |
| Certificates from the store (`cache_certs`, includes the finishing above) | 3,002 ms | - | looks before each part |
| Circuit plan (`circ_plan`), relay choice | 2,441 ms | 192 ms | relay choice looks per relay (#169), plan looks first (**fixed**) |
| Refill of circuits, onion service circuits | 2,383 / 866 ms | 192 ms | **fixed**: looks before each circuit |
| Circuit building (`create_common`), one poll | 1,923 ms | **893 ms** | looks before it begins (**fixed**); **a poll already running is finished: open** |
| Guard update over the sample and the filter's pass | 1,226 ms | 46 ms | filter looks per relay (#169); the changing part is finished |
| Follow a new directory (`keep_netdir_updated`) | 2,171 ms | 2 ms | the same guard update |
| Guard state store (serialize and stage) | 528 ms | 27 ms | not asked for urgency in a stop (#169) |
| Consensus signatures (`cons_verify`) | 977 ms | - | **not divided**: stock check, one piece |
| Sort inside the ring (`dir_ring_sort`) | 765 ms with its loop | - | looks up to the sort; the sort itself is one piece |
| Save: sort, compress, write, check | 208 s | 1,010 ms | looks at every step (#167, #169) |

**Still able to hold a stop longer than 0.5 s**, and why they are left:
- One running poll of circuit building: measured up to 893 ms after a stop, 1,923 ms without one. What takes the time inside it was not examined. **Open.**
- The end of a save: up to 1,010 ms after a stop. Its work is divided; what is left are single card operations and the save's own last steps.
- One card open (1,118 ms), the consensus signature check (977 ms), the ring's sort (part of 765 ms): each one operation that cannot be divided here. None ran across a counted
  stop, so what they cost a stop is bounded by the figure, not measured.
- The Guard state write: on purpose.

## 3. Host suites on the final code

| Suite | Result |
| --- | --- |
| tor-dirmgr | 68 passed, and the two run-alone stop tests |
| tor-dirclient | 33 passed |
| tor-netdir | 50 passed (with `lab-obs`), and the run-alone tests |
| tor-guardmgr | 52 passed (`commit-before-use`, `vanguards`), and the run-alone tests; with `full durable-restart-test` 59 passed, **1 FAILED**, see below |
| tor-circmgr | 75 passed, and the run-alone test |
| p4-tor | all 43 test binaries passed, with the stop and save regressions (#106 to #170) |
| p4-network | 3 passed (`--lib`) |
| C component suite (WSL, -m32) | rc 0 |

FAIL, as measured, and older than this work:
- `guard_durable_restart` (tor-guardmgr, feature `durable-restart-test`) FAILED: it compares a stored size and finds 115 instead of 3,124 bytes. The untouched
  lab state of #169 fails the same way at the same line. Not examined further.
- `p4-network/tests/provider.rs` and p4-tor's `--lib` tests do not compile (a changed listen option; a path to `crate::cancel`). The lines with the
  errors were not changed here; it was not built on the older state to compare.

## 4. The counted series: one image, r170a

Image **r170a**, app SHA-256 `441d2dafe494e1bb9f5bd31a934d04737d39322333aedcadf8258ff7cca33184`, lab commit e861c132, repo commit d61a841. Its sdkconfig is
r169h's plus the one new laboratory switch. Runs W170, V170, C170 (aimed), R170 (random, load), U170 (random, no load), N170 (cycles and refresh), in this order, all on this image.
Every stop is in the table; the time is from the stop call to `simplego_tor_stopped`.

| Group | Stops | Within 2 s | Slowest (ms) | Every stop (ms) |
| --- | ---: | ---: | ---: | --- |
| dir_consensus | 1 | 1 | 659 | 659 |
| dir_certs | 3 | 3 | 815 | 606, 815, 618 |
| dir_microdescs | 3 | 3 | 1,187 | 791, 1,187, 1,095 |
| dir_stored | 1 | 1 | 448 | 448 |
| first_circuit | 3 | 3 | 901 | 746, 816, 901 |
| relay_connect | 3 | 3 | 1,916 | 1,807, 1,908, 1,916 |
| ready | 3 | 3 | 1,250 | 1,248, 1,204, 1,250 |
| save, slot part | 2 | 2 | 983 | 951, 983 |
| save, compact part | 2 | 2 | 1,565 | 1,469, 1,565 |
| save, snapshot sort | 2 | 2 | 1,454 | 1,454, 1,421 |
| first save after a cold start | 1 | 1 | 1,882 | 1,882 |
| random, load | 20 | 19 | 2,140 | 1,194, 448, 1,107, 522, 753, 1,171, 1,190, 1,209, 1,316, 715, 1,455, 1,298, 1,910, 974, 1,426, 1,506, 536, 1,186, 583, 2,140 |
| random, no load | 10 | 10 | 982 | 937, 367, 391, 730, 877, 922, 681, 898, 982, 947 |
| cycle, no load | 5 | 5 | 901 | 690, 854, 891, 901, 724 |
| **All** | **59** | **58** | **2,140** | |

random, load: moment drawn (ms after the start), phase it met, `tor_stopped` (ms)

| # | Moment | Phase | Stopped |
| ---: | ---: | --- | ---: |
| 1 | 325,654 | `ready` | 1,194 |
| 2 | 37,497 | `dir_stored` | 448 |
| 3 | 200,130 | `ready` | 1,107 |
| 4 | 85,300 | `dir_stored` | 522 |
| 5 | 245,479 | `ready` | 753 |
| 6 | 236,869 | `ready` | 1,171 |
| 7 | 266,445 | `ready` | 1,190 |
| 8 | 302,051 | `ready` | 1,209 |
| 9 | 171,952 | `ready` | 1,316 |
| 10 | 47,078 | `dir_stored` | 715 |
| 11 | 135,678 | `relay_connect` | 1,455 |
| 12 | 186,044 | `ready` | 1,298 |
| 13 | 130,110 | `relay_connect` | 1,910 |
| 14 | 321,425 | `ready` | 974 |
| 15 | 346,057 | `ready` | 1,426 |
| 16 | 367,666 | `ready` | 1,506 |
| 17 | 10,604 | `dir_stored` | 536 |
| 18 | 242,769 | `ready` | 1,186 |
| 19 | 111,928 | `dir_stored` | 583 |
| 20 | 122,518 | `relay_connect` | **2,140** late |

random, no load: moment drawn (ms after the start), phase it met, `tor_stopped` (ms)

| # | Moment | Phase | Stopped |
| ---: | ---: | --- | ---: |
| 1 | 45,912 | `ready` | 937 |
| 2 | 19,887 | `dir_stored` | 367 |
| 3 | 19,536 | `dir_stored` | 391 |
| 4 | 89,050 | `ready` | 730 |
| 5 | 44,920 | `dir_update` | 877 |
| 6 | 29,382 | `relay_connect` | 922 |
| 7 | 88,279 | `ready` | 681 |
| 8 | 53,173 | `dir_update` | 898 |
| 9 | 36,006 | `relay_connect` | 982 |
| 10 | 49,958 | `dir_update` | 947 |

The moments were drawn once, before the counted series (`moments170.json`, `series170.py --draw`): evenly from 0 to 60 s after READY, with READY as the smoke run had measured it
(320 s with the load, 31 s without). READY came earlier in many of the runs under the load, so some of those stops fell more than 60 s after it; the moments were not changed.
The third READY stop is the one that ended Tor before the first random start.

**The late stop** (random, load, number 20: 2,140 ms in `relay_connect`):

1. **Works:** the same phase in the other random stops under the load: 1,455 and 1,910 ms, and 1,807 and 1,908 ms aimed.
2. **Difference:** the stop call returned after 1,615 ms, but `simplego_tor_stopped` came 507 ms later. In that time only one bit was set: a call of the device into Tor had not
   returned. In every other counted stop but one this gap is at most 110 ms. That one (`relay_connect`, 1,916 ms, gap 557 ms) has the same bit.
3. **State that changed:** in both, the circuit manager's message "Flushed persistent state at exit" comes *after* the end of the session, otherwise before it. So the device call
   held the last reference to the client. When it let go, the circuit manager's drop stored the state once more. By then every store is written alone and at once: one flash write,
   about 0.45 s.

The order of the rows and the bit are measured. That it was a stream being opened (the call that copies the client, `arti.rs`) is very likely, not proven.
**Not fixed** (found with the last stops of the series). Nothing is skipped or lost by it. A fix must keep that write and make it part of the session's last one, for example by
waiting for the device's calls before it.
**Repeated once with the sampler, outside the count (P170): INCONCLUSIVE.** The same moment (122,518 ms) met `dir_certs` this time and took 808 ms, so it shows nothing about this
case. The explanation rests on the rows above.

**The other conditions**

| Condition | Measured |
| --- | --- |
| Wipes | 59 of 59 intact, nothing left unwiped, no thread alive |
| Refused in the region / escapes | 0 / 0 |
| Region peak | 7,172,272 B (limit 8,000,000 B) |
| Internal RAM over the five cycles | free 227 to 235 KB at the same points, lowest since the boot 214,612 B before the first and after the last |
| Five stop/wipe/start cycles without load | 690, 854, 891, 901, 724 ms |
| `torupdatefull` with its save | done; consensus two hours newer, saved as generation 2 into the other slot |
| After an interrupted save | all 6 forced ones: the next start loaded the complete slot (generation 7, slot 1). First save after a cold start interrupted: the next start was cold. Never BLOCKED |
| Panics, stack overflows, unplanned resets | 0 |
| Starts | 9 cold (one boot), 3 boots booked: the smoke run, W170's install, C170's restart. Budget 12 cold, 8 warm |
| Load, sampler | #115 load; the sampler was off in every counted run |

## 5. Production build check (build only)

Built once with `experiments/phone-package/build-archive.ps1` (feature `board`, no `lab`, no `lab-obs`), with the esp_hosted folder named in the assignment and version
label `0.170.0-check`. It ran from throwaway worktrees of the repo and the lab, so the repo's pin (0.161.0) was never touched. **Nothing is pinned, the archive is deleted.**
The C side was linked twice against the same archive: once as #169 left it, once with the gate below.

1. **The wraps reach the Phone's link.** The link check uses the component as the Phone does and names no wrap itself. Its image has `__wrap_pthread_create`,
   `__wrap_pthread_join` and `__wrap_pthread_detach`; in the disassembly the Rust side's three calls go to them.
2. **They act only on Tor's own threads.** The real functions are called only from inside the wraps (and by the freeing itself). A thread gets a record only if its name is one of
   Tor's; every other thread, and one created detached, goes straight to ESP-IDF. `test_reap_169`, case 4 ("every other thread passes unchanged"), covers it.
3. **No symbol missing or duplicate.** Both links ended with rc 0, no undefined reference, no multiple definition, no global symbol twice. `nm -u` shows `__cxx_fatal_exception`,
   `start_app` and `start_app_other_cores`; the desk image of #169, which runs, shows the same three.
4. **What the Phone must add: nothing**, as long as it links the component through its `CMakeLists.txt`: the options are part of the component's link interface. If the Phone ever
   links the archive or the objects without that file, it must add:

   ```
   -Wl,--wrap=pthread_create -Wl,--wrap=pthread_join -Wl,--wrap=pthread_detach
   -u __wrap_pthread_create -u __wrap_pthread_join -u __wrap_pthread_detach
   -u sgtor_threads_reap -u sgtor_threads_unreaped
   ```

**Lab rows, commands and meters of #167 to #170 in the production build**

| What | Before | Now |
| --- | --- | --- |
| `sgtor_threads_reap_off` (#169: switches the freeing of ended threads off) | in the image, no gate | gated: `CONFIG_SIMPLEGO_TOR_LAB_THREADS_170`, default off |
| `sgtor_threads_reaped` (#169: counter) | in the image, no gate | gated, same switch |
| `sgtor_threads_left` (#169: names and states of Tor's threads) | in the image, no gate | gated, same switch |
| row `state_last` (#170) | new | the normal case is `lab` only; the row stays for a failed last write (section 6) |

With the gate the image has only `sgtor_threads_reap` and `sgtor_threads_unreaped`, which the product needs. Already gated, and not found in the archive: `ran_at_stop`,
`save_gaps`, `raised_prio`, `longest`, the places for aimed stops, the switches of `torstopoff`, the poll meter, all `sgtor_lab_*` exports (the build script refuses them). The commands
`torstopcase`, `torstopat`, `torstopoff`, `torstopprof`, `torlongest` live in the desk image only. Kept on purpose: `start_stopped` (an older status row, now also sent from
three new places) and the fields `cancelled` and `raised` of `tor_stop`, which are older than #167.

## 6. Failures, open points, limits

- **A staged change could be lost by a stop during the start. Found late, fixed after r170a, not on the board yet.** r170a sent `{"event":"state_last","ok":false}` in
  15 of its stops, all of them during a start. A stop drops Arti's unfinished bootstrap, and with it Arti gives the state's lock back (stock behaviour). The last write is then
  refused. What was already handed to the store but only staged (changes that are not urgent wait up to 30 minutes) would be lost. The older flush at the same place, there since #106,
  failed the same way and its error was ignored. A host test shows the loss: `a_change_staged_before_a_stop_in_the_start_is_not_lost` FAILS without the fix.
  Whether a change was actually lost in one of these stops is not known; the row does not tell.
  A Guard in use was never affected: a newly chosen Guard is in flash before it is used.
  **Fix (0aa0d0e):** the lock is taken again for this one write and given back. It touches only the session's last act. It can add one flash write (about 0.45 s) to a stop during a
  start. **r170a does not contain it**; the series was not begun again, because that needs 2 h 20 min and 1 h 50 min were left. The fix is compiled for the board (r170b, built only).
  It should run on the board before any archive.
- The aimed stops in `first_circuit`, `relay_connect`, `dir_stored`, READY and in the saves start without the load, which comes on 1 to 14 s or more before the stop (#169's way).
  With the load on throughout, reading the stored directory alone takes 107 s and READY about 320 s. The cold and the 20 random stops had the load on from the start.
- r170a was built twice under one name. The first build (SHA-256 `d610b1b9…`) ran only the uncounted smoke run S170: the gate of section 5 was missing and
  the console did not know `torlongest`. Every counted stop is from the second build.
- The new meters (`longest`, the poll timing) are laboratory only. They were on during the counted series; the sampler was off.
- One poll of circuit building can run 0.9 s into a stop (section 2), and a device call can bring one more state write after the session's end (section 4). Both add up in
  `relay_connect`, which is why that phase has the least room.
- C170 also contains one stop without the load as preparation (Tor stopped before the card store was cleared): 974 ms. It is not in the table. The two stops of P170 (849 and 808 ms) are not either.
- The privacy check on the diff names one IPv4 literal in `lab170.patch`: the made-up network range of Arti's own guard test. No private value was found.
- The lab's `D:/t82/target-board` is build output of #169's run and was left.

## 7. End state

COM8: r113a, installed with `--hold`. Final image files of r170a: `D:/t170/r170a` (app, ELF, bootloader, partition table, sdkconfig). Lab patch: `experiments/arti-p4-desk/lab/lab170.patch`
(from #169's lab state; it applies cleanly). Backup of the lab with all refs: a verified bundle in the private folder. This run's build output is deleted.
