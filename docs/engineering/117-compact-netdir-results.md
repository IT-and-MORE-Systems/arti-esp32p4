# #117 results: compact rows behind NetDir, the permanent side-by-side test, the board

Assignment: [#117](117-compact-netdir.md). Design: [#116](116-compact-directory-design.md). COM8 only
(COM14 not touched). Desk image r117a (r115b's settings: XIP off, exit path off, the home relay's onion,
Phone-like heap of 12,288 KiB, 7 MiB region, Tor at priority 3, runtime and decoder at 3) with the compact
tor-netdir. Lab: `lab117.patch` against "lab116 state (end of #116)" (`0442433`), lab commit "lab117 state
(end of #117)". Numbers: [`evidence/compact-117.json`](../../experiments/arti-p4-desk/evidence/compact-117.json).
1 MB = 10^6 bytes, 1 KiB = 1,024 bytes, 8 MiB = 8,388,608 B. Times of day are local (UTC+1).

## Result

| | |
| --- | --- |
| Step 1: compact rows | **Built**, inside tor-netdir: a new `compact.rs` (645 lines) and 165 added / 110 removed lines in four existing files of the crate; outside it only the workspace list (2 lines) and the #116 host tool's reference side (p4-tor `Cargo.toml`, `host-compact.rs`). The router list is converted at `PartialNetDir::new` and dropped; each microdescriptor becomes a row in `add_microdesc` and is dropped. Public interface unchanged except `Relay::rs()` / `Relay::md()` (`experimental-api`, not in our build) |
| Step 2: the copy per microdescriptor batch | tor-dirmgr's `Arc::make_mut` now copies **740 B** instead of **798,888 B** (32-bit host); both copies alive cost 182,164 B instead of 764,636 B. How: the consensus rows behind one `Arc`, microdescriptor rows appended in arrival order into shared chunks, only small per-relay indexes copied (section 2) |
| Step 3: side-by-side test | **Permanent and PASS**: stock tor-netdir (vendored unchanged as `tor-netdir-stock`) and the compact one from the same documents; on the private directory **2,209,445 checks, 0 differences** (every accessor of 10,116 relays, 7 roles of weights, 2,000 `pick_relay` and 4 x 500 `pick_n_relays` seeds per role with the RNG state after each draw, 500 HSDir lookups, identity lookups, families, subnets, link specifiers, the partial directory, the shared-copy batches, a refresh); three generated networks with edge cases. Four deliberate faults in the compact code were each caught (section 3) |
| Step 4: board | Warm (READY 23.3 s), cold under load (READY 262.3 s after `torgo`; #115 289.4), refresh under load (a diff applied 29.1 s after `torupdate`; the first try 17 min earlier found no newer consensus at the caches: **INCONCLUSIVE**), at rest: no panic, no unexpected boot. Tor's heap outside the region: cold peak **9,512,326 B** (#115 10,887,052), warm 8,120,295 (9,239,657), refresh 8,402,219 (10,079,714), at rest **4.84 to 6.10 MB** (7.6). With #115's accounting **every case fits the Phone's 18.83 MB; the cold start with its save by 0.63 MB** (it was 0.75 MB short). Section 4 |
| Criteria | (1) 8 MB in one region: **not met** (not in this step's reach; section 5). (2) 100 of 100: **not measured** (one run per case). (3) UI fps: **not measurable on the desk**; the desk load held 20.0 frames/s as in #115. (4) internal RAM 100 KB: **FAIL in the cold run under load** (lowest 91,928 B; #115 82,892 B) |
| Archive 0.117.0 | 63,866,664 B, SHA-256 `e1000a3c67ad73592769b8c68846f1ff082e59420cb8ff7b5f78f923af6a12bf`, pinned; Phone link check **PASS** (build only) |

## 1. The compact rows (step 1)

**What NetDir holds now** (`tor-netdir/src/compact.rs`):

| Part | Per | Size (32-bit) | Notes |
| --- | --- | ---: | --- |
| Consensus row `CRow` | router status, consensus order | 80 B | RSA id, microdescriptor digest, IPv4 and ORPort of the `r` line, `RelayBandwidth` as parsed (value and measured / unmeasured), the known flags, protocol-set index, first index and count of the further addresses |
| Further addresses | `a` line | 20 B | packed IPv4 / IPv6, in order; an IPv6 with flow info or scope id is kept whole in a side list |
| Protocol sets | distinct set | `Protocols` (an `Arc`) | |
| Index by RSA id | relay | 4 B | sorted row numbers; for a duplicate id the **last** row, as stock's `collect::<HashMap>()` |
| Wanted digests | distinct digest | 4 B | sorted row numbers; for a duplicate digest the **last** row, as stock |
| Microdescriptor row `MdRow` | microdescriptor | 76 B | ed25519 id, ntor key, family-list index, two policy indexes; appended in arrival order, chunks of 256 rows |
| Microdescriptor index | relay | 4 B | row of each relay's microdescriptor or none |
| Index by ed25519 id | relay | 4 B per slot, 16,384 slots | open addressing with a random hasher; an insert overwrites the slot of the same id, so the **most recent microdescriptor wins**, as stock's `rsidx_by_ed.insert` |
| Family lists, policies | distinct value | | family ids as the microdescriptor listed them (order and duplicates kept, compared **per id**); policies as interned upstream (`Intern<PortPolicy>`) |
| HSDir ring | HSDir relay | 36 B | stock's ring, now without spare capacity |

The two ed25519 quirks: an id only enters the index when the microdescriptor arrives (last one wins), and
`ids_listed` with only an ed25519 id looks at that index without checking `NoEdConsensus`; both are kept,
both are in the test (relays 12/13 of the edge network share an id). `Relay<'a>` holds two views (a row
and its tables); the accessors hand out references into them, so every signature stays.

**This directory, measured** (host, counting allocator, requested bytes):

| | 32-bit | 64-bit |
| --- | ---: | ---: |
| Stock NetDir (after all microdescriptors) | 5,187,438 B | 6,045,970 B |
| Compact NetDir (the same) | **2,146,350 B** | 2,194,374 B |
| Heap blocks of the NetDir | 19,887 stock, **525** compact | the same |
| Compact by part: consensus rows and tables / microdescriptor side / ring | 998,884 / 912,988 / 225,612 | 998,900 / 925,728 / 250,680 |

- The compact form is **59 % smaller** on the board's pointer size. It is larger than #116's proposed
  1,868,261 B because the indexes are 4 B (no limit at 65,535 relays), the ed25519 index is a hash table
  (64 KiB; it takes arrivals in any order without re-sorting) and the bandwidth (8 B) and flags (4 B) keep
  their parsed types.
- The stock figure is below #116's 5,759,532 B because this harness keeps its own parsed microdescriptors,
  whose interned policies then count on neither side; the two sides are measured the same way.

**Touched upstream files** (lines added / removed, line endings ignored):

| File | + / - | What |
| --- | ---: | --- |
| `crates/tor-netdir/src/compact.rs` (new) | 645 | the rows, tables, indexes, views |
| `crates/tor-netdir/src/lib.rs` | 110 / 106 | NetDir's fields, `PartialNetDir::new` converts, `add_microdesc`, `fill_from_previous_netdir`, the lookups; `Relay`/`UncheckedRelay` hold views; `rs()`/`md()` compiled out; `lab_compact_bytes()` |
| `crates/tor-netdir/src/weight.rs` | 45 / 2 | a `WeightRs` trait so the same weight code reads a parsed router status (while the weight set is computed) or a row |
| `crates/tor-netdir/src/details.rs` | 3 / 2 | `rs_is_dir_cache` takes a row view |
| `crates/tor-netdir/src/hsdir_ring.rs` | 7 / 0 | the ring without spare capacity; its size for the measurement |
| `Cargo.toml` (workspace) | 2 / 0 | the two lab crates below |
| `p4-tor/Cargo.toml`, `p4-tor/src/bin/host-compact.rs` | 3 / 1, 6 / 5 | the #116 host tool takes stock's side from `tor-netdir-stock` |
| `crates/tor-netdir-stock/` (new, lab) | copy | stock tor-netdir 0.49.0 unchanged, renamed, `publish = false` |
| `crates/tor-netdir-sbs/` (new, lab) | 753 | the side-by-side test and the host measure |

Nothing else changed: no parser, no check, no request. The two lab crates are not dependencies of
p4-tor's `board` build: archive 0.117.0 has no `tor_netdir_stock` or `tor_netdir_sbs` symbol, and 178 symbols of `compact`.

## 2. tor-dirmgr's copy on each microdescriptor batch (step 2)

tor-dirmgr adds a batch with `self.netdir.mutate(...)`, that is `Arc::make_mut`: when any other
`Arc<NetDir>` is alive (a circuit manager holding the directory), the **whole NetDir is cloned** first.
Stock's clone copies the per-relay microdescriptor vector and the two `HashMap`s (missing digests, ed25519
ids). The compact NetDir is built so that a clone is shallow:

- the consensus rows, their tables and the RSA and digest indexes: **one `Arc`**, never changed after
  `PartialNetDir::new`, so a clone shares them;
- the microdescriptor rows: appended in arrival order into chunks of 256 behind their own `Arc`s; a clone
  shares every chunk, and the next append copies **only the last, partly filled chunk** (at most 19,456 B);
- copied on the first write after a clone: the per-relay microdescriptor index (40,464 B here), the
  ed25519 index (65,536 B) and, only for a new family list or policy, the small side tables.

Measured (host, the private directory: 95 % of the microdescriptors into the partial directory, the rest in
batches of 500 into the shared directory with a reader holding the old copy):

| | Stock 32-bit | Compact 32-bit | Stock 64-bit | Compact 64-bit |
| --- | ---: | ---: | ---: | ---: |
| Allocated by `Arc::make_mut` (the clone) | 798,888 | **740** | 921,336 | 944 |
| Extra while both copies are alive (batch of 500) | 764,636 | **182,164** | 883,288 | 197,680 |
| Extra while both copies are alive (batch of 14) | 650,656 | 124,764 | 756,896 | 125,032 |

The side-by-side test checks that the reader's copy keeps answering as before after every batch.
Reconfigure (`replace_overridden_parameters`, the other `make_mut`) clones the same way.

## 3. The side-by-side test (step 3)

`crates/tor-netdir-sbs` (lab; host suite entry `lab117/side-by-side.ps1`). Both directories are built from
the same parsed documents in the same order; `compare_netdirs` then checks:

- header values: lifetime, parameters, relay and client protocol statuses, the HSDir time period;
- `all_relays` (ids, usable, guard suitability, directory cache) and `relays` in order, and for each
  relay: both ids, every identity, all addresses in order, ntor key, protocols, the 8 flag predicates,
  exit support on 9 ports for IPv4 and IPv6, effective and declared policies;
- `relay_weight` and `weight_by_rsa_id` for all 7 roles, `total_weight` per role (all and usable Guards);
- `by_id` (both id types), `by_ids`, `ids_listed`, `by_ids_detailed` for 7 targets per relay (right pair,
  crossed pair, each id alone, unknown ids, an unknown ed25519 id with a listed RSA id), and for every
  unusable relay;
- `known_family_members` of every relay; `in_same_family` (with and without declared families) and
  `in_same_subnet` (two configurations) against random partners;
- `circ_target_from_verbatim_linkspecs` for the first 300 relays;
- `pick_relay` (2,000 seeds) and `pick_n_relays` (n = 1 to 4, 500 seeds each) per role with the role's
  predicate, comparing the relays **and the RNG's next output** (the same number of draws);
- `hs_dirs_download` for 500 random blinded ids;
- while building: every `add_microdesc` answer, `n_missing`, the set of `missing_microdescs`,
  `have_enough_paths` after each batch; the shared-copy batches (section 2); then a refresh
  (`fill_from_previous_netdir` from the finished pair) and the whole comparison again.

| Case | Checks | Differences |
| --- | ---: | ---: |
| `private_directory` (the private copy of #116, 10,116 relays, 10,265 microdescriptors, never in the repo) | 2,209,445 | **0** |
| `testnet_default` (Arti's test network, 40 relays) | 50,386 | **0** |
| `testnet_edge_cases`: missing microdescriptors, `NoEdConsensus`, two relays with one ed25519 id, two router statuses with one microdescriptor digest, two with one RSA id, a router status with no microdescriptor wanted, IPv6 and IPv4 `a` lines, unrecognized family ids, BadExit, MiddleOnly, zero and unmeasured bandwidths, a different protocol set (the test asserts these are present) | 48,457 | **0** |
| `testnet_zero_weights` (every bandwidth 0: the uniform fallback) | 50,368 | **0** |

**It fails loudly:** a difference panics with `SIDE-BY-SIDE MISMATCH in CASE: N of M checks differ` and
the names of the first checks (never values); without `SG_DIR_117` the private case fails. Four faults
put into the compact code one at a time were each caught: first-instead-of-last for duplicate ids and
digests (2,436 differences), first ed25519 id wins (24), an RSA lookup that loses rows (all four cases),
further addresses reversed (4). The first of these was not caught by my first edge network (its two
"identical" microdescriptors had different digests); the test now builds the duplicate digest directly and
asserts every edge case exists.

**Arti's own tests against the compact tor-netdir:** tor-netdir 46 pass (with `hs-service`), 44 (with
`geoip`); tor-guardmgr 43 pass (1 ignored), tor-relay-selection 17, tor-hsclient 8. **Not run:**
tor-circmgr's tests do not compile in the lab (test-only imports in `hspath.rs` / `hspool.rs`, files #117
does not touch); tor-dirmgr's test binary fails at the Windows link step (LNK1181) in the lab's host
environment. p4-tor host tests: arena_114, lzma_window_112, pack_109, store_103, xz_099 PASS.

## 4. The board (step 4)

Runs on r117a; the same procedure and load as #115 (cold: `sdformat`, `torphone warm 12288`, the display
load `dispload on 3000 15000`, `torgo`; refresh: `torupdate` under the same load). Each first boot after an
install was watched to READY (`guard117.py`: a panic or unexpected boot holds the board in the ROM loader
at once; it did not trigger).

| Run | What | Result | Time to READY | Tor heap outside the region: peak | C heap peak | Region peak | Outside after READY |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| t117a | the install's COM-open boot: warm start from #115's card store (consensus 9 h old); Arti then fetched and applied a diff on its own, and saved | READY, saved | 39.4 s after boot | 8,178,915 | 96,268 | 4,877,765 | 4,837,853 to 5,009,139 |
| t117c | **cold**: `sdformat`, `torphone warm 12288`, display load, `torgo` | READY, saved 123 s after READY | **262.3 s** after `torgo` (t115c3: 289.4) | **9,512,326** with the save, 8,796,466 to READY (t115c3: 10,887,052) | 96,400 | 4,839,657 (t115c3: 4,877,765) | 5,636,330 to 5,695,525 after the save (t115c3: 10.7 MB, its save had not run) |
| t117w | **warm** (`torphone warm 12288`), then 38 min at rest | READY | **23.3 s** after boot | **8,120,295** (t115w: 9,079,056; #115's table: 9,239,657) | 396 | 4,839,657 (t115w: 4,879,229) | **5,278,583 to 6,095,617** (#115's table: 7,636,326) |
| t117w, `torupdate` at 20:08 under the display load | refresh, first try | **INCONCLUSIVE**: no consensus within 600 s (81 requests, 0 bytes, 0 failures), no save within 400 s; Tor stayed READY | - | - | - | - | - |
| t117f (same boot, no reset), `torupdate` at 20:25 | **refresh** | a **diff** of 26,161 B applied **29.1 s** after `torupdate`, saved 286.5 s later (t115f: 427.2 s, 29,831 B) | - | **8,402,219** (t115f: 9,979,020; #115's table: 10,079,714) | 96,120 | 4,839,661 | 4,884,849 after the save |

- Cold phases after `torgo` (t115c3 in brackets): consensus requested 11.0 s (12.1), certificates
  100.3 s (98.1), microdescriptors 108.6 s (105.3), first circuit 203.7 s (237.4), READY 262.3 s (289.4).
  Consensus 764,373 B in 40.3 s, 18.5 KiB/s (19.2). The desk load held 20.0 frames/s (19.8).
- **Why the first refresh found nothing:** the counters show the request was taken and repeated (12 to 81
  requests) with no body and no failure: the caches answered that they had nothing newer. #115's t115f
  shows the same pattern for 7 minutes before its diff came. A cache fetches the new consensus up to half an
  hour into the hour; at 20:25 the diff came at once. Nothing in this pattern points at the directory's
  representation (the request is built from the stored consensus's digest, not from NetDir), but the first
  try stays INCONCLUSIVE as measured.
- The region still takes the consensus text (3.6 MB) and, while the consensus is parsed, the router list
  (1.2 MB) at every start and refresh; after the conversion the list place is empty (**region in use at
  rest: 0 B**; #115: 1,220,880 B, the router list stayed there).
- **Task-watchdog reports** (the idle task of core 0 starved for 20 s; a report, not a reset): 10 in the
  cold start under the load (t117c), 1 in the refresh under the load (t117f), 0 without the load.
  **#115's t115c3 capture has 6 of the same reports**; the #115 report's "no watchdog event in any run" was
  not right for that run. Each report names the task on core 0 at that moment: `tor-rt` (6 of 10), the
  load's tasks (4).
- **Internal RAM, lowest free** (since boot): 91,928 B in the cold start under the load (t115c3: 82,892),
  191,352 B in the warm boot with its refresh, 205,364 B in t117a.

**Total against the Phone's 18,830,000 B** (as in #115: the region reserved whole, Tor's heap outside it at
its peak, the C heap, every thread stack of the case):

| Case | Region | Heap outside, peak | C heap | Stacks | **Total** | **Spare** | #115 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold start, with its first save (t117c) | 7,340,032 | 9,512,326 | 96,400 | 1,253,376 | **18,202,134** | **+627,866** | 19,576,988 (-746,988) |
| Cold start, to READY (t117c) | 7,340,032 | 8,796,466 | 96,400 | 1,253,376 | **17,486,274** | **+1,343,726** | 19,499,982 (-669,982) |
| Warm start (t117w) | 7,340,032 | 8,120,295 | 396 | 1,253,376 | **16,714,099** | **+2,115,901** | 17,833,433 (+996,567) |
| Refresh, with its save (t117f) | 7,340,032 | 8,402,219 | 96,120 | 1,073,152 | **16,911,523** | **+1,918,477** | 18,589,010 (+240,990) |
| At rest after READY (t117w, highest) | 7,340,032 | 6,095,617 | 396 | 942,080 | **14,378,125** | **+4,451,875** | 15,918,806 (+2,911,194) |

**Every case now fits the Phone's 18.83 MB**, the cold start with its save by 0.63 MB (it was 0.75 MB
short). What Tor actually uses at once (the region's **peak** instead of its reservation): cold 15,701,759 B,
warm 14,213,724 B, refresh 14,411,152 B, at rest **7,038,093 B**.

## 5. Against the four criteria

| Criterion | This step | Status |
| --- | --- | --- |
| (1) All of Tor's PSRAM, stacks included, at most 8 MB in one region, every case | Tor still uses a 7 MiB region plus its normal heap and stacks outside: 14.2 to 15.7 MB at its peaks (cold, warm, refresh), 7.04 MB at rest. Step 1 removes the parsed directory (about 3 MB of heap, 19,000 blocks); what remains at the peaks is the consensus text in the region (3.6 MB), its parse (1.2 MB, transient), the microdescriptor texts while downloaded, Tor's other heap and the stacks | **not met**; needs #116's steps 3 to 7 (one region with Tor's allocator and the stack slots, the diff and the consensus streamed from the card, microdescriptors straight to rows, the bounded window) |
| (2) Cold start and refresh clean 100 of 100 on the Phone | one cold start, one refresh (the first try found no newer consensus at the caches; the retry applied a diff) on the desk | **not measured** (1 run each, desk only) |
| (3) UI 60 fps, never below 50, during Tor's heavy phases | the desk's synthetic load (heavier than the start screen) runs at 20.0 frames/s with Tor at priority 3, as in #115 (19.8); it is not the Phone's UI and cannot show 60 | **not measurable on the desk**; needs the Phone |
| (4) Internal RAM never below 100 KB with Tor running | lowest free 91,928 B in the cold start under the desk load (#115: 82,892 B); 191,352 B and more without the load's cold phase. Step 1 does not touch internal RAM | **FAIL on the desk under load** (the desk's own tasks and load are not the Phone's) |

## Checks

| Check | Result |
| --- | --- |
| Side-by-side, 4 cases | PASS (0 differences in 2,358,656 checks) |
| Mutation check of the test | 4 of 4 faults caught |
| tor-netdir, tor-guardmgr, tor-relay-selection, tor-hsclient tests | PASS |
| tor-circmgr, tor-dirmgr tests | not run (compile / link failures in the lab host, not in tor-netdir) |
| p4-tor host tests | PASS |
| Board: panics, unexpected boots, resets | none |
| Board: task-watchdog reports (no reset) | 10 in the cold start under load, 1 in the refresh under load (t115c3 had 6) |
| Board: the first refresh | INCONCLUSIVE (no newer consensus at the caches within 600 s); the retry applied a diff |
| Archive: no lab export, no lab crate | PASS (the script's `sgtor_lab_*` check; built with feature `board` only) |
| Phone link check with 0.117.0 | PASS (build only) |
| Privacy check on the diff (`privacy092.py`, base `c6e37be`, private folders 082 to 095, 101 and 116) | PASS: 13 published files, 100,667 needles, 0 failures |

Unchanged: certificates, consensus signatures and digests, lifetime and the device floor, every
microdescriptor digest check (still in tor-dirmgr before `add_microdesc`), relay selection and weights,
Guards, vanguards, the onion client, the clock rule, request headers, the frozen transport API, the public
headers.

## Boots (budget 8 warm, 3 cold)

| Ledger | What | Booked |
| --- | --- | --- |
| 139 | install r117a (its boot ran unwatched for about 9 s until the port opened) | warm 1 |
| 140 | its COM-open boot (t117a, watched to READY: 39.4 s, no panic) | warm 2 |
| 141 | t117c: `sdformat`, `torphone warm 12288` (cold) | cold 1 |
| 142 | t117w: `torphone warm 12288` (warm) | warm 3 |
| - | t117f: console reattached to the running boot, no reset | - |
| - | install r113a with `--hold` at the end (no boot) | - |

**3 of 8 warm, 1 of 3 cold.** No panic, no unexpected boot, no boot loop; `guard117.py` never had to
hold the board. **COM8:** r113a (main's normal image, normal heap, no region) written and verified with
`--hold`; it waits in the ROM loader and runs r113a at its next reset or power-on. The card holds the store
saved after t117f.

Time: 18:41 to 20:33 (about 1 h 52 min) of the 3 hours. PR: [#33](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/33) (draft, stacked on #32).
