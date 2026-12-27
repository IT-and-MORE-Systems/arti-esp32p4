# #175: the plan of the board series

Committed before the run and not changed afterwards. One final image, r175b (app SHA-256 `288d19365b955403e24272c42a6f5af98f014e4cbd6cf7bbf727459bd9f05c11`), desk board COM8. Runner and reader: [series175.py](../../experiments/arti-p4-desk/series175.py),
built on #174's (`soak174.py`, `sum174.py`). The words of [174-definition.md](174-definition.md) hold where they fit.

## 1. Starts with a refresh that is due right after READY

- **The stored directory.** The runner keeps copies of directories the board itself saved (`sdkeep`) and puts one back before each start (`sdback`). A copy is used from 100 to 162 minutes after its valid-after time:
  the caches have a newer one, and it is never urgent (that begins at 170 minutes). Two are kept, so that the next one is there when the first is too old.
- **"Due right after READY"** is a lab switch (`tordue`): the wait for Arti's own random time (1 h 45 min to about 2 h 50 min after valid-after) is left out once. Everything after it is the ordinary refresh, with a diff if the cache has one.
- **The stored clock floor** stays where it is while these starts run (`torfloorstay`): a save would raise it above the copy, and the copy would then be refused, as it should be. It is never lowered.
  The floor in RAM and every check are unchanged. The switch is not in the archive.
- **Hold off** is a lab switch too (`torhold off`), so that one image shows both.
- 30 starts: under the #115 load 10 with the hold and 10 without, without load 5 and 5.

  | Block | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | Load | yes | no | yes | no | yes | no | yes | no | yes | no |
  | Order (H: hold, O: without) | HOOH | HO | OHHO | OH | HOHO | HOO | OHOH | H | HOOH | OH |

- Each start is followed until the relay is online **and** the newer directory is saved, then stopped and wiped.

| Word | Row and rule |
| --- | --- |
| relay online | the first phase `ready` or `dir_update` after `tor_ready`, in seconds after READY (as #174) |
| broken handshake | a line `SMP_TLS: TLS handshake failed` between READY and the stop |
| the refresh ran | the first consensus body (`dir_body`, kind 0) after READY |
| held | the row `refresh_hold` with its end: `connection`, `limit`, `urgent` or `stopped`. Longer than its limit: more than 120 s after READY |
| used | a cache's answer newer than the directory in use (`cons_answer`, `newer_s` above 0) |
| saved | `dir_saved` with a later valid-after time than the copy, slot and compact part without an error, at most 1,200 s after the refresh's body |
| not due | every cache said "not modified" for 240 s: the start is made again and stays in the table |

## 2. The other cases

- **Four full refreshes**, load yes, no, yes, no, at least an hour apart: a start from the copy, the relay online, three more onion streams (each with its own isolation), then `torupdatefull`, followed until the new directory is saved.
  The switch holds for one request, so it is given again (at most six times) if that request got no answer.
- **10 cycles** of stop, wipe and start: 5 without load, 5 under load.
- **3 cold starts under load**, the first one stopped in its first save. At most 6 cold starts in all, repeats included.
- **One stop while a refresh is held** (row `refresh_hold` seen, then the stop).
- **3 exit opens** to a public relay by its name. No other exit open.
- The kinds take turns as the copy's age allows: starts and full refreshes while it is usable, the others meanwhile.

## 3. Verdicts

CLEAN, NOT CLEAN or INVALID (a fault of the tool, the cable or the PC, with its reason), as in #174. A case is NOT CLEAN if one of these holds:
a panic or reset; a block refused or escaped; a region peak of 8,000,000 B or more; BLOCKED; a leak counter above 0; the stop later than 2 s (3 s under load) or not whole; other Guards than before;
no READY within 600 s; the relay not online; a refresh held longer than its limit; the newer directory not saved in time; with the hold: a broken handshake.
**Without the hold a broken handshake is a measured result, not a fault of the case.**

The archive's conditions are those of the assignment, part F, read from the same rows. They are not reinterpreted: a doubt is a question.

## Addendum, 2026-12-26 12:59: the same plan on r175c

r175b is out: 11 blocks refused in its first full refresh under load (case 17), one more in an ordinary refresh (case 21). Its 22 cases stay in the report as measured and do not count for r175c.
**r175c** (app SHA-256 `ba58b0ef3fbc7c1e4ad7695a1498ad01aa24c21e82b058f6895f1ed16512c7ee`) differs in two places: a new directory shares the old one's blocks of microdescriptor rows, and the save's list is in pieces of 16 KiB.
Plan, order, words and verdicts are unchanged and begin again at the first case. The run ends at 17:45 at the latest; what is not reached by then is reported as not done.

## Addendum, 2026-12-26 13:26: r175d is the final image

r175c passed its first full refresh under load (case 3). It was replaced because the cause of r175b's case 21 was understood only then: the save asked for its four large blocks again for each of its streams, for minutes, and a check before the save cannot cover that.
**r175d** (app SHA-256 `6e99a21dc1c35284409b4853467e7bfb579d88b5d06fcca15f181e508e5e6ccf`) keeps one deflate state for the whole save; the bytes written are the same. Nothing else changed. r175c's four cases stay in the report and do not count.
Plan, order, words and verdicts are unchanged and begin again at the first case, until 17:45 at the latest.

## Addendum, 2026-12-26 13:55: r175e is the final image, a new order (as assigned at 13:30)

The time limit is 23:00 now. **r175e** (app SHA-256 `6cbfb3b8cb8d87a0f2fb873ae07f8147a3e63d6255549fbcce309f34d2e3c090`) adds one repair to r175d: while Arti has not learned its circuit times, the wait for an onion service's answer comes from a base of 10 s, not 60 s. The assignment calls the final image "r175c"; that name was taken.
**Every counted case runs on r175e and begins at the first one.** The images before it stay in the report as measured: r175b (FAIL: refused blocks), r175c and r175d (replaced, no fault of their own seen).

| Cases, in this order of importance | Number |
| --- | --- |
| Full refreshes under load, three more onion streams open, at least an hour apart | 3 |
| Starts under load with the hold | 10 |
| Opens that lose one answer, times as on a new device: three with the change, one as stock and the open 5 s after it | 4 |
| Cold starts under load, the first one stopped in its first save | 3 |
| Cycles of stop, wipe, start: without load, under load | 5, 5 |
| The rest: starts without load with the hold (5), starts without the hold (1 under load, 1 without; r175b has two under load), a full refresh without load (1), a stop while a refresh is held (1), exit opens to a public relay (3) | 11 |

- They are mixed, so that a kept directory is never waited for; the order of importance decides if time gets short.
- **The lost answer** (lab switches, not in the archive): `tortimes new` starts Tor with Arti's times as on a new device; the stored ones are neither read nor written. `tordropanswer` drops one answer of the service. `torwait stock` waits as stock Arti does. CLEAN: all three opens with the change work inside 120 s, and the rows show that an answer was dropped in each.
- **At the very end, not counted for the archive:** one session with new times that is only connected, until Arti has learned them (at most 40 minutes): how long a new device needs.
- Budgets for r175e: 5 cold starts, 3 exit opens, one full refresh an hour. Verdicts as before.
- What is not reached is reported as not done, and then there is no archive.

## Addendum, 2026-12-26 16:16: r175f is the final image

**r175e failed in its case 9** (a full refresh under load, with the hold): 71 blocks refused, region peak 7,980,140 B, one broken handshake, the relay online after 166 s. Two causes, both in the lab's own code around the directory:

1. The directory in use still lacked 11 microdescriptors when its replacement was due. Arti then replaces it from inside that download, not in the download loop, so the hold did not see that refresh. It ran beside the first connection.
2. The refresh asked for afterwards waited for the start's save. That took 303 s, the wait ends at 300 s, and the refresh went on with the start's 2 MiB read-back cache instead of its own 512 KiB.

**r175f** (app SHA-256 `91f023a02c4ce41fba1e8d186409a09c623470ba0b8fb75be67d18096a259340`) repairs both, each with a host test that fails without it: a directory in use that is due ends its download and is replaced by the loop, and every refresh sets its own cache when it begins. Nothing else changed.

- **Every counted case runs on r175f and begins at the first one**, with the numbers, words, order and verdicts of the last addendum. The case that failed is kept in the form that failed (the start's own refresh, then a full one on request). r175e's nine cases stay in the report and do not count.
- **One change in the reader:** a save is measured from the last consensus body that came before that save began, not from the first body of the case. For r175e's case 9 the old way gave 1365 s, because the row of the first save was damaged on the serial line. Case 9 stays NOT CLEAN either way.
- Budgets anew for r175f: 5 cold starts, 3 exit opens, one full refresh an hour, counted from the last one on r175e.
- The time limit is still 23:00. What is not reached is reported as not done, and then there is no archive.

## Addendum, 2026-12-26 16:57: two starts of r175f are invalid, the image stays

r175f's case 3 (full refresh under load) is CLEAN and counts. **Cases 4 and 5 are INVALID and are made again:** they should have started from the 15:00 directory, but the copy held the one of 13:00, which had passed its end at 16:00. r175e's run had been cut in the middle of a case, and the runner's note of what is on the card was wrong from then on. An expired directory is replaced at once, without the hold, as it must be, so the two say nothing about the hold. Case 5 was cut.

- The reader now compares the directory that was loaded with the one the case wanted; another one makes the case INVALID.
- After a run that was cut, the runner does not trust its note until a directory has been loaded again.
- Order within the assigned importance: full refreshes and starts under load, the lost answers, cold starts, then the rest. Cycles and the lost answers fill the time in which no copy has the right age.
- The series may run until 22:30; the time limit of the assignment (23:00) stays.

## Addendum, 2026-12-26 18:09: cold starts step in when the caches have nothing newer

r175f's cases 21 and 22 (starts under load with the hold) are NOT DUE: the device's directory cache still had nothing newer than the 16:00 directory after 18:00 and answered 304 every time. Everything else in them was good (relay online after 34.7 and 39.8 s, no broken handshake), but a start without a refresh does not test the hold, so they do not count and are made again. Case 23 was cut by hand for this change and does not count.
After two such cases in a row the next cold starts are made first. The number of cases does not change. The runner's `tortimes stored` comes after the stop now (r175f's case 6 had the stored circuit times overwritten by the test's; see the report).

## Addendum, 2026-12-26 18:40: the third cold start now, copies from 80 minutes on

Two cold starts under load are CLEAN (cases 24 and 25). They formatted the card, and the only copy now is the 18:00 directory. The third cold start is made at once. A copy may be used from 80 minutes after its valid-after instead of 100; a start whose caches have nothing newer yet stays NOT DUE and is made again. The series may run until 22:38.
