# #123 results: microdescriptors through the card at a cold start, the idle gate for core 0

Assignment: [#123](123-stream-microdescs.md). COM8 only (COM14 not touched). Desk images r123a (lab `2652115`)
and r123b (lab `d48be48`), both with the settings of r122a: XIP off, exit path off, the home relay's onion,
Phone-like heap of 12,288 KiB with the largest free block outside the region 983,040 B, 7 MiB region, Tor at
priority 3, the desk card FAT16 with 16 KiB clusters. Lab: [`lab123.patch`](../../experiments/arti-p4-desk/lab/lab123.patch)
against "lab122 state (tests)" (`0345760`). 1 MB = 10^6 bytes. Times of day are local (UTC+1).

## Result

| | |
| --- | --- |
| Step 0: merge | PR #37 heads checked (head `49fee46d`, base `d34effee`, both as named), marked ready, merged with a merge commit: **`754f622b00311706a54f5a86fcb43cb55f611745`**, parents `d34effee` (main) and `49fee46d` (feat/stream-cold). Branch kept |
| Step 1: microdescriptors through the card | **Built, on the board.** Every microdescriptor text the store gets (after stock's checks: parsed by stock's parser, its SHA-256 the digest asked for) is appended to a file in the store's folder (`/sdcard/tor/mdsN.txt`, 64 KiB writes) instead of RAM; every read (Arti's cache path and the save) checks the text's SHA-256 against its digest again. The save took all 10,113 texts (4.85 MB) from the card. Tor's heap peak outside the region: cold no load **7.13 MB** (#122: 8.26 MB), under the load **6.08 / 5.98 MB** (#122: 8.58 MB). Tor's total: **cold under the load 7.42 and 7.33 MB: met**; **cold without load 8.48 MB: not met** (0.48 MB over); **the save right after a cold start 9.63 to 10.04 MB: not met** (section 1, 5) |
| Step 2: core 0 watchdog | **Cause found, not fixed (FAIL against 0 reports).** No single Tor task: after `torgo` both cores' idle share falls to 0 to 4 %; Tor's runtime workers (network, cells, TLS) take 26 to 47 % of the CPU, the decoder 5 to 28 %, the display model the rest, and its late frames run back to back. The idle gate (Tor's yield points sleep while an idle task is starved, priorities unchanged): eager (r123a, 0.4 s): **2 reports**, but READY **457.3 s** (+148 s); spaced and also in the cell reactors (r123b, 1 s, one sleep per thread per 100 ms): **6 reports**, READY **304.9 s** (#122: 14 reports, 309.6 s). When Tor steps back the display model's late frames take core 0 (section 2) |
| Step 3: refresh under the load | **Measured: saved, yes.** Requested at 16:05:25 under the load; a diff of 29,470 B, refresh **119.9 s** (#121: 124.2 s), card **5.1 s** of it (write 3.2 s, reads 1.9 s); region 0 B; **Tor's total 9.47 MB: not met** (peak 8.12 MB outside the region while the new directory is swapped in; #121: 7.89 MB) (section 3) |
| Step 4: host tests | **PASS.** Card against RAM with the 10,265 real microdescriptors: 54,259 checks, **0 differences** (the slots' texts and order, every text stock's document under its digest); a changed byte in the file **40 of 40 refused** by the store's read, by the save and by stock; a cut download (5 cuts): the cut document never filed, never readable; changed between write and read **20 of 20 refused**; side-by-side suite 4 of 4, 0 differences; p4-tor 22 test files; tor-dirmgr 64 (63 and the new store test); tor-consdiff 19 (section 4) |
| Step 5: board | Cold A (no load, r123a): READY 86.6 s after `torgo`, saved; cold B (load, r123a): READY 457.3 s, saved, 2 reports; warm from B's save: READY 33.8 s after boot, 0 reports; cold C (load, r123b): READY 304.9 s, saved, 6 reports. **Region during every start: 0 B**; internal RAM lowest **181,692 B** (section 5) |
| Step 6: region | The save is still its only user; its span is now at most **1,531,360 B** (#122: 2,494,832 B). Allowed: **about 4.25 MiB** with today's layout (a text place of 1.5 MiB and the two list places), **1.5 MiB** with one place for the save; kept at 7 MiB (section 6) |
| Archive 0.123.0 | 64,955,316 B, SHA-256 `a0f5574975711e39b64dcf3abe30a75cf79fd0b1ea650f4f61e701a4b49b47a8`, pinned; no lab export; Phone link check **PASS** (build only). It has the microdescriptor file and the idle gate at the yield points (r123a's Rust); the gate's C side is in the component (r123b's timing); the reactor gate (r123b) is not in it |

## 1. Microdescriptors through the card (step 1)

**Before** (#122): the store (`tor-dirmgr` `RamStore`) kept every downloaded microdescriptor text in RAM until
the first save, packed in 64 KiB blocks that a worker thread deflated (#109). The worker fell behind: at cold A's
#122 peak it had 1.24 MB of raw text waiting, with 0.94 MB deflated beside it.

**Now** (lab `2652115`):

1. **Stock's checks first, unchanged.** A microdescriptor download is parsed by stock's parser and each document's
   SHA-256 must be a digest that was asked for (`add_from_download`); only then does the store get the text
   (`store_microdescs`). Request headers are unchanged.
2. **The store writes it to the card.** With a card folder set (the store's folder, as for #121 and #122), the text
   is appended to the current microdescriptor file `/sdcard/tor/mdsN.txt` through a 64 KiB buffer (whole buffers
   written at the file's end); the store keeps a locator (`DocText::Card`: file, offset, length). A text still in
   the buffer is read from there. A card error keeps that text in RAM as before (counted).
3. **Every read checks the digest.** The store's read (Arti's cache path) and the save read the texts in file order
   through one 64 KiB window (`MdCardReader`) and check each text's SHA-256 against the digest it is filed under.
   A text that does not match is missing for Arti (it downloads it again) and stops the save (no slot is written
   with it). Arti's cache path then parses it again with stock's checks, as for a text from a slot.
4. **The save takes the texts from the card**, checked, into the slot as before (v4 blocks). Afterwards every
   text points into the slot; the file goes with its last reference: the next download opens a new file, and
   the old one is removed. Leftovers (`mds*.txt`) are removed at the next start with the refresh files.
5. **Compact rows are built as before** (from the parsed documents, not from the file).
6. Without a card folder (the flash store) or with the switch off (`MD_TO_CARD`, lab) the texts go to RAM and are
   packed as before.

**Card cost** (`mdcard` in the `bootstrap` rows, up to READY): cold A 9,000 texts, 4,277,705 B in 65 writes,
3.84 s of card time; cold B 8,613 texts in 62 writes, 5.68 s; cold C 8,613 texts in 62 writes, 6.23 s (the rest
of the 10,113 arrived after READY). **The card needs about 4.9 MB more free space** in the store's folder until
the first save.

**Memory** (Tor's heap outside the region, `bootstrap` rows): the microdescriptor phase now runs at 5.3 to
6.6 MB (#122: up to 7.6 MB, with peaks of 8.26 / 8.58 MB). Cold A's peak, 7.13 MB, is a short spike while
several microdescriptor responses (text and parse) are in RAM at once; under the load (fewer responses at once)
the peaks were 6.08 and 5.98 MB.

## 2. Core 0 and the task watchdog (step 2)

**What starves IDLE0.** The watchdog's own lines name what ran at the moment of each report: in #122's cold B
`tor-rt` 11 of 14 times; in r123b's cold C `tor-rt` 4 of 6, `lv_draw0`/`lv_load` (the display model) 2 of 6. The
program counters of #122's reports (r122a's ELF) were spread over Tor's work: the LZMA decoder, SHA3, the
directory manager, AES and SHA-1 of the cells, a channel's wait. The CPU samples (`cpusample`, every 2 s) show
why it is no single task: before `torgo` the display model alone leaves 23 % idle; after it the idle share falls
to 0 to 4 % of both cores for minutes. Tor's runtime workers (network, cells, TLS: `rt`) take 26 to 47 %, the
decoder (`dec`) 5 to 28 %, other Tor threads about 5 %, the display model 40 to 54 % with its frames late (17 to
25 frames per second of 53): a late frame starts the next at once, so the model never waits either. The
watchdog runs with a 20 s timeout here: a report means IDLE0 did not run once in 20 s.

**The idle gate** (`components/simplego_tor/sg_tor_threads.c`, archive's `yielding::set_idle_gate`; priorities
unchanged): each core's idle task stamps the time it last ran (an idle hook); Tor's yield points (the existing
ones in the parser, the decoder, the stream and diff paths, the pack worker, and new ones at each 64 KiB of the
card reader, the decoder's page writes, the stream's batches and the microdescriptor file's writes) ask the gate
first; it sleeps the thread a tick at a time (at most 5) while an idle task is starved. The gate's counters are in
the `bootstrap` rows (`gate`: ticks slept, sleeps).

| Cold start under the load | #120 (t120d) | #122 (cold B) | r123a cold B: gate after 0.4 s starved, at every yield point | r123b cold C: gate after 1 s, at most one sleep per thread per 100 ms, also in the channel and tunnel reactors |
| --- | ---: | ---: | ---: | ---: |
| READY after `torgo` | 263.5 s | 309.6 s | **457.3 s** | **304.9 s** |
| `torgo` to Tor's start | | | 56.7 s | 54.1 s |
| Tor's start to the consensus request | | | about 145 s | about 0 s |
| Request to body decoded into the file | | 74.2 s | 87.9 s | 73.7 s |
| Streamed check and parse | | 63.2 s | 57.9 s | 62.5 s |
| Consensus phase (request to partial) | 88.5 s | 144.1 s | 151.3 s | 142.4 s |
| Microdescriptor phase (partial to complete) | 120.7 s | 95.3 s | 98.8 s | 105.4 s |
| Gate: ticks slept / sleeps | - | - | 29,676 / 6,108 | 11,070 / 2,260 |
| `task_wdt` reports (IDLE0) | 7 | 14 | **2** (68 and 88 s after boot) | **6** (68 to 168 s after boot, then none) |

- The eager gate (r123a) nearly removed the reports but held Tor back for minutes (2.5 minutes before its consensus
  request alone). The spaced gate (r123b) keeps Tor at #122's speed but leaves 6 reports, all in the first 170 s
  after boot (connections and the consensus download).
- **Why the gate is not enough here:** when Tor's threads sleep, the display model's late frames take core 0, so
  IDLE0 still does not run. Only a frame that ends inside its 19 ms leaves idle time, and that needs Tor's share
  of the CPU below what it takes during the download. The remaining options change priorities or Tor's CPU
  demand, which this step excludes: Tor's runtime workers or decoder below the display's draw tasks during the
  start (#115's `torprio` exists for the lab), or a lower Tor CPU demand during the download.
- The cold start without the load had no report with either gate (r123a cold A: 0, gate 5,078 ticks).

## 3. Refresh under the load (step 3)

Session t123c on the running board (r123b, no boot), 1,446 s after cold C's start: the load on at 16:05, the
update requested at 16:05:25 (between 5 and 25 minutes past the hour, as asked); one wait of 20 minutes was enough.
The cache sent a diff (29,470 B, `x-zstd`); the result went to the card and was checked and parsed from it (#121's
path); the store kept its microdescriptors in the slot and put the few new ones into a new card file.

| | Refresh under the load (t123c, FAT16 16 KiB) | #121 (t121b, FAT32 1 KiB, load) | #122 |
| --- | --- | --- | --- |
| Refresh time (request to replaced) | **119.9 s** (update row: 119.8 s) | 124.2 s | INCONCLUSIVE |
| Diff applied, result written to the card | 31.5 s, of which **card 3.23 s** (3,553 KiB in 56 writes, sync 4.5 ms), base read and inflate 2.6 s | 42.1 s | |
| Streamed check and parse (two reads) | 71.0 s, of which **card 1.87 s** (7,106 KiB in 116 reads) | 74.7 s | |
| Card share | 5.1 s of 102.5 s (5 %) | about 22 s | |
| Region | **0 B** during the refresh; the save's text place afterwards (in use 1,395,696 B, span 1,526,768 B) | 0 B | |
| Tor's heap outside the region, peak | **8,121,267 B** (between "partial" and "replaced": the new directory filled beside the old one) | 6,543,748 B | |
| **Saved** | **yes** (173.7 s under the load; checks [20, 18, 2, 0, 1]) | yes | |
| `task_wdt` reports during the refresh | 0 | | |
| Internal RAM, lowest | 185,712 B | | |

**Tor's total during the refresh: 8,121,267 + 96,300 (C heap) + 1,253,376 (stacks) = 9,470,943 B: not met**
(#121: 7,893,672 B, met). The stage rows put the peak in the swap of the two directories (heap 7.12 MB at
"partial", 8.12 MB before "replaced", 5.46 MB after); the largest live blocks at the peak are two blocks of about
0.8 MB each (made at the start). Why this swap needs 1.6 MB more than #121's could not be settled in the time left
(#121's run was on another card format and another hour's consensus); kept as measured. Its save: 1,395,696
(place) + 6,927,300 + 96,300 + 1,253,376 = 9,672,672 B, not met.

## 4. Host tests (step 4)

| Test | What | Result |
| --- | --- | --- |
| `md_123::real_mds_card_against_ram` | the 10,265 real microdescriptors of the private store copy: each accepted by stock alone under its digest; written to a card file as the store does; read back through the store's reader (in and out of order), each again stock's document under its digest; saved into a slot from the card and the same texts from RAM into another slot: same texts, same order; the file goes with its last reference | **PASS**: 54,259 checks, **0 differences** |
| `md_123::changed_byte_refused_as_stock_refuses` | 3,000 real microdescriptors on the card; 40 bytes of the file changed one at a time after the write: the store's read, the save and stock (the changed document as a download) | **PASS**: refused **40 of 40** by the read, 40 of 40 by the save, 40 of 40 by stock; the neighbours read back unchanged |
| `md_123::cut_download_leaves_no_usable_entry` | 60 real microdescriptors as one download, cut at 10, 30, 50, 70 and 90 % inside a document; stock's acceptance, then the store's file | **PASS**: only whole documents before the cut accepted; the cut one never filed; its partial text under its digest refused |
| `md_123::changed_between_write_and_read_refused` | a text read back once, then a byte of the file changed, read again, restored | **PASS**: **20 of 20 refused**, readable again after the restore |
| tor-dirmgr `card_round_trip_123` (new) | the store with a card folder: 3,000 texts to the card (none packed, 0 bytes of text in RAM), read back; a changed byte makes that one text missing; a file no text refers to is replaced and removed | **PASS** |
| Side-by-side suite (`lab117/side-by-side.ps1`) | private: streamed 1,772,469, refresh 1,291,389, cold 1,570,981, compact 3,812,234 checks; generated networks 125,880 / 121,056 / 125,862 | **PASS, 0 differences** (4 of 4) |
| Regression, p4-tor (`--features host-compact`, 22 test files) | `arena_114`, `clock090`, `clock092`, `cold_122`, `compact_118`, `compact_119`, `decoders088`, `decoders090`, `lzma_window_112`, `md_123`, `pack_109`, `provision_112`, `refresh_121`, `save_check_121`, `save_place_120`, `sgtor` (22), `sha3_098`, `stop_106`, `stop_load_107`, `store_103`, `stream_120`, `xz_099` | **PASS** |
| Arti's own tests in the lab | tor-dirmgr `--lib` (lab features) 64; tor-consdiff 19 | **PASS** |

The cold start against stock: the consensus path is #122's (its side-by-side cold case, 0 differences, above); what
#123 changes is where the microdescriptor texts wait, and the first test compares exactly that against the RAM
store with the real set.

## 5. Board (step 5)

Images r123a (run t123a) and r123b (runs t123b, t123c), each installed with `--hold`, started by `comreset`, the
first boot watched to READY (r123a 62.8 s, r123b 32.6 s after boot; no panic). Phone-like heap (the largest free
block outside the region **983,040 B** in every sample), 7 MiB region, the #115 load (`cpusample on`,
`dispload on 3000 15000`) where named. Runner [`series123.py`](../../experiments/arti-p4-desk/series123.py),
summaries [`sum123.py`](../../experiments/arti-p4-desk/sum123.py). Cold starts: Tor stopped (`torcancelat 0`),
`sdformat16` (the card's store cleared and the card formatted again, FAT16, 16 KiB clusters; guard state
untouched), `torphone warm 12288`, `torgo`.

| | Cold A (no load, r123a) | Cold B (load, r123a) | Warm from B's save (r123a) | Cold C (load, r123b) | #122 cold A / cold B |
| --- | --- | --- | --- | --- | --- |
| READY after `torgo` | **86.6 s** | **457.3 s** | 33.8 s after boot | **304.9 s** | 82.9 s / 309.6 s |
| **Region during the start** | **0 B** | **0 B** | **0 B** | **0 B** | 0 B / 0 B |
| Region at all | the save's text place (after READY) | the save's text place | none | the save's text place | the same |
| Tor's heap outside the region, peak | 7,131,049 B (microdescriptor phase) | 6,075,446 B | 5,709,665 B | 5,979,602 B | 8,262,396 / 8,581,888 B |
| Microdescriptor texts to the card (to READY) | 9,000 (4.28 MB, 65 writes, 3.8 s) | 8,613 (62 writes, 5.7 s) | - | 8,613 (4.08 MB, 62 writes, 6.2 s) | - |
| C heap, peak | 96,564 B | 95,864 B | 308 B | 96,300 B | 96,544 / 96,500 B |
| Saved | **yes** (25.1 s; in the place 1,394,800 B, span 1,525,872 B) | **yes** (217.2 s under the load; 1,394,800 / 1,525,872 B) | - | **yes** (210.6 s under the load; 1,394,800 / 1,525,872 B; all 10,113 texts, 4.85 MB, from the card) | yes / yes |
| Tor's heap outside during the save: start, peak | 5,901,039, 6,885,292 | 6,307,343, 7,230,492 | - | 6,035,493, 7,299,293 | 6,904,410, 7,676,038 / 6,943,674, 7,950,247 |
| Internal RAM, lowest | 216,364 B | **181,692 B** | 225,856 B | 187,268 B | 207,176 / 179,124 B |
| `task_wdt` reports | 0 | **2** | 0 | **6** | 0 / 14 |
| Panic, unexpected boot | none | none | none | none | none |

r123a's first boot (warm, the store #122 left; a diff applied during the start through the card): READY 62.8 s,
Tor's heap outside 6,395,534 B (the refresh), saved (span 1,531,360 B), 0 reports. r123b's first boot (warm): READY
32.6 s, 5,707,550 B, 0 reports.

## 6. Region and the 8 MB target (step 6)

**What the region holds now:** as #122, nothing during any start, refresh or rest; only the save uses the text
place, now with a span of at most **1,531,360 B** (#122: 2,494,832 B after a cold start under the load: the
inflated microdescriptor blocks are gone from the save).

**The size the measurements allow** (not changed, as asked): with today's fixed layout (a text place and two list
places of 1,441,792 B) the text place must hold the save's span: about **4.25 MiB** (4,456,448 B: a text place of
1,572,864 B and the two list places); with one place for the save, **1.5 MiB** (1,572,864 B). Kept at 7 MiB.

**Tor's actual use per case** (as #117 to #122: the region's peak in use, Tor's heap outside the region at its peak,
the C heap at its peak, and #115's figure for all of Tor's thread stacks at once, 1,253,376 B):

| Case | Run | Region in use | Heap outside, peak | C heap | Stacks | **Total** | 8 MB (8,000,000 B) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| **Cold start, no load** | t123a cold A | **0** | 7,131,049 | 96,564 | 1,253,376 | **8,480,989** | **not met** (0.48 MB over; #122: 9,612,316) |
| **Cold start under the load** (r123a) | t123a cold B | **0** | 6,075,446 | 95,864 | 1,253,376 | **7,424,686** | **met** (#122: 9,931,764) |
| **Cold start under the load** (r123b) | t123b cold C | **0** | 5,979,602 | 96,300 | 1,253,376 | **7,329,278** | **met** |
| Save right after cold A | t123a | 1,394,800 (in the place) | 6,885,292 | 96,564 | 1,253,376 | 9,630,032 | not met (#122: 10,419,862) |
| Save right after cold B (load) | t123a | 1,394,800 | 7,230,492 | 95,864 | 1,253,376 | 9,974,532 | not met (#122: 10,693,915) |
| Save right after cold C (load) | t123b | 1,394,800 | 7,299,293 | 96,300 | 1,253,376 | 10,043,769 | not met |
| **Warm start from B's save** | t123a | **0** | 5,709,665 | 308 | 1,253,376 | **6,963,349** | **met** |
| Warm start with a refresh during the start | t123a first boot | 0 (the refresh); 1,400,288 in the save's place | 6,395,534 | 96,536 | 1,253,376 | 7,745,446 | met (the refresh); its save: 1,400,288 + 5,723,569 + 96,536 + 1,253,376 = 8,473,769, not met |
| Refresh under the load | t123c | **0** | 8,121,267 | 96,300 | 1,253,376 | **9,470,943** | **not met** (#121: 7,893,672, met) |
| Save after the refresh (load) | t123c | 1,395,696 | 6,927,300 | 96,300 | 1,253,376 | 9,672,672 | not met |

**Where the rest is:** during the cold start, the microdescriptor phase's peak is now the responses in flight
(several of about 250 KB of text each with their parse) above a base of about 5.3 to 6.0 MB (the router rows, the
microdescriptor index, Tor's circuits and buffers). The save right after READY adds about 1.0 to 1.3 MB of heap
outside the place and 1.39 MB in it beside that base: the save is now the cold start's largest case.

## Against the four criteria

| Criterion | Now | Status |
| --- | --- | --- |
| (1) All of Tor's PSRAM, stacks included, at most 8 MB in one region, every case | Cold start under the load 7.42 / 7.33 MB (met), without load 8.48 MB (not met); refresh under the load 9.47 MB (not met); the save right after a cold start 9.63 to 10.04 MB (not met); warm 6.96 MB; region 0 B during every start | **not met** for the cold start without load, the refresh under the load (9.47 MB) and every save right after a cold start or a refresh; not met as "one region" (the heap is outside) |
| (2) Cold start and refresh clean 100 of 100 on the Phone | not measured here (desk: 3 of 3 cold starts READY and saved; 1 of 1 refresh under the load applied and saved) | open |
| (3) UI 60 fps, never below 50 | desk load model only: the model's frames per 10 s fell to 148 to 190 during the cold starts (target 530); the task watchdog reported IDLE0 2 and 6 times | not measured on the Phone; the desk model shows the cold start takes most of both cores |
| (4) Internal RAM never below 100 KB | lowest 181,692 B (cold B under the load) | met on the desk |

## Checks

| Check | Result |
| --- | --- |
| Step 0: heads, merge commit, branch kept | PASS (`754f622`, parents `d34effe` and `49fee46`) |
| Host: `md_123` (4 tests), tor-dirmgr store test, side-by-side 4 of 4, regression p4-tor (22 files), tor-dirmgr 64, tor-consdiff 19 | PASS |
| Board: first boots of r123a and r123b watched to READY | PASS (62.8 s, 32.6 s) |
| Board: cold start without the load, microdescriptors through the card, saved | PASS (cold A) |
| Board: cold starts under the load, through the card, saved | PASS (cold B, cold C) |
| Board: warm start from the second save | PASS |
| Board: Tor's total within 8 MB | PASS for the cold starts under the load and the warm start; **FAIL** for the cold start without load (8.48 MB) and for the saves right after cold starts (9.63 to 10.04 MB) |
| Board: 0 task watchdog reports in the cold start under the load | **FAIL** (r123a: 2 reports, READY +148 s; r123b: 6 reports) |
| Board: refresh under the load, through the card, saved | PASS (119.9 s, saved); Tor's total 9.47 MB: **FAIL** against 8 MB |
| Board: panics, unexpected boots, boot loops | none |
| Archive 0.123.0: no lab exports; Phone link check | PASS |
| Privacy check on the diff | PASS (`privacy092.py`, base `754f622`, private folders 086, 088, 090, 092 to 095, 101, 116 and 122): 10 published files, 104,977 needles, 0 failures |

## Boots (budget 3 cold, 4 warm)

| Ledger | Run | What | Booked |
| --- | --- | --- | --- |
| 176 | t123a | r123a's first boot (`comreset`; warm, a diff applied during the start), READY 62.8 s | warm 1 |
| 177 | t123a | cold A (`sdformat16`, `torphone warm 12288`, `torgo`): READY 86.6 s after `torgo`, saved | cold 1 |
| 178 | t123a | cold B under the load: READY 457.3 s after `torgo`, saved | cold 2 |
| 179 | t123a | warm start from cold B's save: READY 33.8 s after boot | warm 2 |
| 180 | t123b | r123b's first boot (`comreset`; warm), READY 32.6 s | warm 3 |
| 181 | t123b | cold C under the load: READY 304.9 s after `torgo`, saved | cold 3 |
| - | t123c | console session on the running board (the refresh under the load): no boot | - |
| - | - | r113a (main's normal image) installed with `--hold` (no boot) | - |

**3 of 3 cold, 3 of 4 warm**, no unexpected boot, no boot loop. Every first boot of a new image watched to READY.

## Follow-ups (named, not done)

- **The save right after a cold start** is now the largest case (9.63 to 10.04 MB): it works beside the whole
  base of the start. Saving in parts, or waiting for the microdescriptor responses to settle and Tor's buffers to
  shrink before the save, are the next steps towards 8 MB.
- **The refresh under the load (9.47 MB, #121: 7.89 MB):** the swap of the two directories; compare its stage
  peaks with #121's run on the same card format and the same hour's consensus.
- **The cold start without load (8.48 MB):** fewer microdescriptor responses in flight at once (Arti's download
  parallelism) would cut the spike; it costs time.
- **Core 0:** the gate cannot free core 0 while the display's frames are late; a lower priority for Tor's runtime
  workers and decoder during the start (or a smaller CPU share for them) is a decision for Sascha. The reactor gate
  (r123b) is in the lab, not in archive 0.123.0.
- The Phone's watchdog timeout (the ESP-IDF default is 5 s; the desk uses 20 s) decides how many reports the same
  starvation gives there.

Evidence: [`md-123.json`](../../experiments/arti-p4-desk/evidence/md-123.json) (`sum123.py` per run: sizes,
counts and times only). **COM8:** r113a (main's normal image) written and verified with `--hold`; it runs at its
next reset or power-on. tor_state verified unchanged by every install.

Time: 14:48 to 16:18 (about 1 h 30 min) of the 2 h 30 min. Code: lab `2652115` (r123a), `d48be48` (r123b). PR: [#38](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/38) (draft).
