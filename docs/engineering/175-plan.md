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
