# #158: cold start refused for lack of room, full consensus refresh escapes, slow stop under load

Desk board COM8 only, 2026-12-20, 18:40 to about 20:20 by the PC clock (about 1 h 40 min of 3 h). Branch `feat/phone-19z5` (draft PR #45),
on top of #157 (195d06d). Lab (Arti tree `D:/t82`): `1c6d4e0` (r158a) and `e37c669` (r158b) on top of `74e7076` (r156a), diff in
[`lab158.patch`](../../experiments/arti-p4-desk/lab/lab158.patch). No merge, no archive. Captures stay private (runs `O158`, `P158`,
`O158b`, `P158b`, `S158`, `A158b`, `B158b`). 1 KB = 1000 B.

Method for each fault, in this order: 1) what demonstrably works, 2) the exact difference to the failing run, 3) which state changed.
Then the fix and the board proof.

| Fault | Cause | Fix | Board proof |
| --- | --- | --- | --- |
| A: cold start refused (C1) | **Proven: not a leftover and not fragmentation.** C1 ran on a fresh boot (wipes 0, largest free 7,077,888 before `dir_consensus`). The directory cache sent the consensus **uncompressed (3,606,883 B on the wire)** instead of x-tor-lzma (about 759 KB in every passing cold start). Arti decodes identity and deflate bodies as a stream, and the lab joined them into **one block of the body's size**: 3.6 MB in 32 KiB pieces plus a 3.6 MB block on top of the start's 1.1 to 1.3 MB does not fit in 8,000,000 B at all. The 4.95 MB "in use" was the body's own pieces | Such a consensus goes to a body file on the card piece by piece, the same `BodyFile` and the same streamed parse and checks as the x-tor-lzma body (#122). The (b) sequence shows why the old path also fails after earlier starts in one boot: about 300 small blocks survive a stop and a wipe, and the largest free block falls to 1.3 to 1.9 MB | (b) cold start in the same boot after 2 stop/wipe/start cycles, a stop, a wipe and `sdformat16`: before `dir_consensus` used 993,152 B, largest free **1,900,544 B**; READY, save done, **0 refused, 0 escapes**. The identity path itself was **not exercised on the board** (all caches sent x-tor-lzma); host test only: **INCONCLUSIVE on the board** |
| B: full refresh escapes | **Proven.** The 262,144 and 131,072 B requests are stock Arti's path selection (`NetDir::pick_relay`): it collects every usable relay into a `Vec<Relay>` (16 B each on riscv32), which doubles to 16,384 x 16 = 262,144 B; it runs for every circuit. During and after a full refresh the live directory, the new one and the LZMA decoder's 2 MiB read-back cache leave the region's largest free block at 204 to 557 KB | `pick_relay` and `pick_n_relays` pick by row index (`Vec<u32>`, one block of exactly the row count): the same relays, the same order, the same weights, so the same random draws and the same relay (host test against a copy of stock's code). Once a directory is live the decoder's read-back cache is 512 KiB (2 MiB at a start) | r158a: 1 refused / 1 escape (27,548 B, at the peak 7,868,296, below the reserve). r158b: `torupdatefull` **0 refused, 0 escapes**, `rust_outside` 0 / 0 / 0, peak 7,520,308, the refresh got a newer consensus and saved it |
| C: stop under load 4.8 s | **Proven.** The save thread (`tor-dirsnap`) runs at FreeRTOS priority 0 (idle); under the #115 load (2 to 9 % idle) it reached its next chunk 1.76 s after the stop, and the session joined it before flushing the Guard state | A stop raises every thread that lowered itself to idle (save thread, the store's load) to Tor's priority; the session loop sees the stop within 50 ms (was 200), flushes the Guard state while the save ends, then joins it. New lab row `tor_stop.steps` | Under the #115 load: forced save stopped twice: **stop 1,470 / 1,532 ms, `tor_stopped` 1,513 / 1,773 ms**; #157's own case (cold start under load, stop 90 s after READY in the first save): **stop 1,440 ms, `tor_stopped` 1,869 ms** (#157: 4,781 / 5,327) |

New image names and SHA-256: r158a `bc523412d286e2997a193de585d269e75a79fc28717438d94307e57e96fbdbc5` (6,073,296 B, used for O158 and
P158), **r158b `96b854c444686e308869206dfc69afa206f19c29366c23f43f24c4a4fb35e51c`** (6,073,408 B, every later case).

## Fault A: cold start refused (C1)

### 1. What works
Every cold start that passed fetched the consensus as x-tor-lzma: #155 A (fresh boot) 758,997 B on the wire, #155 B 758,997,
#157 B three times 758,652 to 758,747. That body goes through the LZMA decoder thread straight into a file on the card (#122); no
block of 128 KiB or more is made for it. The region before `dir_consensus` on a fresh boot:

| Run | Image | Used | Largest free (TLSF class) | Blocks | Wipes |
| --- | --- | ---: | ---: | ---: | ---: |
| #155 A | r154a | 539,048 | 7,340,032 | 313 | 0 |
| #157 C1 | r156a | 771,852 | 7,077,888 | 1,702 | 0 |
| O158 (cold first boot, see Board) | r158a | 512,444 | 7,340,032 | 197 | 0 |

### 2. The exact difference in C1
- C1 was **not** on a boot where Tor had run before: `torphone warm 12288` rebooted the board after `sdformat16`, the region's
  `start` row shows wipes 0 and a largest free block of 7,077,888, as on every fresh boot.
- The consensus response was 3,606,883 B on the wire (`dl_trace.total`, the seven 2 s buckets add up to exactly this), the size of
  an uncompressed microdescriptor consensus, against about 759 KB as x-tor-lzma. Tor's directory caches choose the encoding; this
  one sent the text as is (identity; a deflate body would be about a third of it). The request was the same as always
  (`dirreq` row, the same Accept-Encoding).
- In the lab's `send_request` an encoding without a one-shot decoder (identity, deflate) goes through Arti's stream decoder into
  `read_body_inner`, which collects 32 KiB pieces and at the end joins them into **one block of exactly the body's size**
  (`try_reserve_exact`). The refused request (`start_ceiling_exceeded`: `refused_size` 3,606,883, `biggest_request` 3,606,883,
  `refused_largest_free` 2,883,584) is that join. The start check did nothing wrong: the ceiling is off (0); the region refused
  a real request, and the start stopped as for any refusal.

### 3. Which state changed
Only the response's encoding. The 4.95 MB peak is the start's 1.1 to 1.3 MB plus the body's own 32 KiB pieces (110 pieces, 3.6 MB);
the joined block would need another 3.6 MB: about 8.5 MB, more than the region. Not fragmentation, not a leftover. The 3.6 MB
contiguous need is real in the old code (the joined text is what tor-dirmgr parsed), and no start check could have let it pass.

### (b) a cold start after earlier starts, stops and wipes in the same boot (board, r158b, run A158b)
Sequence: warm board, `torarenastop` twice (stop, wipe, warm start), `torcancelat 0`, `torwipe`, `sdformat16`, `torstart` (cold,
same boot).

| Moment | Used | Largest free | Blocks (free) |
| --- | ---: | ---: | ---: |
| after the 1st stop and wipe | 98,092 | 1,343,488 | 497 (319) |
| after the 2nd stop and wipe | 41,280 | 1,900,544 | 494 (315) |
| right before `dir_consensus` of the cold start (`dir_loaded` row) | 993,152 | **1,900,544** | 1,865 (163) |
| (a) fresh boot, O158 | 512,444 | 7,340,032 | 197 (35) |

What holds the region in (b) and not in (a), by activity label after the wipe: `start` 216 to 218 blocks / 12.3 to 12.6 KB,
`circuit` 56 to 71 / 3.1 to 6.7 KB, `none` 36 / 3.1 KB, and after the first cycle `save` 3 blocks / 55,484 B (gone after the
second). About 300 small blocks, the known small leak (#147 to #157: +5 blocks per start) and session statics. Few bytes, but spread
over the whole region: the largest free block after a stop was 2,752,512 in #157's L and 1.3 to 1.9 MB here.

`simplego_tor_region_wipe()` (sg_tor_arena.c) frees nothing: it overwrites every free byte of the region and checks it. Blocks still
allocated (the ~300 above) survive into the next start where they are. So **after a stop in the same boot, no request larger than
about 1.9 MB can be served**; C1's 3.6 MB join would fail there too, whatever the encoding of the body before it.

### Fix
`tor-dirclient` (lab, `#158`): for a consensus (not a partial-response request) with a body folder set, the stream-decoded body
(identity, deflate) goes piece by piece into a `FileSink` (the same body file type as the LZMA path: SHA3 while it is written, synced,
removed on any error or cut). `tor-dirmgr` takes it as before (`lab_take_file`): a consensus is parsed from a stream of the file, a
diff read back with its digest checked. Bytes are read, counted, timed and limited exactly as before (`maxlen`, the stall rule); the
request is unchanged. Without a body folder (no card) the body stays in RAM as before. No consensus body of any encoding is now held
in one block. Counter `STREAM_BODIES_TO_FILE`.

Not changed: an x-zstd **consensus** is still decoded in one shot into one block (zstd `decompress_bound`, about 1.07 x the text). No
cache sent one in any capture (#088 to #158); if one does, the same refusal follows. A streamed zstd decoder needs a window as large
as the frame's (Tor's consensus frames: several MiB), so the fix would be to decode it into pieces on the card, the way #139 did for
LZMA microdescriptors. **Proposal, not built.**

Host test `tor-dirclient` `stream_consensus_to_file_158`: identity (no Content-Encoding and `identity`, 6.5 pieces of 32 KiB) and
deflate: with a body folder the response has a body file with byte for byte the text the RAM path gives, nothing in RAM, no file or
permit left; a cut deflate body is the same error as in RAM and leaves no file. Whole `tor-dirclient` lab suite: 27 of 27 passed.

## Fault B: full consensus refresh escapes

### 1. What works
Diff refreshes and warm starts: 0 refused, 0 escapes in #157's O, L, S, B. The region's peak in those is 7.0 to 7.4 MB.

### 2. The exact difference in #157's probe
`torupdatefull` asks for the whole consensus with a directory live. In #157's capture (P157):
- the 11 refusals are all labelled `circuit` (the runtime's threads outside a directory part); sizes 262,144, 262,144, 131,072,
  262,144 during the download (1,560 to 1,590 s of the boot), then 36,864, 36,864, 26,532, 27,524, and 262,144 three times between
  1,712 and 1,803 s, two to four minutes **after** "Directory is complete", with no download running;
- no microdescriptor request in the capture (so not #139's x-zstd microdescriptor bound);
- the region: used 4.89 MB before; at the download's peak 7.75 MB (`decode` activity peak 2,199,892: the LZMA decoder's 2 MiB read-back
  cache); afterwards 4.97 MB used with a largest free block of 204,800 to 241,664 B (frag 920 per mille). Before the refresh the
  largest free block was 1,572,864.

### 3. Which state changed, and what the requests are
- 262,144 = 16,384 x 16 and 131,072 = 8,192 x 16: a `Vec` of 16-byte elements doubling past about 9,000 entries.
  `tor_netdir::NetDir::pick_relay` (stock Arti) does `self.relays().filter(usable).collect()`: a `Vec<Relay>`; `Relay` is two
  compact views of 8 B each on riscv32 (16 B); with ~9,200 relays it grows 8,192 -> 16,384 slots. It runs for every circuit's path
  selection, so it keeps coming after the download. 36,864 = 4,608 x 8: the `WeightedIndex` of a filtered set (u64 per relay).
- Those requests always happen; they fail only when the region's largest free block is below 256 KiB. That is the case during a full
  refresh (live directory + decoder cache + new directory) and after it (the freed pieces leave holes, largest 204 to 241 KB).
- `torupdatefull` is a **lab-only** console path (tor-dirmgr `lab::force_full_update`: no diff base, no If-Modified-Since). The
  normal path to the same full download: a refresh whose base the cache has no diff for (the stored consensus older than the diffs a
  cache keeps, e.g. after the Phone was off for a long time), or a cache that does not serve diffs; Arti then gets the whole
  consensus with a directory live. The same happens if the store has no usable base while a directory is in use.

### Fix
- `tor-netdir` (lab, `LAB #158`): `pick_relay` and `pick_n_relays` collect the usable relays as row indices (`u32`) into one block of
  exactly the row count (36,864 B for 9,216 rows), weight them through the same `weight_rs_for_role`, and build the chosen `Relay`
  from its index. `choose_weighted` and `sample_weighted` see a slice of the same length with the same weights in the same order:
  the same random numbers, the same pick. `pick_n_relays`: `(u32, u64)` (16 B) instead of `(Relay, u64)` (24 B, doubling).
- `tor-dirclient` `lab_card::set_cache` and the board: once the start's work is released (a directory is live), a refresh's
  downloaded consensus decodes with a 512 KiB read-back cache (2 MiB at a start; the next start's load sets 2 MiB again). The decode
  reads older pages back from the card file more often; checks and result are the same (#122's decoder, tested with 512 KiB in
  `cold_122`).

Host test `tor-netdir` `pick_by_index_same_as_stock_158`: for 5 roles x 20 seeds x 50 draws (a filter that changes per draw),
`pick_relay` and `pick_n_relays` give exactly the relays stock's code gives with the same RNG; nothing usable gives `None`. With the
stock tests `test_pick`, `test_pick_multiple`, `test_pick_multiple_from_insufficient`, `t_pick_bwfunc`: 5 of 5 passed.

### Board
| Run | Image | Refused | Escapes | `rust_outside` | Peak | Largest free after | Notes |
| --- | --- | ---: | ---: | --- | ---: | ---: | --- |
| P157 (#157) | r156a | 11 (262,144 x 6, 131,072, 36,864 x 2, 26,532, 27,524) | 11 | 100,260 / 3 / 362,404 | 7,752,760 | 241,664 | |
| P158 | r158a (index pick) | **1** (27,548, `circuit`) | 1 | 0 / 0 / 27,548 | 7,868,296 | 655,360 | no request of 128 KiB refused; the one refusal at the peak, below the reserve (`decode` 2,200,232 live) |
| P158b | r158b (+ 512 KiB cache) | **0** | **0** | 0 / 0 / 0 (every row) | 7,520,308 | 393,216 | `decode` peak 615,588; the refresh found a newer consensus, fetched its microdescriptors and saved it (generation 2); 10 min watched |

## Fault C: stop under load takes 4.8 s

### 1. What works
Idle and warm stops: 0.66 to 1.38 s (#157 L and S), `tor_stopped` within 0.1 s after the stop returned.

### 2. The exact difference (#157 B157, cold start under the #115 load, stop 90 s after READY)
Time line from the capture (stop called at about 549.74 s of the boot):

| ms after the stop | What |
| ---: | --- |
| +1,755 | `dir_save_cancelled`: the save thread reached its next chunk |
| ~+1,850 to +2,260 | Guard state flushed (FLASH `state` 405 ms) |
| +3,733 | `tor_stopping` row (the session task done) |
| +4,230 | `tor_thread_end` |
| +4,781 | the stop returned |
| +5,327 | `tor_stopped` (FreeRTOS tasks freed by the idle task) |

`SG102 stacks` shows `tor-dirsnap` at **priority 0** (FreeRTOS idle). The CPU rows show the load at 47 to 63 %, idle 2 to 9 %.

### 3. Which state changed
The load. The save thread is lowered to idle by design (#098: the save must not take CPU from the device). Under the load it hardly
runs: it needs 1.76 s to reach a chunk boundary and see the stop, then runs its own unwinding at idle, and the session waited for it
(join) **before** flushing the Guard state. Everything after that (rows, drops, the runtime's shutdown) ran at Tor's priority but
behind the load. The last thing to end was the save thread; the stop waited on it through `snap.join()`.

### Fix (board_smp.rs, sg_tor_threads.c)
- A thread that lowers itself to idle (the save thread, the store's load at a start) registers its FreeRTOS task while it runs
  (`lower_here()`, removed under the same lock when the thread ends, so a registered task always exists). `simplego_tor_stop()` and
  the session's stop raise every registered task to Tor's priority (`sgtor_task_raise`, capped at
  `CONFIG_SIMPLEGO_TOR_TASK_PRIORITY`). A thread that would lower itself during a stop stays at Tor's priority.
- The session loop checks the stop every 50 ms (was 200).
- The Guard state is flushed right after the save is told to stop; the save thread is joined after the flush. The stop still never
  waits for a save to complete; the save ends at its next chunk.
- Lab row `tor_stop.raised` and `tor_stop.steps`: ms from the stop's call to: loop left, save told and raised, state flushed, save
  thread joined, stopping row, owner dropped, client dropped, task done, runtime shut down, thread end.

### Board (r158b)
| Case (run) | Load (CPU rows) | What the stop hit | Stop (ms, rc 0) | `tor_stopped` (ms from the stop; after return) | `steps` (ms): loop left, raised, flushed, save joined, row, owner, client, task, runtime, thread end |
| --- | --- | --- | ---: | --- | --- |
| #157 B157, for comparison (r156a) | 47 to 63 % | first save after a cold start | 4,781 | 5,327 (546) | (no row) |
| S158, forced save 8 s after `torsavenow`, warm | 50 to 63 % | slot part (`dir_save_cancelled`) | **1,470** | **1,513** (33) | 29, 29, 558, 775, 1,016, 1,016, 1,018, 1,025, 1,256, 1,334 |
| S158, forced save 26 s after `torsavenow`, warm | about 60 % | slot part (`dir_save_cancelled`) | **1,532** | **1,773** (230) | 310, 312, 819, 843, 1,103, 1,103, 1,103, 1,108, 1,315, 1,394 |
| B158b, cold start under load, stop 90 s after READY | 52 to 57 % | the first save, slot part (`dir_save_cancelled`) | **1,440** (`arena_stop` 1,453) | **1,869** (415) | 154, 157, 157, 668, 961, 961, 963, 967, 1,172, 1,260 |
| A158b, warm, no load, 2 x `torarenastop`, `torcancelat 0` | none | no save | 860 / 991 / 1,092 | 884 / 1,004 / (no poll) | 1, 2, 429, 439, 610, ... 763 (first) |

All stops and `tor_stopped` within 2 s, also under the load. After the fix the save thread is joined 0.2 to 0.5 s after the stop
(was 1.8 s and more); what remains is the Guard state's flash write (0.4 to 0.5 s when it changed), the large `tor_stopping` row
(about 0.25 s under load), the runtime's 200 ms shutdown wait and, after the stop returned, up to 0.4 s until the idle task has freed
the ended tasks (it runs only when the load leaves it CPU). Every restart after an interrupted save was correct: S158's two restarts
loaded the **older slot (generation 2) with its compact file** (warm, READY, no BLOCKED: the case #157 could not exercise), B158b's
restart was cold (no slot after a first save) and saved (generation 1, 35.0 s).

## Lab help: a save on a warm board
Console `torsavenow` (desk app.c) -> `sgtor_lab_save_now()` (lab feature only): the snapshot thread's next check saves the
directory in use as a new generation (`maybe_save` with `force`, the same save path; the generation goes above every header that
decodes). Row `dir_save_asked`; the `dir_saved` row carries `forced`. Not in the archive's default path (the entry point is
`#[cfg(feature = "lab")]`; the flag is never set otherwise). Used in S158: two forced saves stopped, then one completed
(generation 3, 33.5 s under the load).

## Board series
Images installed with the lab installer and `--hold` (`board092.py install`, PASS: identity, 32 MiB flash, nvs_keep, phy_init and the
core NVS unchanged), partition table and sdkconfig identical to r156a. Every new image's first boot watched to READY: no panic, no stack
overflow, no boot loop. COM8 only; COM14 not touched. `run092.py` boot budget 234 -> 242; ledger 232 -> 235 (3 booked boots).

| Run | Image | Plan | Starts | Result | Refused / escapes | Peak | Internal RAM lowest | Task-wdt reports |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: |
| O158 | r158a | install, `comreset`, first boot | **1 cold** (the card had no directory: #157's C1 had formatted it and never saved) | READY 111 s (runner 114 s), saved | 0 / 0 | 6,647,996 | 234,072 | 0 |
| P158 | r158a | `torupdatefull`, 10 min | none | complete, no save (nothing newer) | **1 / 1** (27,548 B) | 7,868,296 | 234,072 | 0 |
| O158b | r158b | install, `comreset`, first boot | 1 warm | READY 38 s, loaded generation 1 with its compact file | 0 / 0 | 5,945,428 | | 0 |
| P158b | r158b | `torupdatefull`, 10 min | none | newer consensus, microdescriptors, **saved** (generation 2) | **0 / 0** | 7,520,308 | 236,252 | 0 |
| S158 | r158b | load on, `torsavenow` + stop (twice), `torsavenow` to the end | 2 warm | both restarts from the older slot, READY 187 s / 164 s under load; the last forced save done (generation 3, 33.5 s) | 0 / 0 | 7,520,308 | 217,360 | 2 (IDLE0 starved by the load) |
| A158b | r158b | (b): 2 x `torarenastop`, `torcancelat 0`, `torwipe`, `sdformat16`, `torstart` | 2 warm, **1 cold** (same boot) | READY 36 s / 36 s; cold READY 106 s, saved (55 s) | 0 / 0 | 7,520,308 (boot) / 6,834,592 (cold start) | | 0 |
| B158b | r158b | fresh boot, load on, cold start, stop 90 s after READY, cold restart, save | **2 cold** | READY 408 s / 368 s (runner), saved (generation 1) | 0 / 0 | 7,235,940 | 211,588 | 12 (IDLE0, under the load; #157's B157: 7) |

Starts: **4 cold** (O158, A158b, B158b x 2) of 4, **5 warm** (O158b, S158 x 2, A158b x 2) of 6. The O158 cold start was not planned
(the card was empty after #157); the cold-under-load case was cut to one stop to stay within the budget. `rust_outside` 0 / 0 / 0
in every row of P158b, S158, A158b and B158b. COM8 is back on **r113a with `--hold`** (install PASS, not booted).

Expected values:

| Expected | Result |
| --- | --- |
| A: a cold start after earlier starts, stops and wipes in the same boot passes | **met** (A158b, largest free before `dir_consensus` 1,900,544, 0 refused) |
| A: an uncompressed or deflate consensus never needs one block of its size | **met on the host** (test); **INCONCLUSIVE on the board**: every cache sent x-tor-lzma in this series (the path cannot be provoked without changing the request) |
| B: full refresh 0 refused, 0 escapes | **met** with r158b (P158b); r158a alone **not met** (1 / 1) |
| C: stop and `tor_stopped` within 2 s in every case | **met**: stop 860 to 1,532 ms, `tor_stopped` 884 to 1,869 ms (4 under load) |
| restart after an interrupted save with an older slot loads it | **met** (S158, twice) |
| refused 0, escapes 0 in every run with r158b | **met** |

## Rules
- Security checks and request headers: untouched. The path selection picks the same relays with the same randomness (test against
  stock's code); the body file path keeps every check of the RAM path (tor-dirmgr parses the file with #120's streamed parser and
  #122's checks; a diff is read back with its digest).
- Public headers: unchanged. New C functions `sgtor_task_current`, `sgtor_task_raise` (component-internal, called by the archive).
- Frozen transport API: unchanged. Lab features (`torsavenow`, `stop_steps`) off in the archive's default path; the priority raise,
  the 50 ms loop, the flush order, the index pick, the 512 KiB refresh cache and the body file are not lab switches.
- `upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch` untouched.
- No stored directory, compact file, key, guard state, relay id, address or capture in this change, its logs or this report.
- No eFuse, Secure Boot or flash encryption action; no erase-flash; guard state not touched; COM14 not touched.

## Time
18:40 to about 20:20 by the PC clock: about 1 h 40 min of 3 h. Two board builds (r158a 18:52 to 18:58, r158b 19:11 to 19:15,
pwsh 7 from PowerShell, `build-desk.ps1 -Out D:/t158/desk-r158X -SimpleGo D:/t101/simplego -Core 2b814e1 -Relay relay-onion.defaults
-ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3 -Stacks133 -Labels145 -Gens150`, settings as r156a). No wait
for a network event longer than 20 minutes. Temporary target dir `D:/t158/tgt-host` deleted; the image folders `D:/t158/desk-r158a`
and `D:/t158/desk-r158b` stay.

## Follow-ups
- An x-zstd **consensus** still decodes into one block (about 1.07 x the text); no cache sent one so far. Proposal above (pieces on
  the card); not built.
- The ~300 blocks left after a stop (the known leak plus session statics) cap the largest free block at 1.3 to 2.8 MB for every later
  start in the same boot. Harmless now (no request above 671,744 B in any start), but any future request above about 1.3 MB fails
  after a stop. Finding and freeing the `start` labelled leftovers (216 blocks) is the lasting fix.
- Task-wdt reports (IDLE0 starved) under the #115 load: 12 in B158b, 2 in S158; reports, not resets, as in #115 and #157.
