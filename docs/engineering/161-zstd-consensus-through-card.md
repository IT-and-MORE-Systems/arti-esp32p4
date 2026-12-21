# #161: no consensus is decoded in one block: x-zstd through the card, and three loose ends

Desk board COM8 only, 2026-12-21, 08:04 to about 09:15 by the PC clock (about 1 h 10 min of 3 h). Branch `feat/phone-19z5` (draft PR #45), on
top of #160 (bd504a9). Lab (Arti tree `D:/t82`): `5969080` (zstd-sys 2.1.2 copied as published), `e7987b9` (r161b) and `9aab707`
(test-only) on top of `5bab3fa` (r160b); diffs in [`lab161.patch`](../../experiments/arti-p4-desk/lab/lab161.patch) (Arti, p4-tor) and
[`zstd-sys-lab161.patch`](../../experiments/arti-p4-desk/lab/zstd-sys-lab161.patch) (the libzstd change). No merge, no archive. Captures
stay private (runs `O161`, `C161`, `W161`). 1 KB = 1000 B.

Method, for the fault and every claim below: 1) what demonstrably works, 2) the exact difference to the failing run, 3) which state
changed. Verified before diagnosed: every figure below is read from a capture, a host test or the code at the named place.

| Item | Result |
| --- | --- |
| Fault B160 (BLOCKED 6) | **Proven x-zstd** from the capture and the code (below): one-shot decode into one block of zstd's bound (29 x 131,072 = 3,801,088 B) next to the 788,910 B wire block, then a 3,608,227 B copy for `shrink_to_fit` |
| Fix | An x-zstd consensus or diff with a body folder is decoded **block by block into the card body file** by the libzstd already in the build (stock Arti's decoder library), its history beyond the current block read back from that file through a bounded cache; x-zstd microdescriptor batches decode into 64 KiB pieces. No second decoder, no change to the request |
| Host tests | `tor-dirclient` 33 of 33 (6 new, 4 MiB+ texts against stock's DStream, levels 1/3/9/19, windows 2^22 to 2^24, frames, corruption, truncation, limits); **mutation check fails the main test** as required |
| Board self test, warm (directory live, 512 KiB cache) | digest match, 3,800,000 B in **36.0 s**; region 4,696,188 -> peak **5,953,768** (rise 1,257,580); largest free block before 606,208, **lowest 606,208** |
| Board self test, in a cold start's work (2 MiB cache) | digest match, **17.4 s**; region 734,052 -> peak **4,776,856** (with the start's own LZMA consensus decode running at the same time); largest free block before 7,077,888, **lowest 3,145,728** |
| #158 and #160 on r161b | cold start + **full refresh at READY**: 0 refused, 0 escapes, `rust_outside` 0/0/0, region peak 7,388,120 (margin 611,880); second cold start 6,319,228, 0/0; warm start READY 22.3 s, 6,200,860, 0/0 |
| Loose ends | a `dir_body` row for every directory response (encoding, path, declared length; wire size before a one-shot decode); `torcancelat` reports `tor_stopped`; `stop_153` and `md_123` pass with parallel threads, `md_123` on synthetic input |

New image **r161b** `586f3898217c8b5588b01a2aedc4dc7927ac8c6e631f3964d6cd2a4fc254b9e2` (7,139,616 B: + the 1,020,758 B self test file in
flash; app partition 8 MB), ELF `e152484173acacf5495c0058748af2eece844f467ad8a20a779346ce515a1009`. Partition table and sdkconfig identical
to r160b. r161a (two-block segment) was built and never installed.

## 1. The fault and every remaining one-block place

### What works
Every consensus in #155 to #160 that was not x-zstd: x-tor-lzma through `XzThread` into a card body file (#122), identity and deflate
through `FileSink` (#158). Neither makes a block of the body's size.

### The exact difference in B160 (capture `B160`, r160b)
- `start_ceiling_exceeded`: `biggest_request` **3,801,088**; region `large` row: ... **788,910, 3,801,088, 3,608,227**, 1,200,480;
  `decode` activity at the region's peak 3,608,672 (peak 3,897,344); region 7,822,868 used, `below_reserve` 1.
- 3,801,088 = 29 x 131,072 exactly: `lab::decode`'s zstd branch reserves `min(8 x wire, ZSTD_decompressBound)`; for a frame without a
  content size (Tor's) the bound is blocks x 128 KiB; 8 x 788,910 is larger, so the bound is the room. The LZMA one-shot would reserve
  5 x wire = 3,944,550 (or grow in text-place steps), the stream decoders never reserve a room. So the body **was x-zstd** (now proven
  from the code and the numbers; the header itself was not printed in B160, which r161 now does).
- 788,910: the wire body, joined into one block by `read_body_inner` before the one-shot decode. 3,608,227: the decoded text,
  `out.shrink_to_fit()` reallocating it while the 3,801,088 block was still live.

### Which state changed
Only the cache's choice of encoding. Same request (Accept-Encoding unchanged), same board state as the passing cold starts.

### Places where a directory body or text of more than 64 KiB was decoded or held in one block (lab `5bab3fa`)
(an audit of `tor-dirclient`, `tor-dirmgr`, `tor-consdiff` and `p4-tor`, checked at the named functions; request limits: consensus and
diff 16 MiB - 1, microdescriptors 8 KiB x digests with at most 500 per request, certificates 16 KiB x ids.)

| # | Place | Documents | Encodings | When | Largest block | After #161 |
| --- | --- | --- | --- | --- | --- | --- |
| A | `read_body_inner`, final join | any body read with `keep` | wire bytes (one-shot paths), text (identity/deflate in RAM) | every RAM path | body size | consensus/diff x-zstd: **no longer** (streamed to the decoder thread); the RAM paths below keep it |
| B+D | `send_request` one-shot branch, `lab::decode` zstd | consensus, diff, certs | **x-zstd** | always (no body file for zstd) | wire + min(8 x wire, blocks x 128 KiB, limit), then I | consensus/diff with a body folder: **card path** (next section); certificates (about 14 KB wire) and the no-card case unchanged |
| E | `lab::decode` LZMA-alone | consensus, diff, certs | x-tor-lzma | stream switch off, thread spawn failure, thread without a result | 5 x wire guess or text-place steps | unchanged (none of these happen on the board: the switch is on, every capture shows `card_lzma`) |
| F, G | `.xz` container | any | x-tor-lzma with the .xz magic | Tor never sends it | up to about 2 x text | unchanged |
| H | `XzThread` RAM text | consensus without a body folder, certs | x-tor-lzma | no card | text | unchanged (no card) |
| I | `out.shrink_to_fit()` after a one-shot decode | as B, E, F | | always | a copy of the text next to the room | gone for x-zstd consensus/diff with a card |
| J | `SpoolWriter::read_back` | microdescriptor batch | all | md spool on | wire size (51.6 to 57.6 KB measured) | unchanged (below 64 KiB in every capture; up to 4 MB in theory) |
| K | md spool decode | microdescriptor batch | identity, deflate (text), **x-zstd (bound: 262,144 at 2 blocks)** | md spool | text or zstd bound | **x-zstd: 64 KiB pieces** (board: 20 batches per start, every one this path); identity/deflate unchanged |
| L | `SpoolFile::read_checked` | microdescriptor batch | all | applying a batch | text (about 240 KB) | unchanged (stock's parser takes the batch text whole) |
| M | `BodyFile::read_checked` | diff (and a full consensus if the streamed parse is off) | all | a diff | diff text | unchanged |
| N, O, P, Q | consdiff `StrOut`, stock `apply_diff` fallback, `text_of`, `try_string` | diff result, stored base | all | the diff not applied through the card, or fallbacks | consensus size | unchanged (fallback paths; the card path applies diffs as a stream since #121) |

**Remaining after #161** (all of them are either not consensus bodies, or fallbacks not taken on the board): the x-zstd one-shot for
certificates and for a consensus when no card is present (B/D), LZMA fallbacks (E to H), the microdescriptor wire block and batch text
(J, K for identity/deflate, L), the diff text (M) and the stock fallbacks for applying a diff (N to Q). The consensus itself, in every
encoding Arti accepts, no longer has a block of its size when a body folder is set.

## 2. The decoder: libzstd with its history on the card

**No architecture change and no second decoder** (step 6): the decoder is the libzstd 1.5.7 that is already in the build (zstd-sys
2.1.2, the same C library stock Arti uses through async-compression). The lab carries a copy of zstd-sys as published
(`p4-deps/zstd-sys-2.1.2`, licence BSD-3-Clause, bundling libzstd 1.5.7 under BSD-3-Clause OR GPL-2.0; no new crate) with a lab hook
of about 60 lines (`zstd-sys-lab161.patch`), the way #122 patched lzma-rs.

- Driven block by block with libzstd's buffer-less API (`ZSTD_decompressBegin`, `ZSTD_nextSrcSizeToDecompress`,
  `ZSTD_decompressContinue`), on its own thread (`dirzst`, 32 KiB stack, the decode priority), fed while the body arrives (the same tee
  as `XzThread`; the wire bytes are read, counted, timed and limited exactly as before).
- Output: one block at a time into a RAM segment of **131,584 B** (one block of 128 KiB and libzstd's slack); each block, once decoded,
  is appended to the card body file (`FileSink`: SHA3-256 while written, synced, removed on any error or cut).
- History: every match that reaches before the current block goes, in libzstd's sequence executor (the extDict branch of its four
  `ZSTD_execSequence*` functions), to the hook instead of to a second RAM segment. The hook reads the bytes from a cache of
  `cache` bytes in 4 KiB blocks (least recently used goes first), filled as blocks are written (the nearest history stays in RAM) and
  read back from the body file for older matches. The cache is #122's: **2 MiB at a start, 512 KiB once a directory is live**.
- What the decoder holds: the segment (131,584), one input block (131,088), the cache, libzstd's context (about 96 KB, Tor's C heap:
  `c_heap` peak 96,832), the channel's backlog of wire pieces of at most 32 KiB. No block of the body's or the text's size.
- The result is the same `BodyFile`, the same `lab_take_file`, the same streamed parse and checks in tor-dirmgr as every other encoding.
  Without a body folder (no card): the one-shot RAM decode, as before.
- x-zstd microdescriptor batches (step 5): the same decoder with a history in 64 KiB pieces in RAM (the batch text is kept in RAM in
  any case); its bound was 262,144 B at 2 blocks (#139) and up to 8 x wire with small blocks, more than 256 KiB, so it is covered.
  Every microdescriptor batch on the board in this series was x-zstd and took this path (20 per start).

Lab rows: `dir_body` (below), the save of a decode in `update.detail.decodes` as before, `lab_zstd::last()` and counts in the self
test's row.

## 3. Security
- libzstd's own checks stay in force (frame header, block types and sizes, Huffman and FSE tables, literal and sequence bounds, offsets
  within the frame's history: `virtualStart`, unchanged, before the hook is asked), and **the frame checksum is verified when present**
  (buffer-less mode validates it at the frame's end).
- Stock's limits: a frame window above **2^27** (libzstd's default `windowLogMax` for a DStream, what stock uses) is refused; a match
  offset above the frame's window is refused (stock's encoder never makes one); a declared content size above the object limit is
  refused before decoding; the output never exceeds the object limit (`ResponseTooLong`).
- Errors: truncated, corrupt or oversized input gives the error the one-shot path gives (`IoError(InvalidData)`, `ResponseTooLong`,
  `IoError(OutOfMemory)`), never a panic (the hook runs under `catch_unwind` and only copies within bounds it checks), never partial
  output: the body file is removed by `FileSink`'s drop on every error.
- The request is unchanged (byte-identical; Accept-Encoding untouched). No check of tor-dirmgr changed.
- The hook is active only for the one libzstd context it names (`ZSTD_lab_setHook`), one decode at a time (a lock); every other libzstd
  use (the certificates' one-shot decode, the SimpleGo core's own zstd, which is a separate copy by the archive's symbol prefix) is
  unchanged.

## 4. Host tests (all synthetic text; no directory data)
`cargo test --release -p tor-dirclient --lib` (nightly-2026-10-19, `D:/t161/tgt-host`): **33 of 33** (27 before + 6 new):

| Test | What |
| --- | --- |
| `same_as_stock_161` | a 4,494,304 B consensus-like text (random names, digests, private addresses; a 48 KiB random block at its start repeated at its end, so a match reaches back across the whole text) compressed as Tor does (streaming, no content size) at levels 9 (Tor's consensus cache), 3, 1 and 19, windows default (2^22), 2^22, 2^23, 2^24, with and without checksum; decoded through the card history with caches 2 MiB, 512 KiB, 64 KiB and 4 KiB, and through 64 KiB pieces: **byte for byte stock's DStream output** every time; small caches read back; a match beyond (text - 200,000 B) seen |
| `mutation_read_back_is_seen_161` and the **mutation run** | with every block read back from the card changed in one byte (`mutate_read_back`, or `SG_MUTATE_161=1` for the main test), the output differs: **`same_as_stock_161` FAILED** under the mutation ("level 9 wlog None cache 2097152: output differs"), passes without it |
| `frames_as_stock_161` | two frames, a skippable frame and an empty frame in one body: as stock |
| `errors_as_stock_161` | cuts at 13 points (header, blocks, checksum) with and without checksum: an error, as stock; 200 changed bytes each way: an error exactly where stock errs, otherwise stock's output; one byte over the limit: `TooLong`; a declared size over the limit: refused before any output; a 2^28 window: refused, as stock refuses it; empty and non-zstd input: an error |
| `zstd_consensus_to_file_161` | through `send_request` with a body folder: a body file with the text and its SHA3-256, nothing in RAM, no file or permit left; a changed and a cut body: the one-shot path's error, no file |
| `zstd_md_pieces_161` | microdescriptor batches at levels 1, 3, 9: pieces of at most 64 KiB, the one-shot decoder's text; limit and cut errors as the one-shot decoder |

Also passed: `tor-dirmgr` lab suite 68 of 68; p4-tor `decode_139` 4 of 4 (`--test-threads=1`, as its suite runs it; in parallel its
census tests count each other's blocks), `decoders088` 4, `decoders090` 3, `files_125` 2, `stop_160` 2, `xz_099` 2, `md_fault_127` 1,
`cold_122` 4, `refresh_121` 1 and `stream_120` 1 (both with `SG_DIR_117` set: without it they stop at their precondition, recorded).

## 5. Board

### Self test (`zstdtest`, lab only)
`p4-tor/lab161/zst161.bin` is made on the PC by the ignored test `make_selftest_frame_161`: a 3,800,000 B synthetic text, level 9, no
content size, the encoder's own window (2^22 = 4 MiB, as Tor's), frame 1,020,702 B, SHA3-256 of the text
`24eb11c3e9b1da2e845166e0dcadab5b59b3b7903ef6ced0719f9686aea15c1e` (not in git). It is in the image's flash (the no-XIP image reads it
through the flash cache: no PSRAM). The console command writes the frame to `/sdcard/tor/zst161.bin`, then feeds it from the card in
32 KiB pieces, at most 256 KiB ahead of the decoder, to the same `ZstdThread` a downloaded consensus uses (body folder, cache in force),
compares the body file's length and SHA3-256, removes both files, and prints `zstd_selftest`; a sampler reads the region every 10 ms.

| Run | When | Cache | Time (decode) | Region used before -> peak (rise) | Largest free before / lowest | Read-backs (card read) | Fetches, longest offset | Digest |
| --- | --- | ---: | ---: | --- | --- | ---: | --- | --- |
| O161 | warm board, directory live, after a full refresh | 512 KiB | 36.0 s | 4,696,188 -> **5,953,768** (1,257,580) | 606,208 / **606,208** | 22,046 (89.2 MB, 24.8 s) | 55,926, **3,750,987** | **match** |
| C161 | 3 s after `torgo` of a cold start (its consensus, x-tor-lzma, decoded at the same time from 43 s) | 2 MiB | 17.4 s | 734,052 -> **4,776,856** (4,042,804 with the start's own work) | 7,077,888 / **3,145,728** | 2,216 (10.2 MB, 9.6 s) | 55,926, 3,750,987 | **match** |
| W161 | warm start (fresh boot), 35 s after READY | 512 KiB | 39.1 s | 4,887,588 -> **6,200,312** (1,312,724) | 2,293,760 / **1,736,704** | 22,046 (89.2 MB, 27.9 s) | 55,926, 3,750,987 | **match** |

29 blocks, 28 restarts of the segment, window 4,194,304 every time; 0 refused, 0 escapes in each run. The longest offset is the
synthetic text's repeated head (the whole window back). The read-backs dominate the time at 512 KiB: a real x-zstd refresh body would
take about as long; at a start (2 MiB) the decode is about twice as fast.

**No cache sent an x-zstd consensus in this series** (every consensus `dir_body` row: x-tor-lzma, `card_lzma`). Caches did send
x-zstd for certificates (one-shot, 13,946 B wire) and for **every microdescriptor batch** (20 per start, 51,625 to 57,583 B wire, about
240 KB text each): all through the new pieces path, 0 refused.

### #158 and #160 still hold (r161b)
| Run | Case | Result | Refused / escapes | `rust_outside` | Region peak (margin) | Task-wdt |
| --- | --- | --- | --- | --- | --- | ---: |
| O161 | install `--hold`, `comreset`: the card had no complete slot after #160, so a **cold start**; `torupdatefull` at READY (#160 A); the self test after the refresh | READY 105.8 s (runner 108 s), saved generation 1 (38.0 s); full refresh held until the save, then ran (request at 160 s, x-tor-lzma body to the card, parsed and replaced) | **0 / 0** | 0 / 0 / 0 | **7,388,120 (611,880)** | 0 |
| C161 | `torcancelat 0`, `sdformat16`, cold start with the self test in its work | READY 100.5 s after the start, saved generation 1 (33.9 s) | **0 / 0** | 0 / 0 / 0 | 6,319,228 (1,680,772) | 0 |
| W161 | fresh boot, **warm start** from C161's slot, the self test | READY 22.3 s after the start (slot 0, generation 1, its compact file used) | **0 / 0** | 0 / 0 / 0 | 6,200,860 (1,799,140) | 0 |

Full refresh at READY of a cold start: #160's C2160 had 7,328,204 (margin 671,796); O161 7,388,120 (611,880), 0/0: #160's fix holds
(the index at 698,584 B at the peak). Every first boot of the new image watched: no panic, no stack overflow, no boot loop.

## 6. Loose ends
- **Body row** (`dir_body`, every image): for every directory response with status 200, right after its headers and before its body is
  read or decoded: kind (consensus/diff, certificates, microdescriptors, other), encoding, the path it will take (`card_lzma`,
  `card_zstd`, `card_stream`, `oneshot_zstd`, `spool_zstd_pieces`, ...), the Content-Length if the cache sent one (none did); and, for
  the paths that read the whole body before decoding (one-shot, md spool), a second row with the wire size before the decode starts
  (`oneshot_read`, `spool_read`). Streamed paths decode as the body arrives, so their wire size is only known at the end (the existing
  `req` row). O161: 45 rows, C161: 42 + 2 cut by another task's print (one of them the consensus row, recovered from the line).
- **`torcancelat`** (desk `app.c`): after `sgtor_start_cancel` returns, the same `tor_stopped` poll as `torarenastop` (one helper):
  C161: `{"after":"cancel","rc":0,"ms":1311,"after_stop_return_ms":348}`, nothing running.
- **Host tests**: `stop_153` holds one lock per test for its whole run (the process-wide stop switch is no longer met by another
  test): **3 of 3 with parallel threads** (was 1 of 3). `md_123`'s `changed_byte_refused_as_stock_refuses` now builds 3,000 synthetic
  microdescriptors (about 450 B each, random keys and family, each accepted by stock's parser, checked) instead of the private copy's
  first 3,000: its 1 MiB precondition no longer depends on that copy. In parallel it then still failed at its save check (3 of 4;
  with `--test-threads=1` 4 of 4): the file's tests share the store's refusal counter and card permits; the same per-file lock as
  `stop_153`: **4 of 4 in parallel, twice**. Test-only changes.

## Board series
Image installed with the lab installer and `--hold` (`board092.py install`, PASS: identity, 32 MiB flash, nvs_keep, phy_init and the
core NVS unchanged). COM8 only; COM14 not touched. `run092.py` boot cap 248 -> 252 (budget 3 cold, 5 warm); ledger 244 -> 247 (three booked boots: O161's `comreset`, C161 and W161's `torphone warm`; the installs with `--hold` do not boot).

| Run | Plan | Starts | Notes |
| --- | --- | --- | --- |
| O161 | `first161` | 1 cold | install r161b, `comreset`; cold (no slot), `torupdatefull` at READY, self test warm |
| C161 | `coldz` | 1 cold | `torcancelat 0` (with `tor_stopped`), `sdformat16`, `torphone warm`, `torgo`, self test 3 s later |
| W161 | `warmz` | 1 warm | `torphone warm`: warm start, self test |

Starts: **2 cold** of 3, **1 warm** of 5. COM8 is back on **r113a with `--hold`** (install PASS, not booted).

## Rules
- Security checks and request headers: unchanged (section 3). Frozen transport API unchanged; public headers unchanged (`board_smp.rs`
  gains the lab-only `sgtor_lab_zstd_selftest`; the desk `app.c` declares it).
- No new crate and no PC install: zstd-sys 2.1.2 was already in the build; the lab now builds it from a local copy (as lzma-rs).
- `upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch` untouched.
- No stored directory, compact file, key, guard state, relay id, address or capture in this change, its logs or this report; the self
  test's text and every host test text are synthetic (private 10.x addresses, random names).
- No eFuse, Secure Boot or flash encryption action; no erase-flash; guard state not touched.
- Privacy check (`privacy092.py`, base `74cad20`, private folders 086, 088, 090, 092, 095, 101, 116 and 122) before the push: 51
  published files, **1 failure, not from #161**: `lab158.patch` (#158, already on the remote) carries one IPv4 literal, the synthetic
  `10.0.0.1` of #158's host test text. None of #161's files fails; the private folder's name appears in `lab161.patch` only as an
  existing context line (the default path of `SG_DIR_117`, published since `lab117.patch`).

## Time
08:04 to about 09:15 by the PC clock: about 1 h 10 min of 3 h. Two board builds (r161a 08:23 to 08:32, not installed; r161b 08:35 to 08:39; pwsh 7 from PowerShell, `build-desk.ps1 -Out D:/t161/desk-r161X -SimpleGo D:/t101/simplego -Core 2b814e1 -Relay relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3 -Stacks133 -Labels145 -Gens150`, settings as r160b). Board runs 08:41 to 09:01, r113a back at 09:03. No wait for a network event longer than 20 minutes (longest: O161's first READY, 108 s). Temporary target dir `D:/t161/tgt-host` deleted; the image folders `D:/t161/desk-r161a` and `D:/t161/desk-r161b` stay.

## Follow-ups
- An x-zstd consensus from a real cache was not seen in this series (none since B160); the path is proven by the host tests and the
  self test only. A refresh with an x-zstd body at 512 KiB takes about 36 s of card read-backs; a larger refresh cache or a smarter
  cache policy would shorten it.
- Microdescriptor batches keep their wire (J) and text (L) blocks (51 to 58 KB wire, about 240 KB text): the text is what stock's
  parser takes in one piece.
- The diff text (M) and the stock fallbacks for applying a diff (N to Q) still hold diff-sized or consensus-sized blocks when taken.
