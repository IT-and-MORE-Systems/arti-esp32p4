# #127 results: a refused microdescriptor text no longer blocks saves, Tor's card files never past two, no save beside a refresh

Assignment: [#127](127-card-faults.md), draft PR [#41](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/41). Code and host tests only: no board, COM8 and COM14 not
touched, no archive built. Lab: [`lab127.patch`](../../experiments/arti-p4-desk/lab/lab127.patch) against "lab125
state (r125a)" (`31566ba`), lab commit `3c4def2` "lab127 state (r127a)". Desk image **r127a** built, not flashed
(section 7).

## Result

| | |
| --- | --- |
| Step 1: fault 1 | **Reproduced on the host** (`md_fault_127`: fails on r125a's code with the board's error, `microdescriptor changed on the card`, at the first save and every save after; passes on the fix). **Cause (most likely, see 1.2):** the store's microdescriptor card file was written without a checked close: a write the card did not keep (the last sector and the new size, lost with a failed close) went unnoticed, and the next write seeked past the file's end, which on FAT grows the file with whatever the card holds there. Those texts can never match their digests again. **Fix:** every write of the file is synced (errors seen) and first checks that the file holds exactly what was written; a file that does not is given up (its later texts go to a new file) |
| Step 2: recovery | A text refused on read (not its digest, or not on the card) is **left out of the save in place** (never saved), **dropped from the store** after the attempt, and counts as missing, so Arti fetches it again when a directory is next built from the store, as stock does for a document its store lacks. Never handed out, never saved. A newer download of the same microdescriptor is kept |
| Step 3: card files | **No wait goes ahead**: a wait that reaches the limit (now 120 s) refuses the file (an error the phase handles), never a third file. **#125 bug found and fixed:** `gate::try_acquire` built its permit with `then_some(Permit(None))`, so every refused try dropped a permit it never took and gave back one another file held; Tor's count drifted low and more than two files could be open (#126: peak 3). **Card phase:** a save and a refresh (diff apply and the parse of its result) never run at once; a due save is put off while a refresh runs, a refresh waits for a running save |
| Step 4: cold start under load | Our own waits are small: card permit waits **0**, spool permit waits **0**, idle gate sleeps at most 5.2 s (E) and 8.0 s (B); the one-at-a-time decode costs nothing visible (E's microdescriptor phase 152.0 s against #124's 154.9 s without the spool). The rest is the consensus (network read 45 s, decode to the card, parse from the card 65 s), the microdescriptor phase and the relay link. **B's extra ~150 s: Arti fetched the whole consensus twice.** Nothing of ours to fix (section 4) |
| Step 5: Phone | **No flash or NVS operation on the calling thread** of `simplego_tor_stop` / `sgtor_start_cancel`: all NVS and `tor_dir` work runs on `sgtorflash` (section 5) |
| Step 6: host tests | **PASS**: side-by-side 5 of 5, 0 differences; the 3 new tests; #121 to #125 mutation and cut cases; p4-tor 26 files (71 tests); tor-dirmgr 66; tor-consdiff 19; tor-dirclient 26 (section 6) |
| Step 7: r127a | **Built, not flashed:** `D:/t127/desk-a/build/sg_desk_device.bin`, settings of r125a (section 7) |
| Privacy check | **PASS** before each push (`privacy092.py`, base `4336e13`, private folders 086, 088, 090, 092, 095, 101, 116 and 122): 0 failures |

## 1. Fault 1: "microdescriptor changed on the card" at every save (step 1)

### 1.1 What #126 showed

After E's cold start under load every save attempt (20 of 20) stopped at the same text: `mdcard`'s "texts refused"
rose by exactly one per attempt, and each attempt read back the same number of texts (10,014) first. One text on
the card persistently did not match its digest; no card or FAT error was printed. A and B (no fault) saved.

### 1.2 Cause

What can make one text persistently wrong while every check before it passed: the text was checked when it was
applied (its SHA-256 is the digest asked for) and appended to the store's card file (`mdsN.txt`, `MdFile`) through
a 64 KiB buffer. Since #125 each buffer flush opens the file, seeks to the end of what was written before, writes,
and **drops the handle without a checked close** (Rust ignores the close's result; on ESP-IDF's FAT the close is
where the last partial sector and the file's new size are written). A failed close therefore loses the end of
that write and the size update silently. The **next** flush seeks to where the file should end, past its real end:
FatFs (as NTFS on the host) grows the file and fills the gap with whatever the clusters hold. The texts in that
gap are on the card under offsets the store handed out, they never match their digests again, and #125's save
stops at the first of them, every time. The refresh changes nothing (the texts stay where they are).

This fits all of #126's figures (one persistent text near the end of the file's written part, no error printed,
only under load where card operations are slowest and most contended); the board itself cannot show the failed
close (it is not reported anywhere). A second contributor of the same kind, found while testing step 3 (section
3.2): the gate's miscount let Tor open more card files than counted, beyond what the card mount allows, which makes
card operations fail under load. Ruled out on the way: the hardware SHA (the apply and the save use the same
function on the same bytes), a name collision of card files (distinct prefixes and counters, files of a previous
session removed at start), the reader window (append-only file, consistent under the file's lock), the store
index (keyed by the whole digest), the save's ordering.

### 1.3 Fix (`tor-dirmgr` `storage/lab_snapshot.rs` `MdFile::append`)

- Before a flush writes, the file's length on the card must equal what was flushed before; if not
  (`md file on the card is not as written`, counted in `mdfault[0]`) the write is refused.
- Every flush is synced (`sync_data`) before the handle goes, so a failing close shows as an error of the write.
- A failed write marks the file broken (as before: the texts still in its buffer stay readable from there); new:
  the store starts a new file for the next texts (`RamStore::md_file`), instead of keeping every later text in RAM.
- Texts the card lost before the failure was seen are refused on read and handled by step 2.

### 1.4 Stress test (`p4-tor/tests/md_fault_127.rs`)

Three sessions, each on a freshly made card folder (the "reformat"; statics carry on as in one boot): three threads
append 3,000 texts to the store's card file while a spooler thread keeps Tor's permits busy with 64 KiB files (the
file buffers and flushes in large pieces), then the card loses the file's last write (its size goes back about
70 KiB, to a sector boundary), then 2,000 more texts (they flush past it), the save after the cold start, 1,500
texts of a refresh, and its save. Every saved text is read back from the slot and checked against its digest.

| Code | Result |
| --- | --- |
| r125a (lab changes stashed, test kept) | **FAILS** at session 0's first save: `Custom { kind: InvalidData, error: "microdescriptor changed on the card" }`, the board's error |
| #127 | **PASSES**: every save of every session succeeds; 271 texts of the lost write left out per session (6,229 of 6,500 saved), every saved text its microdescriptor |

## 2. Recovery (step 2)

- `MdCardReader::get` refuses a text whose SHA-256 is not its digest, or that is not on the card (the file ends
  before it), records it (`Refused`: digest, file, offset; the file is not kept alive by the record) and returns an
  error `is_refused` recognises. Nothing refused is handed out.
- The save (`p4-tor` `dirflash::save`) leaves a refused text out **in place**: its placement is `SKIPPED`, the
  index counts and lists only the texts written, `commit` does not re-point it. The save goes on; `Saved.left_out`
  counts them. Other read errors fail the save as before (they may be transient).
- After every save attempt (`warm.rs`), `drop_refused` removes each refused microdescriptor from the store while
  its entry still points at the refused text (a newer download of it is kept). It then counts as missing: Arti asks
  for it again when a directory is next built from the store (a consensus, a refresh, a warm start), as stock does
  for a document its store lacks. The store's read path (`RamStore::microdescs`) already treated a refused text as
  missing; it records it now too.
- Rows: `res.mdfault` and `dir_saved.mdfault` [flushes that found the file not as written, texts dropped],
  `dir_saved.md_dropped`, `dir_saved.saved.left_out`; `res.mdcard[7]` (texts refused) as before.
- Test `refused_text_dropped_127` (tor-dirmgr `--lib`): a changed byte in one text and a lost card write: the
  texts are missing on read, never handed out; the next flush notices the short file and a new file takes the
  next texts; `lab_drop_refused` drops exactly the refused entries, not a newer download; afterwards every text
  left reads back and nothing more is refused.

## 3. Card files and the card phase (step 3)

### 3.1 Rules (`tor-dirclient` `lab_card::gate`)

- At most two permits, as #125. **A wait never goes ahead:** after `WAIT_MAX` (120 s, was 30 s and then went
  ahead) the file is refused with `no card file free (Tor holds two)`: a refresh fails and Arti retries it, a save
  attempt fails and is tried again, a spooled response fails as a download error. `cardfiles[3]` now counts these
  refusals.
- **The card phase** (`gate::Phase`): one save or one refresh at a time.
  - A refresh takes it (`gate::phase`, waiting off the executor in its blocking task) before its diff apply and
    holds it to the end of the parse of its result file (`bootstrap.rs` `lab_refresh_to_file`).
  - A save takes it with `gate::try_phase` before the save place (`warm.rs` `maybe_save`); while a refresh runs the
    save is put off (`dir_save_waiting`, reason `refresh running`) and the caller checks again later, as for a
    taken save place.
  - Row `cardphase` [saves, refreshes, saves put off by a refresh, refreshes that waited for a save, longest such
    wait (ms), holder now] in `res` and `dir_saved`.
- Everything else (spooled responses, microdescriptor writes and reads, consensus bodies) takes a permit per file
  as #125; microdescriptor writes still never wait (buffer).

### 3.2 The miscount (#125)

`gate::try_acquire` was `take_global(1, false).then_some(Permit(None))`. `then_some` evaluates its argument first:
the permit was built also when none was free, and dropping it gave back a permit it had never taken. Every refused
try (the spooler polls every 10 ms, microdescriptor flushes try at every page) freed a permit another file still
held: the count drifted below the files really open, and Tor could hold three or more (the desk mount allows four
for the whole image). Found in this test (with it, a refresh holding both permits saw its count drop to 0 while
its files were open). Now `if take_global(1, false) { Some(Permit(None)) } else { None }`.

### 3.3 Test (`p4-tor/tests/card_phase_127.rs`)

The load at once: refreshes that hold both permits for about 5 s (a slow diff apply, then a slow parse of the
result), saves of 3,000 card texts into the slots falling due while a refresh runs, spooled responses polling for
a permit every 10 ms, microdescriptor appends. The wait limit is cut to 1.5 s so a save stuck behind a refresh
shows.

| | Refresh errors | Save errors | Waits that ran out | Peak | Phases |
| --- | ---: | ---: | ---: | ---: | --- |
| Without the phase (#126's rule, same load) | 0 | **1** (`no card file free`) | **3** | 2 | - |
| With the phase | **0** | **0** | **0** | 2 | 3 saves, 2 refreshes, saves put off 265 times |

#125's `files_125` (strict mode: a third open file fails at once) passes unchanged.

## 4. Cold start under load: where READY time goes (step 4)

From the captures (times since boot; READY = the `ready` phase; only phase times, counters and sizes used):

| Segment | B (t126c, r125a) | E (t126d, r125a) | #124 (t124b, r124b) | r123b (t123b) |
| --- | ---: | ---: | ---: | ---: |
| Clock to consensus request | 2.2 s | 2.0 s | 2.8 s | 2.8 s |
| Consensus (request to certificates) | **290.9 s** | 142.5 s | 145.5 s | 136.6 s |
| of which: body read off the network | 43.1 + 45.8 s (**two downloads**) | 44.6 s | 43.4 s | 49.4 s |
| of which: written to the card (incl. the read) / parsed from the card | 83.4 s (both) / 62.3 s | 73.7 s / 65.3 s | | |
| Certificates | 10.3 s | 10.3 s | 10.5 s | 9.5 s |
| Microdescriptors (to the first circuit) | 138.5 s | 152.0 s | 154.9 s | 107.3 s |
| First circuit to relay connect | 5.0 s | 7.6 s | 16.7 s | 2.4 s |
| Relay connect to READY (relay link) | 43.4 s | 39.7 s | 86.6 s | 37.7 s |
| **READY after `torgo`** | **500.3 s** | **363.9 s** | 426 s | 304.9 s |

Our own queueing in these starts:

| | B | E |
| --- | ---: | ---: |
| Card permit waits (`cardfiles[2]`) | 0 | 0 |
| Spool permit waits (`mdspool[4]`, 10 ms steps) | 0 | 0 |
| Idle gate sleeps (`gate[1]`, at most 5 ticks of 1 ms each) | 1,603 (at most 8.0 s) | 1,031 (at most 5.2 s) |
| Microdescriptor card writes (`mdcard[3]`) | 9.2 s | 10.8 s |
| Bodies decoded at once (`mdspool[5]`) | 1 | 1 |

- **The one-at-a-time decode costs nothing visible:** E's microdescriptor phase (152.0 s, spooled) against #124's
  (154.9 s, in RAM, same load); B's 138.5 s.
- **B's 150 s over E is the consensus fetched twice:** two complete bodies (764,605 B, then 764,731 B, a newer one)
  went to the card (`bodies_to_file` 2, two parses); the capture shows no error for the first. That is Arti's
  download logic and the network, not a wait of ours.
- **The rest is network and parsing under the load:** the consensus body read (about 45 s each time), the parse
  from the card (about 65 s), the microdescriptor phase (Arti's parallel requests and the parse, 138 to 155 s
  under the load, 107 s in r123b's run), and the relay link (40 to 87 s).
- **Nothing of ours to fix.** The idle gate is the only wait of our own that adds time (at most 5 to 8 s), and it
  is there for the task watchdog (#123).

## 5. Phone: cancel and stop do no flash or NVS work on the calling thread (step 5)

- `simplego_tor_stop(timeout)` (`components/simplego_tor/sg_transport_tor.c:158`) calls `sgtor_service_stop`
  (`rust/board_smp.rs:651`): takes the running session, sets its stop flag, `t::uninstall()` (drops the engine,
  bumps the open-cancel counter, ends the live streams: memory only, `rust/transport.rs:181`), polls
  `thread.is_finished()` every 20 ms and joins Tor's thread. No flash, NVS or file call.
- `sgtor_start_cancel(timeout)` (`rust/board_smp.rs:259`, `simplego_tor_start.h:52`): sets `STOP_LOAD`, calls
  `sgtor_service_stop`, waits for the loading thread (`dirflash::stop_load_and_wait`) and the preload thread,
  then frees parsed-ahead data (`dir_pre::release_all`) and an unused preloaded snapshot. Memory only.
- **All NVS and `tor_dir` work runs on `sgtorflash`:** `platform/sg_tor_platform.c` `run()` queues every job to
  the flash owner task (`owner_start`, task "sgtorflash", priority 6, core 0) and blocks the caller on a semaphore
  until it is done; it runs a job inline only when the caller **is** `sgtorflash`. NVS: `state_mount`,
  `state_get`, `state_set`, `state_commit`, `state_stats` (`do_mount` ... `do_stats`); `tor_dir`: `tor_dir_read`,
  `tor_dir_erase`, `tor_dir_write` (`do_read`, `do_erase`, `do_write`). The Rust side reaches flash only through
  these (`p4-tor` `dirflash::Board`).
- What does run on the calling thread at a stop is waiting (polls of 20 ms and 10 ms, the joins). Work Tor's own
  thread does while it ends (a save in progress, the guard state) runs on Tor's threads and, for flash and NVS,
  on `sgtorflash`. Only with a card folder configured (the desk lab's SD card, not the archive's default path) can
  a dropped last reference remove a Tor file on the card (FAT, not flash or NVS) on the thread that drops it.

## 6. Host tests (step 6)

| Test | What | Result |
| --- | --- | --- |
| Side-by-side suite (`lab117/side-by-side.ps1`) | stock tor-netdir against the compact one (private copy, streamed, refresh, cold, compact, policies by value, generated networks) | **PASS, 0 differences** (5 of 5; 10,656,518 checks on the private copy, as #125) |
| `md_fault_127` (new, p4-tor) | fault 1's pattern, three sessions on fresh card folders, a lost card write (section 1.4) | **PASS**; on r125a's code **FAILS** with the board's error |
| `card_phase_127` (new, p4-tor) | refreshes, saves, spooled responses and appends at once, wait limit 1.5 s (section 3.3) | **PASS**: 0 errors, 0 waits ran out, peak 2; without the phase 3 ran out and a save failed (the test asserts that too) |
| `refused_text_dropped_127` (new, tor-dirmgr `--lib`) | the recovery (section 2) | **PASS** |
| Mutation and cut cases of #121 to #125 | `refresh_121`, `save_check_121`, `stream_120`, `cold_122` (cut bodies), `md_123` (changed byte, cut download, changed between write and read), `save_wait_124`, `files_125`, `md_spool_125_*` (changed on the card, cut, corrupted), `late_microdescs_reach_netdir_125` | **PASS**. One expectation changed on purpose: `md_123`'s changed byte made the whole save fail (#123); now the save leaves that text out and saves the rest, and the test checks that the changed text is not in the slot and every saved text is its microdescriptor (40 of 40) |
| Regression, p4-tor (`--features host-compact`, 26 test files) | #125's 24 (`arena_114` to `xz_099`, `store_103`, `save_wait_124`, `files_125`) and the two new: 71 tests | **PASS** (`refresh_121` and `stream_120` with `SG_DIR_117` set) |
| Arti's own tests in the lab | tor-dirmgr `--lib` (lab features) 66; tor-consdiff 19; tor-dirclient 26 (`--test-threads=1`) | **PASS** |

Logs: `D:/t127-sbs.log`, `D:/t127-reg-p4tor.log`, `D:/t127-reg-p4tor2.log`, `D:/t127-reg-dirclient.log`,
`D:/t127-reg-consdiff.log` (local). Not run: p4-tor's own library unit tests (`--lib`): they do not compile (an
unresolved import in `p4-network/src/stream.rs`, a file #127 does not touch); #125 did not run them either.

## 7. Desk image r127a (step 7)

- **Path:** `D:/t127/desk-a/build/sg_desk_device.bin` (6,007,136 B, SHA-256
  `cb559740bcb986692a1ed47f13fee778eb182782ab7c16531304de9ec94c6738`), bootloader and partition table beside it;
  Tor archive `D:/t127/desk-a/sgtor-desk.a`; log `D:/t127/build-a.log` ("Project build complete"; the same three
  "overflow evaluating the requirement Send" warnings as r125a's build).
- **Settings (as r125a):** `build-desk.ps1 -Out D:/t127/desk-a -SimpleGo D:/t101/simplego -Core 2b814e1 -Relay
  relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaKB 7168 -TorPriority 3`: XIP off, exit path off, the
  home relay's onion, Phone-like heap 12,288 KiB, 7 MiB region, Tor at priority 3. Lab `3c4def2` (the build ran
  before the last test-only change, `md_123.rs`; no source of the image changed after it started).
- **Not flashed** (COM8 not touched); no archive built (0.124.1 stays pinned). The new row keys (`cardphase`,
  `mdfault`, `md_dropped`, `left_out`) are in the ELF.

## Notes for the board session

- New rows: `res.cardphase`, `res.mdfault`, `dir_saved.cardphase`, `dir_saved.mdfault`, `dir_saved.md_dropped`,
  `dir_saved.saved.left_out`; `dir_save_waiting` with reason `refresh running`. Expect `cardfiles[1]` (peak) <= 2,
  `cardfiles[3]` (now: refused after 120 s) = 0, no `dir_save_error` with `microdescriptor changed on the card`;
  if `mdfault` is not [0, 0], the card lost a write and the store recovered from it (report it).
- The refresh under load: a due save is put off while the refresh runs (`cardphase[2]` rises); the refresh's figure
  is now clean of a save beside it.
- Run the warm start (D) before the last cold start (#126's note).
- No archive carries #125 or #127 (0.124.1 stays pinned).

Time: 08:43 to 09:45 (about 1 h 2 min) of the 1 h 45 min.
