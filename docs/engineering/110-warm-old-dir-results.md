# #110 results: the warm start from an old stored directory, and large blocks

Assignment: [#110](110-warm-old-dir.md). COM8 only, core `2b814e1` (read only), desk image **r110a**
(XIP off, exit path off, the home relay's onion; the same build settings as r109a). Runs:
[`evidence/runs-110.json`](../../experiments/arti-p4-desk/evidence/runs-110.json). Ceiling from now on:
**17.3 MB = 16,894 KiB**. Boots: see the table at the end (ledger 88 to 92).

## Step 0: PR #27

Checked before merging: PR #27 head `bb454d1e` and main `abcb905b`, both unchanged. Marked ready and
merged with a merge commit: **`5790d1e51506b4c819714d13ed614b9aad4dd899`**, parents `abcb905b` (main)
and `bb454d1e` (feat/cold-fit). `feat/cold-fit` is kept.

## Result

| Old-directory warm start | Before | After | Target |
| --- | --- | --- | --- |
| Host twin, stored directory 9 h old, peak of the start and the refresh right after it | **19.31 MB** (h_off1) | **16.21 MB** (h_on3; 16.28 MB with the board's stream settings) | 13.5 MB: **not met** on the twin |
| Board (COM8) | t109i (#109, day-old store): 16.35 MB | **not measured: INCONCLUSIVE** (section 4) | |

| Board runs, r110a, 16,894 KiB (17.3 MB) | Result | Tor heap peak | Largest free PSRAM block (lowest sample) | First circuit |
| --- | --- | --- | --- | --- |
| Warm, stored directory 1 h old (t110fw, `fitwarm`) | **READY**, no refresh during the start (0 consensus requests in 9.5 min) | 11.57 MB | 9.18 MB (free 10.14 MB at the lowest) | 15.1 s |
| Fresh warm (t110i, the boot after the install; **no PSRAM cut**) | **READY** | 11.57 MB | 18.35 MB (no cut) | 15.2 s |
| Cold (t110fc, `fitcold`) | **READY** | 11.34 MB (start), 12.57 MB (first save, after ready) | 7.34 MB (free 8.87 MB at the lowest) | 82.6 s |

- **What changed** (section 2): after a warm start, the next consensus reuses the parsed microdescriptors
  of the directory in use, as stock Arti does (#106 had lost that link): -2.5 MB on the twin. The raw
  new consensus text is deflated before the new directory is built: -0.5 MB. The store's index is 16
  blocks instead of one of 1.06 MB (the block whose allocation failed in t109c1).
- **13.5 MB is not reached on the twin.** What is left at the peak is the old directory in use (about
  9 MB with the client), the new consensus's raw text (3.6 MB, needed whole by Arti's parser and
  signature check) and its parse and deflate buffers. The twin runs higher than the board (before:
  19.3 MB on the twin against 16.35 MB on the board for the same kind of start, a ratio of 0.85); at
  that ratio the board's peak would be about 13.8 MB. That is an estimate, not a measurement.
- **The board did not reproduce the old-directory refresh.** The store the board can have within the
  time limit is one hour old, and Arti does not refresh a consensus that is still valid at start (it
  picks a later time, as stock Arti does). A refresh at start needs a store about 3 hours old (the Phone
  off overnight); waiting for that was outside the 20-minute rule.
- **No allocation of the start above 512 KiB** is not reached: the consensus text (3.6 MB), the
  streamed LZMA window (4 MiB), the parsed router list (1.2 MB), the parse-ahead batch (2.2 MB), the
  deflated consensus (1.0 MB) and the directory's maps (0.6 MB) stay (section 3, with reasons).

## 1. The old-directory warm start on the host twin

**Setting.** The host twin's own stored directory from last night (`D:/t109/h_w1`, written by the
#109 twin runs; copied to the private lab area `D:/t110`, never into the repo): its consensus is from
22:00 UTC, the run at about 07:05 UTC, so it is 9 hours older than the current one and past its
valid-until (Arti's tolerance still lets it be used). The twin used it instead of the board's store:
reading the board's flash would have reset the board (a boot outside the budget), and its store is
refreshed every 10 minutes while it runs. Each run starts from a fresh copy of that directory.

**What happens.** Arti reaches READY from the stored directory in about 0.45 s (twin), then fetches the
newer consensus at once (a consensus diff, about 170 KB on the wire, and about 90 KB of new
microdescriptors). The peak is not in the start but in this refresh right after it, while the new
directory is built next to the old one (stage log of the refresh, `STAGES_END`):

| Stage (twin, before) | Tor heap | Peak since the stage before |
| --- | --- | --- |
| request (old directory in use) | 9.84 MB | |
| diff base loaded, diff applied | 13.94 MB | 14.87 MB |
| new consensus parsed, stored | 15.48 MB | |
| signatures verified | 17.02 MB | |
| new partial directory | 14.90 MB | 18.08 MB |
| **new directory replaces the old one** | 10.98 MB | **19.30 MB** |

**Top 3 holders at the peak** (dhat profile of the same run, by allocation path, 18.06 MB at its
global maximum):

1. **The old directory** from the warm load: 6.46 MB (parsed consensus, parsed microdescriptors, the
   directory's indexes, the store's index). It is in use (circuits are built on it) until the new one
   replaces it.
2. **The microdescriptors parsed a second time** for the new directory: 4.73 MB in 27,871 blocks. The
   same 10,000 microdescriptors the old directory already holds parsed were read from the store and
   parsed again (`add_from_cache` in `update_state`).
3. **The new consensus**: 2.74 MB (its 3.6 MB raw text while the store deflates it, its parse, the
   deflated copy), plus 2.05 MB of the new directory's indexes being built.

**Why item 2 existed.** Stock Arti's download loop starts from a state that knows the directory in use
(`prev_netdir = Some(dirmgr.netdir)`), and the state for a new consensus fills the new directory with
the parsed microdescriptors of the old one (`PartialNetDir::fill_from_previous_netdir`, which shares
them). Since #106 the desk goes on from the state its cache load ended in (no second load of the
stored consensus); that state was made by `load_directory`, which (as in stock Arti) passes no
previous directory. So on the first refresh after a warm start there was nothing to fill from, and
every microdescriptor was loaded and parsed again. A #106 side effect, not stock behaviour.

## 2. What changed (lab110.patch, against "lab109 state (start of #110)")

| Change | Where | Twin peak of the old-directory warm start |
| --- | --- | --- |
| Before (the 0.109.0 code path: `P4TOR_PREV=0`, `P4TOR_PACKWAIT=0`) | | **19.31 MB** (h_off1; 19.29 and 19.30 in two runs of the unchanged binary) |
| A. The state the download loop goes on from gets the directory in use as its previous directory, as Arti's own first state of the loop does | `tor-dirmgr` `state.rs` (`lab_set_prev_netdir`), `lib.rs` (`download_forever`) | 16.79 MB (h_on1), 17.50 MB (h_pw0) |
| B. The download loop waits, off the executor, until the store has deflated the new consensus before the state advances and builds the new directory (the 3.6 MB raw text is no longer held next to it) | `tor-dirmgr` `bootstrap.rs` (stage `packed`) | 16.27 MB (h_on2) |
| C. Store index in 16 maps; the microdescriptor digest lists get their room once | `storage/ram.rs` (`MdIndex`), `lab_snapshot.rs`, `docid.rs`, `bootstrap.rs` | **16.21 MB** (h_on3); 16.28 MB with the board's stream settings (h_s_on, `P4TOR_STREAM=1`) |

- **A** restores stock Arti's behaviour: the microdescriptors that are in both consensuses are the
  same documents (same SHA-256 digest, checked when each was first parsed) and are shared, not copied.
  New microdescriptors are still loaded from the store or downloaded and digest-checked as before.
  The previous directory is also what Arti uses for the onion-service hash ring's reuse.
- **B** changes when the state advances, not what it checks: the wait is for the store's own worker
  (#109), on a blocking thread. It adds the remaining deflate time to the refresh (twin: 12 ms from
  `added` to `packed`; board: up to the 0.7 s of #109's consensus deflate).
- **C** only changes how the store holds its locators and how much room two vectors reserve.
- **Every check stays**: certificates, consensus signatures, lifetime and the device's floor, the
  SHA3 of a stored consensus, each microdescriptor's SHA-256, relay selection. No request is changed.
  Lab switches: `set_prev_after_load`, `set_pack_before_advance` (host twin `P4TOR_PREV=0`,
  `P4TOR_PACKWAIT=0`). Frozen transport API v1 and the public status header: unchanged.

**Peak after the changes** (twin, h_on3): request 9.09 MB, diff applied 14.14 MB, parsed 14.68 MB,
**deflate of the new consensus 16.21 MB**, partial 14.26 MB, replaced 14.01 MB. The peak is now the
store's deflate of the new consensus, with the old directory, the raw text (3,598,035 bytes), both
parsed router lists (1,521,520 and 1,516,352 bytes) and the deflate's output buffer (1,199,345 bytes)
alive together.

**Against the target.** 16.21 MB on the twin is 2.7 MB above 13.5 MB. The next candidates, not done in
this time limit: deflate the new consensus while it is parsed (the raw text would still be held
whole during the parse: the parse window, 14.7 MB on the twin, would become the peak); a chunked
deflate output (saves the 0.16 MB the output buffer is reserved above its final size and splits a
1.2 MB block); dropping the parse-ahead's batch earlier. None of them removes the old directory or
the raw text, which are 12.7 MB of the twin's 16.2 MB.

## 3. Allocations of 512 KiB or more (host twin, line tables)

Sizes are the twin's (64-bit); the board's are smaller where a block holds pointers (board sizes from
its `mem_tor` rows where seen). Lists: `SITE` lines of h_on3, h_s_on (warm, board stream settings),
h_cold2, h_s_cold (cold); the twin's 16 MiB slot file buffer is a host stand-in for flash and is left
out. "512 KB" is read as 512 KiB (524,288 bytes), as everywhere in these reports.

**Fixed:**

| Block | Twin | Board | Where | Change |
| --- | --- | --- | --- | --- |
| Store's microdescriptor index | 1,196,048 (+ 598,032 while it grew) | 1,064,964 (#109; the allocation that failed in t109c1) | `lab_snapshot::into_store`, `ram::store_microdescs` | 16 maps of about 1/16 each (`MdIndex`), each reserved once: largest about 75 KB |
| Microdescriptor digest query | 524,288 | 524,288 | `docid::DocQuery::push` (doubling) | room reserved once: 10,000 × 32 = 320 KB |
| Digests wanted from the parse ahead | 524,288 | 524,288 | `bootstrap::load_and_apply_documents` (filtered collect, doubling) | room reserved once |
| Microdescriptors parsed a second time | 4.7 MB in small blocks | | refresh, `add_from_cache` | not made any more (change A) |

**Left, with the reason:**

| Block | Twin | Board | Where | Why it stays |
| --- | --- | --- | --- | --- |
| Consensus text (decompressed, diff output, or inflated from the slot) | 3,584,402 to 3,794,755 | 3,598,035 | `dirclient::lab::decode`, `expand_response_text`, `dirflash::inflate_exact` | Arti's parser and the signature digest take the consensus as one contiguous `&str`. Splitting needs a new parser |
| LZMA dictionary of the streamed decoder | 4,194,304 | | `tor_dirclient::lab` (`set_stream_xz`) | the window the stream declares; freed when the response is decoded, before the parse |
| Compressed response | 758,951 | | `read_and_decompress` | the body as it arrives; freed after decoding |
| Parsed router list of a consensus | 1,521,520 | 1,201,200 | `tor-netdoc` `from_items` | one `Vec<RouterStatus>` indexed by `RouterStatusIdx` throughout `tor-netdir`; splitting changes Arti's public types |
| Parse-ahead microdescriptors | 2,321,856 | 2,217,240 | `lab_pre::microdescs_begin` (warm start) | the parse ahead's batch, taken by the directory and freed before ready; splitting it into chunks is possible but not done in this time limit |
| Deflated consensus and the deflate's output buffer | 1,037,769 / 1,199,345 | about 1.03 MB | `lab_pack::deflate` | one stream, as the slot writer copies it; chunking it touches the reader and the slot writer: not done in this time limit |
| Directory indexes (digest and identity maps) | 671,760, 671,760, 540,688 | 606,212, 606,212, 540,676 | `PartialNetDir::new`, `NetDir` clone in `apply_netdir_changes` | `tor-netdir`'s own maps (`HashMap` per index); a sharded map there changes Arti's directory crate in many places |
| Index read from the slot | 720,576 | | `dirflash::parse_index` (warm load) | freed at the end of the load |
| Parse-ahead list (digest, offset, length) | 655,360 | 655,360 | `dirflash::load_v3` | freed when the parse ahead is done |
| Microdescriptors registered at once | 524,288 | | `register_microdescs` | at most 512 KiB (not above it) |

## 4. Board runs (COM8, r110a)

**Ceiling.** `torfit warm|cold 16894 6144`: Tor's start ceiling 16,894 KiB (17.3 MB) and free PSRAM cut
to it plus 6,144 KiB for the rest of the device and Tor's thread stacks (the margin #109 needed for
XIP off): 24,110,276 bytes free after the cut (9,437,184 reserved). The largest free block comes from
the `mem` rows, sampled every 30 s, not at the instant of the peak: the lowest sample is given.

**Getting an old stored directory on the board.** The board saves every newer consensus within
10 minutes while it runs, so its store is only old after it has been off. It was held in its ROM
bootloader twice (esptool `chip-id --after no-reset`, read only, no app start) to stop that: at 08:34
(too early: its consensus, 07:00 UTC, was still the current one when the install booted it: t110i is
therefore a fresh warm start) and from 08:43 to 09:03, after the 08:00 UTC consensus was published.

| Run | What happened |
| --- | --- |
| t110i (boot after the install) | Stored consensus 07:00 UTC = the current one. READY, peak 11.57 MB at `replaced` of the load, first circuit 15.2 s. No PSRAM cut (an install boot cannot carry the `torfit` flags). |
| t110o (hard reset after the hold) | Stored consensus 07:00 UTC, 08:00 published: READY, peak 11.58 MB, first circuit 15.1 s. **No consensus request during the start**: Arti's schedule fetches a still-valid consensus later. Listened 1.3 min (t110o-upd: only the load's own update window). Then `torupdate` (a lab nudge, t110o-upd2, 3.4 min after boot): Arti asked for a consensus 75 times in 7 min (requests decaying, over the 3 open channels, no failure counted), and no newer consensus was applied: **INCONCLUSIVE**. Probably the caches asked did not have the 08:00 consensus yet (caches fetch it during the first half hour). Since change A, Arti refuses a consensus that is not newer than the one in use (stock); before, the same consensus would have been applied again. The request is the same either way (date and digest come from the store). |
| t110fw (`fitwarm`, 16,894 KiB) | Stored consensus still 07:00 UTC. READY, peak 11.57 MB, first circuit 15.1 s, lowest free PSRAM 10.14 MB, largest block 9.18 MB. 0 consensus requests in 9.5 min (t110fw-upd, no nudge): no refresh. This is the warm start at the ceiling, with a store one hour old. |
| t110fc (`fitcold`, 16,894 KiB) | READY, start peak 11.34 MB (microdescriptors), first circuit 82.6 s, Arti's bootstrap 75.8 s. Stage `packed` 0.72 s after `added` (the wait of change B). Consensus 08:00 UTC fetched, so the first save ran after ready: peak 12.57 MB, 27.2 s plus an 8.3 s read-back. Lowest free PSRAM 8.87 MB, largest block 7.34 MB (at 95 s, during the first save). |

- Compared with #109 (same build settings, r109a): warm first circuit 15.1 to 15.2 s (t109w1 15.1 s),
  warm peak 11.57 MB (11.73 MB), cold first circuit 82.6 s (78.4 and 83.7 s), cold peak 11.34 MB
  (11.55 and 11.14 MB). One run each: within the spread, **INCONCLUSIVE** below it.
- The 1.06 MB store index is gone from the board's large blocks (`mem_tor` peak blocks of t110i:
  3,598,035, 2,217,240, 1,201,200, 656,960, 655,360, 606,212 bytes and smaller).

## 5. Archive 0.110.0

- **0.110.0**: 63,574,348 bytes, SHA-256 `50df1ce89ff42cf9d1a581a5db4a87f8947c8c34f019dbdd1a9ae0488fc8e92a`,
  pinned in `components/simplego_tor/prebuilt/archive.cmake`. Production profile (`board`, no `lab`).
- Phone link check (build only) with the pinned archive: **PASS** (`pinned archive 0.110.0 (SHA-256
  checked)`, project build complete).
- For the Phone: no API change, the same exports as 0.109.0. The lab switches of section 2 are on by
  default and not exported.

## Checks

| Check | Result |
| --- | --- |
| tor-dirmgr lib (lab-compact-cache) | 61 pass (60 before + `md_index_is_one_map_in_shards`) |
| tor-dirclient lib | 22 pass |
| p4-tor: pack_109, store_103, stop_106, stop_load_107, sha3_098, xz_099 2, sgtor 22 | PASS |
| Phone link check with 0.110.0 | PASS (build only) |
| Privacy check on the diff (`privacy092.py`, base `5790d1e`, private folders 086 to 101) | PASS: 9 published files, 0 failures |

## Boots (budget 4 warm, 2 cold)

| Ledger | Run | Kind | Counted as |
| --- | --- | --- | --- |
| 88 | install of r110a (the install's reset) | warm, not captured | warm 1 |
| 90 | t110i, the reset when COM8 opened after the flash (booked after the fact: the runner does not book it) | warm (store current) | warm 2 |
| 89 | t110o, hard reset after the bootloader hold | warm (store 1 h old) | warm 3 |
| 91 | t110fw, `fitwarm` 16,894 KiB | warm | warm 4 |
| 92 | t110fc, `fitcold` 16,894 KiB | cold | cold 1 |

**4 of 4 warm starts and 1 of 2 cold starts.** No boot loop, no panic. Not boots: the two bootloader
holds (ROM download mode, no app start), the listening of t110o-upd, t110o-upd2 and t110fw-upd and the
`torupdate` nudge (no reset). The board is left running r110a after t110fc (store: 08:00 UTC).

Time used: 08:02 to 09:33 (1 h 31 min), inside the 2 hours.
