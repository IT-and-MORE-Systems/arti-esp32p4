# #174: what "clean" means in the long run

Committed before the run starts and not changed afterwards. Image r172e (the sources of archive 0.172.0), desk board COM8.

## The definition (as given)

- **Cold start:** READY within 10 minutes without BLOCKED and without a retry of the whole start; nothing refused, nothing escaped; no panic or reset; its save complete; the stop after it as below.
- **Refresh:** the newer directory is in use and saved; nothing refused or escaped; no BLOCKED; READY kept. If the caches have nothing newer, the case is "not due" and is not counted.
- **Cycle:** `simplego_tor_stopped` within 2 s without load, within 3 s under load; last Guard state write ok; Guards the same after the start; wipe intact, `not_wiped` 0; READY again.
- Each case is CLEAN, NOT CLEAN or INVALID. INVALID is only for a fault of the test tool, the cable or the PC, with the reason and the proof. A failure in the Tor network is NOT CLEAN, with its cause named separately. Every case stays in the table.
- The first onion open is reported on its own and does not decide "clean".

## How each word is read from the board's rows

| Word | Row and rule |
| --- | --- |
| READY | the row `tor_ready` (Tor itself is ready). It comes before the first onion open. The status phase `ready` also needs the messenger's relay online, so it contains the first open; it is reported as "relay online" and decides nothing |
| within 10 minutes | from the start to `tor_ready`: at most 600 s. "READY again" in a cycle has the same limit |
| BLOCKED | a phase row `blocked`, from the start to the stop |
| retry of the whole start | a second `tor_start`, a `tor_failed`, or the directory manager's "Unable to download a usable directory. (We will restart ...)" before READY |
| refused, escaped | the region's counters `refused` and `escaped` grew during the case |
| panic or reset | a panic text, a stack fault, or a boot row that the runner did not cause |
| its save complete | `dir_saved` without an error in its slot part and its compact part, at most 1,200 s after READY |
| cold | the card was formatted, `dir_loaded` names no slot (or, if that row is cut, the start went to `dir_consensus` with `stored` 0). Without this proof the case is INVALID |
| newer directory in use | the valid-after time from the status row's directory age is later than before the request |
| saved (refresh) | `dir_saved` with that valid-after time or a later one, both parts without an error |
| READY kept | from the request to the save no phase of a start, no `off`, `link_lost` or `blocked`. `reconnecting` (the messenger's own stream ended) is noted and does not decide |
| not due | the directory in use is already the one of this hour, or every consensus answer after the request brought nothing newer |
| within 2 s or 3 s | `tor_stopped`: rc 0 and `ms` (from the stop call) at most 2,000, or 3,000 if the load is on |
| last Guard state write ok | `state_last` with `ok` true |
| Guards the same | the next `guards_same` row has no 0 (1: the same, -1: nothing to compare) |
| wipe | `region_wipe`: rc 0, `intact` 1, `not_wiped` 0, no thread alive |
| integrity error | a heap corruption text, `intact` 0, or a stored directory refused for its checksum or key (not: "no valid header", "no compact file") |

Starts and stops that only connect two cases (for example the warm start between a cold start and a cycle) are listed as "connector" with the same rules, and are not counted.

## The plan of a block

A block holds 4 cold starts, 1 refresh and 5 cycles. Blocks take the place of hours: under load four cold starts with their saves do not fit into 60 minutes. A block that needs longer is finished, not cut.

- Odd blocks without load, even blocks under the #115 load (`cpusample on`, `dispload on 3000 15000`).
- Every fourth block (4, 8, ...) asks for a full refresh, the others for a normal one.
- Three more onion streams, each with its own isolation, are open during the cycles in blocks 3, 4, 7, 8, ... That is every second block on average. In strictly every second block they would always or never meet the load.
- At most 4 cold starts in any 60 minutes, 90 in all; at most one full refresh in 60 minutes; no exit opens.
- A refresh is asked from minute 45 on, if the directory in use is older than this hour's.
- The run stays in one boot, except after a fault, so that growth can be seen.
