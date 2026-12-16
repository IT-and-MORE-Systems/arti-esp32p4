# #118 results: merges, the compact store on the SD card, upstream tests, internal RAM, the board

Assignment: [#118](118-compact-store.md). COM8 only (COM14 not touched). Desk image r118a: r117a's settings
(XIP off, exit path off, the home relay's onion, Phone-like heap of 12,288 KiB, 7 MiB region, Tor at
priority 3, runtime and decoder at 3) with the compact store, the desk's received Ethernet frames in PSRAM and
the status task's stack in PSRAM. Lab: `lab118.patch` against "lab117 state (end of #117)" (`fc229b6`), lab
commits "lab118 state (r118a)" (`49d26a8`, the code of the image) and "lab118 state (end of #118)". Numbers:
[`evidence/compact-118.json`](../../experiments/arti-p4-desk/evidence/compact-118.json). 1 MB = 10^6 bytes,
1 KiB = 1,024 bytes. Times of day are local (UTC+1).

## Result

| | |
| --- | --- |
| Step 0: merges | #32 merged as `b797e5f` (parents `c6e37be`, `be3b708`), #33 retargeted, diff unchanged apart from #32's files, merged as `5b7ad61` (parents `b797e5f`, `9c01c06`). Heads as named; both branches kept (section 0) |
| Step 1: compact store | **Built.** After each save (and once per session if missing) `compactN.bin` next to `slotN.bin`: the directory's **microdescriptor rows** (108 B each, 1.14 to 1.38 MB on the card), bound to the slot's generation and index digest, SHA-256 per 64 KiB block and over the whole, CRC over the header, written as a slot (header last, synced, read back). A warm start takes the rows first and parses only the texts they leave missing. **The consensus is still loaded from its text and checked exactly as before** (its rows are not in the file: that would skip the signature check); section 1 names the one difference in kind (a row is covered by the file's digests, not re-hashed from its text) |
| Step 2: side-by-side | **PASS**: a directory loaded from the compact stream (whole; half, then the texts) against stock's built in the same order: on the private directory **6,021,679 checks** (3,812,234 on the compact-loaded directories), **0 differences**; three generated networks 0 differences; malformed streams refused; a deliberate fault caught (section 2) |
| Step 3: upstream tests | **tor-circmgr 75 passed, tor-dirmgr 63 passed** (64 with wider features), 0 failed, against the compact tor-netdir, on lab117 and on lab118; no code changed (features `testing` and `rusqlite/bundled`). tor-netdir 46, tor-guardmgr 43 (1 ignored), tor-relay-selection 17, tor-hsclient 8 (section 3) |
| Step 4: internal RAM | The low point was **received Ethernet frames waiting for Tor** (about 117 KB), not Tor's allocations. Desk: frames copied into PSRAM (as the Phone's esp_hosted path); component: an opt-in PSRAM stack for the status task. **Lowest internal RAM in the cold start under load: 198,900 B** (#117 91,928 B); the same image with the copy switched off: 107,860 B (section 4) |
| Step 5: board | **Warm start from the compact file: READY 18.0 s after boot** (#117 23.3 s), all 10,090 rows taken, Tor's heap outside the region **5,403,613 B** at its peak (#117 8,120,295), at rest 4.54 to 4.72 MB (#117 5.28 to 6.10). Refresh (a 31,552 B diff) with its save: 7,746,298 B (#117 8,402,219). Cold start with its save: 8,624,826 B (#117 9,512,326) but **READY 334.3 s after `torgo`** (#117 262.3 s): slower, cause not established (**INCONCLUSIVE**, section 5). Against the Phone's 18.83 MB: cold +1.51 MB, warm +4.83, refresh +2.57, at rest +5.82 |
| Criteria | (1) 8 MB in one region: **not met** (warm 11.5 MB in use with the region's peak, cold 14.8 MB). (2) 100 of 100: **not measured**. (3) 60 fps: **not measurable on the desk**. (4) internal RAM 100 KB: **met on the desk in every #118 run** (lowest 198,900 B with the desk's frame copy; 107,860 B with it switched off); the Phone's own path is not measured |
| Archive 0.118.0 | 64,033,762 B, SHA-256 `2a375a203313c07fbe1acede5635320a901e441ba1775da040abbd8b9a047480`, pinned; Phone link check **PASS** (build only) |

## 0. Merges (step 0)

| PR | Head checked | Merge commit | Parents |
| --- | --- | --- | --- |
| [#32](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/32) docs/116-compact-directory into main | `be3b7084` (as named), main at `c6e37beb` (as named) | `b797e5f7368f805ca7c446ba37875dd530a87b90` | `c6e37beb462c50251e7515d910b489171353df59`, `be3b70841f43346fcca500303ed3bf7dc3c8c730` |
| [#33](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/33) feat/compact-netdir, retargeted to main | `9c01c06a` (as named) | `5b7ad615572fc15295c98437aed86d16e831307d` | `b797e5f7368f805ca7c446ba37875dd530a87b90`, `9c01c06a1a713062daa42470792bb62444424f75` |

Before #33 was merged: its file list against the new main equals its list against #32's head, and the
diff `main..9c01c06` is byte-identical to `be3b708..9c01c06` (SHA-256 of both diffs
`833d790f…6db3`). Both PRs were marked ready, then merged with a merge commit. Both branches are kept.
`feat/compact-store` starts at `5b7ad61`.

## 1. The compact store (step 1)

**What is stored.** After a directory save, the store writes `compactN.bin` next to `slotN.bin` on the card:
the **microdescriptor rows** of the directory in use, in arrival order, each with the digest its relay's
router status lists (`tor_netdir::NetDir::lab_compact_md_export`), and the side tables (family id lists,
exit policies, each in its text form and checked to read back equal before it is written). Row: digest,
ed25519 id, ntor key, three table indexes (108 B). On this directory: **10,090 rows, 1,377,722 B**.

**Integrity and the slot rules** (`p4-tor/src/dirflash.rs`):

- The header (first 4 KiB) names the slot, the slot's **generation** and the **SHA-256 of the slot's index**,
  so a file only ever applies to the very directory its slot holds; a later save of the same slot, the other
  slot, a formatted card or a file copied under another name is refused (`compact: other directory`).
- It carries the payload length, a **SHA-256 per 64 KiB block**, a SHA-256 over the whole payload and a CRC
  over the header.
- Write order as for a slot: the old header zeroed and synced, the payload written, the length set and synced,
  the header written last and synced, then **read back** block by block with every check a load makes; a failed
  read-back zeroes the header again. A torn write leaves no valid file (the texts are then used).
- At load each block is read and its digest compared **before any of its bytes is handed out**; the whole
  payload's digest at the end. A block that fails ends the import: the rows taken before it are complete
  rows from checked blocks, everything else stays missing and comes from the stored texts.
- Written only from the directory tor-dirmgr is using (`lab_pre::current_netdir`): every microdescriptor in it
  came through Arti's checked paths (its SHA-256 matched the digest the verified consensus lists). Written
  after each save, and once per session if the newest slot has no valid file (first boot after an update of
  the image; a file whose blocks fail).

**What a warm start does.** The slot's index is checked as before; then the compact file's header. If it is
valid the file is offered to tor-dirmgr and nothing is parsed ahead. The consensus is loaded from its stored
text and checked **exactly as before** (signatures with the stored certificates, lifetime, the device's floor
and clock rule). Then the microdescriptor state takes the rows first: a row only for a digest the verified
consensus lists and that is still missing, exactly the condition `add_microdesc` applies to a parsed
microdescriptor (`PartialNetDir::lab_compact_md_import`); then the stored texts fill whatever is still
missing, through the unchanged path (parse, SHA-256 against the store key, `add_microdesc`). The texts stay
stored (diffs and the fallback need them).

**Why the consensus is not in the compact file.** Loading consensus rows directly would skip Arti's signature
check of the consensus at every start (that check runs on the parsed document); that is a check change and
against this assignment's rule. The consensus text and its parse therefore stay in the warm start (the region
peak of about 4.8 MB is unchanged); #116's streaming check (its step 5) is what removes them without dropping
the check.

**One difference in kind, named.** Stock Arti re-hashes every cached microdescriptor at load. A row from the
compact file is instead covered by the file's digests and its binding to the slot; it was hashed when it
entered the directory. A SHA-256 detects corruption, not deliberate tampering: someone who can write the card
could replace a row (for example a relay's ntor key) and recompute the digests, while a tampered text would
fail its digest against the signed consensus. A keyed digest with a key that never leaves the device's
internal flash closes that; it is not in this step (section 6).

**Touched code** (lab, lines added / removed):

| File | + / - | What |
| --- | ---: | --- |
| `crates/tor-netdir/src/compact.rs` | 187 / 0 | the stream: export of the rows and tables, reading back with index checks, a row added as `add_microdesc` would |
| `crates/tor-netdir/src/lib.rs` | 44 / 0 | `NetDir::lab_compact_md_export`, `PartialNetDir::lab_compact_md_import` |
| `crates/tor-dirmgr/src/lab_pre.rs` | 63 / 0 | the offered stream, its outcome, the directory in use (weak reference) |
| `crates/tor-dirmgr/src/bootstrap.rs`, `state.rs`, `lib.rs` | 30 + 33 + 2 / 0 | the rows go in before the texts; only a partial microdescriptor state takes them (not with `dirfilter`) |
| `p4-tor/src/dirflash.rs` | 339 / 2 | the compact file: header, write, read-back, checked reader, load, catch-up check |
| `p4-tor/src/warm.rs` | 40 / 2 | written after each save and once per session if missing |
| `components/simplego_tor/rust/board_smp.rs` | 1 / 0 | `tor_ready.compact_load` (rows taken, error, missing after, ms) |
| `p4-tor/tests/compact_118.rs` (new) | 118 | host test of the file's checks |
| `crates/tor-netdir-sbs` (lab test) | 156 / 1 | section 2 |

No parser, no check, no request header changed.

## 2. Side-by-side (step 2)

The permanent test (`lab117/side-by-side.ps1`) now also builds, for every case, a compact directory from the
texts (all microdescriptors before it is finished, as a warm start), writes its compact stream and then:

- (a) loads a directory from the **whole stream** and compares it with stock's built in the same arrival order
  (every check of section 3 of #117: accessors, identities, addresses, keys, policies, families, subnets, link
  specifiers, weights of 7 roles, seeded `pick_relay` / `pick_n_relays` with the RNG state after each draw,
  HSDir lookups); its stream written again must be byte-identical;
- (b) loads the **first half of the stream** (the import ends with an error mid-row), then the stored texts
  for what is missing, and compares it with stock built in the same arrival order;
- (c) a row with a table index out of range is refused before anything is taken; (d) a stream of another kind
  is refused.

| Case | Checks in all | Of them on the compact-loaded directories | Differences |
| --- | ---: | ---: | ---: |
| `private_directory` (10,116 relays, never in the repo) | 6,021,679 | 3,812,234 | **0** |
| `testnet_default` | 125,880 | 75,494 | **0** |
| `testnet_edge_cases` (two relays with one ed25519 id, duplicate digests and RSA ids, unrecognized family ids, ...) | 121,056 | 72,599 | **0** |
| `testnet_zero_weights` | 125,862 | 75,494 | **0** |

Mutation check: the IPv4 and IPv6 policy indexes swapped in the import: **caught** in all three generated
networks (25, 21, 25 differences, among them the re-written stream). The host test of the file
(`compact_118`) checks: written and read back (300,001 B, 5 blocks), one changed payload byte refused (block
digest), a changed header refused (CRC), a zeroed header and a short file refused, the load offers a valid file,
a file of the other slot or an older generation refused, the switch off writes and offers nothing. It found
one gap before the board: the once-per-session check looked at the header only, so a file with a bad block
would never have been rewritten; it now reads every block. `store_103` passes unchanged.

## 3. Upstream tests (step 3)

No code was changed; the fixes are command-line features. tor-circmgr's tests import `crate::TestConfig`,
which is exported only with the feature `testing` (#117's compile failure); tor-dirmgr's LNK1181 was a
missing `sqlite3.lib` when `rusqlite/bundled` is not on. Against the compact tor-netdir (lab117 state
`fc229b6` and again on lab118 state `49d26a8`, which carries this step's tor-dirmgr change):

| Crate | Command (lab host setup) | lab117 | lab118 |
| --- | --- | ---: | ---: |
| tor-circmgr | `cargo test --release -p tor-circmgr --features "hs-common hs-client hs-service vanguards testing" --lib` | **75 passed**, 0 failed | **75 passed**, 0 failed |
| tor-circmgr | the same with `--all-features` | 75 passed | - |
| tor-dirmgr | `cargo test --release -p tor-dirmgr --features "lab-compact-cache rusqlite/bundled" --lib` | **63 passed**, 0 failed | **63 passed**, 0 failed |
| tor-dirmgr | `--features "lab-compact-cache lab-private-cache static routerdesc experimental"` | 64 passed | - |
| tor-netdir | `cargo test --release -p tor-netdir --features hs-service --lib` | 46 (#117) | 46 passed |
| tor-guardmgr / tor-relay-selection / tor-hsclient | `--lib` | 43 (1 ignored) / 17 / 8 (#117) | 43 (1 ignored) / 17 / 8 |

Not runnable in the lab, both in lab code outside tests (not changed here): tor-dirmgr without
`lab-compact-cache` (`bootstrap.rs` calls `lab_snapshot::wait_preload()` unconditionally) and tor-dirmgr with
`bridge-client` (three `E0603 BridgeConfig is private` in `storage/ram.rs`).

## 4. Internal RAM (step 4)

**Top consumers at #117's low point** (t117c, cold start under the display load, lowest free 91,928 B of
397,796 B internal heap; read from the capture's `SG102 stacks` / `mem2` / `SG115 cpu` rows, the image's ELF
and the IDF sources; no board time):

| Consumer | Bytes | Tor's? | Can it move to PSRAM? |
| --- | ---: | --- | --- |
| **TCP data received but not yet read**: the desk's Ethernet driver allocates every received frame (1.5 KB) in internal RAM and lwIP keeps it until Tor reads the socket. Free internal RAM dropped in steps of 66 to 72 KB while a connection's window was at 0 (`wnd_min` 0, CPU idle 0 under the load) | **about 117,000, transient** (the low point: about 1.7 full 64 KiB windows held) | Tor's sockets, the desk's driver | **Yes**: copy each frame into PSRAM in the input path, as the Phone's esp_hosted path does since #083 (Hosted RX copies in PSRAM) |
| Internal task stacks | about 105,700 in all | `torstat` 6,144 (Tor); `flashown` 4,096 (serves Tor) | `torstat`: yes, if its callback writes no flash or NVS. `flashown`: **no** (IDF asserts an internal stack for tasks doing flash operations) |
| of them the desk's own: `main` 32,768 (uses at most 5,484), display load 3 x 4,096, `lab_sampler` and idle-gap probes 12,288, the core's `sg92*` 16,384 | | no | desk matter (not changed here) |
| IDF tasks (`tcpip`, `emac_rx`, timers, idle, IPC) | about 23,000 | no | no |
| Task control blocks (38 tasks) | about 4,600 (Tor about 2,700) | partly | no (IDF keeps them internal) |
| Ethernet DMA ring and descriptors | about 16,000 | no | no (DMA) |
| Steady cost from Tor's start to READY, not attributed per owner (pthread data, FreeRTOS semaphores of Rust's mutexes and condvars, lwIP socket mailboxes) | about 41,400 | mostly | not without a shim (measure first) |
| Static data `.dram0.data` + `.bss` | 23,118 + 67,072 (Tor's Rust statics 20,010) | partly | Tor's `.bss` (about 11.8 KB) only with external BSS and a linker fragment naming the archive (later) |

Tor's thread stacks, its Rust heap and its C heap are already in PSRAM. **The low point was not Tor's
allocations but received frames waiting for Tor** (the load starves Tor's runtime, the socket backs up).

**Implemented (safe moves only):**

- **Desk:** each received Ethernet frame is copied into PSRAM in the input path and the internal frame freed at
  once (`app.c` `eth_rx_psram`; a frame stays internal only if PSRAM is out; the glue frees either kind with
  `free()`; L2 TAP is off). This is the desk's network driver, not the package: it makes the desk behave as the
  Phone's esp_hosted path already does. Counter `mem2.rx_psram_fail` (0 in every run). Lab switch `ethpsram
  on|off` (r118b) for the A/B below.
- **Component:** `CONFIG_SIMPLEGO_TOR_STATUS_STACK_PSRAM` (default **off**): the status task's 6 KiB stack in
  PSRAM. Off by default because the phase callback then must not write flash or NVS and the Phone's callback is
  not known to this package; the header says so. The desk turns it on (it sets no callback).
- Not changed: `main`'s 32 KiB stack (desk; stack sizes are not taken from high-water marks, #115), the flash
  owner (must stay internal), task control blocks, DMA memory.

**Lowest free internal RAM since boot** (the `internal` field of the resource rows, as in #117):

| Run | What | Lowest free internal RAM |
| --- | --- | ---: |
| t117c (#117) | cold under load | 91,928 |
| t117w / t117f (#117) | warm, refresh under load | 191,352 / 190,936 |
| t118a | warm from the texts (no compact file yet) | 226,944 |
| t118w | warm from the compact file, rest, refresh under load | 205,912 |
| **t118c** | **cold under load** | **198,900** |
| t118w2 | warm from a partial compact file (r118b) | 224,808 |
| t118c2 | cold under load, **frame copy switched off** (`ethpsram off`) | 107,860 |

The A/B (t118c against t118c2, the same image) shows that the frame copy is what lifts the cold start's low
point: about 91 KB. No frame stayed internal for lack of PSRAM (`rx_psram_fail` 0 in every row). On the Phone
the esp_hosted path already copies into PSRAM (#083); its internal RAM under Tor is not measured here.


## 5. The board (step 5)

Runs on r118a and r118b (r118a plus the lab switch `ethpsram on|off`), the procedure and load of #115/#117
(cold: `sdformat`, `torphone warm 12288`, `dispload on 3000 15000`, `torgo`; refresh: `torupdate` under the same
load). Every boot was watched (`guard117.py`; it never had to hold the board).

| Run | What | Result | Time to READY | Tor heap outside the region: peak | C heap peak | Region peak | Compact file |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| t118a | r118a's COM-open boot: warm start from #117's card store | READY; then the catch-up wrote the first compact file | 21.8 s after boot | 8,225,472 (texts path, with the compact write) | 340 | 4,839,661 | at load `compact: missing` (texts used); written: 10,090 rows, 1,377,722 B in 14.5 s (read-back 5.5 s) |
| **t118w** | **warm from the compact file** (`torphone warm 12288`), 12 min at rest | READY | **18.0 s** after boot (t117w 23.3 s); first circuit 11.0 s (14.9 s) | **5,403,613** (t117w 8,120,295) | 352 | 4,839,661 | offered (22 blocks, header 4 ms); **10,090 rows taken, 0 left for the texts**, import 2.9 s |
| t118w, at rest | 60 s to 742 s after boot | - | - | **4,536,048 to 4,720,307** (t117w 5,278,583 to 6,095,617) | 352 | 0 in use | - |
| t118w, `torupdate` at 742.9 s under the display load | **refresh** | a **diff** of 31,552 B; the update took 91.3 s (its row; diff applied in 27.9 s and the new consensus parsed in 47.7 s of blocking work under the load); READY phase again at 833.8 s; saved (112.6 s) with a new compact file | - | **7,746,298** (t117f 8,402,219) | 96,216 | 4,840,055 | 10,066 rows, 1,142,666 B, 36.5 s (read-back 16.6 s) under the load |
| **t118c** | **cold** under the load | READY, saved | **334.3 s after `torgo`** (t117c 262.3 s) | **8,624,826** with the save, 7,968,624 to READY (t117c 9,512,326 / 8,796,466) | 96,420 | 4,840,055 | 8,591 rows, 1,179,546 B, 50.6 s |
| t118w2 | r118b's COM-open boot: warm from t118c's compact file (8,591 rows) | READY | 21.0 s after boot | 5,855,602 | 96,476 | 4,840,055 | **8,591 rows taken, 1,500 from the texts**, import 2.5 s |
| t118c2 | **cold** under the load, frame copy **off** (A/B) | READY, saved | 449.3 s after `torgo` (the directory stage went back to certificates at 343.7 s) | 9,683,725 with the save, 8,737,527 to READY | 96,360 | 4,841,156 | 8,593 rows, 1,177,546 B, 50.6 s |

- **The warm start** no longer parses the microdescriptors: their rows come from the card (2.9 s for 10,090 rows,
  with every block checked), and nothing is parsed ahead. Tor's heap outside the region peaks **2.7 MB lower**
  than #117's warm start and 2.8 MB lower than the same image's warm start from the texts (t118a, 8,225,472 B).
  The region still takes the consensus text and its parse (region peak 4.84 MB, unchanged; section 1).
- **The mixed path** works on the board: t118w2 took 8,591 rows and parsed the 1,500 texts the file did not cover.
- **The cold start got slower, cause not established (INCONCLUSIVE).** Nothing in #118 runs on the cold path
  before the first save (a compact file is only offered with a stored slot, and the card was formatted). The A/B
  with the frame copy off (t118c2) was slower still, so the copy is not the cause. During the microdescriptor
  phase (from `dir_microdescs` to the first circuit) the CPU rows show, per mille of both cores:

  | Run | Phase length | Tor runtime | Display load | Idle | Load frames per 10 s | Samples with a receive window at 0 |
  | --- | ---: | ---: | ---: | ---: | ---: | ---: |
  | t115c3 (#115) | 132 s | 379 | - | 22 | 178 | 36 of 62 |
  | t117c (#117) | 95 s | 400 | 432 | 2 | 168 | 20 of 43 |
  | t118c | 190 s | 306 | 490 | 55 | 211 | 43 of 87 |
  | t118c2 (copy off) | 268 s | 333 | 500 | 26 | 206 | 83 of 123 |

  In both #118 cold starts Tor's runtime got less CPU and the load more, while data waited in the receive
  windows; the consensus itself came at the same speed (764,387 B in 40.7 s, 18.3 KiB/s; #117 18.5). The
  directory caches and the time of day (22:00 against 19:50) differ; one run each cannot separate that from a
  change on the board. The cold peaks differ by 1.06 MB between the two #118 runs, so the cold heap figures
  carry that spread.
- **Refresh**: #117 reported "a diff applied 29.1 s after `torupdate`" from the runner's wait on the `update`
  row; here that row was printed only after the save and was cut by another task's line in the capture, so the
  runner's `wait:update` and `wait:dir_saved` steps report *not found* although both events are in the capture.
  The figure used here is the row's own duration (91.3 s); the two are not the same measure.
- **Task-watchdog reports** (the idle task of core 0 starved for 20 s; reports, not resets): t118c 8, t118c2 10,
  t118w 2 (during the refresh under the load), t118a 0, t118w2 0 (t117c: 10, t117f: 1).
- No panic, no unexpected boot, no reset other than the booked ones.

**Total against the Phone's 18,830,000 B** (as in #115/#117: the region reserved whole, Tor's heap outside it at
its peak, the C heap, every thread stack of the case; the stacks are #117's plus the status task's 6,144 B, now
in PSRAM):

| Case | Region | Heap outside, peak | C heap | Stacks | **Total** | **Spare** | #117 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold start, with its first save (t118c) | 7,340,032 | 8,624,826 | 96,420 | 1,259,520 | **17,320,798** | **+1,509,202** | +627,866 |
| Cold start, to READY (t118c) | 7,340,032 | 7,968,624 | 96,420 | 1,259,520 | **16,664,596** | **+2,165,404** | +1,343,726 |
| Cold start with its save, copy off (t118c2) | 7,340,032 | 9,683,725 | 96,360 | 1,259,520 | 18,379,637 | +450,363 | - |
| **Warm start from the compact file (t118w)** | 7,340,032 | 5,403,613 | 352 | 1,259,520 | **14,003,517** | **+4,826,483** | +2,115,901 |
| Warm start, partial compact file (t118w2) | 7,340,032 | 5,855,602 | 96,476 | 1,259,520 | 14,551,630 | +4,278,370 | - |
| Refresh, with its save (t118w) | 7,340,032 | 7,746,298 | 96,216 | 1,079,296 | **16,261,842** | **+2,568,158** | +1,918,477 |
| At rest after READY (t118w, highest) | 7,340,032 | 4,720,307 | 352 | 948,224 | **13,008,915** | **+5,821,085** | +4,451,875 |

What Tor actually uses at once (the region's peak instead of its reservation): warm **11,503,146 B**, cold with
its save 14,820,821 B, refresh 13,761,865 B, at rest 5,668,883 B.

## 6. Against the four criteria

| Criterion | This step | Status |
| --- | --- | --- |
| (1) All of Tor's PSRAM, stacks included, at most 8 MB in one region, every case | The warm start dropped to 11.5 MB in use (14.0 MB with the region reserved whole); the region still holds the consensus text and its parse at every start and refresh (4.84 MB) and the normal heap is outside it | **not met**; needs the consensus streamed from the card and checked there (#116 step 5), then one region for everything (step 3 of #116's list) |
| (2) Cold start and refresh clean 100 of 100 on the Phone | two cold starts, one refresh, three warm starts on the desk, all READY and saved; the cold starts slower than #117 (INCONCLUSIVE) | **not measured** |
| (3) UI 60 fps, never below 50, during Tor's heavy phases | the desk's synthetic load ran at 20.6 to 21.1 frames/s in the cold starts' microdescriptor phase (#117 16.8); it is not the Phone's UI | **not measurable on the desk** |
| (4) Internal RAM never below 100 KB with Tor running | lowest 198,900 B in the cold start under load (#117 91,928); every #118 run above 100 KB, 107,860 B with the frame copy off | **met on the desk** (with the desk's frame copy, which the Phone's esp_hosted path already does); not measured on the Phone |

**Open, named:** a keyed digest for the compact file (a key that never leaves the device's internal flash), so
that a card writer cannot replace a row; the side tables are written whole, so a file after a refresh can carry
family lists and policies no row uses any more (1.38 MB against 1.14 MB for about the same rows); the cold-start
time against #117 (same-hour runs of r117a and r118a would separate the network from the board).

## Checks

| Check | Result |
| --- | --- |
| Side-by-side, 4 cases, with the compact-loaded directories | PASS (0 differences in 6,394,477 checks) |
| Mutation check of the new part | caught (policy indexes swapped) |
| `compact_118`, `store_103` (host) | PASS |
| Upstream: tor-circmgr, tor-dirmgr, tor-netdir, tor-guardmgr, tor-relay-selection, tor-hsclient | PASS (75, 63, 46, 43 + 1 ignored, 17, 8) |
| Board: panics, unexpected boots | none |
| Board: compact file refused at load | once, as designed (`compact: missing`, t118a); never a block or digest failure |
| Board: runner waits | `wait:update` / `wait:dir_saved` in t118w: *not found* (the row was cut in the capture), both events present |
| Board: the cold start against #117 | INCONCLUSIVE (slower; cause not established) |
| Archive: no lab export, no lab crate | PASS (the script's `sgtor_lab_*` check; no `tor_netdir_stock` / `tor_netdir_sbs` symbol) |
| Phone link check with 0.118.0 | PASS (build only) |
| Privacy check on the diff | PASS (`privacy092.py`, base `5b7ad61`, private folders 086 to 095, 101 and 116): 14 published files, 100,608 needles, 0 failures |

Unchanged: certificates, consensus signatures and digests, lifetime and the device floor, the clock rule,
every downloaded and every stored text's microdescriptor digest check (the texts' path), relay selection and
weights, Guards, vanguards, the onion client, request headers, the frozen transport API, the public headers
(one comment line added to `simplego_tor_status.h`).

## Boots (budget 8 warm, 3 cold)

| Ledger | What | Booked |
| --- | --- | --- |
| 143 | install r118a (its boot ran unwatched for about 9 s until the port opened) | warm 1 |
| 144 | its COM-open boot (t118a, watched to READY: 21.8 s, no panic) | warm 2 |
| 145 | t118w: `torphone warm 12288` (warm from the compact file; rest; refresh in the same boot) | warm 3 |
| 146 | t118c: `sdformat`, `torphone warm 12288` (cold) | cold 1 |
| 147 | install r118b | warm 4 |
| 148 | its COM-open boot (t118w2, watched to READY: 21.0 s, no panic) | warm 5 |
| 149 | t118c2: `sdformat`, `torphone warm 12288`, `ethpsram off` (cold, A/B) | cold 2 |
| - | install r113a with `--hold` (no boot) | - |

**5 of 8 warm, 2 of 3 cold.** No panic, no unexpected boot, no boot loop. **COM8:** r113a (main's normal image,
normal heap, no region) written and verified with `--hold`; it waits in the ROM loader and runs r113a at its
next reset or power-on. The card holds the store and compact file saved after t118c2.

Time: 21:00 to 22:45 (about 1 h 45 min) of the 3 hours. PR: [#34](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/34) (draft).

