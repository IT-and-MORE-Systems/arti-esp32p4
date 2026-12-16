# #125 results: microdescriptor responses through the card, the directory in use complete, Tor's card files at most two

Assignment: [#125](125-md-inflight.md), draft PR [#40](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/40). Code and host tests only: no board, COM8 and COM14 not touched, no
archive built. Lab: [`lab125.patch`](../../experiments/arti-p4-desk/lab/lab125.patch) against "lab124 state (r124b)"
(`997482c`), lab commit `31566ba` "lab125 state (r125a)". Desk image **r125a** built, not flashed (section 5).

## Result

| | |
| --- | --- |
| Step 1: microdescriptor responses | **Through the card.** Each response body is read off the network into a card file (`/sdcard/tor/mdrN.txt`, one 64 KiB piece in RAM per request in flight), then decoded **one response at a time** by the same decoders and limits as before, its text written back into that file, and read back (SHA3-256 and length checked) when the directory manager applies it. At most one body is in RAM beyond the one being parsed. Arti's parallelism is **unchanged** (stock's); request headers untouched |
| Step 2: the directory in use incomplete | **Cause:** an inverted condition in Arti's `GetMicrodescsState::get_netdir_change` (`collected_microdescs.is_empty().then_some(AddMicrodescs)`): microdescriptors that arrive after the directory was handed over were collected and **never added** to the directory in use (only an empty list was ever offered). The store had them; the directory in use kept missing them until the next consensus, so #124's save wait ran to its 300 s limit. **Fix:** offered when the list is not empty. No check changed |
| Step 3: card files | **At most two, by construction.** Every card file of Tor is opened under a permit (`lab_card::gate`, 2 permits); the slot files and the microdescriptor file no longer hold a handle between operations; a phase that needs two files at once (a diff applied from one card file into another) reserves both first. An unsaved cold start leaves **no** card file open; a refresh right after it works with only two files allowed (host test, strict mode) |
| Step 4: host tests | **PASS**: side-by-side 5 of 5, 0 differences; 3 new spool tests, the step 2 test, 2 card-file tests (refresh right after an unsaved cold start); #121 to #124 mutation and cut cases; p4-tor 24 files (69 tests); tor-dirmgr 65; tor-consdiff 19; tor-dirclient 26 (section 4) |
| Step 5: r125a | **Built, not flashed:** `D:/t125/desk-a/build/sg_desk_device.bin`, settings of r124b (section 5) |
| Privacy check | **PASS** on the pushed diff: no addresses, onion names, keys, relay ids, captures or private paths; the only digests and compressed bytes are Arti's own test vectors |

## 1. Microdescriptor responses through the card (step 1)

#124 found seven ~240 KB blocks alive together at the peak: Arti's parallel microdescriptor requests complete
together (a fast network), the lab's streamed round (#099) queues every finished response in an unbounded
channel, and each holds its decoded text (and, for x-zstd and x-tor-lzma, its compressed bytes) until it is
applied.

**Design** (`tor-dirclient` `send_request`, `lab_card::SpoolWriter` / `SpoolFile`, `DirResponse::lab_load_spool`;
`tor-dirmgr` `lab_apply_response`):

1. A 200 response to a microdescriptor request is read with the same loop as before (same progress timeout,
   same object size limit on the bytes read), but each full 64 KiB piece is appended to `mdrN.txt` and the piece
   reused. RAM per request in flight: one piece.
2. When the body is complete (or cut), the response waits for `DECODE` (one response at a time), reads its
   bytes back (SHA3-256 checked), decodes them with **the decoder the RAM path uses** (the one-shot decoders for
   x-zstd and x-tor-lzma, Arti's stream decoder for deflate and identity, the same `maxlen`), writes the text
   back into the file, and frees both. Errors (bad compression, too long, unknown encoding, a cut body) are the
   same errors at the same point as before: `send_request` returns them, so Arti counts them against the source
   exactly as before; a cut body of a request for several microdescriptors keeps its decoded part (stock's
   partial response).
3. The directory manager reads the text back when it applies the response (`lab_apply_response`, one at a
   time); a file changed on the card is refused there (the response is dropped and its microdescriptors stay
   missing, so Arti asks again). The file is removed.
4. Switch `lab_card::set_md_spool` (default on; only when the store's card folder is set). Stale `mdr*.txt` of
   a previous session are removed with the other text files at start (`set_refresh_dir`).

What RAM holds now for microdescriptor responses: one 64 KiB piece per request in flight, plus at most one
response being decoded (its compressed bytes and its text), plus the one being parsed. Counters (row `mdspool`
in the board's `res`): [bodies spooled, wire bytes, text bytes, card writes, 10 ms permit waits, most bodies
decoded at once, bodies read back, refused on read].

## 2. The directory in use missed microdescriptors the store had (step 2)

After the directory becomes usable, Arti hands it to the client (`AttemptReplace`, the state's `netdir` becomes
`None`), and later microdescriptors go into the state's `collected_microdescs`, to be handed over as
`NetDirChange::AddMicrodescs`. Arti's (stock) code returned that change only when the list was **empty**:

```rust
collected_microdescs.is_empty().then_some(NetDirChange::AddMicrodescs(collected_microdescs))
```

So every microdescriptor that arrived after the directory was usable was stored (the store and the card had
them: #124's 10,093 texts) but never added to the directory in use (`current_netdir`: 1,093 missing, exactly
those that came after READY), until the next consensus built a new directory. #124's save wait (stock's
`n_missing` of the directory in use) therefore could not end before its limit. Fixed to
`(!collected_microdescs.is_empty()).then_some(...)`; the microdescriptors themselves were already checked
(digest asked for) when they were collected. Test `late_microdescs_reach_netdir_125` (tor-dirmgr).

With the fix, a save after a cold start goes ahead when the directory in use is complete (or Arti gives up and
the 300 s limit applies, as before).

## 3. Tor's card files (step 3)

The desk card mount allows 4 open files for the whole image. #124's cold B left three of Tor's open (the two
slot files, held for the store's lifetime, and the microdescriptor file, held while its texts live), and the
refresh failed to create its result file.

**Design** (`tor-dirclient` `lab_card::gate`):

- Every card file of Tor is opened under a `Permit` that lives as long as the file is open: the slot files and
  compact files (`p4-tor` `dirflash`), the microdescriptor file (`MdFile`), the body files (`FileSink`,
  `BodyFile`), the refresh file, `CardReader`, `CardWriter`, the spool files. **At most 2 permits are out.**
- **No file is held between operations** except while a phase streams it: `FileSlots` opens its slot file for
  each read, erase or write (a header write still syncs the payload first, then itself), `MdFile` opens for each
  64 KiB write and each read (a write that finds no free permit keeps buffering: it runs under the store's lock
  and never waits).
- A phase that needs two files at once reserves both first (`gate::reserve(2)`): the diff applied from its base
  (a card file or a slot) into the refresh file. Files the reserving thread opens draw from its reservation, so
  two such phases never wait on each other. Everything else needs one file at a time (the save: the consensus
  file and a slot write, then a microdescriptor read and a slot write, one after the other).
- A wait longer than 30 s goes ahead and is counted (`over`), so a mistake shows in the counters, not as a hang.
- Row `cardfiles` (in `res` and in `dir_saved`): [permits out now, peak, waits, over, refused tries,
  reservations].

**Files of an unsaved start before a refresh:** none is open (nothing holds a handle between operations), so a
refresh can always open its two. The unsaved start's files stay on the card while the store refers to them (its
microdescriptor texts, the consensus it uses) and go with their last reference, as before; files a previous
session left are removed at start.

**Most open files Tor needs: 2** (a diff apply: base and result; a save: a text file and a slot; every other
phase: 1). Documented in [integration-phone.md section 25](../integration-phone.md).

## 4. Host tests (step 4)

| Test | What | Result |
| --- | --- | --- |
| Side-by-side suite (`lab117/side-by-side.ps1`) | stock tor-netdir against the compact one (private copy, streamed, refresh, cold, compact, policies by value, generated networks): 10,656,518 checks, as #124 | **PASS, 0 differences** (5 of 5) |
| `md_spool_125_against_ram` (new, tor-dirclient) | 12 responses through RAM (the lab's path before #125) and through the card, compared: identity, deflate, x-zstd (300 KB), deflate cut (1 and 2 microdescriptors: error, partial), x-zstd corrupted and cut, too long (1 and 2), unknown encoding, bad UTF-8 | **PASS**: same outcome, body, partial flag and error in all 12; no file left; no permit left out; at most 1 body decoded at once |
| `md_spool_125_changed_on_card` (new) | a spooled body changed on the card before it is applied (mutation) | **PASS**: refused (InvalidData), file removed |
| `md_spool_125_seven_at_once` (new) | seven 300 KB x-zstd responses arriving together | **PASS**: every body as sent, at most **1** decoded in RAM at once, card files peak 2, no wait ran out |
| `late_microdescs_reach_netdir_125` (new, tor-dirmgr, step 2) | microdescriptors downloaded after the caller took the directory | **PASS**: offered as `AddMicrodescs` (all three), nothing afterwards, state complete. Run against stock's condition (the lab line put back temporarily): **FAILS** as expected (stock offers an empty change when nothing was collected and none when something was) |
| `files_125` `refresh_right_after_unsaved_cold_start_125` (new, p4-tor) | slot files, cold consensus file and a microdescriptor file (texts written) alive, nothing saved; then a refresh (base and result on the card), the result read back, then a save, all in **strict mode** (a third open card file fails at once, as the card mount refuses it) | **PASS**: no card file open after the cold start, refresh and save work, peak 2 |
| `files_125` `phases_together_stay_at_two_125` (new) | four refreshes, two saves, 4,000 microdescriptor writes and four consensus reads on four threads at once | **PASS**: peak 2, no wait ran out, every digest as written |
| Mutation and cut cases of #121 to #124 | `refresh_121`, `save_check_121`, `cold_122` (cut bodies), `md_123` (changed byte, cut download, changed between write and read), `save_wait_124`, side-by-side cases | **PASS** |
| Regression, p4-tor (`--features host-compact`, 24 test files) | #124's 23 (`arena_114` to `xz_099`, `store_103`, `save_wait_124`) and `files_125`: 69 tests | **PASS** |
| Arti's own tests in the lab | tor-dirmgr `--lib` (lab features) 65; tor-consdiff 19; tor-dirclient 26 (stock's and the lab's, `--test-threads=1`) | **PASS** |

Logs: `D:/t125/sbs.log`, `reg-p4tor.log`, `reg-dirmgr.log`, `reg-consdiff.log`, `reg-dirclient.log` (local).

## 5. Desk image r125a (step 5)

- **Path:** `D:/t125/desk-a/build/sg_desk_device.bin` (6,001,408 B, SHA-256
  `a9b38397b9ec6233451e8202e8a66d264d53c017829bbb098a836507d62d72de`), bootloader and partition table beside it;
  Tor archive `D:/t125/desk-a/sgtor-desk.a`; log `D:/t125/build-a.log` (rc 0; the same three "overflow evaluating
  the requirement Send" warnings as r124b's build).
- **Settings (as r124a/b):** `build-desk.ps1 -Out D:/t125/desk-a -SimpleGo D:/t101/simplego -Core 2b814e1 -Relay
  relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaKB 7168 -TorPriority 3`: XIP off, exit path off, the
  home relay's onion, Phone-like heap 12,288 KiB, 7 MiB region, Tor at priority 3. Lab `31566ba`.
- **Not flashed** (COM8 not touched); no archive built (0.124.1 stays pinned). The new row keys (`mdspool`,
  `cardfiles`) are in the ELF.

## Notes for the board session

- New rows: `res.mdspool`, `res.cardfiles`, `dir_saved.cardfiles`. Expect `mdspool[5]` (most bodies decoded at
  once) = 1, `cardfiles[1]` (peak) <= 2 and `cardfiles[3]` (over) = 0; `dir_saved.md_wait[2]` (missing at the
  save) should now be 0 after a cold start whose last microdescriptors arrived after READY.
- The slot files are opened per call now: compare the warm start's READY time against r124b (31.1 s after boot).
- No archive carries #125 (0.124.1 stays pinned). The spool and the gate are on by default in the lab; an archive
  built from this lab would carry them, so the board series decides before any archive does.
