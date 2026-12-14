# #109 results: the cold start fits the Phone's 15.5 MB

Assignment: [#109](109-cold-fit.md). COM8 only, core `2b814e1` (read only), desk image **r109a** with
XIP from PSRAM off. Runs: [`evidence/runs-109.json`](../../experiments/arti-p4-desk/evidence/runs-109.json).
Boots: see the table at the end (ledger 79 to 87).

## Result

| Cold start (no directory cache, Guard state kept), 15.5 MB ceiling | Result |
| --- | --- |
| Before (packing off, the 0.108.0 code path), t109c2 | **BLOCKED (memory)** at 74.4 s, at 89 % of the microdescriptors, Tor heap 16.78 MB when the crossing was seen |
| After (packing on), t109c3 and t109c5 | **READY**, peak **11.55 and 11.14 MB** (target 14.0 MB), first circuit 78.4 and 83.7 s |

| Same image, same settings | Before (t109c4, 20 MB ceiling so that it ends) | After (t109c3 / t109c5) |
| --- | --- | --- |
| Tor heap peak of the start | 17.03 MB | 11.55 / 11.14 MB (**-5.5 / -5.9 MB**) |
| First circuit (Tor ready, status phase) | 77.0 s | 78.4 / 83.7 s |
| Arti's bootstrap | 69.9 s | 71.4 / 76.6 s |
| Tor heap at rest after ready, before the first save | about 17.6 MB | about 10.3 MB |
| First save (peak) | not run on the board (host: 20.68 MB) | **11.54 MB** (t109s5: 10.77 MB before, 8.10 MB after, 24.1 s plus an 8.3 s read-back; #106's cold first save: 18.03 MB) |

- **What changed.** One change in Tor's own code: the directory texts the store keeps until the first
  save are held **deflated in RAM** (section 3). Nothing else in the start path changed.
- **Time.** One baseline run against two runs with packing: the microdescriptor phase took 39.4 s
  before, 38.9 and 47.7 s after; the consensus download 26.8 s before, 27.7 and 25.0 s after. The spread
  of this network path is larger than any effect: **INCONCLUSIVE**, no slowdown that shows above it.
- **Warm start** (section 4): first circuit 15.1 s, Tor heap peak 11.73 MB (t109w1); #106's XIP-off warm start: 14.9 s. **PASS** (+0.2 s, the rule allows 2 s).

## 1. Tor's static PSRAM footprint and the corrected ceiling

Measured from the map of the Phone link check with archive 0.108.0 (SHA-256 `d68ef6c6…d37b`):

| Archive sections | Bytes | Where they are |
| --- | --- | --- |
| `.data` | 8,171 | internal RAM (`.dram0.data`) |
| `.bss` | 11,777 | internal RAM (`.dram0.bss`) |
| code (`.flash.text`) | 3,579,136 | flash with XIP off; **PSRAM with XIP on** |
| read-only data (`.flash.rodata`) | 699,070 | flash with XIP off; **PSRAM with XIP on** |

- The Phone's configuration does not allow `.bss` in PSRAM (`CONFIG_SPIRAM_ALLOW_BSS_SEG_EXTERNAL_MEMORY`
  is not set), and Tor has no static buffers placed there (no `EXT_RAM` attribute, no link section).
- **With XIP off Tor's static PSRAM footprint is 0 bytes. The corrected ceiling is 15.5 MB**
  (15,137 KiB, the value used in every run below). Archive 0.109.0: `.data` 8,208, `.bss` 11,826 bytes, both internal; code 3,598,644 and read-only data 699,582 bytes in flash: also 0 bytes of PSRAM.
- With XIP on, Tor's code and read-only data (4.28 MB) would sit in PSRAM, on top of what the Phone
  measured without Tor linked.

## 2. The cold start before the change

**Setting.** `torfit cold 15137 MARGIN` restarts once with the stored directory ignored (the store
tool of the desk image: the slots stay as they are, the Guard state is not touched), cuts free PSRAM to
the ceiling plus a margin for the rest of the device and Tor's thread stacks, and sets the start
ceiling. Packing off (`torpack off`) is the code path of 0.108.0.

- **t109c1, margin 3,072 KiB: FAIL (abort).** Tor's heap was 15.0 MB, under the ceiling, when the
  physical PSRAM ran out: 2.3 MB free, largest block 1.28 MB, then an allocation of 1,064,964 bytes
  failed and Rust aborted. The margin that served #107 (XIP on) is too small for this XIP-off image. One
  restart followed (booked), which reached READY; no loop.
- **t109c2, margin 6,144 KiB: BLOCKED (memory, reason 6)** at 74.4 s, at 89 % of the microdescriptors;
  Tor heap 16.78 MB when the crossing was seen, 16.45 MB at the stop. No abort.
- **t109c4, ceiling 20 MB: READY**, for the full profile below (peak 17.03 MB).

Peak by phase (t109c4; the directory stage log of the start, tor-dirmgr `lab::stage`):

| Phase | Time | Tor heap peak |
| --- | --- | --- |
| Consensus fetch and decompress | 6.1 to 32.9 s | 6.22 MB |
| Consensus parse and verify (parse, store, certificates, signatures) | to 37.6 s | 5.52 MB |
| Microdescriptor fetch, parse and store (they overlap: each response is applied as it arrives, #099) | 37.6 to 77.0 s | **17.03 MB** |
| First circuits (after the directory is complete) | to Tor ready | 16.40 MB |

**Top 3 at the peak (17.03 MB):**

1. The parsed directory (router status list, parsed microdescriptors, indexes), about 8.8 MB: the part
   that stays after the first save (8.2 MB at rest, #106). Its largest single blocks are the parsed
   router status list (1,195,800 bytes) and the store's microdescriptor index (1,064,964 bytes: 16,384
   buckets of 64 bytes).
2. The microdescriptor texts kept for the first save: 4.70 MB in about 10,000 small blocks.
3. The consensus text kept for the first save: 3.58 MB in one block.

Items 2 and 3 are held only so that the first save can write them; Arti does not read them during the
start (a microdescriptor is parsed from the download, not from the store).

## 3. The change: the store's texts deflated in RAM

`tor-dirmgr` `storage/lab_pack.rs` (new), `ram.rs`, `lab_snapshot.rs`; `p4-tor` `dirflash.rs`
(`lab109.patch`):

- A stored microdescriptor text is copied into a block of at most 64 KiB raw (a text never spans two
  blocks). A full block goes to a worker thread (`dirpack`), which deflates it in place (raw deflate,
  level 1). The consensus text goes to the same worker and is deflated as one stream; its raw text is
  dropped when the stream is complete. Until the worker reaches a block or the consensus, it is read raw.
- The first save copies a deflated consensus stream into the slot as it is (it is the format the slot
  holds), inflates the microdescriptor blocks and writes them as before. After the save the store
  points at the slot, as before, and the deflated forms go.
- **No check changed.** Every reader gets the inflated text, and the checks that apply to a text from
  the slot apply to it: the consensus's SHA3 against its metadata (also for a packed consensus read
  back in RAM; host test `packed_consensus_with_wrong_digest_is_not_served`), and each
  microdescriptor's SHA-256 against its digest when the cache is read. A block or stream that does not
  inflate reads as missing, and Arti fetches it again. Signatures, consensus validity and relay
  selection are not touched. No request is changed (the header line logged by `lab088` is the same).
  Frozen transport API v1 and the public status header: unchanged.
- The worker runs at the main task's priority, starts on demand and ends when idle; its stack is
  96 KiB of PSRAM while it runs (the compressor's 66 KB state is built on it before it is boxed; host
  tests overflowed 64 KiB). That stack is not Tor heap: count it with Tor's thread stacks (about 1.2 MB).
  A stopped start (BLOCKED, cancel) drops the jobs not started and waits for the worker
  (`dirflash::stop_load_and_wait`).
- Packing is on by default; lab switch `sgtor_lab_pack(level)` (desk console `torpack off|on|N`, kept
  across software restarts), host twin `P4TOR_PACK=0|N`.

**What it saved (board, t109c3):** 8,278,888 bytes of text became 2,021,617 bytes:

| Part | Raw | Deflated | Saved |
| --- | --- | --- | --- |
| Consensus | 3,580,145 | 1,031,466 | 2.55 MB |
| Microdescriptors | 4,698,743 | 990,151 | 3.71 MB |

The worker spent 1.8 s of CPU in all (0.7 s of it on the consensus). Peak by phase after the change:
consensus fetch 6.29 / 6.14 MB, parse and verify 6.96 / 6.82 MB (the consensus is deflated during this
phase, raw and deflated copies briefly side by side), microdescriptors **11.55 / 11.14 MB**, first
circuits 11.40 / 11.11 MB (t109c3 / t109c5).

**Host twin** (the same code on the PC, cold, one run each): peak after the stored directory load
18.40 MB (off) and 12.46 MB (level 1, -5.9 MB); first save 20.68 MB and 14.12 MB; level 4 saved
0.23 MB more than level 1 for 3.3 times the CPU, so level 1 stays.

**Candidates measured and not taken:**

| Candidate | Measured | Why not |
| --- | --- | --- |
| Fewer parallel microdescriptor requests (Arti: 4) | host, packing on: 4 in flight 12.29 / 12.41 MB, 2 in flight 11.97 / 12.13 MB, 1 in flight 11.89 MB; the microdescriptor phase 2.1 / 2.8 s, 3.4 / 2.5 s and 9.1 s | -0.3 MB for a slower phase; the board's peak is already 3.9 MB under the ceiling. Kept as a lab switch only (`set_md_parallelism`, default Arti's) |
| Free the consensus text and decompress buffers once parsed | board stage log: the decoder's buffers are gone at `expanded` (6.22 MB peak, then 4.0 MB); the consensus text is now deflated during parse and verify | not on the peak: the peak is at the end of the microdescriptors |
| Stream microdescriptors into the directory store (the SD card) | not built: the card wrote 0.44 MB/s in #104, so 8.3 MB of text would cost about 19 s of writing during the start | deflating in RAM saves 6.3 of the 8.3 MB without the card |
| Shrink or reuse parse buffers | the in-flight responses are what the parallelism row shows (0.3 to 0.5 MB) | too small to matter now |

## 4. Warm start check

One warm start at the end (t109w1, hard reset, stored directory fresh, packing on):

| | t109w1 (0.109.0 code) | #106 r106x (XIP off, before #109) |
| --- | --- | --- |
| Directory: certificates, microdescriptors | 11.2 s, 14.4 s | 10.0 s, 14.2 s |
| First circuit (Tor ready) | **15.1 s** | 14.9 s |
| Arti's bootstrap | 7.4 s | |
| Tor heap peak | 11.73 MB | 11.76 MB (#106, XIP on) |

- **PASS**: 0.2 s slower, inside the 2 s the rule allows (one run each: the comparison is INCONCLUSIVE
  below that spread).
- Packing did no work in this start (0 jobs): a warm start with a fresh stored directory downloads no
  texts, so its path is the same with packing on or off.
- A matched warm start with packing off was planned but did not happen: `torpack off` was set, but the
  runner's hard reset is a power-on reset (reason 1), which clears the flag, and the board booted with
  the default (on). No further warm boot was spent on it.
- The first save after a cold start was caught on the running board without a reboot (t109s5, after the
  next hourly consensus): peak 11.54 MB, written 2.44 MB, 8,346,096 bytes of packed text taken.

## 5. `tor-dirclient` `decomp_xz_bad`

- **Why it failed.** The test feeds a valid `.xz` stream ("One fish Two fish Red fish Blue fish") whose
  block header declares an LZMA2 dictionary of 64 MiB and expects an I/O error. Stock Arti decodes
  `x-tor-lzma` with liblzma under a 16 MiB memory limit (`XzDecoder::with_mem_limit`), which refuses
  that block. The lab's one-shot decoder (#088) sends an `.xz` container to lzma-rs, which had no such
  limit and decoded it. So the test has failed since #088 (`lab088 state` commit), not since #105; #105
  was the first report that ran this suite and noticed it.
- **Fixed, not skipped.** The `.xz` branch now refuses a block whose LZMA2 decoder would need more than
  16 MiB (dictionary plus about 32 KiB of state, as liblzma counts it), before decoding it
  (`lzma_rs::lab::xz_decompress_with_dict_limit`, vendored lzma-rs in `p4-deps`,
  `lab/lzma-rs-lab109.patch`). `tor-dirclient --lib`: 22 of 22 pass.
- Not changed: the LZMA-alone path (what Tor caches send). It never allocates the declared dictionary
  (the output vector is the dictionary, bounded by the object size limit), so the memory limit has
  nothing to protect there. lzma-rs's own test suite could not be built offline (a dev-dependency is
  not in the local cache).

## 6. Archive 0.109.0

- **0.109.0**: 63,421,100 bytes, SHA-256 `6d8b7cbf288d9b6d797b8dbb3ac94e7f173e241ac53c3440a0825f787b23fadc`,
  pinned in `components/simplego_tor/prebuilt/archive.cmake` (the file itself is not in git). Production
  profile (`board`, no `lab`): no laboratory export; packing is on.
- Phone link check (build only) with the pinned archive: **PASS**.
- For the Phone, no API change: the same exports as 0.108.0. New at run time: the `dirpack` thread
  during the start (96 KiB PSRAM stack while it runs).

## Kept as observed

- **A warm start with a stale stored directory peaks at 16.35 MB** (t109i, the boot after the install:
  the stored consensus was a day old, so Tor fetched a new one during the start). The peak is at the
  moment the new directory replaces the old one (stage `replaced`), with both alive. That is above the
  Phone's 15.5 MB and outside this assignment; packing already shrank the new consensus text there.
- The cold runs themselves wrote no save: the snapshot policy saves only a consensus newer than the
  stored one, and the stored (ignored) slot already held the same hour's. The save was caught later on
  the running board (t109s5, section 4); the baseline's first save was not run on the board.
- The BLOCKED baseline (t109c2) has no stage log (the row is written at ready); t109c4 gives the profile.
- `torpack` changes the next boot only; the flag survives software restarts, a power-on reset means
  the default (on).

## Checks

| Check | Result |
| --- | --- |
| tor-dirmgr lib (lab-compact-cache) | 60 pass (53 before + 5 `lab_pack` + 2 store round trips) |
| tor-dirclient lib | 22 pass (`decomp_xz_bad` included) |
| p4-tor: sgtor 22, store_103, stop_106, stop_load_107, xz_099 2, sha3_098, pack_109 (new) | PASS |
| Phone link check with 0.109.0 | PASS (build only) |

## Boots (budget 8 cold, 6 warm)

| Ledger | Run | Kind | Counted as |
| --- | --- | --- | --- |
| 79 | install of r109a (the install's reset) | warm, not captured | warm 1 |
| 80 | t109i, the reset when COM8 opened after the flash | warm (stale stored directory) | warm 2 |
| 81 | t109c1, baseline, margin 3,072 KiB | cold: **FAIL** (abort) | cold 1 |
| 82 | restart after t109c1's abort | warm, reached READY | warm 3 |
| 83 | t109c2, baseline, 15.5 MB | cold: BLOCKED (memory) | cold 2 |
| 84 | t109c3, packing, 15.5 MB | cold: READY | cold 3 |
| 85 | t109c4, baseline, 20 MB ceiling | cold: READY | cold 4 |
| 86 | t109c5, packing, 15.5 MB | cold: READY | cold 5 |
| 87 | t109w1, final warm start | warm: READY | warm 4 |

**5 of 8 cold starts and 4 of 6 warm starts.** No boot loop. Not boots: `torpack` lines and the
listening of t109s5 (no reset). The board is left running r109a with packing on.
