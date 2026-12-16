# #122 results: the cold download decoded into a card file, card I/O measured per phase

Assignment: [#122](122-stream-cold.md). COM8 only (COM14 not touched). Desk image r122a (lab `c2e3043`, the
settings of r121a: XIP off, exit path off, the home relay's onion, Phone-like heap of 12,288 KiB with the largest
free block outside the region 983,040 B, 7 MiB region, Tor at priority 3). Lab:
[`lab122.patch`](../../experiments/arti-p4-desk/lab/lab122.patch) and
[`lzma-rs-lab122.patch`](../../experiments/arti-p4-desk/lab/lzma-rs-lab122.patch) against "lab121 state (r121a)"
(`136a326`). 1 MB = 10^6 bytes. Times of day are local (UTC+1).

## Result

| | |
| --- | --- |
| Step 0: merge | PR #36 heads checked (head `9e8008a0`, base `05adee61`, both as named), marked ready, merged with a merge commit: **`d34effee112b1acb3bef3cf61f5c358655d06b93`**, parents `05adee61` (main) and `9e8008a0` (feat/stream-refresh). Branch kept |
| Step 1: card I/O | **Measured, per phase.** Card writes and reads now go through one aligned 64 KiB buffer, whole buffers, one sync (`CardWriter`, `CardReader`), and every card call is timed. **The card's cluster size decides, not the buffer:** on this card's FAT32 with 1 KiB clusters 3.6 MB take about 10.6 s to write with either writer, reads 1.4 s; with 16 KiB clusters (`sdformat16`) **2.5 s and 0.5 s**, a 4 KiB read-back 1.1 ms instead of 28 ms. A real refresh (FAT32, no load): apply 16.2 s of which card 8.5 s, parse 17.5 s of which card 2.9 s; **#121's 124 s under the load were mostly computation** at Tor's priority (card about 22 s of it) (section 1) |
| Step 2: cold download through the card | **Built, on the board.** The `x-tor-lzma` body is decoded while it arrives into a new file in the store's folder (`/sdcard/tor/cnsdN.txt`), SHA3-256 while writing; the decoder's window keeps 2 x 64 KiB in RAM and reads older bytes back from the file (4 KiB blocks, 2 MiB cached); the file is checked and parsed by #120's streamed path, the checks of `add_from_download` unchanged; a failed or cut download leaves no file. **Region during both cold starts: 0 B** (#120: 4.85 MB). What still lands there in a cold start: nothing; the save afterwards uses its text place (section 2) |
| Step 3: compact check decides first | **Built, on the board:** the check runs outside the place and found the compact file valid in 3.0 s and 1.2 s without taking it; the place is taken only to write one (section 3) |
| Step 4: host tests | **PASS.** Side-by-side cold case **1,570,981 checks, 0 differences** (suite 4 of 4, 0 differences); a changed body byte gets stock's verdict 60 of 60, a changed text byte refused by both 120 of 120; a body cut in the middle leaves **no file** (5 of 5, and over the limit); a file changed after the write refused 40 of 40, between the reads 20 of 20; regression p4-tor 21 test files, tor-dirmgr 63, tor-consdiff 19 (section 4) |
| Step 5: board | Cold A (no load): READY **82.9 s** after `torgo`, region 0 B, saved; cold B (load): READY **309.6 s** (#120: 263.5 s), region 0 B, saved; warm from B's save: READY 33.9 s, region 0 B. Tor's total: **cold 9.61 MB / 9.93 MB: not met** (#120: 14.52 MB; the peak is now the microdescriptor phase outside the region); warm **6.90 MB met**; rest under the load **6.19 MB met**; the refresh under the load **INCONCLUSIVE** (the caches answered "not modified" until the session was stopped for the time limit). Internal RAM lowest 179,124 B (section 5) |
| Step 6: region | Only the save uses the region now (span at most 2,494,832 B). Allowed: **about 5.25 MiB** with today's layout, **2.5 MiB** with one place for the save; kept at 7 MiB (section 6) |
| Archive 0.122.0 | 64,933,268 B, SHA-256 `5754580303635bfcaddc388b15f30b2ba98aa6ec49412179bb8216c458513e81`, pinned; no lab row or hook in it (`cardbench`, `sdformat16` are desk-only); Phone link check **PASS** (build only) |

## 1. Card I/O: where the time goes, before and after (step 1)

**Measured how.** Every card call of the new paths is timed (`tor_dirclient::lab_card`: microseconds and KiB in
write, read and sync calls, file opens and removes), and each consensus that goes through the card leaves one
`card` record in the `update` row: phase 1 (the diff applied with the result written, or the body decoded and
written), its card time and, for a diff, the time reading the base (slot read and inflate); phase 2 (the
streamed check and parse, two reads), its card time. What is not card time in a phase is computation (apply,
SHA3-256, LZMA, parse) and waiting for the CPU. A console bench (`cardbench`, lab only) writes 3,600 KiB of
directory-like text with #121's writer and with #122's, reads it back with #121's reader and with #122's, and
times 400 window read-backs (4 KiB at spread offsets), on the card as it is, alone and under the #115 load.

**What changed** (the "after"; no buffer above 64 KiB):

- `CardWriter`: one 64 KiB buffer aligned to a cache line (the SD host moves it without its bounce copy),
  written whole at offsets that are multiples of 64 KiB, the rest at the end, then **one** sync (#121: a 16 KiB
  `BufWriter`, then one sync).
- `CardReader`: one aligned 64 KiB buffer filled whole (#121: an 8 KiB `BufReader`). Used for both reads of
  the streamed check, the save's checked copy, and the cold download's file.
- The decoder writes its 64 KiB pages straight from its aligned window (no copy).

**The bench** (`cardbench`, SG122 rows; 3,686,400 B; ms; the old writer's total includes making the text, the new
writer's total also its SHA3-256, so compare its card time):

| Card format, load | #121 writer: total | #122 writer: total / **card** (64 KiB writes) | sync | #121 reader (8 KiB) | #122 reader (64 KiB): total / **card** | 400 read-backs of 4 KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| FAT32, 1 KiB clusters (as #104 formatted it), no load | 11,361 | 15,843 / **10,625** | 39 / 38 | **1,424** | (bench fault: see below) | - |
| FAT32, 1 KiB clusters, #115 load | 14,935 | 28,958 / **13,399** | 42 / 53 | **4,565** | 4,369 / **4,295** | **11,329** (28.3 ms each) |
| **FAT16, 16 KiB clusters** (`sdformat16`), no load | 3,785 | 7,644 / **2,543** | 36 / 38 | **519** | 477 / **453** | **430** (1.1 ms each) |

- **Writes are bound by the card's cluster size, not by the buffer.** FatFs moves at most one cluster per card
  command; with this card's 1 KiB clusters every 1 KiB is its own two-sector write (about 0.35 MB/s whatever the
  buffer). With 16 KiB clusters the same 3.6 MB take 2.5 s of card time (1.45 MB/s), **4.2 times faster**. The
  aligned 64 KiB buffer and the single sync change little on either format (the sync was already one).
- **Reads were never the problem:** 3.6 MB in 1.4 s (no load) with #121's 8 KiB reader on 1 KiB clusters, 0.5 s on
  16 KiB clusters; the new reader is about as fast (reads are cluster-bound the same way).
- **A seek costs what the cluster chain costs:** a 4 KiB read-back at a spread offset 28 ms on 1 KiB clusters
  under the load (FatFs walks the chain from the file's start), 1.1 ms on 16 KiB clusters.
- Bench fault, kept as measured: the first run (no load, 1 KiB) failed at the #122 reader with "too many open
  files" (the bench kept #121's reader open; the card is mounted with `max_files = 4`, and a save had two slot files
  and a compact file open at that moment). The runs after it did not overlap a save. The real paths close each
  file before the next is opened (the decoder's file before the stream's reads).

**A real refresh per phase** (r122a's first boot: the stored consensus was old, Arti fetched a diff of 50,938 B
during the start; FAT32 1 KiB, no load; the `card` record of the `update` row):

| Phase | Total | Card | Card in detail | Not card (CPU: apply, SHA3, parse; waiting for it) |
| --- | ---: | ---: | --- | ---: |
| Apply, base streamed from the slot, result written | 16,182 ms | **8,532 ms** | writes 8,491 ms (3,549 KiB, 56 writes), sync 41 ms; base read and inflate 1,005 ms | 6,645 ms |
| Streamed check and parse (two reads) | 17,470 ms | **2,896 ms** | reads 2,893 ms (7,098 KiB, 116 reads of 64 KiB), opens 3 ms | 14,574 ms |
| #121 (t121a, the same case) | apply 15,700 ms, parse 17,200 ms | not measured | | |

**Where #121's 124 s under the load went** (its apply 42.1 s and parse 74.7 s, FAT32 1 KiB): the bench under the
same load puts the card at about 13 s for the write and about 9 s for the two reads; **the rest, about 95 s, is
computation at Tor's priority under the display load** (apply, SHA3-256, the parse of 10,100 entries), not card
I/O. The refresh under load in this run (section 5, FAT16) is the after.

## 2. The cold download through the card (step 2)

**Where** (lab `c2e3043`):

1. **The request** is unchanged (headers byte-identical; `Accept-Encoding` as before). The response's body is read
   by the same loop with the same progress-based timeout (#115: at least 16 KiB per 20 s window, at most 300 s,
   the object size limit on the compressed bytes); for a consensus with a card folder set the loop no longer keeps
   the compressed bytes (`read_and_decompress_keep(.., false)`: one 64 KiB piece reused; it counts and times them
   exactly as before), they only go on to the decoder thread (#099's `Tee`).
2. **The decoder** (`tor-dirclient` `XzThread`, `dirxz` thread, 32 KiB stack) decodes the `x-tor-lzma` body with
   lzma-rs's own LZMA decoder (the same `DecoderState` and range decoder, the same checks: header, dictionary size,
   every match distance against the declared dictionary and the output so far, the end marker, the object size
   limit) into a new **window** (`lzma_rs::lab::lzma_decompress_to_pages`): the page being written and the page put
   last (2 x 64 KiB, aligned) in RAM; each full page is **put** to the file at once (64 KiB at its offset) and
   digested (SHA3-256) as it is put; a match that reaches further back reads its bytes back **from the file** in
   4 KiB blocks, of which 2 MiB stay cached (least recently used goes first). The output is byte-identical to the
   decode into RAM (host test, real cache body).
3. **The file** is new in the store's folder (`/sdcard/tor/cnsdN.txt`, 8.3 names), opened read and write; synced
   once at the end. Any error (a decoder error, a cut body, the size limit, a card error, out of memory) drops it
   and **removes the file at once**; a reset leaves at most one, removed at the next boot with the refresh files
   (`cns*.txt`). The response then carries the file (`DirResponse::lab_take_file`) instead of a text; its body in
   RAM is empty.
4. **Check and parse** (`tor-dirmgr` `lab_apply_response`, then #121's `lab_add_file` on blocking tasks): a file
   that starts like a diff is read back (its digest checked) and goes on as text (a diff is small; #121 then writes
   its result to the card); a consensus goes through #120's streamed path exactly as #121's refresh file: first
   read (UTF-8, digests, layout, header and footer parsed by stock Arti's parser with the streamed signature
   hashes), second read (router entries in batches of about 64 KiB, each by the same stock parser into compact
   rows), the whole digest of both reads must equal the one computed while writing; then `add_from_download`'s
   checks in its order (the requested cutoff, the device floor, `lab_accept_unverified`: authorities, certificates,
   signatures, lifetime and tolerance, unchanged). The store keeps the file as the consensus's text
   (`ConsText::File`) until the save copies it into a slot (#121).
5. **Without a card folder** (the flash store), with the window cache set to 0, or for a body that is not
   `x-tor-lzma` (identity, deflate, zstd: Tor's caches send LZMA when it is offered) the body goes to RAM as
   before.

**Settings** (`dir_snapshot::BODY_BLOCK` 4,096, `BODY_CACHE` 2 MiB, read at `set_refresh_dir`). The real cache
body (763,550 B of `x-tor-lzma` for a 3,624,104 B consensus, private copy) reaches back over the whole text (the
largest match distance 3,619,472 B): the cache's size decides how often the decoder reads back from the card
(host, same body):

| Read-back block | Cache | Blocks read back | Bytes read back |
| ---: | ---: | ---: | ---: |
| 512 B | 256 KiB | 21,706 | 10.6 MiB |
| 4 KiB | 256 KiB | 18,483 | 72.2 MiB |
| 4 KiB | 512 KiB | 14,071 | 55.0 MiB |
| 4 KiB | 1 MiB | 8,389 | 32.8 MiB |
| 16 KiB | 1 MiB | 7,733 | 120.8 MiB |
| **4 KiB** | **2 MiB** | **2,647** | **10.3 MiB** |
| (64 KiB pages, 32 resident = 2 MiB) | | 2,258 | 141 MiB |

The whole window in RAM (3.6 MB) reads nothing back; 2 MiB with 4 KiB blocks reads 2,647 blocks: on the
desk card 1.1 ms each with 16 KiB clusters (about 3 s), about 28 ms each with 1 KiB clusters under the load (about
75 s; section 1).

**What still lands in the region during a cold start: nothing.** The region's only block during the cold starts
was the save's text place (after READY); the consensus text, the router list and the microdescriptor bodies all
stayed outside it (section 5). The microdescriptor downloads go into compact rows as before; their texts stay in
the store (in RAM, outside the region) until the save, and that phase holds Tor's heap peak (section 5).

## 3. The compact check decides first (step 3)

**Before** (#121): the once-per-session compact check was a `Due::CompactCheck` that took the whole text place
first and then read and checked the newest slot's compact file (every block, about 1.1 MB from the card) inside it,
4.5 s on the board, whether or not anything had to be written.

**Now** (`p4-tor/src/warm.rs`): the check runs **before** the place is taken, outside it (`dirflash::compact_needed`:
the file's header against the slot's generation and index digest, every block's digest and the MAC, as a load
reads it). Nothing to do: the check counts as decided without the place (a fifth counter in `checks`: compact
checks that found nothing) and a `dir_compact_checked` row says so. Work to do: the place is taken and the save
scope writes the compact file at once (no second check). Host test `save_check_121` (five counters) PASS.

**Board:** r122a's first boot (warm, store from #121): the compact check ran outside the place, found the
newest slot's compact file valid in 3,002 ms and **did not take the place** (`checks` [1, 1, 0, 0, 1]; at the
end of that boot [15, 14, 1, 0, 1]: 15 checks, 14 without the place, 1 save, 0 compact writes, 1 compact check
that found nothing). After a cold start the save writes the compact file itself, so no check is left
(cold A [6, 5, 1, 0, 1], cold B [2, 1, 1, 0, 1]).

## 4. Host tests (step 4)

| Test | What | Result |
| --- | --- | --- |
| `cold_122::real_body_to_file_equals_ram` | the real cache body (`full.arti`, private copy) decoded into a file with 10 window settings, fed in 1,498-byte pieces: the file equals the decode into RAM byte for byte, its SHA3-256 (computed while writing) equals the file's; the file goes with its last reference | **PASS** (read-back figures in section 2) |
| `cold_122::changed_byte_gets_the_ram_verdict` | 24 bytes of the body changed one at a time: decode into RAM and into a file give the same verdict, and the same bytes when both decode; no file left | **PASS** (24 of 24) |
| `cold_122::cut_body_leaves_no_file` | the body cut at 10, 30, 50, 70, 90 %, and the size limit below the text: refused, **no file** in the folder | **PASS** |
| `cold_122::cold_download_against_stock` | stock: the body decoded in RAM, the whole text parsed, the signatures checked (the private store copy's authority certificates); the lab: the body decoded into a file, the file streamed (two reads, `CardReader`), its whole digest against the write's, the same signature check. 60 changed body bytes; 120 changed text bytes (the body made again by lzma-rs's encoder); 40 changes of the file after it was written; 20 between the two reads | **PASS**: body 60 of 60 with stock's verdict (59 refused by both; 1 accepted by both: offset 13, the first byte of the range coder's input, which lzma-rs's decoder skips, so the text is unchanged; "stock" here is the lab's decode into RAM, lzma-rs since #088, compared with liblzma then); text 120 of 120 refused by both; file changed after the write **40 of 40 refused** (file digest); changed between the reads **20 of 20 refused** |
| Side-by-side, new cold case (`check_cold_file`, `lab117/side-by-side.ps1`) | the decoded body file: stock parses the whole text and builds its directory; the lab streams the file (1,000-byte reads) into rows and builds its directory; every comparison of #117/#120 (digests, signature hashes and items, rows, microdescriptors per batch of 500, `n_missing`, `have_enough_paths`, accessors, ids, families, weights, 2,000 seeded picks per role, HSDir lookups, link specifiers) | **1,570,981 checks, 0 differences** |
| Whole side-by-side suite | private: streamed 1,772,469 (#120), refresh 1,291,389 (#121), cold 1,570,981, compact 3,812,234; generated networks 125,880 / 121,056 / 125,862 | **PASS, 0 differences** (4 of 4) |
| Regression, p4-tor (`--features host-compact`, all 21 test files) | `arena_114`, `clock090`, `clock092`, `cold_122`, `compact_118`, `compact_119`, `decoders088`, `decoders090`, `lzma_window_112`, `pack_109`, `provision_112`, `refresh_121`, `save_check_121` (five counters now), `save_place_120`, `sgtor` (22), `sha3_098`, `stop_106`, `stop_load_107`, `store_103`, `stream_120`, `xz_099` | **PASS** |
| Arti's own tests in the lab | tor-dirmgr `--lib` (lab features) 63; tor-consdiff 19 | **PASS** |

## 5. Board (step 5)

Image r122a (installed with `--hold`, started by `comreset`, first boot watched to READY: 64.0 s after boot, no
panic), Phone-like heap (the largest free block outside the region **983,040 B** in every sample), 7 MiB region,
the #115 load (`cpusample on`, `dispload on 3000 15000`) where named. Runner
[`series122.py`](../../experiments/arti-p4-desk/series122.py), summaries
[`sum122.py`](../../experiments/arti-p4-desk/sum122.py). Three console sessions on one board: t122a (install,
first boot, benches, cold A, cold B), t122b (no boot at its start: a requested update, then the warm start), t122c
(no boot: the refresh under load); each handed over to the next by stopping the session (the board kept running).
The runner's `wait:card_bench` steps could not see SG122 rows and ran to their timeouts (time lost, nothing else).
Cold starts: Tor stopped (`torcancelat 0`), `sdformat16` (the card's store cleared and the card reformatted
FAT16 with 16 KiB clusters; guard state untouched), `torphone warm 12288`, `torgo`.

| | Cold A (no load) | Cold B (#115 load) | Warm from B's save | #120 cold (t120d, load) |
| --- | --- | --- | --- | --- |
| READY after `torgo` | **82.9 s** | **309.6 s** | 33.9 s after boot (21.2 s after Tor's start) | 263.5 s |
| Consensus phase (request to partial directory) | 40.4 s | 144.1 s | (stored: streamed 14.8 s) | 88.5 s |
| - body received and decoded into the file | 23.4 s (body 765,304 B) | 74.2 s (765,187 B) | - | - |
| - streamed check and parse of the file | 15.5 s | 63.2 s | - | - |
| Microdescriptor phase (partial to complete) | 28.9 s | 95.3 s | 1,000 left after 9,104 compact rows | 120.7 s |
| **Region during the start** | **0 B** (no block) | **0 B** (no block) | **0 B** | 4,845,818 B |
| Region at all | the save's text place only (after READY) | the save's text place only | none | |
| Tor's heap outside the region, peak | 8,262,396 B (microdescriptor phase) | 8,581,888 B (microdescriptor phase) | 5,646,457 B | 8,324,124 B |
| - at "response" (the download and decode) | 3,089,263 B | 3,162,862 B | - | - |
| - at "parsed" (the streamed parse) | 1,750,090 B | 1,618,691 B | - | - |
| C heap, peak | 96,544 B | 96,500 B | 304 B | 96,388 B |
| Decoder: window blocks read back / input queued at most | 2,673 / 442,411 B | 2,678 / 265,624 B | - | - |
| Saved | **yes** (generation 1, 18.2 s; in the place 1,393,904 B, span 2,468,096 B) | **yes** (generation 1, 191.8 s under the load; in the place 1,393,792 B, span 2,494,832 B) | - | |
| Tor's heap outside during the save: start, peak | 6,904,410, 7,676,038 | 6,943,674, 7,950,247 | - | |
| Save checks at the end ([all, without the place, saves, compact writes, compact checks with nothing to do]) | [6, 5, 1, 0, 1] | [2, 1, 1, 0, 1] | [1, 1, 0, 0, 1] (the compact check 1,194 ms, outside the place) | |
| Internal RAM, lowest | 207,176 B | **179,124 B** | 225,708 B | 184,960 B |
| Panic, unexpected boot | none | none | none | |
| `task_wdt` reports (IDLE0 starved; reports, not resets) | 0 | **14** (68 to 328 s after boot, `tor-rt` on CPU 0 in 11) | 0 | 7 |

**Card time per phase in the cold starts** (the `card` records; FAT16, 16 KiB clusters):

| | Cold A (no load) | Cold B (load) |
| --- | --- | --- |
| Phase 1: the decoder thread (body arriving, LZMA, SHA3-256, card) | 22,459 ms | 71,454 ms |
| - card writes (3,549 KiB in 56 writes of 64 KiB) | 2,702 ms | 3,204 ms |
| - window read-backs (2,673 / 2,678 blocks of 4 KiB, 10.4 MiB) | 3,430 ms (1.3 ms each) | 12,743 ms (4.8 ms each) |
| Phase 2: streamed check and parse | 15,477 ms | 63,174 ms |
| - card reads (7,098 KiB in 116 reads of 64 KiB, two passes) | 946 ms | 1,925 ms |
| Card share of both phases | 7.1 s of 37.9 s (19 %) | 17.9 s of 134.6 s (13 %) |

The body arrived faster than the decoder wrote it (up to 442 KB of compressed input queued, in RAM outside the
region): the decoder thread runs at Tor's priority and, under the load, needed 74 s from the request to the finished file.
The window's read-backs are the card's largest part; the parse is the largest part of all (CPU at Tor's priority
under the display load, as in #121).

**The refresh under the load: INCONCLUSIVE** (kept as measured). Session t122c: the load on from 12:23, a rest of
38 minutes, then `torupdate` at 13:01:48 for the hour's new consensus; Arti kept asking (the request counter went
from 26 to 63 by 13:09) and every cache answered "not modified": the new consensus had not reached them by
13:12, when the session was stopped to keep the time limit (one wait of 20 minutes started, not used up).
No refresh, so no "after" figure for a refresh under the load on the new card format; the first boot's refresh
(FAT32, no load, section 1) is the only refresh of this run.

**Rest under the load** (t122c, 12:23 to 13:12, the display load on; Tor at rest until the request at 13:01): **region 0 B** in every one of
the 106 `arena` samples (text and list places' peaks 0), **all 51 save checks decided without the place**
([51, 51, 0, 0, 1] at the end), Tor's heap outside 4.49 to 4.94 MB, internal RAM lowest 206,776 B, no `task_wdt` report.

## 6. Region and the 8 MB target (step 6)

**What the region holds now:**

| Case | Text place (4,456,448 B) | List places (2 x 1,441,792 B) | Region in use, peak |
| --- | --- | --- | ---: |
| **Cold start** (with or without the load) | **empty** (#120: the downloaded text, 3,633,578 B) | **empty** (#120: the router list, 1,212,240 B) | **0** (#120: 4,845,818) |
| Refresh, warm start, at rest, a check that decides nothing, the compact check that finds nothing | empty | empty | 0 |
| A save | the whole place while it runs; used at most 1,393,904 B, span at most **2,494,832 B** (the save right after a cold start under the load; after a refresh 1,539,200 B) | - | (place) |

**The size the measurements allow** (not changed, as asked): the save is the region's only user, and no case
uses a list place any more. With today's fixed layout (a text place and two list places) the text place must
hold the save's span (2,494,832 B): about **5.25 MiB** (5,505,024 B: a text place of 2,621,440 B and the two list
places); with a layout of one place for the save, **2.5 MiB** (2,621,440 B). Kept at 7 MiB.

**Tor's actual use per case** (as #117, #120 and #121: the region's peak in use, Tor's heap outside the region at
its peak, the C heap at its peak, and #115's figure for all of Tor's thread stacks at once, 1,253,376 B):

| Case | Run | Region in use | Heap outside, peak | C heap | Stacks | **Total** | 8 MB (8,000,000 B) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| **Cold start, no load** | t122a cold A | **0** | 8,262,396 | 96,544 | 1,253,376 | **9,612,316** | **not met** (1.61 MB over; #120: 14,519,706) |
| **Cold start under the load** | t122a cold B | **0** | 8,581,888 | 96,500 | 1,253,376 | **9,931,764** | **not met** (1.93 MB over) |
| Save right after cold A | t122a | 1,393,904 (in the place) | 7,676,038 | 96,544 | 1,253,376 | 10,419,862 | not met |
| Save right after cold B (load) | t122a | 1,393,792 (in the place) | 7,950,247 | 96,500 | 1,253,376 | 10,693,915 | not met |
| **Warm start from B's save** | t122b | **0** | 5,646,457 | 304 | 1,253,376 | **6,900,137** | **met** |
| Warm start with a refresh during the start (FAT32, bench and save in the same minutes) | t122a first boot | 0 (the refresh); 1,408,128 in the save's place | 6,666,648 (the refresh: both directories) | 96,512 | 1,253,376 | 8,016,536 | not met by 16,536 B (#121, same case: 7,767,445) |
| At rest under the load | t122c | **0** | 4,940,348 | 304 | 1,253,376 | **6,194,028** | **met** |
| Refresh under the load | t122c | - | - | - | - | - | **INCONCLUSIVE** (no new consensus reached the caches in the window; #121: 7,893,672, met) |

**Where the cold start's peak is now:** not in the consensus any more (3.09 to 3.16 MB of Tor's heap while the body
is decoded into the file: the window's 2 MiB cache, two pages, the queued compressed input; 1.62 to 1.75 MB while
it is parsed from the file), but in the **microdescriptor phase** (8.26 to 8.58 MB outside the region, as in #120:
8.32 MB): about 10,100 microdescriptors are fetched in batches, parsed into compact rows, and their texts are kept
by the store in RAM until the save writes them; the save right after READY then works beside all of them.

## Against the four criteria

| Criterion | Now | Status |
| --- | --- | --- |
| (1) All of Tor's PSRAM, stacks included, at most 8 MB in one region, every case | Cold start 9.61 MB (no load) and 9.93 MB (load), region **0 B** in both (#120: 14.52 MB); the save right after a cold start 10.42 to 10.69 MB; warm start 6.90 MB; at rest under the load 6.19 MB; the refresh under the load not run (INCONCLUSIVE; #121: 7.89 MB); Tor's heap is still outside the region | **not met for the cold start and its save** (the microdescriptor phase outside the region); met in actual use for the warm start and at rest; not met as "one region" (the heap is outside) |
| (2) Cold start and refresh clean 100 of 100 on the Phone | not measured here (desk: 2 of 2 cold starts READY and saved, the first boot's refresh through the card applied and saved; the refresh under the load INCONCLUSIVE) | open |
| (3) UI 60 fps, never below 50 | desk load model only (cold B: the model's frames per 10 s 133 at the lowest, 256 median; #120 t120d: 173 average); 14 `task_wdt` reports (IDLE0) during cold B | not measured on the Phone |
| (4) Internal RAM never below 100 KB | lowest 179,124 B (cold B under the load) | met on the desk |

## Checks

| Check | Result |
| --- | --- |
| Step 0: heads, merge commit, branch kept | PASS (`d34effe`, parents `05adee6` and `9e8008a`) |
| Host: `cold_122` (4 tests), side-by-side with the cold case, regression p4-tor (21 files), tor-dirmgr 63, tor-consdiff 19 | PASS |
| Board: first boot of r122a watched to READY | PASS (64.0 s) |
| Board: cold start without the load, through the card, saved | PASS (cold A) |
| Board: cold start under the load, through the card, saved | PASS (cold B); 14 `task_wdt` reports (not resets) |
| Board: warm start from the second save | PASS |
| Board: refresh under the load, through the card, saved | INCONCLUSIVE (no new consensus at the caches between 13:01 and 13:12; the first boot's refresh through the card: PASS, FAT32, no load) |
| Board: the compact check without the place | PASS (2 of 2 checks found nothing, neither took the place) |
| Board: Tor's total within 8 MB | FAIL for the cold starts (9.61 / 9.93 MB) and the saves right after them; PASS for the warm start and at rest |
| Board: panics, unexpected boots, boot loops | none |
| `cardbench` first run | FAULT of the bench (too many open files: it kept a reader open during a save), kept as measured |
| Archive 0.122.0: no lab rows or hooks; Phone link check | PASS |
| Privacy check on the diff | PASS (`privacy092.py`, base `d34effe`, private folders 086, 088, 090, 092 to 095, 101, 116 and 122): 14 published files, 104,977 needles, 0 failures |

## Boots (budget 3 cold, 4 warm)

| Ledger | Run | What | Booked |
| --- | --- | --- | --- |
| 172 | t122a | r122a's first boot (`comreset`; warm, a diff applied through the card during the start), READY 64.0 s | warm 1 |
| 173 | t122a | cold A (`sdformat16`, `torphone warm 12288`, `torgo`): READY 82.9 s after `torgo`, saved | cold 1 |
| 174 | t122a | cold B under the load: READY 309.6 s after `torgo`, saved | cold 2 |
| 175 | t122b | warm start from cold B's save: READY 33.9 s after boot | warm 2 |
| - | t122c | console session on the running board (rest under the load, the refresh, its save): no boot | - |
| - | - | r113a (main's normal image) installed with `--hold` (no boot) | - |

**2 of 3 cold, 2 of 4 warm**, no unexpected boot, no boot loop. Every first boot of r122a watched to READY.

## Follow-ups (named, not done)

- **The microdescriptor phase is now the cold start's peak** (8.26 to 8.58 MB of Tor's heap outside the region):
  the store keeps every microdescriptor text in RAM until the save. Writing them to the card as they arrive (as the
  consensus now) and saving from there is the next step towards 8 MB for the cold start; the save right after
  READY then needs less too.
- **The window's cache** (2 MiB) is about two thirds of the download's own peak (3.1 MB); 1 MiB would read back
  three times as many blocks (8,389), about 11 s more on this card under the load.
- **The decoder runs at Tor's priority:** under the load the decode took 74 s and the parse 63 s; the 14
  `task_wdt` reports of cold B fall in the same minutes. The parse at a higher priority for its batches only, as
  named in #121, is still open.
- **The Phone's card:** check its cluster size (section 1: 16 KiB or more); this desk card came with 1 KiB
  clusters from #104's format and is now FAT16 with 16 KiB clusters (`sdformat16`).
- The console runner (`console114.py`) cannot wait for SG122 rows (`wait:card_bench`); harmless, but it cost
  about 18 minutes of waiting in this run.

Evidence: [`cold-122.json`](../../experiments/arti-p4-desk/evidence/cold-122.json) (`sum122.py` per run: sizes,
counts and times only). **COM8:** r113a (main's normal image) written and verified with `--hold`; it runs at its
next reset or power-on. tor_state verified unchanged by every install.

Time: 10:56 to 13:16 (about 2 h 20 min) of the 2 h 30 min. Code: lab `c2e3043` (r122a) and `0345760` (tests).
PR: [#37](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/37) (draft).
