# #142 results: 32 KiB instead of 64 KiB, zones off, tags on

Code and host tests only, 2026-12-18 ([assignment](142-chunks-32k.md)). No board, no COM8, no COM14, no archive.
Lab `D:/t82` at `32b2e61` (lab139) plus [`lab142.patch`](../../experiments/arti-p4-desk/lab/lab142.patch) (lab commits
`c6a5744` r142a, `5569934` r142b). The private
directory copy (`SG_DIR_117`) was read locally by the host tests only; nothing from it is in the repo except byte
counts. 1 MB = 10^6 bytes.

## Result

| Step | |
| --- | --- |
| 1. 32 KiB | **Done, 10 sites** (table below). Two of them are on-card formats: the slot's microdescriptor blocks and the compact file's blocks get a new magic each (`SGTDIR05`, `SGTCMP20`; same layout, same checks); files written before (`SGTDIR04`, `SGTCMP19`) are still read |
| 2. Zones off | r142a without `-ZoneLargeBytes`/`-ZoneMinBytes`: `# CONFIG_SIMPLEGO_TOR_ZONES_141 is not set` (Kconfig default stays `n`, the code stays); `CONFIG_SIMPLEGO_TOR_TAGS_141=y`, row keys `tag_site`, `left_new`, `left_group` in the ELF |
| 3. Replay | **Not 0 in every case.** One zone, save chunk and pieces 32 KiB, 10 seeds x 2 calibrations: **18 of 20 runs without a refusal of the save chunk or a 32 KiB piece; seed 5 heavy refused 1 and seed 8 heavy 3 save chunks of 32 KiB.** Save chunk at 16 KiB (the rest 32 KiB): 0 in all 20. Every run, at any chunk size, still refuses 2 to 8 requests the region model has above 64 KiB: row chunks of 81,920 B during C's diff and the save's 110,592 B block (section 3) |
| 4. Bootloader | **Build time only.** r139a and r141a (and r142a) bootloaders differ in 4 bytes of the build time string in the bootloader description (`CONFIG_BOOTLOADER_COMPILE_TIME_DATE=y`) and in the image's trailer (checksum, appended SHA-256); config identical. The installer never writes it (section 4) |
| 5. Host tests | **PASS** except the #142 replay assertion (2 of 20): C tests, p4-tor 95 passed / 3 ignored, `chunks_142` (old slot read, new slot written), side-by-side 0 differences, tor-netdir 47, tor-dirmgr 66, tor-consdiff 19, tor-dirclient 26 |
| 6. r142a | Built, **not flashed**: `D:/t142/desk-r142a/build/sg_desk_device.bin`, SHA-256 `fb3292c3f82b6bc6be73f17f295ded15e188ef1ee9e0789300420053b3633ce5` |

## 1. The sites

Found by a search of the lab and this repo for `64 * 1024`, `65536`, `65_536`, `1 << 16`, `0x10000` and "64 KiB",
then read at each hit. Changed: every buffer or piece Tor allocates at 64 KiB while it runs.

| # | Site (lab) | What | Old | New | Card time / cost |
| --- | --- | --- | ---: | ---: | --- |
| 1 | p4-tor `dirflash.rs` `CHUNK` | The slot writer's buffer (the save's chunk: erase and program unit), the slot reader's and `OldReader`'s window | 65,536 | 32,768 | Same bytes, twice the write calls. On the desk the slots are card files (16 KiB clusters, FatFs moves one cluster per command, #122): same number of card commands. On a NOR flash store: erase unit 32 KiB, still a multiple of the 4 KiB sector, payload offsets sector-aligned (`HEAD` stays 64 KiB) |
| 2 | p4-tor `dirflash.rs` save index | Reserve of the index buffer; microdescriptor entries per piece | 65,536 B; 1,024 entries (49,152 B) | 32,768 B; 512 entries (24,576 B) | None (same bytes through the same writer, same length check and digest). The head (consensuses, certificates, protocols) is built whole as before, about 20 KB: if it ever passed 32 KiB the Vec grows |
| 3 | p4-tor `dirflash.rs` md blocks | Raw bytes per compressed microdescriptor block in the slot (`blk` at the save, the cached inflated block on every read) | 65,536 (`SGTDIR04`) | 32,768 (`SGTDIR05`) | Deflate level 4 over the private copy's 4,850,916 B of microdescriptors: 927,437 B in 75 blocks vs **983,890 B in 149 blocks (+56,453 B, +6.1 %)**, host CPU 48 vs 45 ms. At #122's 1.45 MB/s about **+40 ms card time** per save; block table +592 B; a read inflates half as much |
| 4 | p4-tor `dirflash.rs` compact | Payload block of the compact file (writer buffer, reader block) | 65,536 (`SGTCMP19`) | 32,768 (`SGTCMP20`) | Same bytes; header +32 B per block (1.4 MB: 43 instead of 22 blocks, +672 B). Largest payload 124 x 32 KiB = 4,063,232 B (the board's files 1.1 to 1.4 MB) |
| 5 | tor-dirclient `lib.rs` `PIECE` | A response body collected in pieces (the md spool's piece per request in flight) | 65,536 | 32,768 | Twice the spool's write calls, same bytes |
| 6 | lzma-rs lab `PIECE` | md x-tor-lzma decoded into pieces (#139), written to the card per piece | 65,536 | 32,768 | As 5 |
| 7 | lzma-rs lab `OUT_PAGE` = tor-dirclient `lab_card::PAGE` | `CardWriter` / `CardReader` buffers and the decoder window's pages (cnsN, cnsdN, the cold body) | 65,536 | 32,768 | Writes at multiples of 32 KiB (cluster-aligned with 16 KiB clusters), same command count; `APage` alignment unchanged (`align(128)`, #137's DMA rule) |
| 8 | tor-dirmgr `lab_pack.rs` `BLOCK`, `STEP` | In-RAM deflated md pack blocks (#109) and the inflate output step | 65,536 | 32,768 | No card. RAM: about +6 % of the packed texts (as 3, about +56 KB in the region) |
| 9 | tor-dirmgr `lab_snapshot.rs` `MD_PAGE` | mdsN.txt append buffer (reserve `MD_PAGE` + 8 KiB: 73,728 -> 40,960 B) and read window | 65,536 | 32,768 | Twice the append writes, same bytes |
| 10 | tor-dirmgr `ram.rs` `MERGE_MAX` | Largest merged read of neighbouring texts | 65,536 | 32,768 | More, smaller reads |

Not changed (not a buffer of 64 KiB that Tor allocates): `HEAD` (slot layout offset), `MAX_MD_RAW`, `MAX` in
`md_parse_ahead`, tor-persist `MAX_TOTAL`, tor-consdiff `BYTE_THRESHOLD` (limits and checks); `inflate_exact`'s
`chunks_mut(64 KiB)` and tor-dirmgr `docmeta.rs` `chunks(64 KiB)` (slices of an existing buffer, no request); p4-tor
`alloc.rs` `LARGE` and the peak step (counting); lzma-rs lab `.max(64 KiB)` and tor-llcrypto `lab_prof` growth (the
first step of a whole-output Vec that grows past it anyway); the `mdahead` thread's 64 KiB stack (a stack sized in
#133; halving it is not measured); p4-network's stack and `client.rs`'s exit limit (not in the desk image, exit
off).

**Formats.** `Header4` and `CHeader` carry the block size, taken from the magic (`SGTDIR04` 64 KiB, `SGTDIR05` 32 KiB;
`SGTCMP19` 64 KiB, `SGTCMP20` 32 KiB). Every check is the one before with that size: block count against `md_raw`,
table length, block size at most twice the block, compact block count against the payload, CRC, MAC (the magic is
under the CRC and the MAC as before). `SGTCMP18` is still refused. The first save on r142a writes `SGTDIR05`, the next
compact file `SGTCMP20`; old files on the card are read until then.

## 2. Zones off, tags on

r142a's `sdkconfig`: `# CONFIG_SIMPLEGO_TOR_ZONES_141 is not set`, `CONFIG_SIMPLEGO_TOR_TAGS_141=y`,
`CONFIG_SIMPLEGO_TOR_STACKS_133=y`. The ELF has `sgtor_tag_site`, `lab_region141_rows`, the row keys `tag_site`,
`left_new`, `left_group`, and the four magics (`SGTDIR04`/`05`, `SGTCMP19`/`20`).

## 3. Replay

`test_zones_141.c` gets `piece=N` (the page window's pages and the md decode pieces, 64 KiB before) and `r142` (assert:
no refusal of the save chunk or of a piece of the new size), and prints every size the region did not hold. `run.sh`
runs one zone, `chunk=32768 piece=32768 r142`, seeds 141, 7, 99, 1, 2, 3, 4, 5, 6, 8, base and heavy, and for
comparison the save chunk at 16 KiB.

| One zone | Runs | Save chunk or 32 KiB piece refused | Other misses (every run) |
| --- | ---: | --- | --- |
| chunk 32 KiB, pieces 32 KiB | 20 | **0 in 18; seed 5 heavy 1, seed 8 heavy 3** | 81,920 B x 2 to 5, 110,592 B x 1 to 4 |
| chunk 16 KiB, pieces 32 KiB | 20 | 0 in 20 | 2 to 8 in all |
| #141's three seeds at 32 KiB chunk (pieces 64 KiB) | 6 | 0 | 6 per run (not reported in #141) |

- #141's "0 in all 24 runs" counted only the save chunk over three seeds; over ten seeds the 32 KiB chunk is not
  enough in two seeds of the heavy calibration (45 row chunks). In seed 141 base C's save starts with the largest
  free block at 44,032 B, close to the chunk.
- The model's other misses (row chunks of 81,920 B while C's new rows are made, the save's 110,592 B block) happen
  in every run at any chunk size. #140's board refused only 65,536 B (88 of 88): the model is harsher there than the
  board, or the board's row chunks are made earlier. Their sources are not 64 KiB and not changed here; r142a's
  `tag_site` rows name them on the board.
- So on the board: expect the 64 KiB refusals gone, possibly a few 32 KiB ones in heavy cases; 16 KiB for the save
  chunk would close the model's remaining save cases.

## 4. Bootloader r139a / r141a

`bootloader.bin` of r139a (`df75ee85...`), r141a (`305a1124...`) and r142a (`cb7d23d2...`) are 23,376 B each and
differ in 37 bytes: 4 bytes at offsets 85 to 91, inside `esp_bootloader_desc_t.date_time` ("Dec 18 2026 13:38:47" vs
"... 19:09:45", r142a "... 21:48:57"; `CONFIG_BOOTLOADER_COMPILE_TIME_DATE=y`), and the image trailer (checksum byte
and the appended SHA-256, which cover those bytes). `build/bootloader/config/sdkconfig.h` is identical; ESP-IDF 6.1.1
and the bootloader's sources unchanged. Same code, same configuration: identical in function.

The board installer (`board092.py install`) writes only the partition table (0x8000) and the app (0x10000); it never
writes the bootloader, so an install of r142a leaves the board's bootloader as it is.

## 5. Host tests

| Suite | Result |
| --- | --- |
| C host tests (`test/host_region/run.sh`, WSL, ESP-IDF 6.1.1): #131 to #139 and `test_zones_141` (one zone and two zones, 6 runs each, with #141's chunk variants) | **PASS** (0 failures) |
| #142 replay (end of `run.sh`, 20 runs, asserted) | **FAIL: 2 of 20** (seed 5 heavy, seed 8 heavy; section 3). `run.sh` exits 1 on it |
| p4-tor regression #103 to #141 (`--features host-compact --test '*' --no-fail-fast -- --test-threads=1`, `SG_DIR_117`, `SG_COLD_122`) | **PASS: 31 files, 95 passed, 3 ignored** (as #141), 0 failed; `compact_119` checks the magic `SGTCMP20` |
| `chunks_142` (new) | **PASS**: 10,265 microdescriptors read from the private copy's `SGTDIR04` slot, saved, read back from `SGTDIR05`, 0 differences; `md_123`, `compact_118`, `compact_119`, `stream_120` again after it: PASS |
| Side-by-side (`lab117/side-by-side.ps1`) | **PASS, 0 differences**, 5 of 5 (`fails` 0 in every row) |
| tor-netdir `--lib` (`hs-common hs-service testing`) | **PASS, 47** |
| tor-dirmgr `--lib` (`lab-private-cache,lab-compact-cache,static,rusqlite/bundled`) | **PASS, 66** after one test change: `lab_pack::block_round_trip` put 50 texts (51 KB) into one block, which held only with 64 KiB blocks; now 30 texts (26,655 B). The store opens a new block when one is full (unchanged) |
| tor-consdiff | **PASS, 19** |
| tor-dirclient (`--test-threads=1`) | **PASS, 26** |

Not run: lzma-rs's own unit tests (not a workspace member; `cargo test -p lzma-rs` wants to download a dev
dependency offline). Its lab code is covered by p4-tor's `lzma_window_112`, `xz_099` and `decode_139` (PASS above).
Not tested on the host: reading an old `SGTCMP19` compact file (no such file in the private copy; the reader takes the
block size from the magic, the checks are the same code). The `lab_pack` test change is in a `#[cfg(test)]` module,
made after r142a was built; the image's code is the same.

## 6. Desk image r142a

Built, **not flashed**: `D:/t142/desk-r142a/build/sg_desk_device.bin`, SHA-256
`fb3292c3f82b6bc6be73f17f295ded15e188ef1ee9e0789300420053b3633ce5`; partition table `95d476c9...` (as r141a);
bootloader `cb7d23d2...` (build time only, section 4); Tor archive `D:/t142/desk-r142a/sgtor-desk.a` (`6a11594b...`);
log `D:/t142/build-r142a.log`; no Wi-Fi symbols linked.

- **Settings** as r139a, tags on, zones off: `build-desk.ps1 -Out D:/t142/desk-r142a -SimpleGo D:/t101/simplego -Core
  2b814e1 -Relay relay-onion.defaults -ExitOff -NoXip -PhoneHeapKB 12288 -ArenaBytes 8000000 -TorPriority 3 -Stacks133
  -Tags141` (built under pwsh 7 from PowerShell; started from Git Bash the IDF export refuses MSys).
- **For the board session**: C's refusals by size (`refusal`, `refused_size`) and `tag_site` for any request of 64 KiB
  or more still made (expected: none from the sites above; the 80 KiB row chunks and the 108 KiB block if they are
  real); the first warm start reads the old `SGTDIR04` slot and `SGTCMP19` file, the first save writes `SGTDIR05`,
  the compact file after it `SGTCMP20`; L: `left_group` from cycle 2 on.

Time used: about 36 minutes of the hour (21:30 to 22:06 local). Lab committed as `c6a5744` (lab142 state).

## 7. #142b: the save chunk at 16 KiB, r142b

Decided after section 3: the save's chunk and the save index's pieces go to 16 KiB before the board session; the
on-card block sizes of `SGTDIR05` and `SGTCMP20` stay 32 KiB, every other site of section 1 stays 32 KiB.

| Site (lab `5569934`) | r142a | r142b |
| --- | ---: | ---: |
| `dirflash.rs` `CHUNK` (slot writer buffer, erase/program unit, slot readers' window) | 32,768 | **16,384** |
| Save index buffer | 32,768 (head built whole, about 20 KB) | **16,384**, written once 12 KiB are in (head and entries) |
| Index entries per piece | 512 (24,576 B) | **256 (12,288 B)** |

- The head (consensuses, certificates, protocols) is no longer built whole: its length is counted first, item by item
  as it is written, so the index's whole length is known and checked against `MAX_INDEX` before a byte of it is
  written (as before), and the length written is checked against it at the end (as before: a counting mistake fails
  the save with "directory index length", it never writes a wrong index). Same bytes, same digest.
- Card time: the slot writes are cluster-bound (16 KiB clusters): one cluster per buffer, the same card commands.

**Replay** (`run.sh`, one zone, `chunk=16384 piece=32768 r142`, 10 seeds x base/heavy): **0 of 20 runs** with a
refusal of the save chunk or a piece (asserted; `run.sh` exit 0, every C test 0 failures). The misses above 64 KiB
of section 3 remain in the model in every run (81,920 B x 2 to 5, 110,592 B x 0 to 4).

**Host tests**: C tests PASS (above); p4-tor regression #103 to #142 (`--test '*' --no-fail-fast --
--test-threads=1`, `SG_DIR_117`, `SG_COLD_122`): **PASS, 32 files, 96 passed, 3 ignored** (`chunks_142` included:
old `SGTDIR04` slot read, new slot written and read back, 0 differences); side-by-side **PASS, 0 differences** (5 of
5, `fails` 0 in every row).

**r142b** (settings as r142a: zones off, tags on), built, **not flashed**: `D:/t142/desk-r142b/build/sg_desk_device.bin`,
SHA-256 `9ffcafb6d6b3a84a14d324bc2ac8c64b595e817a9c6213d5094d29cd26a478ee`; partition table `95d476c9...`
(unchanged); bootloader `067b2c52...` (differs from r142a's only in the build time string and the trailer, config
identical; the installer does not write it); Tor archive `D:/t142/desk-r142b/sgtor-desk.a` (`73332be7...`); log
`D:/t142/build-r142b.log`; no Wi-Fi symbols linked; sdkconfig `# CONFIG_SIMPLEGO_TOR_ZONES_141 is not set`,
`CONFIG_SIMPLEGO_TOR_TAGS_141=y`; ELF has `tag_site`, `left_group`, `SGTDIR05`, `SGTCMP20`. r142a is superseded.
