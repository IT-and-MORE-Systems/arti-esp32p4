# #175: the first connection beside a refresh, two memory points, rows for the next case

**No archive 0.175.0. 0.172.0 stays pinned.** One condition of the assignment does not hold on the final image r175f: under load 23 of 26 stops were done within 2 s (88.5 %, asked for were 90 %). None took longer than 2.13 s. Every planned case was made, and all 37 that count are clean.

> **Added 2026-12-27:** the [night run #176](176-night-run.md) decided this with 60 more stops: 81 of 86 within 2 s. Case 9's situation was reached on the board six times and held. **Archive 0.175.0 is pinned**, built from r175f's sources. The text below is as it was on 2026-12-26.

**The answer to A1:** the relay ended the stream, by its own 60 s limit for a TLS handshake, because the core makes its connection on the `main` task at priority 1, below Tor and the display, and a refresh beside it takes the CPU time the handshake needs.

| What holds on r175f | |
| --- | --- |
| A2, the hold | 10 of 10 starts under load: relay online after 34 to 50 s, no broken handshake. Without the hold, same image: 176.5 s, one broken |
| B and C, memory | 3 of 3 full refreshes under load with three more streams: nothing refused, region peak at most 6.99 MB, saved after 614 to 638 s |
| The Phone's 120 s | reproduced (120 s, then 72 s more); with the change three of three opens work after 35 s |
| Cold starts under load | 3 of 3 |

| What does not hold, or is not shown | |
| --- | --- |
| Stops under load | 88.5 % within 2 s, not 90 % |
| The two repairs of r175f itself | proven by host tests. On the board the first was seen only in a case that does not count (4), the second not at all: no start's save took 300 s again |
| Every reconnect beside a refresh | can still break: that needs the core's priority (section 1), for the Phone chat |
| The board's learned circuit times | overwritten by a test of this run, against the assignment (section 5) |


## 1. A1: who ended the stream

**The relay did, 60 s after the stream had opened, because the device had not finished its half of the TLS handshake by then.** Read from the stream counters in #174's raw logs (rows `tor_res`, once a minute):

| Start | ClientHello written at | Relay's answer read from | What the relay sent last | Seen at the stream's age |
| --- | --- | --- | --- | --- |
| 53, first try | 34.5 s | 35.5 s, the rest not before 84.4 s | 24 B at 60.4 s, then an orderly end | 95.6 s |
| 120, first try | 16.0 s | 17.4 s, the rest not before 104.6 s | 24 B at 61.0 s, then an orderly end | 107.4 s |
| 98, first try | 6.4 s | 7.8 s, the last read at 16.6 s | nothing yet at 52.2 s | 52.2 s |
| 25 (the good one) | no counter row in the short time it needed; relay online after 48 s | | | |

- **24 B is one encrypted TLS 1.3 alert** (5 B header, 2 B alert, 1 B type, 16 B tag), and the end that followed was orderly (`CLOSED`: the relay's own END), not a lost circuit (`ERR_IO`). The relay's software gives a TLS handshake 60 s and then closes the connection (its public source, `tlsSetupTimeout`).
- **It was not the core's own timeout:** that one ends as wolfSSL "want read" (2), not as -308. -308 is what the core reports when the stream says closed or broken.
- **Moved:** 204 B out (ClientHello) and 1,339 B in (the relay's whole half), then nothing. The device's 74 B never went out. Both had arrived within 1 to 2 s; the rest of the time the device was computing or waiting for the CPU.
- 171's two handshakes fell between two counter rows (its opens were at 14.4 and 103.5 s, the ends at 97.5 and 173.9 s after READY); they fit the same picture, but have no counters of their own.

**Why the device was so slow: the priority of the task that connects.** The core makes its first connection, and every reconnect, on the App Task, which is ESP-IDF's `main` task: **priority 1**, pinned to CPU 0 (the board's own task list; the core's source says the same).
Above it run Tor's threads (3) and the display load of the test (3 and 4). With the load on, the idle share is about 1 %, so `main` gets what is left over. A handshake needs a few seconds of pure computing (X25519, Ed448 or Ed25519, wolfSSL without assembler).
Without a refresh this takes about 25 to 30 s under the load. A refresh adds the decoder (priority 3, about 20 % of both CPUs), the diff and the parse, and then 60 s are not enough.

**For the Phone chat** (the core is read only here, nothing was changed):

- `smp_app_run()` connects on the caller of `simplego_core_run()`, by the source the `main` task, priority 1 (`smp_tasks.h`: "App logic: main task priority (not configurable here)"). `smp_tls_open_ex()` does all of the handshake's computing there.
- The core's own network task has priority 7, but it only takes over once the connection stands.
- **The complete repair is one of these two:** raise the calling task above Tor (4 or more) while it connects, or connect on the network task. Tor cannot do it: its threads would have to go below priority 1, and a download would then stand still under a busy screen (measured in #115).
- Until then every reconnect beside a refresh can break the same way, also long after READY. The hold of section 2 protects the first connection after a start only.
- The relay's 60 s run from the moment the stream opens, also while the device has not sent anything yet (start 53: 34.5 s before the first byte).

## 2. A2: a refresh that can wait lets the first connection go first

- **What it does.** After a start, a refresh that is due waits until a connection stands, at most 118 s after READY (120 s less two looks of a busy device). It waits in the download loop before its request, and holds nothing meanwhile: neither the save nor the refresh has a turn then, so nothing can wait in a circle.
- **The sign that a connection stands: the relay has answered three times** (its first bytes after something the device wrote), or twice and 10 s have passed. For the messenger the first answer is the relay's half of the TLS handshake, the second its hello, the third the answer to the login.
  The proposed sign, "data both ways for a few seconds", is true in the middle of the handshake: exactly there the connections of #174 were lost. It is counted in the transport, so the Phone needs no change. It holds for onion and exit streams.
- **Never held:** a directory that is unusable, below the floor or within 600 s of its end (the rule of #172, asked again at every look).
- **Both kinds:** Tor's own refresh and one that is asked for. One that is asked for while another waits is the same one (in #174's case 172 it was made a second time).
- **A stop** ends the wait at the next look (0.25 s).
- **A second way in, found on the board (r175e, case 9).** A directory that still lacks some microdescriptors when its replacement is due was replaced from inside that download, as in stock Arti, and not in the loop where the hold is. The refresh began 2.3 s after READY; the first connection broke once and stood only after 165 s.
  Now such a directory, if it is in use, ends its download, and the loop replaces it like any other. What it lacks is not fetched any more; its replacement brings its own list. A directory that is not usable is still replaced at once.
- Rows (also in the product, counts and times only): `first_connection` (when it stood) and `refresh_hold` (when it began to wait, how long, and why it went on: connection, limit, urgent, stopped).

## 3. B and C: the two memory points

### 3.1 The save's 262,144 B (case 153)

**Its largest single block is 85,196 B** (its deflate state; 86,016 B as the board's heap gives it), measured on the host for every request of 16 KiB or more and on the board with a new column in the lab's activity rows. The compact part's is 32,772 B. Nothing in a save needs 256 KiB.

- **Gate:** a free block of 98,304 B (it was 262,144 B) and the same free total as before, 1,572,864 B.
- **And all of a save's blocks must have a place at once.** The largest block alone says little: a save holds about 45 blocks, 1.1 MB in all. The region's 64 largest free blocks are looked at, and the save begins only if each of its blocks fits, with an eighth to spare.
- **The list of microdescriptors is in pieces of 16 KiB** (64 KiB before). In r175b's case 17 ten blocks of 64 KiB had no place for more than ten minutes, with 2.5 MB free.
- **One deflate state for the whole save.** It was made anew for each of about 150 streams, four blocks of 64 to 85 KB every time, for minutes. A check before the save cannot cover that: r175b's case 21 refused one of them in the middle of a save. The bytes written are the same.

### 3.2 Refused blocks at the swap (case 54)

**What is alive at the peak** (r175b's case 17, a full refresh under load; finer labels than #174 had):

| | r175b | Of that |
| --- | --- | --- |
| both directories: relay rows and tables | 2.20 MB | the old one's go only when nothing uses it any more |
| the old directory's microdescriptor rows | 0.78 MB | |
| **the new directory's microdescriptor rows** | **0.78 MB** | **a copy: nearly all are the same rows** |
| both rings of onion directories | 0.55 MB | the new one is built while the old one is in use |
| circuits, channels, streams | about 1.5 MB | |
| everything else, thread stacks | about 1.8 MB | |

- **Repair: the new directory shares the old one's blocks of rows** instead of copying them. A block is copied, with its wanted rows only, once more than an eighth of it is unused, at most six blocks at one refresh, so the unused ones go bit by bit.
- On the host, 20 refreshes in a row with a real directory: 18.6 million answers compared with stock Arti, no difference. Beside the old directory a refresh took 19 to 96 KB instead of about 800 KB; at most 10.4 % of the rows were unused.
- Also gone: a list of all usable relays (146,096 B in one block) at every refill of the vanguards and the Guard sample. The draw is the same, number for number.

### 3.3 A refresh with the start's cache (r175e, case 9)

- **71 blocks were refused**, 40 of them seen one by one: half by the decoder (4 KiB), half by circuits (5 to 21 KB). Region peak 7,980,140 B. The decoder held 2.12 MB of read-back blocks.
- A start decodes its consensus with a cache of 2 MiB, because no directory is live yet; a refresh takes 512 KiB (#158). The board made the change when the start's own work was released. That start's save took 303 s, and a refresh waits for that work for 300 s at most (#153). It went on by the limit, with the start's cache.
- **Repair:** a refresh sets its own cache when it begins, whatever let it go on.

### 3.4 Region at the swap, full refreshes under load, three more onion streams open

| Image, case | Region peak (B) | Largest free block just before the swap | After it | Smallest of the whole case | Refused |
| --- | --- | --- | --- | --- | --- |
| r175b, 17 | 7,623,408 | 86,016 | 249,856 | 86,016 | **11** |
| r175c, 3 | 6,861,492 | 499,712 | 294,912 | 294,912 | 0 |
| r175e, 4 | 7,045,544 | 917,504 | 835,584 | 835,584 | 0 |
| r175e, 9 (section 3.3) | 7,980,140 | 655,360 | 704,512 | 5,632 | **71** |
| **r175f, 3** | 6,933,864 | 933,888 | 573,440 | 335,872 | 0 |
| **r175f, 20** | 6,987,920 | 704,512 | 286,720 | 286,720 | 0 |
| **r175f, 27** | 6,880,808 | 868,352 | 638,976 | 217,088 | 0 |
In r175f's three, the streams were open and alive before the request, and still after the save (rows `xlist`). Read from the region's rows, one every 30 s; the peak is exact, the free blocks are those of the nearest row.

## 4. D: rows, and what can use up 120 s in one onion open

- **`stream_open` has `steps` now** (product too): per step [tries, ms in all, of that waiting for a circuit]. The steps are `descriptor`, `rendezvous`, `introduction` and `answer` (the service's answer at the rendezvous point). `at` and `at_ms`: which step was running when the open failed, and for how long. `tries`: tries of the open itself (exits: up to 3).
  `joined`: another open had begun this connection. `reused`: it was there already. No names and nothing that stands for a relay.
- **`cons_answer`, lab only:** each cache's answer to a consensus request (cache number, status, how much newer than the directory in use). **It explains #174's case 37:** seen again in the trial of this image: the device asks the same two or three caches again and again, and as long as those have nothing newer each says "not modified" (304).
  A cold start asks other caches first and can get the new one at once.
- A correction note is in section 5 of the [#174 report](174-long-run.md).

**What can use up 120 s inside one onion open** (from the source):

| Wait | Before Arti has learned its times | With a learned base of 5 s |
| --- | --- | --- |
| the service's answer after a good introduction (RENDEZVOUS2) | **485 s**; a single-hop service **195 s** | 40 s; 16 s |
| a first part of a circuit, if none is in stock | 60 s | 5 s |
| its last step to an HsDir or an introduction point | 40 s | 3.3 s |
| the descriptor's request, or the introduction's acknowledgement | 40 s each | 3.3 s |
| the rendezvous point's acknowledgement | 30 s | 2.5 s |
| a connection to a Guard | 10 s | 10 s |

- Arti starts with 60 s for a three-hop circuit and uses its own times only from 100 finished circuits on. The other waits are multiples of it. A slow device does not lengthen them.
- A second try inside the same open (Arti makes up to six) comes in time after a dead HsDir or introduction point, but **never after a missing answer**: that wait alone is longer than the open.
- **The attempt goes on after the caller's timeout:** it runs in a task of its own, and a later open with the same isolation joins it (`joined` in the row).

## 5. The Phone's 120 s: reproduced, and one wait made shorter

The sum is the coordinator's: 120 + 5 + 77.4 = 202.4 s and 120 + 5 + 79 = 204 s on the Phone, against Arti's 195 s for the lost answer of a single-hop service plus the steps before it. **A host test with Arti's own state machine and connect code, in virtual time, shows it** (times not learned, single-hop service, one answer dropped, each open given up after 120 s, the next one 5 s later):

| Case | Stock | With the change |
| --- | --- | --- |
| single-hop service, one answer lost | given up at 120 s; the second open joins and works at **195 s** | works at **32 s**, in the first open |
| the same, three answers lost | not measured | works at 97 s, in the first open |
| another service, one answer lost | the fourth open works at **485 s** | works at 80 s, in the first open |
| times learned (5 s here), one answer lost | 16 s | 16 s, unchanged |

- **The change:** only this one wait (`complete_rendezvous`), and only while Arti has not learned its times, comes from a base of 10 s instead of 60 s, a sixth of stock's: 32.5 s for a single-hop service, 80.8 s for another. If Arti doubles its base after many failures, this doubles with it. It is never longer than stock's. The number of tries, the choice of relays, the proof of work and every check are stock's.
- **Why 10 s is enough:** in 34 onion opens on the board the answer came after 0.1 s (median) without load and 0.4 s under it, the slowest after 1.8 s. The service builds its circuit on its own machine, so our load does not slow it.
- **That the Phone lost an answer is still an inference:** the numbers fit within 2 s twice, and the mechanism is shown. The Phone's own `stream_open` row will say it directly the next time (`at`: `answer`).

**How long a new device needs to learn its times** (one session on r175e, connected, no load, nothing else asked of it):

| Minutes after READY | 3 | 6 | 12 | 18 | 24 | 30 | 38 to 39 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Circuits counted (Arti needs 100) | 18 | 22 | 37 | 49 | 63 | 78 | 100: learned |

- **About 39 minutes.** Until then the base is 60 s; at the hundredth circuit it was 0.6 s at once. A device in heavier use builds more circuits and is quicker; one that is switched on for a few minutes at a time needs several sessions.
- **The learned times survive.** The desk board's stored ones (1,000 circuits, base 2.1 s) were there again after every stop, cold start, restart and installation of this run, until a test overwrote them (below). They are part of Arti's state, not of the directory. **An unfinished count survives as well:** 43 circuits at a stop were 43 at the next start, then 53 and 53, 64 and 65 (r175f, cases 6 to 9).

**On the board** (r175f, case 6, no load, times as on a new device, one answer dropped in each connection by a lab switch):

| Open | Result | The answer's step |
| --- | --- | --- |
| 1, with the change | works after **34.8 s** | 2 tries, 32.7 s |
| 2, with the change | works after **35.0 s** | 2 tries, 32.6 s |
| 3, with the change | works after **34.8 s** | 2 tries, 32.7 s |
| 4, waiting as stock Arti does | **TIMEOUT at 120.0 s**, waiting for the answer for 118.4 s | 1 try |
| the open 5 s after it | joins the same connection, works after 72.0 s more | 2 tries, 195.2 s |

- The last two are the Phone's picture: 120 + 5 + 72 = 197 s here, 202 and 204 s there.
- The Guards were the same afterwards. **The stored times were not left alone, against the assignment:** the runner switched back to them before the stop, and the stop's last write put the test's 43 circuits in the place of the board's 1,000 (the learning session above had done the same with its 100). An error of the test, not of the archive: these switches are not in it. The runner switches back after the stop now.
  The board's old times are gone; nothing was written back from outside, and Arti counts again by itself. The cases after this one began with an unfinished count, as on a rather new device.

## 6. The board series

Runner and reader: `experiments/arti-p4-desk/series175.py`; the plan with all its changes, each committed before the run went on: [175-plan.md](175-plan.md).

### 6.1 The images

| Image | App SHA-256 | Cases | Outcome |
| --- | --- | --- | --- |
| r175b | `288d1936...` | 21 | **FAIL**: 11 blocks refused at a full refresh (17), 1 in a save (21) |
| r175c | `ba58b0ef...` | 3 | replaced: the cause of r175b's case 21 was understood only then |
| r175d | `6e99a21d...` | 4 | replaced: the answer wait of section 5 was added |
| r175e | `6cbfb3b8...` | 9 | **FAIL**: 71 blocks refused, one broken handshake (9; sections 2 and 3.3) |
| **r175f** | `91f023a0...` | see below | the final image |

### 6.2 r175f

| Cases | Planned | Clean | |
| --- | --- | --- | --- |
| Full refresh under load, three more onion streams | 3 | **3** | section 3.4 |
| Start under load, with the hold | 10 | **10** | relay online: median 36.6 s, slowest 49.7 s; refresh saved after 446 to 500 s |
| Start under load, without the hold | 1 | 1 | relay online after 176.5 s, one broken handshake |
| Lost answers (four opens) | 1 | 1 | section 5 |
| Cold start under load | 3 | **3** | one stopped in its first save; READY after 356 to 391 s |
| Cycles, without and under load | 5, 5 | 5, 5 | |
| Exit opens to a public relay | 3 | 3 | 1.4 to 7.9 s |
| Start without load, with the hold | 5 | **5** | relay online after 6.5 to 8.5 s; refresh saved after 65 to 67 s |
| Start without load, without the hold | 1 | 1 | relay online after 9.9 s |
| Full refresh without load, three more onion streams | 1 | 1 | peak 6,576,036 B, saved after 103 s |
| Stop while a refresh is held | 1 | 1 | the hold ended as `stopped`, stop 1.2 s, wipe whole |

- **Not counted, and why:** case 4 (INVALID) and case 5 (cut) started from an expired directory, an error of the runner. Cases 21 and 22 (NOT DUE): the hold worked, but the directory cache had nothing newer, so no refresh followed. Case 23 was cut by hand to change the order.
- **With and without the hold, all images** (starts under load, refresh due at once):

| Hold | Image | Starts | Relay online after | Starts with a broken handshake |
| --- | --- | --- | --- | --- |
| yes | r175f | 10 | 34 to 50 s | 0 |
| yes | r175e | 4 | 35 to 58 s | 0 |
| yes | r175d | 1 | 34 s | 0 |
| yes | r175b | 2 | 36 and 55 s | 0 |
| no | r175f | 1 | 177 s | 1 |
| no | r175e | 1 | 191 s | 1 |
| no | r175d | 1 | 186 s | 1 |
| no | r175b | 2 | 173 and 191 s | 2 |

  r175e's case 9 is not in this table: its refresh went round the hold.

### 6.3 Stops

| | Stops | Within 2 s | Slowest |
| --- | --- | --- | --- |
| without load | 15 | 15 | 1.27 s |
| under load | 26 | 23 (88.5 %) | 2.13 s |

- The three slower ones: 2.12 s (case 19, a stop with several streams used before it), 2.13 s (29, 0.35 s more than usual until the last thread was gone) and 2.05 s (37, 0.25 s more at the very beginning). No common step.
- Without the three cases that do not count it is 20 of 23. Extra stops only to reach the 90 % were not made.
- The images before: r172e 31 of 32 under load.

### 6.4 The conditions for the archive

| Condition | Result |
| --- | --- |
| last state write good, Guards the same, wipe whole after every stop | holds |
| no panic, no BLOCKED | holds |
| refused 0, escaped 0 in every case; region peak below 8,000,000 B; internal RAM flat; leak counters 0 | holds: 0, 0; 6,987,920 B; 230.3 to 230.7 KB at every start after the first load; 0 |
| with the hold no broken handshake in the 15 starts, no refresh held longer than its limit | holds: 0 in 15; the longest hold ended 47.2 s after READY (limit 118 s) |
| every refresh used and saved within 20 minutes | holds: at most 638 s |
| without load every stop within 2 s | holds: 15 of 15, slowest 1.27 s |
| **under load at least 90 % of the stops within 2 s**, none later than 3 s | **does not hold: 88.5 %**; none later than 2.13 s |
| the three opens with a lost answer work inside 120 s | holds: 35 s |
| the three exits open | holds |
| host suites pass | holds (section 7) |
| the Phone link check passes | holds, with an archive built from r175f's sources (not released, not pinned) |

## 7. Host tests

| Suite | Passed |
| --- | --- |
| tor-dirmgr | 77 |
| tor-hsclient | 12 |
| tor-netdir (two feature sets), beside the stock crate | 53, 52, 6 programs |
| tor-dirclient | 33 |
| tor-circmgr | 75 |
| tor-guardmgr (four feature sets) | 43, 65, 53, 65 |
| tor-persist (three feature sets) | 18, 28, 42 |
| p4-network, p4-tor | 7, 159 |
| run alone (stop tests) | 8 |
| C tests of the region | all |

- Every repair has a test that fails without it; each was tried that way.
- On r175f's code three suites failed once, while an image was being built beside them. tor-hsclient: two tests of this run used one table at the same time (test repaired, then 40 runs in a row). tor-dirclient and p4-network: checks of short times; both passed whole when run alone.

## 8. What comes next

1. **Decide about the stops.** Three of 26 were 53 to 127 ms too late. Either the rule stays, and the next run looks for these 0.1 s, or 0.175.0 is built from r175f as it is.
2. **The Phone chat:** the priority of the task that connects (section 1). It is the complete repair; the hold covers only the first connection after a start.
3. Case 9's situation on purpose on the board: a start's save that takes longer than 300 s, with a refresh behind it.


## 9. Where things are

- Lab patch of this run: `experiments/arti-p4-desk/lab/lab175.patch` (on top of #172's state).
- COM8: r113a, installed with `--hold` after the identity check. The Phone's ports and checkouts were not touched.
- The unreleased archive candidate and the final image r175f are kept outside the repository, with their SHA-256. `prebuilt/archive.cmake` is unchanged (0.172.0).
- Raw logs stay private: they hold relay names.
