# #171: Guard state proof, the last write of a stop, short series on r171a

2026-12-23 23:21 to 2026-12-24. Branch `feat/phone-30-stops` (draft PR #46) from f948211. Desk board COM8 only. No merge.

**Guard state is safe: no Guard in use can be missing after a restart.** `guard_durable_restart` was a wrong test since #082, not a fault of #169; it is repaired (section 1). The
review found a smaller, real gap: a stop during a start could lose a change that only RAM knew, such as a Guard's confirmation. It is fixed and was in the measured image. On the board every
comparison said "same".

**No archive 0.171.0. 0.161.0 stays pinned.** Three conditions failed on r171a (section 5):
1. Two stops under the #115 load were later than 2 s (2,301 and 2,080 ms); one was allowed.
2. **One start was BLOCKED.** A stop in the last seconds of a save of a *newer* directory leaves the device with an older directory that its own clock floor refuses
   (section 4). The code that does it is also in 0.161.0.
3. 35 blocks (909,024 B) were refused in the region and went outside it, when a second directory refresh was forced while the first one was being saved.

## 1. The Guard state (part 1)

### The failing test

`guard_durable_restart` (tor-guardmgr, feature `durable-restart-test`) on the older lab states:

| Lab state | plain, and with `full` | with `full commit-before-use` |
| --- | --- | --- |
| 12719778 (#080) | passes | - |
| **1f4b20d1 (#082)** | **FAILS, first here** (`before == after`) | FAILS, 115 instead of 3,124 |
| 2667e2a8 (#163) | FAILS | FAILS, 115 / 3,124 |
| 0a02d652 (#167) | FAILS | FAILS, 115 / 3,124 |
| 79bc623d (#169) | FAILS | FAILS, 115 / 3,124 |

- **What the 115 bytes are.** The test measured the "empty" file *after* the Guard was chosen. Since #082 the whole sample is written before a Guard is handed out, so that file already held it:
  3,009 bytes (the record, 3,000, and 9 of frame). The confirmation then adds 124 bytes, which is 115 + 9. So 115 is the size of the *last change*, not of what is stored. Nothing is missing.
- **The plain failure** (`before == after`): the test adds unknown fields and expects them in flash at once. Since #082 changes that are not urgent are staged for up to 30 minutes. The test never wrote them out.
- **The product stores the same**, complete: it is the same store code, and the feature `commit-before-use` is the product's.
- **Repair.** The empty size is measured before the Guard manager exists, the test asks for the whole record in the file *before* the Guard is used, and it ends with the session's last write as
  the product does. It passes with both feature sets.

### Review of 0aa0d0e

| Question | Answer | Host test |
| --- | --- | --- |
| Can the last write overwrite a newer state? | It could in theory (a late old session after a new one). Now refused: the lock is taken again only if nobody else held it since | `coalescing_and_the_last_write_171` |
| Can it collide with a new start that holds the lock? | No, it is refused | same test |
| Is the lock always given back, also when the write fails? | Yes; taking, writing and giving back is one step now | `the_last_write_gives_the_lock_back_when_it_fails_171` |

The review found three gaps, all fixed:
- **A stop in a start lost what only RAM knew.** Dropping Arti's unfinished bootstrap gives the lock back, so the circuit manager's own store at its end was refused. A Guard's confirmation up to 60 s
  old could be lost. The Guard itself was always in flash before use. Now the session takes the lock back before the client goes.
- **A busy store was taken for a foreign lock** and the last write refused. Now it waits: `the_last_write_waits_for_a_busy_store_171`.
- **A change was forgotten if the flash refused the write.** Now it stays staged for the next write.

### On the board

The lab image compares inside itself, with numbers salted per boot; only "same" or "not same" leaves it. It compares what the new session read with what the old one held in RAM at its end, the first
confirmed Guard, and the primary Guards in their order.

**Every comparison was "same", none "not same".** They cover restarts after stops in guards_load, dir_stored, dir_consensus, dir_certs, dir_microdescs, first_circuit, relay_connect, ready and the saves.
Limits:
- Stops 60 to 600 ms after a start end before there is anything to compare. The next comparison (after the stop at 1,100 ms) covers them, because the reference stays.
- One stop in `dir_stored` (R171) has no row of its own; the next one said "same".
- After a reboot the first comparison has nothing to compare (the salt is new). This happened once, at the start of C171.
- **No stop was made in `clock`**: the phase lasts about 1 s, and the stop aimed at it fell into `guards_load`.

## 2. The device call that held the client (part 2)

**Cause, proven on the host:** `sgtor_open` kept its copy of the client while it waited for the stream. When the call came back after the session's end, it dropped the last reference and the circuit
manager stored once more.

**Fix:** the call lets the client go as soon as the stream's task has its own. After the runtime has ended the session waits (1 s at most) until no call holds the client, and then
makes its last write. `stopped` still waits for the call itself (`SG_TOR_RUN_CALL`), so it cannot become true too early. A second fault was found beside it: an open that crossed a stop
could wait its full time on a runtime that was gone; it now sees the stop.

`stop_171.rs`, 6 tests, all pass. Without the fixes: `an_open_that_waits_does_not_hold_the_client` FAILS on #170's transport ("the waiting open held the client"), and with the fixes switched off two more
FAIL ("written once more after the session's last write", "what only RAM knew was lost").

**On the board:** in all 49 counted stops `state_last` was ok, and the case of #170 (a write after the session's end) did not come back. The circuit building poll was not touched.

## 3. The series: one image, r171a

App SHA-256 `c68ec83c0e131e6fa30d9e782e8cdc8bbe273f91edf9364b9b29b1e8c2a2093f`, lab commit d4e81443, repo commit 76bf7f0, sampler off. Runs W171, V171, C171, R171 (load), U171, N171 (no load).
Time from the stop call to `simplego_tor_stopped`.

| Group | Stops | Within 2 s | Slowest (ms) | Every stop (ms) |
| --- | ---: | ---: | ---: | --- |
| dir_consensus | 1 | 1 | 1,185 | 1,185 |
| dir_certs | 3 | 3 | 873 | 568, 873, 711 |
| dir_microdescs | 3 | 3 | 1,812 | 1,812, 1,325, 1,241 |
| dir_stored | 1 | 1 | 513 | 513 |
| first_circuit | 3 | **2** | **2,301** | **2,301**, 760, 1,736 |
| relay_connect | 3 | **2** | **2,080** | 1,246, 1,479, **2,080** |
| ready | 2 | 2 | 1,399 | 720, 1,399 |
| save, slot part | 1 | 1 | 966 | 966 |
| save, compact part | 1 | 1 | 1,421 | 1,421 |
| first save after a cold start | 1 | 1 | 1,430 | 1,430 |
| random, load | 15 | 15 | 1,768 | 910, 700, 705, 1,768, 1,234, 1,202, 926, 1,251, 1,159, 1,618, 553, 1,296, 703, 696, 1,285 |
| random, no load | 10 | 10 | 849 | 411, 407, 441, 492, 448, 849, 804, 411, 397, 405 |
| cycle, no load | 5 | 5 | 879 | 760, 879, 671, 715, 850 |
| **All** | **49** | **47** | **2,301** | load: 32 of 34; no load: 15 of 15, slowest 879 |

Per stop: `state_last` ok in 49 of 49, wipe intact in 49 of 49, Guards "same" after each (limits in section 1).

The second READY stop is the one that ended Tor before the first random start. The uncounted smoke run S171b had 6 stops without load, 199 to 790 ms. The random moments were drawn before the run (`moments171.json`):
under the load they met `dir_stored` 6 times, `relay_connect` 4 times and `ready` 5 times.

### Why two stops were late

Both wrote the Guard state to flash **twice**: once at the stop, and once at the end because something had changed in between.

| Stops under the load, `first_circuit` and `relay_connect` (aimed and random) | Times (ms) |
| --- | --- |
| no second write | 760, 1,159, 1,246, 1,251, 1,479, 1,618 |
| second write | 1,736, 1,768, **2,080**, **2,301** |

The second write and the runtime's end together took 0.66 to 0.69 s in these four, against about 0.21 s without a write. In the slowest stop the first write was only done after 812 ms and the save thread
needed 510 ms more. In #170 `relay_connect` looked the same: 1,807, 1,908 and 1,910 ms with a second write, 1,916 and 2,140 ms with one after the session's end. So #170's one late case is fixed, but the limit is still too tight for two writes under this load.

**Not fixed here.** The assignment says to keep the write, and a change now would not have been in the measured image. The way out by the source: one write instead of two. Since this work the last write always
happens and is safe, so the early one could be left out in these phases. That needs a decision, because until the last write a crash would lose what only RAM knew.

## 4. New fault: BLOCKED after a stop at the end of a save

Seen once (V171), after the aimed stop in the compact part. The steps, all from the capture and the source:

1. The desk had directory A in its store and got directory B, one hour newer.
2. The save of B finished its slot. **The clock floor was raised to B** at that moment (`warm::maybe_save`).
3. The stop came while B's compact file was being written (about 5 s of a save that takes 110 s under the load).
4. The next start may not use a slot without its compact file (#156), so it loaded A.
5. The clock check refused A: "consensus older than the floor". Arti itself was content with A, so it asked for nothing newer.
6. After 600 s: `blocked` with code 2 (directory expired). READY did not come in the 900 s watched. The card store was cleared for the next run, as planned.

**How long it lasts (by the source, not measured):** until Arti's normal refresh of A. Its time is drawn between 1 h 45 min and 2 h 51 min after A's valid-after. So the device can be without Tor
for up to nearly three hours, and restarting it does not help while the store is the same. No Guard state is involved and nothing is insecure; the check does what it should.

**0.161.0 has the same two rules** (slot only with compact file, floor raised after the slot part), read in the lab state it was built from (2667e2a8), not measured with it. #170's interrupted saves did not
show it, because they saved the same directory again.

**Not fixed here**: found at the end of the series, and it touches the clock floor. The smallest repair by the source: raise the floor only when the compact file is complete too, as after a stop
in the slot part. The floor would never be lower than the directory the next start can load. It needs a host test and a board run.

## 5. The archive's conditions, one by one

| Condition | Measured on r171a | |
| --- | --- | --- |
| `state_last` never fails | 49 of 49 ok | met |
| Guards the same after every restart | every comparison "same" | met (limits in section 1) |
| Every wipe intact | 49 of 49, no thread alive, nothing left unwiped | met |
| Refused 0, escapes 0 | 0 / 0 in five runs; **35 / 35 (909,024 B) in N171** | **FAILED** |
| No BLOCKED | **one** (V171, section 4) | **FAILED** |
| No panic | none, no stack overflow | met |
| Region peak below 8,000,000 B | 7,650,600 B | met |
| Internal RAM flat over the cycles | 227,660 to 227,880 B free, lowest since boot unchanged at 214,280 B | met |
| Every save not stopped on purpose done | C171's first save and N171's save done | met |
| Without load every stop within 2 s | 15 of 15 | met |
| Under the load at most one later than 2 s, within 2.5 s | **two**, 2,080 and 2,301 ms | **FAILED** |
| Part 1 closed | yes | met |
| All host suites pass | yes, section 6 | met |

**The refused blocks.** In N171 an automatic refresh ended at 4,913 s and its save began. `torupdatefull` asked for another refresh at 4,925 s, while that save ran (113.6 s). Both together filled the region:
largest free block 475,136 B, 35 blocks refused (the row names a size of 20,992 B). They went outside the region and were all given back (0 live after the next start). #170 had the same steps without the overlap: 0 / 0. An
automatic refresh is not due that soon after another, so the command makes it likely; that it cannot happen in normal use is not proven. The wipe does not reach blocks outside the region; no wipe was
made while they were live.

The other parts of N171: the update was done (a diff), one save was done. That save was the automatic refresh's; a save of its own for the forced update was not seen. The second start asked right after a stop answered 0
and reached READY. (That stop answered -1 because the desk's command gives it 400 ms, as in #168.)

12 task-watchdog reports in C171 and 1 in R171, all the idle task under the load; #170 had 10 and 11.

## 6. Host suites on the final code

| Suite | Result |
| --- | --- |
| tor-persist | 32 passed (did not compile since #082, repaired) |
| tor-guardmgr | 52 passed (`commit-before-use`, `vanguards`); 60 passed (`full durable-restart-test commit-before-use lab-obs`); run-alone tests pass |
| tor-circmgr | 75 passed, run-alone test passes |
| tor-netdir | 50 passed, three run-alone tests pass |
| tor-dirmgr | 68 passed, run-alone tests pass |
| tor-dirclient | 33 passed with `--test-threads=1`. **In parallel 1 FAILED** (`test_download_truncated`): a race between tests, known since #163, where it failed the same way in both profiles |
| p4-tor | all 44 test binaries pass, and `--lib` 2 passed (did not compile before, repaired) |
| p4-network | 3 passed, and `provider.rs` 4 passed (did not compile before, repaired) |
| C component suite (WSL, -m32) | rc 0. A first run ended with rc 1: my copy lacked one folder of ESP-IDF |

## 7. Production build check (build only, nothing pinned)

Built twice in a throwaway worktree with version labels `0.171.0-check` and `-check2`; both are deleted. The second is the branch's code: 65,772,748 B, SHA-256 `ad13be8bb96a83071df9852e3b7571d96619a81ddfa0b65d7dad2f1752aa6615`.

| Item | In the archive | How confirmed |
| --- | --- | --- |
| Out: `dir_body`, `save_gaps`, `steps` of a stop, `raised_prio`, `ran_at_stop`, `longest` meter, poll meter, `zstd_selftest`, `dir_save_asked`, `dir_update_asked`, `start_stages`, sampler | none | byte search. `savegap` is left only as `look` and `look_same`, the save's looks at the stop; `longest` only as `zip_longest` and `longest_stretch_ms`, as in 0.161.0 |
| Out: `torstopat`, `torstopcase`, `torstopoff`, `torstopprof`, `stoptrace`, SG141, SG150, SG169, SG170 | none | byte search. `stop_at` is a function of Arti's parser, as often as in 0.161.0 |
| Out: Guard comparison of #171 | none | byte search (`guards_same`, `lab_same`) |
| Out: `sgtor_threads_reap_off`, `_reaped`, `_left`, all `sgtor_lab_*` | none | byte search; the build script refuses the exports |
| Found: `LAB_SAVE_NOW` (#158, flag of the forced save; also in 0.161.0) | **was in, now gated** | 1 in the first build, 0 in the second |
| In: fixes of #171 | `client_let_go`, `take_back`, `last_write` | symbols |
| In: row `state_last` | only for a failed last write | source |

**Link check:** rc 0, no undefined reference, no multiple definition. `__wrap_pthread_create`, `_join`, `_detach` are in the image. `simplego_tor_need`, `simplego_tor_stopped` and
`simplego_tor_region_wipe` are defined in the component's library; the link-check program calls neither of the first two, so the linker leaves them out of its image.

The branch is one line group ahead of r171a: the gate of `LAB_SAVE_NOW`. It changes nothing in the lab profile.

## 8. Failures and limits

- The first smoke run S171 was broken off by me: a stop aimed at `guards_load` after READY never fires. S171b replaced it; neither is counted.
- The aimed stops in `first_circuit`, `relay_connect`, `dir_stored` and READY start without the load, which comes on shortly before the stop (as #169 and #170).
- V171 waited 900 s for READY and then went on; both of its stops were already made.
- Budget: 9 cold starts (one boot) of 12, 3 boots booked (270 in total).

## 9. End state

COM8: r113a, installed with `--hold`. Final image: `D:/t171/r171a` (app, ELF, bootloader, partition table, sdkconfig). Lab patch: `experiments/arti-p4-desk/lab/lab171.patch` (from #170's lab state; it applies cleanly).
Backup of the lab with all refs: a verified bundle in the private folder. This run's other build output is deleted.
