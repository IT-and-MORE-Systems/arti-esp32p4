# #174: the long run on the desk board

2026-12-25, 10:02 to 2026-12-26, 08:00. Desk board COM8, image r172e (the sources of archive 0.172.0), app SHA-256 `cd7014b07d261de164c445cbfb11fd79cc6777b5a13914514439e0c64b0d1c52`.
What "clean" means was committed before the run ([174-definition.md](174-definition.md)) and not changed.

**This is evidence for the desk board, not proof for the Phone.** The Phone has another core, another display and another load.

## 1. Result

- **149 of 152 counted cases are clean.** Without load all 76, under load 73 of 76.
- **Every cold start (61) and every cycle of stop, wipe and start (80) is clean.** The three cases that are not clean are refreshes under load, each with another cause.
- **No first onion open failed.** The lab's early open, the true first one, took 3.7 s without load and 15.2 s under load (medians); the slowest of 165 took 35.5 s. The Phone's 120 s did not happen here.
- **Found beside it:** under load, a refresh that runs while the messenger makes its first connection can break that connection's TLS handshake. The relay was then online only after 177 to 314 s instead of 35 to 70 s (section 5). The onion open itself had worked.
- The run ended by itself at 08:00:11: Tor stopped, wiped, board idle, no runner process left. One boot for the whole 22 hours: no panic, no reset, no integrity error, no pause, no invalid case.

| Case | Load | Clean | Not clean | Invalid | Not due (not counted) |
| --- | --- | --- | --- | --- | --- |
| Cold start | no | 32 | 0 | 0 | - |
| Cold start | yes | 29 | 0 | 0 | - |
| Refresh | no | 4 | 0 | 0 | 1 |
| Refresh | yes | 4 | **3** | 0 | 0 |
| Cycle | no | 40 | 0 | 0 | - |
| Cycle | yes | 40 | 0 | 0 | - |
| **All** | | **149** | **3** | **0** | 1 |

50 more starts and stops only connected two cases (25 warm starts, 25 stops). They are not counted; all were clean by the same rules.
How far the numbers carry: 61 or 80 clean cases in a row still allow a true failure rate of up to about 5 % or 4 % (95 % confidence). Eleven refreshes are few.

## 2. The cases that are not clean

| Case | What failed | Cause |
| --- | --- | --- |
| 54, 14:48, full refresh, load | 4 blocks refused (12,208, 19,680, 10,496 and 20,992 B); all four went to memory outside the region and were given back | **Region full for a moment.** It happened within the 31 s in which the new directory took the old one's place. The region's peak was 7,645,560 of 8,000,000 B, the highest of the run. At the last refusal the largest free block was 16,384 B. The refresh was used and saved |
| 153, 01:45, full refresh, load | the newer directory was in use but not saved within 20 minutes | **Free memory in pieces.** The save asks for a free block of 262,144 B. The largest was 258,328 B, 3,816 B short, from the swap to the end of the case, while 2.6 to 2.9 MB were free in all. The save was put off at least 21 times |
| 172, 04:50, refresh, load | the newer directory was in use but not saved within 20 minutes | **The save waited about 900 s behind a second refresh.** Tor had begun a refresh by itself at the start, and the runner asked for another. The second one found nothing newer and kept asking. The save then began, and its first part (281 s under load) was done when the runner's limit of 1,200 s ended the case |

- Case 172 is a known point of #172 (a save can wait up to 15 minutes). With a longer limit it would probably have been saved; only the compact part was missing, which took 33 to 76 s in the other saves under load. It stays NOT CLEAN, because the save was not complete.
- If Tor stops in the state of case 153 or 172, the next start loads the directory before it. Nothing is lost, but the refresh has to be done again. Here a cold start followed, so this was not tried.

**Case 37 is "not due" by the committed rule, but not a good one.** 12:45, no load: 36 consensus requests in 4 minutes, none brought anything newer than the directory of 10:00 UTC. A cold start 15 s later got the one of 11:00 UTC at once, so a newer one existed.
The image has no row for the caches' answers. **Cause unknown.** Counted as not clean, the refreshes would be 8 of 12.

## 3. First onion open

The lab opens an onion connection of its own 0.1 s after READY. The Phone has nothing like it, so **this early open is the true first open after a start**. The core's own open comes after it and shares its descriptor and circuit.
Times in seconds, from the begin of the open until it works. Opens belong to their start here, not to the runner's case.

### 3.1 The early open (the true first one)

| After | Load | Opens | Failed | Median | 90 % within | Slowest | Over 20 s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cold start | no | 32 | 0 | 3.7 | 4.9 | 6.8 | 0 |
| stored directory (warm) | no | 50 | 0 | 3.6 | 5.2 | 7.7 | 0 |
| cold start | yes | 29 | 0 | 21.2 | 31.4 | 33.8 | 16 |
| stored directory (warm) | yes | 54 | 0 | 13.9 | 20.2 | 35.5 | 6 |
| **All** | **no** | **82** | **0** | **3.7** | **5.0** | **7.7** | **0** |
| **All** | **yes** | **83** | **0** | **15.2** | **26.0** | **35.5** | **22** |

All 165 worked at the first try. One more start (case 126) has no result: the runner stopped Tor 10.6 s after the open began. That is a fault of the runner, not a failed open.

The slowest ones, and what ran beside them:

| Case | After | Load | Total | To the descriptor | Introduction and rendezvous | Beside it |
| --- | --- | --- | --- | --- | --- | --- |
| 21 | warm | yes | 35.5 | 17.6 | 17.9 | Tor 42 % and display load 48 % of the CPU, idle 1 %; descriptor fetched twice |
| 103 | cold | yes | 33.8 | 30.5 | 3.4 | Tor 48 %, load 42 %, idle 0 %; two failed connections to a Guard; descriptor fetched twice |
| 79 | cold | yes | 33.1 | 18.0 | 15.1 | Tor 45 %, load 45 %, idle 1 %; last microdescriptors; one failed connection to a Guard |
| 124 | cold | yes | 31.4 | 11.1 | 20.3 | Tor 44 %, load 45 %, idle 1 %; last microdescriptors |
| 53 | warm | yes | 27.7 | 9.8 | 17.8 | Tor 50 %, load 42 %, idle 1 %; a refresh |
| 89 | warm | no | 7.7 | 2.4 | 5.3 | nothing seen |
| 160 | warm | no | 6.8 | 3.3 | 3.5 | nothing seen |
| 68 | cold | no | 6.8 | 3.4 | 3.4 | last microdescriptors |

Under load no part stands out: with an idle share of about 1 %, both halves take roughly 3.5 to 6 times as long as without load.

### 3.2 The core's own first open

| After | Load | Opens | Failed | Median | 90 % within | Slowest |
| --- | --- | --- | --- | --- | --- | --- |
| cold start | no | 32 | 0 | 2.8 | 4.1 | 5.3 |
| stored directory (warm) | no | 50 | 0 | 2.9 | 4.4 | 7.1 |
| cold start | yes | 29 | 0 | 12.4 | 25.2 | 31.7 |
| stored directory (warm) | yes | 54 | 0 | 10.8 | 15.5 | 25.2 |

- These times look better than a Phone would see: the early open has already done part of the work. In 27 of 83 opens under load the descriptor was there before the core asked, and those took 2.0 s (median).
- It begins 0.4 to 2.5 s after READY without load, and up to 37 s after READY under load.
- The slowest are the same starts as above (103: 31.7 s, 50: 26.1 s, 28 and 53: 25.2 s; without load 89: 7.1 s), with the same things beside them. Case 50: Tor 49 %, load 42 %, last microdescriptors. Case 28: Tor 48 %, load 44 %.
- One row was cut by another one (case 81, no load); its time, 2.5 s, was read by hand. It is in the table.
- 120 more onion streams, each with its own isolation, were opened during the cycles: all worked, median 4.6 s, slowest 20.9 s.

## 4. Times and growth over the run

| | No load | Load |
| --- | --- | --- |
| READY after a cold start, median (slowest) | 96 s (147) | 359 s (386) |
| READY with the stored directory, median (slowest) | 25.6 s (57.8, the first boot) | 126.6 s (144.4) |
| Stop in a cycle, median (slowest) | 0.82 s (1.01) | 1.40 s (2.21) |
| Stop after a cold start, median (slowest) | 1.18 s (1.37) | 1.57 s (2.00) |
| Save complete after READY of a cold start, median (slowest) | 61 s (63) | 429 s (705) |

- Every stop was within its limit (2 s without load, 3 s under load). Three under load took longer than 2 s: 2.21, 2.03 and 2.002 s. The last state write was ok, the wipe intact and the Guards the same every time.
- **Three slow cold starts without load** (143 to 147 s): twice the first cache sent a consensus older than the device's floor. It was refused and the next cache asked, as it should be. Once a directory request timed out.
- **Two slow saves under load** (672 and 705 s): 10 and 13 microdescriptors never came, so the save waited for them up to its limit, as designed.

Growth, over 166 starts in one boot:

| | Begin | End | Reading |
| --- | --- | --- | --- |
| Blocks left after a wipe | 461 | 727 | grew until about case 31, then flat (717 to 740 after cold starts and connecting stops) |
| Bytes left after a wipe | 87 KB | 93 KB | 76 to 81 KB from case 31, 83 to 87 KB from case 77, 92 to 94 KB from case 179; 117 to 135 KB after most sessions with a refresh, gone at the next stop. **Not flat; cause unknown** |
| Internal RAM free at a start | 252,532 B | 233,164 B | one step of 19 KB when the lab's load was switched on for the first time, then flat (232,712 to 233,252) |
| READY with the stored directory, no load | 24.4 s | 25.6 s | one step after the first hour, then flat |
| Stops, median of a loaded block | 1.49 s | 1.51 s | flat |

- Lowest internal RAM of the boot: 212,932 B. All leak counters stayed 0.
- 166 task watchdog lines, 165 of them under load: the load leaves the idle task no time. They only print.

## 5. Found beside it: relay online late when a refresh runs

After the onion open the messenger still has to do its TLS handshake and its login over that connection. "Relay online" is the time from READY until that is done.

| After | Load | Refresh begun before that | Starts seen | Median | Slowest |
| --- | --- | --- | --- | --- | --- |
| cold start | no | no | 32 | 7.5 s | 12.5 s |
| warm | no | no | 50 | 7.2 s | 11.9 s |
| cold start | yes | no | 29 | 52.2 s | 69.7 s |
| warm | yes | no | 23 | 43.4 s | 68.4 s |
| warm | yes | **yes** | **5** | **201 s** | **314 s** |

| Start | Refresh begins after READY | Handshake failed at | Relay online |
| --- | --- | --- | --- |
| 25 | 36 s (asked by the runner) | - | 48 s |
| 53 | 6 s (Tor by itself) | 157 and 232 s | 314 s |
| 98 | 31 s (runner) | 88 s | 177 s |
| 120 | 32 s (runner) | 210 s | 242 s |
| 171 | 7 s (Tor by itself) | 96 and 172 s | 201 s |

- In four of these five starts the onion open worked after 12 to 28 s, but the TLS handshake over it ended with a socket error (wolfSSL -308) and was begun again. Without a refresh beside it no handshake failed in the 52 loaded starts that were followed until the relay was online.
- **Limits of this:** five starts, not planned for; no such start without load; 27 loaded warm starts were stopped before the relay was online, because the runner waited only for the onion open. Why the handshake breaks is not known. Tor's and the load's CPU shares were about the same with and without the refresh.
- **It could be what the Phone saw** (120 s failed, then 77 s): a start with an older stored directory begins its refresh right after READY, beside the first connection. That is an assumption. A Phone log with the refresh and the TLS rows would show it.

> **Correction (#175, 2026-12-26).** The sentence above does not hold; it stays here as it was written. On the Phone the onion `stream_open` *itself* ended with a timeout after exactly 120.0 s, twice, and the second open
> took 77 to 79 s. That is not the broken TLS handshake of this section: here every onion open had worked, and only the handshake over it broke. One of the Phone's cases was a cold start without a stored directory,
> where no refresh is due. So this section must not be read as the explanation of the Phone's 120 s. Why the handshake breaks is known now: see [#175](175-first-connection.md), section 1.
> What can use up 120 s inside one onion open is in its section 4.

## 6. Limits and faults of the test tool

- **Two wrong verdicts while the run went on:** cases 3 and 13 stand as NOT CLEAN in the live files. Rows printed into each other had misled the reader. It was corrected in the first hour. All 203 cases were judged again from the raw log for this report, and a second plain text search agrees in every case. The corrections change how rows are read, not the rules.
- **The runner ended the wait for the open too early in two starts** (126 and 131): it took the relay-online row of the session before for the new one. In 131 the open worked, after the case had ended; [opens174.py](../../experiments/arti-p4-desk/opens174.py) counts opens by their start for that reason.
- 16 blocks in 22 hours: a loaded block took 85 to 115 minutes. 61 cold starts (at most 90 were allowed), 12 refreshes, 3 of them full. The refresh is missing in blocks 7, 9, 13 and 16: no moment for it came, or the run ended.
- Full refreshes always fell into loaded blocks, so there is none without load.
- The image has no rows for introduction and rendezvous, so they are given together, and none for the caches' answers. Its list of directory requests ends after 128 per boot.
- One place, one network, one relay, one night.

## 7. Next step (proposed, nothing was changed)

**First: a short measurement of the first connection beside a refresh.** Start with a directory that is one to two hours old, with and without load, about ten starts each, and follow every start until the relay is online. Once as it is, and once with the refresh held back until the relay is online (with a time limit).
If holding it back helps, it is a small change with a clear use for the Phone. At the same time, look in the Phone's log for a refresh and TLS errors beside the 120 s.

After that, in this order:

1. The save's need for one free block of 262,144 B (case 153). It missed by 3,816 B while 2.6 MB were free.
2. The refused blocks while a refresh swaps the directory under load (case 54).
3. A row for the caches' answers, so that a case like 37 can be explained.

## 8. End state

- COM8: r113a, installed with `--hold` after the identity check. The Phone's ports and checkouts were not touched.
- No build was made, so there is no build output to delete. r172e and the raw logs are kept, the logs in this assignment's private folder.
- Nothing was changed in Tor, the archive or the lab tree. Flash was never erased and the Guard state never touched from outside.
