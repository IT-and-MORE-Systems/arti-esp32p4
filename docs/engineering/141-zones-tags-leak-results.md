# #141 results: two zones in the region, caller tags for large requests, the second small leak

Code and host tests only, 2026-12-18 ([assignment](141-zones-tags-leak.md)). No board, no COM8, no COM14, no archive.
Lab `D:/t82` unchanged at `32b2e61` (lab139). #140's captures read locally for numbers only (sizes, counts, ms); none
of them is in the repo. 1 MB = 10^6 bytes.

## Result

| Step | |
| --- | --- |
| 1. Caller tags | **Done (lab, `CONFIG_SIMPLEGO_TOR_TAGS_141`).** Every region request of 64 KiB or more (Rust, C, the runtime's stack) gets a caller identity: up to six code addresses found on the caller's stack, plus the task name; per site count, live, largest and last size, KiB in all, longest and last lifetime. Rows `SG141 tag_site` (one per site with new requests), `SG141 zones` (owner of the largest live tagged block: size, site, age; the region's largest used block). Resolver [`tags141.py`](../../experiments/arti-p4-desk/tags141.py) checks each address against the ELF (kept only after a call instruction) and names the first frames outside the allocator |
| 2. Two zones | **Done (lab, `CONFIG_SIMPLEGO_TOR_ZONES_141`).** Large zone 5,500,000 B (PID6), small zone 2,500,000 B (PID7), threshold 65,536 B; fallback both ways, counted; refusal judged on the whole region as before; wipe and integrity check over both zones. Derivation in section 2 |
| 3. Second leak | **Owner not found from #140's rows** (they list only the first 64 leftover sizes in address order). One unbounded per-start growth fixed: `STEPS` (session steps, never cut, +about 16 entries per start). The about 20 blocks per cycle are **not** explained by it (it is one block). New lab rows `SG141 left_new` / `left_group`: every region block made since the start that is still there after the stop, grouped by caller, so the next L series names the owner |
| 4. Replay | One zone reproduces C (refusals of 65,536 B with 1.1 to 1.2 MB free, largest free block 48 to 61 KB; B clean). **Two zones at the derived sizes do not reliably serve them**: 21 instead of 26 refusals over three seeds (base calibration), 24 instead of 36 (heavy); one seed of six at 0. No layout of 15 tried (threshold 4, 16, 64 KiB; large zone 4.5 to 6.5 MB) reached 0 on every seed. **A save chunk of 32 or 16 KiB instead of 64 KiB: 0 refusals in all 24 runs**, one zone or two (section 3) |
| 5. Host tests | **PASS**: C tests #131 to #139 and `test_zones_141` (12 runs, both layouts); p4-tor 95 passed / 3 ignored (as #139), side-by-side 0 differences, tor-netdir 47, tor-dirmgr 66, tor-consdiff 19, tor-dirclient 26 |
| 6. r141a | Built, **not flashed**: `D:/t141/desk-r141a/build/sg_desk_device.bin`, SHA-256 `62deb8d6656b335ab5ac3af2f910cbfb0f4122ce3d1053e07b90d716717f2bf9` |

## 1. Caller tags

`sg_tor_arena.c`, all under `CONFIG_SIMPLEGO_TOR_TAGS_141` (off by default; the archive keeps only the zone counters):

- **Identity.** Rust and ESP-IDF's RISC-V build have no frame pointers, so there is no exact walk. `tag_scan` reads the
  caller's stack from the current stack pointer up (at most 256 words for a large request, 48 for a leftover tag) and
  keeps the words that point into the image's code (`_text_start`/`_text_end`, `_iram_text_start`/`_iram_text_end`,
  even): the saved return addresses of the live frames, sometimes a stale word. Only Tor's threads are scanned (stack
  in the region, so its end is known); another task's request is tagged with its task name and no address.
  `tags141.py` drops every address that does not follow a call (jal/jalr with ra, c.jal, c.jalr, read from the ELF)
  and every frame of the allocator (`sgtor_heap_*`, `__rust_alloc`, `RawVec`, `finish_grow`, `p4_tor::alloc`, ...),
  then prints the next three frames with file:line (`addr2line -f -C -i`). Tested on r141a's ELF with a made-up row:
  a word that is not a return address is dropped, the others resolve to `lab_region141_rows (lab113.c:162/163)`.
- **Per site** (64 sites; the 65th and later counted as lost): requests, live, largest and last size, KiB in all,
  longest and last lifetime (ms). Live table of 64 blocks (more: counted). A request moved by realloc is tagged again
  where it lands.
- **Owner of the largest live block**: in every `SG141 zones` row (`owner` = size, site, age ms), next to
  `largest_used` (the region's largest used block by heap walk: when it is larger than `owner`'s size, the largest
  block is not a tagged request).
- **Leftover tags**: every region block made after `sgtor_arena_begin` (each start) is entered with its size and four
  code addresses in an open-addressing table (16,384 slots, tombstones, 48 probes; full: counted `left_tags[1]`); a
  free removes it. After the stop (`lab_region_wipe`), `left_new` gives the blocks still there and `left_group` one
  row per caller (blocks, bytes, smallest, largest, addresses).
- **Memory**: the tables (site table 5.5 KB, leftover table 448 KiB) are in the device's PSRAM heap, outside the
  region and outside internal RAM (r141a: 4 B of internal BSS for the pointer). Cost: one stack scan of at most 48
  words per region request while on. The scan reads only the calling task's own stack.
- Host test (`test_zones_141`, test 3): the scan on a made stack (odd address and repeat skipped), a site with two
  requests, size, lifetime 250 ms, the owner of the largest block, the leftover groups before and after the frees.

## 2. Two zones

`sg_tor_arena.c`, `CONFIG_SIMPLEGO_TOR_ZONES_141` (off by default). The same two heaps as #133's place: the large zone at
the region's start, a heap with Tor's second private bit (PID6, caps `{PID6, 0, 0}`), the small zone the rest (PID7,
`{PID7, 0, 0}`). No request without one of these bits matches either (no foreign allocation; `foreign` stays exact
and 0 in the host test). The region's length stays 8,000,000 B.

- Requests of 65,536 B or more go to the large zone first, the rest to the small zone first (Rust heap and C heap via
  `sgtor_heap_alloc`/`_realloc`). Tor's stacks (the wrap), mutexes and condvars (`sg_tor_sync.c` through
  `sgtor_heap_alloc`, all small) and the card's DMA buffers go to the small zone; a stack or DMA buffer the small zone
  cannot hold goes to the large zone (`stack_in_large`).
- **A zone full**: the request goes to the other zone, counted (`large_in_small`, `small_in_large`). Only when neither
  holds it is it refused, and the refusal is judged as before on the whole region (`refuse()`: largest free block of
  both zones and the region's free part; a class miss with room escapes without a stop, a real shortage stops the
  start with BLOCKED 6).
- Wipe and integrity: `region_walk` and `heap_caps_check_integrity` cover both heaps (host: every freed byte of a
  block in each zone rewritten, `intact` 1, `not_wiped` 0).
- Row `SG141 zones`: zones on, both lengths, threshold, each zone's free bytes and largest free block (raw), the
  three fallback counters, large requests refused.

**Derivation from #140's rows** (mem_tor and region rows of t140d/t140e; Rust blocks of 16 KiB or more are the only
size split the rows have):

| | Figure | Source |
| --- | ---: | --- |
| Refused size, every one of C's 88 | 65,536 B | `refusal`, `refused_size` |
| Rust blocks of 16 KiB or more at C's first refusal | 125 blocks, 5,271,270 B | mem_tor `live_large`, boot ms 2,902,603 |
| the same requests served outside then | 412,948 B in 11 blocks | `rust_outside` |
| region used then | 6,045,384 B | region row 2,902,734 |
| everything else then (small Rust, C heap, stacks) | 774,114 B | used minus the 16 KiB figure |
| B/C steady before the refresh: used, 16 KiB+ | 5,523,900 B; 110 blocks, 4,329,420 B | 2,720,073 |
| B cold body (108 s): used, 16 KiB+ | 3,779,504 B; 8 blocks, 316,697 B | t140d |
| B's first rows: blocks of 16 to 64 KB | 186 KB (38,880 x 3, 25,600, 22,393, 20,992) | `peak_top` 77.5 s |

- **Threshold 65,536 B**: the refused size; every request below it fit in #140 (largest free block never below 58,368 B).
- **Large zone 5,500,000 B**: the large requests at C's first refusal are at most 5,271,270 + 412,948 = 5,684,218 B
  (the 16 KiB figure includes blocks of 16 to 64 KiB, at least 186 KB of which go to the small zone): 5.50 MB.
- **Small zone 2,500,000 B**: C's small part 0.77 MB (steady 1.19 MB, highest of C's rows 1.45 MB) plus the blocks of
  16 to 64 KiB; margin about 0.8 MB. The cold body's small peak (3.46 MB at 108 s, mostly the page window's 512
  cache slots of 4 KiB) does not fit: about 1 MB goes to the large zone while it is nearly empty (transient,
  counted).

#140's rows do not say how the 110 to 132 blocks of 16 KiB or more split into 16 to 64 KiB and 64 KiB or more; the
zones depend on that split (section 3). r141a's `tag_site` rows give it.

## 3. Replay of B and C (`test_zones_141.c`)

ESP-IDF 6.1.1's own heap (TLSF) and `sg_tor_arena.c` as in the image, an 8,000,000 B region. The trace follows #140's
B (cold start under load) and C (refresh under load on the same boot) phase by phase, with sizes from the rows and
the code: Tor's stacks (#133 sizes, the runtime's 200 KiB); the cold body's page window (3 pages of 64 KiB, 512 cache
slots of 4 KiB) with 8,000 parse objects among them, all gone afterwards (#140 B: 1.44 MB used at 138 s); twelve
microdescriptor batches (x-zstd 262,144 B or x-tor-lzma pieces of 64 KiB, the md text 452,624 to 459,400 B read whole,
one 671,744 B block) while 30 row chunks of 81,920 B and blocks of 16 to 40 KB build up; the save (index chunks of
65,536 B, at most 7 live as C's `rust_outside` 412,948 B / 11 blocks, one 110,592 B block); C: the diff through the
window (200 slots), 12 new row chunks while the old ones live, then the save four times. Tor's small objects (12 to
1,200 B) between all of these, a share of them kept. The order of single requests is a model, not a recording (the
board has no per-request record); the calibration is checked against the board's figures:

| One zone | Model (seed 141) | #140 |
| --- | --- | --- |
| B steady: used, blocks, largest free | 5,881,664 B; 3,480; 458,752 B | 5,523,900 B; 4,267; 557,056 B |
| B refusals | 0 | 0 |
| C: first refusal of 65,536 B at free / largest free | 1,149,248 B / 59,392 B | >0.5 MB / 58,368 B |
| C: region peak | 7,751,164 B | 7,467,088 B |

Two calibrations of the unknown split: **base** (30 row chunks, 84 blocks of 16 to 40 KB) and **heavy** (45 chunks, 36
blocks). Requests of C's save refused (out of 28; B in brackets when not 0):

| Layout | base 141 / 7 / 99 | heavy 141 / 7 / 99 | sum |
| --- | --- | --- | ---: |
| one zone, save chunk 64 KiB (as the board) | 8 / 4 / 14 | 9 / 15 / 12 | 62 |
| **two zones 5.5 MB / 2.5 MB, threshold 64 KiB, chunk 64 KiB** | **0** / 13 / 8 | 8 / 4 / 12 | **45** |
| one zone, save chunk 32 KiB | 0 / 0 / 0 | 0 / 0 / 0 | 0 |
| two zones, save chunk 32 KiB | 0 / 0 / 0 | 0 / 0 / 0 | 0 |
| one zone or two zones, save chunk 16 KiB | 0 / 0 / 0 | 0 / 0 / 0 | 0 |

Other layouts, base calibration, chunk 64 KiB (sum over seeds 141 / 7 / 99; one zone 26):

| Threshold | large 4.5 MB | 5.0 | 5.5 | 6.0 | 6.5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 4 KiB | 29 | 32 | 31 | 29 | 25 |
| 16 KiB | 13 (B 15) | 18 (B 12) | 15 (B 3) | 12 (B 6) | 30 (B 5) |
| 64 KiB | 24 | 28 | 21 | 16 | 19 |

Why the zones do not hold: the zone walk at C's save (seed 7, 5.5 MB / 64 KiB) shows the small zone full (blocks of 16
to 64 KiB plus Tor's small objects, 2.0 MB, largest free 34 KB) and 493 blocks (1.5 MB) of it spilled into the large
zone during the directory phase; with the threshold at 16 KiB those stay out of the small zone, but then the large
zone holds 102 blocks of 16 KiB to 460 KB in 4.7 MB of its 5.5 MB with 0.8 MB free in 70 pieces (largest 79,876 B),
and the small zone cannot take the cold body. At C the region is 85 to 97 % in use with mixed sizes; a fixed split
moves the fragmentation, it does not remove it (#133 found the same for a large place). The size of the request is
what decides: with the save's 64 KiB requests cut to 32 KiB, every replay is clean, with one zone or two.

So the test asserts what holds: one zone reproduces C (seed 141, base); the two-zone figures are printed, not
asserted. The source of the 65,536 B requests is not changed here (not part of this assignment): r141a's tags name
it (p4-tor `dirflash.rs` has `CHUNK = 64 * 1024` for the slot writer's buffer; #133's save index pieces are another
candidate).

## 4. The second leak

- #140 L: region leftovers +268 blocks / +37 KB over 15 cycles in steps (+47, +13, +7, +33, +25, +8, +33, +6, +9,
  +33, +8, +9, +31, +6), Rust heap blocks at the next start the same. `region_left` lists only the first 64 sizes in
  address order; their counts change (12 B blocks 12 to 31 of 64, 100 B blocks appear) but the rows cannot tell which
  blocks are new or whose they are.
- Checked in the code: per-session statics in `board_smp.rs`, `transport.rs` (groups and stream list cleared by
  `forget_session`, #131), p4-tor `alloc.rs`, tor-llcrypto `lab_prof` (requests and events capped at 128 / 512),
  `Box::leak` and `mem::forget` in the lab crates; #139's TLS table counts (made minus freed constant 6).
  **Found**: `STEPS` in `board_smp.rs` (the session's steps for the profile row) was never cut: one entry (16 B on the
  board) per `step()`, 15 step names, about 16 entries per start. Fix: at a session's start the steps of an earlier
  session of the same boot go (`truncate` to the first `session` entry, `shrink_to_fit`); the boot's own steps stay.
  It is one block that grows (realloc), at most about 4 KB after 15 cycles: **not** the 20 blocks per cycle.
- Not found: what keeps about 20 blocks (about 2.5 KB) per cycle. #139's TLS wrap shows 11 threads per cycle; 20
  blocks would fit about two blocks per ended thread, but the host model of #139 (ESP-IDF's own TLS code) leaves none.
- **For the board** (r141a): `left_new` / `left_group` after each stop list the blocks made since that start that are
  still there, with their callers; `tags141.py` resolves them. In cycle 2 and later those are the leak (cycle 1 also
  shows what the first start keeps for the boot). The STEPS fix runs only on the board (`board_smp.rs` is the board's
  service); its effect is the profile row's step list staying at one session.

## 5. Host tests

| Suite | Result |
| --- | --- |
| C host tests (`test/host_region/run.sh`, WSL, ESP-IDF 6.1.1): `test_region_131`, `test_sync_137`, `test_refusal_137`, `test_region_133` (both), `test_eta_133`, `_135`, `_137`, `test_tls_139` (idf: leak reproduced; wrap), `test_eta_139`, **`test_zones_141` (one zone and two zones, 6 runs each, plus the chunk variants)** | **PASS** (0 failures) |
| p4-tor regression #103 to #140 (`--features host-compact --test '*' --no-fail-fast -- --test-threads=1`, `SG_DIR_117`, `SG_COLD_122`) | **PASS: 31 files, 95 passed, 3 ignored** (as #139: 2 flow-only, `leak_137` with its reason), 0 failed |
| Side-by-side (`lab117/side-by-side.ps1`) | **PASS, 0 differences**, 5 of 5 (`fails` 0 in every row) |
| tor-netdir `--lib` (`hs-common hs-service testing`) | **PASS, 47** |
| tor-dirmgr `--lib` (`lab-private-cache,lab-compact-cache,static,rusqlite/bundled`) | **PASS, 66** |
| tor-consdiff | **PASS, 19** |
| tor-dirclient (`--test-threads=1`) | **PASS, 26** |

The lab is unchanged since #139 (`32b2e61`); the Rust change of this session is `board_smp.rs` (board only).

## 6. Desk image r141a

Built, **not flashed**: `D:/t141/desk-r141a/build/sg_desk_device.bin`, SHA-256
`62deb8d6656b335ab5ac3af2f910cbfb0f4122ce3d1053e07b90d716717f2bf9`; partition table `95d476c9...` (layout unchanged);
bootloader `305a1124...` (r139a: `df75ee85...`; same layout and settings, rebuilt); Tor archive
`D:/t141/desk-r141a/sgtor-desk.a` (`2139d7e6...`); logs `D:/t141/build-r141a.log` (archive and image) and
`D:/t141/build-r141a-2.log` (image again, `-SkipRust`, after the tag tables moved out of internal RAM); no Wi-Fi
symbols linked.

- **Settings** as r139a plus the zones and tags: `build-desk.ps1 -Out D:/t141/desk-r141a -SimpleGo D:/t101/simplego
  -Core 2b814e1 -Relay relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3
  -Stacks133 -ZoneLargeBytes 5500000 -ZoneMinBytes 65536 -Tags141`. sdkconfig: `ZONES_141=y`,
  `ZONE_LARGE_BYTES=5500000`, `ZONE_MIN_BYTES=65536`, `TAGS_141=y`, `STACKS_133=y`, `REGION_LARGE_BYTES=0`.
- **In the ELF**: `sgtor_region_zones`, `sgtor_tag_site`, `sgtor_tag_owner`, `sgtor_leak_groups`,
  `lab_region141_rows`, the row keys `zones`, `tag_site`, `left_new`, `left_group`; internal BSS `R` 1,096 B
  (+4 B), tag tables pointer 4 B.
- **For the board session**: every case: `SG141 tag_site` rows resolved with `tags141.py --elf
  D:/t141/desk-r141a/build/sg_desk_device.elf` (the 65,536 B site in C's save, the 45x KB rows, the 262,144 B zstd
  buffer, the 1.4 / 1.6 MB live block: `zones.owner` against `largest_used`); `zones` counters (`small_in_large`,
  `large_in_small`, both zones' largest free block at C's save); L: `left_group` after each stop from cycle 2 on.
  Expect C's refusals not to be gone (section 3); the board's figures decide the next step (cut the 64 KiB request
  at its source).

Time used: about 55 minutes of the 2 hours (18:32 to 19:27 local).
