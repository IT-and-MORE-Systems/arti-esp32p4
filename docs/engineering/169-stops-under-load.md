# #169: stops under full load within 2 s

2026-12-23. Branch `feat/phone-30-stops` (draft PR #46) from 0e00e74. Desk board COM8 only. No merge, no archive.
Target (Sascha's rule): `simplego_tor_stopped` within 2 s of the stop in every phase, also under the #115 load.

**Result: the target is not met yet in `first_circuit` and `relay_connect`.** On the final image 3 of 7 stops under load were within 2 s and 4 were later (2,109 / 2,565 /
2,769 / 3,533 ms; #168's worst was 6,350, r169f's 6,677). Every other phase was within 2 s once its cause was fixed: `dir_consensus`, `dir_certs`, `dir_microdescs`,
`dir_stored`, READY, the save's snapshot and slot parts; the compact part once at 2,148 ms, not repeated on the final image. The cause of what is left is known and open
(section 1, point 4). Over all images 17 of 51 stops under load were late; each one is in the table with its reason. No stop was made faster by skipping work that protects the
Guard state, and no wipe began before the threads had ended.

Final image **r169h**, app SHA-256 `1f7e20aef6e83fb4822fe25a42aaf2ab03ec322cbe1e764b88eda6f1ce67cd87` (sdkconfig equal to r167a's). The assignment named r169a; the
board showed further causes, so seven images were on it (r169a to r169f, r169h; r169g was built, not installed). Times are from the stop call. 1 KB = 1000 B.

## 1. The points

For each: 1) what demonstrably works, 2) the exact difference to the failing run, 3) which state changed.

### Point 1: `dir_certs`, "ended tasks not freed"

**The guess (idle task) is not what held these stops. The cause is a TCP connect that nobody could interrupt. Proven.**

1. **Works:** `dir_certs` with every connection established: 670 ms on r169e, same place, same load.
2. **Difference:** in the late runs (7,674 / 5,475 ms, and `dir_microdescs` 5,340 ms) one of Tor's threads was still there. It
   was no ended task: FreeRTOS lists it as *blocked* (state 2) in both `dir_certs` cases, not as deleted, with a 12,288 B stack. Only the thread of a TCP
   connection has that size (`p4-network/src/stream.rs`, one per connection). It sat in one `connect_timeout(8 s)` to a relay that did not
   answer. The cancellation was looked at only after it. In the 7,674 ms case the idle tasks had about 15 % of the CPU during the wait and
   Tor's threads none (rows `rt` 0, `tor` 0.1 %), so a task that only waits for the idle task would have been freed.
3. **State that changed:** the connection's flag `cancelled` was set at the stop; the thread did not read it. The longest possible wait is
   8 s, which is also above #168's 5.9 s; that case has the same signature (only the task bit). It was not examined with this tool, so for it
   the cause is very likely, not proven.

**Fix:** the same connect (same calls, same errors, same 8 s in total), waited for in pieces of 50 ms with a look at `cancelled`.

**The idle-task mechanism is real all the same** and is closed too. By ESP-IDF's source a detached thread deletes itself, and then the idle task
must free its stack and control block; the same holds for a joined thread still running on the other core. The C model shows it
(`test_reap_169`, without the fix 2 failures). A late stop on the board caused by it was **not** seen: READY with the fix switched off took 932 ms.
`sg_tor_reap.c` (link wraps for `pthread_create`, `_join`, `_detach`, Tor's threads only): an ended thread suspends itself, and a running thread
of Tor, or `simplego_tor_stopped()`, or the wipe frees it. A thread counts as alive until its stack **and** control block are freed. The idle task's
priority and the scheduler are untouched.

### Point 2: the join of the save thread (`relay_connect`)

**Three causes, all proven.**

1. **Works:** a stop while the save thread is computing or writing; it looks at the stop there.
2. **Difference:** (a) between two attempts the thread slept 500 ms and then asked the store without a look. A priority does not help a thread that
   sleeps. (b) After the join the last thing of the session was the drop of the circuit manager, which writes the Guard state: one
   flash write, 400 to 445 ms, seen in the board's rows after the stop had returned (tails of 0.5 to 1 s in `relay_connect` and READY).
3. **State that changed:** (a) the stop flag, unread for up to 500 ms plus the store's answer; (b) the order of the last write only.

**Fix:** (a) a stop wakes the thread, and it looks before it asks the store. The session's own waits are woken the same way. (b) The Guard state is
written at once at the stop, by a thread of its own beside the session's end. It is **not skipped**: the session waits for its result, writes it itself if
no thread took it, and a change made after it is written at once as well. After a stop no new guard update begins; a running one is finished.
r169b still wrote it twice (READY 3,334 ms); r169c writes it once.

(c) Storing that state took 1.2 to 1.9 s of every stop at READY, though the flash write is 0.4 s of it. The sampler shows why: each store of the guards parses
the old and the new state from JSON to decide whether the change is urgent. At a stop everything is written in the very next step, so the question has no
use. **Fix (r169h):** it is not asked during a stop. The content written is the same. One thing changes: an urgent guard change that falls into the stop goes
to flash with the common write of the stop (under a second later) instead of alone and first.

### Point 3: 37,983 ms without a look in the snapshot

**Proven on the board:** a forced save under load, stopped 5 or 20 looks into the snapshot's sort: 2,169 ms with the looks switched off, 1,078 ms with them.
1. **Works:** the slot's text part, which looks at every block. 2. **Difference:** collecting and sorting the microdescriptor keys in one stretch.
3. **State:** none after the stop; the snapshot was finished for nothing. **Fix:** looks while collecting, inside the sort's comparisons (at most 5,120
between two looks) and before the snapshot is handed on. The consensus part (5,432 ms) got a look per piece; stopped there, the
save saw it after 141 ms.

Over a whole first save under load on r169f the longest stretch without a look was **503 ms in the snapshot** (37,983 ms in #168) and 3,089 ms in the
consensus part. The largest is now 4,380 ms, in the compact part. These are times on the clock: the save runs at the lowest priority and gets little CPU. A
stop raises it to Tor's priority; the saves that were stopped saw the stop after 4 to 141 ms.

### Point 4: the session sees the stop late (`dir_microdescs`)

**Proven on the host:** with the stop set inside a batch of 500 microdescriptors, all 500 were still parsed and all 500 texts stored; the certificates
behaved the same. 1. **Works:** the download itself (#167). 2. **Difference:** parse and store of one batch run in one poll. 3. **State:** the flag only.
**Fix:** a look before each microdescriptor and certificate. The parser and every check are unchanged: an item is parsed whole or not at all,
and a stopped batch is dropped, not stored. On the board, a stop inside
such a parse took 1,585 ms (#168: 3,042 ms in `dir_microdescs`).

**A second cause, `first_circuit` and `relay_connect`: the choice of relays. Proven by the sampler.** 1. **Works:** stops in the same phase with no
pick running at the end (880 / 1,759 ms on the same image). 2. **Difference:** in the late stops (r169f: 4,430 / 6,677 / 3,480 ms) one worker was still in
`pick_relay`, which checks every relay of the directory (usable, same family, same subnet), several times in one poll. A runtime can only be ended between
two polls. 286 of 348 samples of the 4,430 ms stop are in that worker, almost all in this check. 3. **State:** none; the pick was finished for a circuit nobody
wanted. The 4,242 ms stop on r169d fits (runtime threads 28 % CPU while waiting) but had no sampler. **Fix (r169h):** a look per relay; at a stop the pick
returns "no relay", an answer its callers know. Without a stop it draws the same numbers and picks the same relay.

**Open, found on r169h (3,533 ms in `first_circuit`, 2,769 and 2,109 ms in `relay_connect`), shown by the sampler:** a worker begins several circuits in one poll. For each it chooses a guard, and each
choice stores the whole Guard state: serialized, parsed, summed. 103 of the 333 samples are in that store. The stop ended the session after 2.2 s, the worker went on for 1.3 s.
Since r169c a changed state is also written to flash at once after a stop, which can add 0.4 s per change; how much of the 1.3 s that was is not
separated. **Next step:** a look before each circuit is begun, and the changes after a stop written together once. Not built: no time left for an image and its stops.

The guard manager's pass over all relays holds its lock for a long stretch too. The part that only reads (which share of the guard bandwidth the
filter permits) now ends at a stop, before any guard is changed.

### Point 5: slot and compact part

Slot part on r169f: 1,043 / 953 / 986 ms (#168: 2,100). Compact part: 2,148 / 1,984 / 1,659 ms (#168: 2,044). The save itself saw the stop within 141 ms each time.
What was left in the compact stops was the Guard state's store (point 2 c), fixed in r169h; the compact stops were **not repeated** on r169h.

## 2. Tests that fail without the fix

| Fix | Test | With | Without |
| --- | --- | --- | --- |
| waiting connect | `a_waiting_connect_ends_at_a_stop_169` (p4-network) | 32 ms after the stop | 1.89 s, FAIL |
| relay choice | `stop_ends_the_pick_169` (tor-netdir) | ends at that relay, none taken | all relays checked, FAIL |
| freeing of ended threads | `test_reap_169` (C) | 51 checks pass | 2 failures |
| save thread looks first | `the_save_thread_looks_before_it_asks_the_store` | pass | FAIL |
| Guard state first, no later change lost | `the_state_is_written_first_and_no_later_change_is_lost` | pass | FAIL |
| wakes | both wake tests of `stop_169` | pass | save thread 454 ms late; 18 of 30 session wakes late, FAIL |
| looks in parses, store, snapshot | `a_stop_ends_the_work_inside_169` | pass | 500 of 500 parsed and stored, snapshot made, FAIL |
| no new guard update after a stop | `no_update_starts_after_a_stop_169` | pass | FAIL |
| guard filter's pass | `frac_bw_permitted` test, extended | ends at the 4th relay | not run without the fix (the function did not exist) |

**Suites on the final code:** tor-dirmgr 68 passed, tor-dirclient 33, tor-netdir 37, tor-guardmgr 56, the three run-alone stop tests, p4-tor stop and save
regressions (13 files) and the `host-compact` group, p4-network 2, the C component suite rc 0. All passed.

Failures on the way, as measured:
- `every_await_of_the_session_sees_a_stop` (#167) FAILED on r169e's code: it did not know the new wait for the stop itself. That wait is woken by the
  stop, so it was added to the test's list.
- tor-dirclient fails 2 tests when run in parallel (shared card path); alone they pass, as in #167.
- p4-network's older test overflowed its 12 KiB thread on Windows in about 4 of 10 runs, **with the old connect as well** (9 of 24, new 12 of 24). Host
  threads now have more stack (48 of 48 pass). On the board these threads use about 2.4 KB of 12,288 B, 16 B more than before.
- `a_stop_wakes_the_session` failed once while an image build used all cores; it now counts late wakes instead of taking the worst one.
- tor-persist's own unit tests do not compile. They did not before #169 either; the new rule is covered from p4-tor.

## 3. Every stop on the board

All under the #115 load unless noted. `@` means a place inside a save or parse. Every stop returned rc 0 except the one marked.

| Image | Aimed at | Phase | Stop (ms) | `tor_stopped` (ms) | Within 2 s | Note |
| --- | --- | --- | ---: | ---: | --- | --- |
| r169a | `ready` 0 | `ready` | 833 | 932 | yes | `torstopoff 2` |
| r169a | `@snap_sort` 5 | `ready` | 1,567 | **2,169** | **no** | looks switched off on purpose (point 3) |
| r169a | `ready` 0 | `ready` | 598 | 963 | yes |  |
| r169a | `first_circuit` 0 | `first_circuit` | 609 | 1,118 | yes |  |
| r169a | `first_circuit` 0 | `first_circuit` | 1,149 | 1,623 | yes |  |
| r169a | `first_circuit` 0 | `first_circuit` | 1,588 | 1,602 | yes |  |
| r169a | `relay_connect` 0 | `relay_connect` | 1,034 | **2,024** | **no** | tail: Guard state written last |
| r169a | `relay_connect` 500 | `relay_connect` | 741 | 1,751 | yes |  |
| r169a | `relay_connect` 1500 | `relay_connect` | 1,359 | 1,436 | yes |  |
| r169a | `dir_stored` 1500 | `dir_stored` | 440 | 454 | yes |  |
| r169a | `@snap_sort` 20 | `ready` | 832 | 1,078 | yes |  |
| r169a | `@slot_cons` 3 | `ready` | 1,353 | 1,562 | yes |  |
| r169b | `ready` 0 | `ready` | 2,553 | **3,334** | **no** | Guard state written twice |
| r169b | `first_circuit` 0 | `first_circuit` | 1,548 | 1,562 | yes |  |
| r169b | `first_circuit` 0 | `first_circuit` | 817 | 1,631 | yes |  |
| r169b | `relay_connect` 0 | `relay_connect` | 1,780 | 1,850 | yes |  |
| r169b | `relay_connect` 300 | `relay_connect` | 2,491 | **2,848** | **no** | tail after the session, not sampled |
| r169c | `ready` 0 | `ready` | 10,519 | **20,084** | **no** | rc -1, sampler artifact (section 5) |
| r169d | `ready` 0 | `ready` | 1,547 | 1,557 | yes |  |
| r169d | `first_circuit` 0 | `first_circuit` | 625 | 640 | yes |  |
| r169d | `first_circuit` 0 | `first_circuit` | 1,527 | **4,242** | **no** | relay choice, very likely |
| r169e | `dir_consensus` 15000 | `dir_consensus` | 467 | 481 | yes |  |
| r169e | `dir_certs` 300 | `dir_certs` | 391 | **7,674** | **no** | connect |
| r169e | `dir_certs` 1000 | `dir_certs` | 655 | 670 | yes |  |
| r169e | `dir_certs` 2500 | `dir_certs` | 404 | **5,475** | **no** | connect |
| r169e | `dir_microdescs` 5000 | `dir_microdescs` | 827 | **5,340** | **no** | connect, very likely (12 KB thread left; not sampled) |
| r169e | `dir_microdescs` 20000 | `dir_microdescs` | 724 | 738 | yes |  |
| r169f | `dir_certs` 300 | `dir_certs` | 460 | 474 | yes |  |
| r169f | `@md_parse` 1500 | `dir_microdescs` | 1,029 | 1,585 | yes |  |
| r169f | `@snap_sort` 10 | `relay_connect` | 1,304 | 1,748 | yes |  |
| r169f | `ready` 0 | `ready` | 1,737 | 1,752 | yes |  |
| r169f | `first_circuit` 0 | `first_circuit` | 865 | 880 | yes |  |
| r169f | `first_circuit` 0 | `first_circuit` | 1,662 | 1,759 | yes |  |
| r169f | `first_circuit` 0 | `first_circuit` | 804 | **4,430** | **no** | relay choice |
| r169f | `relay_connect` 0 | `relay_connect` | 2,148 | **6,677** | **no** | relay choice |
| r169f | `relay_connect` 500 | `relay_connect` | 1,808 | 1,822 | yes |  |
| r169f | `relay_connect` 1500 | `relay_connect` | 2,524 | **3,480** | **no** | Guard state store 1.9 s, a relay choice beside it; then 0.9 s with only the device-call bit (most likely a lab row) |
| r169f | `dir_stored` 6000 | `dir_stored` | 462 | 473 | yes |  |
| r169f | `@slot_cons` 3 | `ready` | 1,028 | 1,043 | yes |  |
| r169f | `@slot` 500 | `ready` | 938 | 953 | yes |  |
| r169f | `@slot` 5000 | `ready` | 971 | 986 | yes |  |
| r169f | `@compact` 2 | `ready` | 2,133 | **2,148** | **no** | Guard state store 1.6 s |
| r169f | `@compact` 60 | `ready` | 1,970 | 1,984 | yes |  |
| r169f | `@compact_read` 1 | `ready` | 1,644 | 1,659 | yes |  |
| r169h | `ready` 0 | `ready` | 1,328 | 1,353 | yes |  |
| r169h | `first_circuit` 0 | `relay_connect` | 1,530 | 1,840 | yes |  |
| r169h | `first_circuit` 0 | `first_circuit` | 631 | 646 | yes |  |
| r169h | `first_circuit` 0 | `first_circuit` | 2,223 | **3,533** | **no** | Guard state stored for every circuit begun (point 4, open) |
| r169h | `relay_connect` 0 | `relay_connect` | 1,624 | **2,769** | **no** | as the 3,533 ms stop (open) |
| r169h | `relay_connect` 500 | `relay_connect` | 1,503 | **2,109** | **no** | as the 3,533 ms stop (open) |
| r169h | `relay_connect` 1500 | `relay_connect` | 1,326 | **2,565** | **no** | very likely as the 3,533 ms stop (open) |

## 4. Expected values

| Expected | Result |
| --- | --- |
| `tor_stopped` within 2 s under load in every phase | **not met**: r169h 4 of 7 later, all in `first_circuit` and `relay_connect` |
| without load within 2 s | **met**: three stop/wipe/start cycles on r169h, 836 / 869 / 847 ms, wipes intact |
| every stop rc 0 | **met** but for the sampler artifact on r169c |
| every wipe intact | **met**: 50 of 50 under load; the 51st (sampler artifact) was refused because threads were alive, as it must |
| refused 0, escapes 0 | **met** in all runs |
| region peak below 8,000,000 B | **met**: 7,131,716 B at most |
| after an interrupted save the older complete slot or a cold start, never BLOCKED | **met**: generation 1, slot 0 loaded each time; after the interrupted first save a cold start; no BLOCKED |
| first save after a cold start completes | **met** once: slot 327 s, compact rows 34.7 s, under load |
| `torupdatefull` with its save | **met** on r169h without load: complete, READY again 63 s after the request, saved (generation 5, slot 33.6 s, compact rows 5.5 s) |

Internal RAM lowest 215,740 B. No panic, no stack overflow, no `tor_failed`. Watchdog reports only under the load (24 in all, most in cold starts).

## 5. Lab help

Lab only, behind the lab feature: `torstopat WHERE N SAVE RESTART` (any start phase plus N ms, or `@part N`: a look inside `slot_cons`, `slot`, `compact`,
`compact_read`, `snap_collect`, `snap_sort`, `md_parse`), `torstopoff BITS` (parts of the fix off), `torstopprof 0|1` (where Tor's threads are from the stop to
"stopped"). Scripts: `series169.py`, `sum169.py`, `prof169.py`.

**An artifact of the instrument:** r169c's first sampler read all task stacks at high priority and used 60 to 80 % of the CPU. The READY stop with
it returned -1 after 10.5 s, was not stopped after 20 s, and the wipe refused with 7 threads alive, which is right. That stop says nothing about
Tor. The sampler was rewritten.

## 6. Deviations, budget, housekeeping

- **Images.** Points 1, 2 and 4 needed fixes found on the board. Stops of older images stand for their phase only where the later changes cannot make it
  slower; the table names the image of every stop. A row of r169e or earlier says nothing about the connect, one of r169f nothing about the relay choice.
- **Fewer stops than asked:** `dir_microdescs` 3 in all (one with the connect fixed), `dir_certs` 4 in all (one with it fixed), the first save's snapshot part 1 of 3. The
  second aim there was lost on the console during the restart, so that save ran to its end. Two more snapshot stops were made in forced saves.
  The compact stops and the first save were made on r169f, not repeated on r169h.
- One stop aimed at `first_circuit` on r169h hit `relay_connect`: the phase was over between two looks of the trigger.
- **Boots: 8** (ledger 256 to 264; one is the reboot after the card was cleared).
- **Cold starts: 11 of 12** (seven on r169e, the last one ended unused for the image change; four on r169f). **Warm starts: 6 of 10** (one per image but
  r169f, whose first boot was cold). Restarts inside a boot with a stored directory are not counted.
- First boot of every image watched to READY (r169f: a cold start): no boot loop, no stack overflow.
- Lab: `lab/lab169.patch` (difference from 0a02d65). Backup: `backup-2026-12-23-169` (private), all refs, verified, fetched into an empty repository.
- COM8 is back on **r113a with `--hold`** (not booted). COM14 not touched. No eFuse, Secure Boot, flash encryption or erase-flash action; guard state never cleared.
- Build output of this run deleted; kept: r169h's `.bin`, `.elf`, bootloader, partition table and sdkconfig (`D:/t169/r169h`).
- Not covered: the Phone; a production build with `sg_tor_reap.c` and its link wraps; the board comparison with the idle-task fix off in a start phase.
