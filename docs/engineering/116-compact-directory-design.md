# #116 design study: a compact directory for the Phone, with numbers (no board)

Assignment: [#116](116-compact-directory.md). Host only: no board, no flash, COM8 untouched (held in the ROM
loader as before). Nothing in the archive or on main changed. Lab: `lab116.patch` against "lab115 state
(end of #115)" (lab commit "lab116 state (end of #116)"): a host binary `p4-tor/src/bin/host-compact.rs`
(feature `host-compact`, never in the archive), a read-only export of a stored slot
(`dirflash::export_texts`, host feature only) and three Python tools in `lab116/`. Numbers:
[`evidence/compact-116.json`](../../experiments/arti-p4-desk/evidence/compact-116.json).

The directory measured is the newest slot of a private copy of the desk board's store (2026-12-14,
generation 34: 10,116 relays, 10,265 microdescriptors); it stays in the private lab area. 1 MB = 10^6 bytes,
1 KiB = 1,024 bytes, 8 MiB = 8,388,608 B. "Measured" means counted by an allocator or a tool in this study;
"estimate" means computed from measured parts, with the basis given.

## Result

| | |
| --- | --- |
| API map (step 1) | The swap stays **inside tor-netdir**. No public method in our build hands out a raw document: the only two that do (`Relay::rs()`, `Relay::md()`) are behind `experimental-api`, which our build does not enable. Raw documents only go **in** (`PartialNetDir::new(MdConsensus)`, `add_microdesc`). About 100 call sites in tor-circmgr, tor-guardmgr (with vanguards), tor-relay-selection, tor-hsclient, tor-dirmgr, tor-chanmgr, arti-client and p4-tor: **none needs a change** (section 1) |
| Compact layout (step 2) | A 40 B consensus row per relay plus a 104 B microdescriptor row (shared between an old and a new consensus), deduplicated side tables, three 2-byte indexes, one HSDir ring: **1,868,261 B for this directory (185 B per relay)** (section 2) |
| Measured (step 3) | Stock Arti's NetDir for the same directory: **5,759,532 B** on a 32-bit host (the board's layout: 120 B per router status, as measured on the board in #112), 6,680,728 B on 64-bit. The compact form measured by the tool (140 B record, two rings): **2,047,063 B**, the same on every target. The proposed layout: **1,868,261 B, 32 % of stock** (section 3) |
| Differential test (step 4) | **Runs on the host, PASS**: for all 10,116 relays every accessor is equal; for 7 roles × 10,116 relays every weight and every selection predicate is equal; **2,000 of 2,000** seeded `pick_relay` and `pick_n_relays` draws per role and **500 of 500** `hs_dirs_download` lookups give the same relays, computed from the compact rows only (section 4) |
| Streaming (step 5) | A diff is already applied while its base streams past (`lab_apply_diff_stream`, #088): no line index is needed; only its output must go to the card instead of one string. The consensus is checked first (digests and signatures streamed over the card copy), then parsed in batches of entries into rows (section 5) |
| Download window (step 6) | Today's `x-tor-lzma` consensus (the encoding caches send for our header) declares an 8 MiB dictionary and **needs 3,620,121 B, practically the whole 3,624,104 B text**: its farthest match reaches back 3,619,472 B. A 1 MiB window in RAM misses 10,745 matches (447,929 B) that would be read back from the card; 256 KiB misses 30,674. zstd declares 4 MiB. Deflate needs 32 KiB but means a different `Accept-Encoding` header (section 6) |
| Region (step 7) | One region, one TLSF heap for every Tor allocation, no block above 64 KiB except the thread stacks, which get fixed slots in the region through a small `pthread_create` shim with static tasks. Outside: the task control blocks and about 30 KB of static data and small tasks in internal RAM, and lwIP's buffers (not measured here) (section 7) |
| Footprint (step 8), estimate | Cold 7.51 to 7.62 MB with an xz window of 1 MiB (6.60 with deflate; **10.24 MB if xz keeps the whole text in RAM**), warm 6.47, refresh 7.48, rest 5.90 MB, stacks included. **All under 8 MB except a cold start that keeps the xz window whole.** The largest uncertainty is Tor's non-directory heap at the cold peak, taken from the measured state at rest (section 8) |
| Effort (step 9) | About 3,000 to 4,000 lines in 8 steps; the first step alone (compact rows behind NetDir, whole-document parse as today) saves about 3.9 MB at rest. Merge cost: the lab carries 96 upstream files today; this adds about 8 (tor-netdir 6, tor-netdoc 2), of which tor-netdir `lib.rs` is the one that will conflict at upstream merges (section 9) |

## 1. API map (step 1)

Full map: every public method, the data it reads, whether a compact view answers it identically, and every
call site with file and line. It was made from the lab tree (Arti 0.49 crates, lab115). Summary:

**Our build.** tor-netdir is built with `hs-client`/`hs-common` only; `experimental-api`, `geoip`,
`hs-service` are off. The lab fork does not change tor-netdir (empty diff against the upstream base).

**What NetDir holds today** (`tor-netdir/src/lib.rs` 399-457): the whole parsed consensus
(`Arc<MdConsensus>`), `NetParameters`, one `Option<Arc<MicrodescAndHash>>` per router, three HashMaps (missing
microdescriptors by digest, routers by RSA id, by ed25519 id), the HSDir rings, the weights. `Relay<'a>` is a
pair of references `{ rs: &MdRouterStatus, md: &MicrodescAndHash }`.

**Every per-relay fact an accessor reads:** from the router status the RSA id, IPv4 address and ORPort, every
`a` line in order, the flags (one `u16` set), the bandwidth (`Measured(u32)` or `Unmeasured(u32)`), the
protocols, the microdescriptor digest; from the microdescriptor the ed25519 id, the ntor key, the family ids
(`HappyFamilyIds`; the old `family` line is gone in 0.49), the IPv4 and IPv6 exit policies (already interned
upstream). **Never read by any accessor:** nickname, DirPort, publication time, version, the TAP onion key.

| API | Data | Compact view identical? |
| --- | --- | --- |
| `lifetime`, `params`, `replace_overridden_parameters`, `relay_protocol_status`, `client_protocol_status` | header values (lifetime, raw params, protocol statuses) | yes (kept in the header) |
| `relays`, `all_relays` | rows in consensus order, md present, NoEdConsensus | yes, **order must stay the consensus order** (the RNG draws run over it) |
| `by_id`, `by_ids`, `by_ids_detailed`, `ids_listed`, `weight_by_rsa_id` | RSA and ed25519 indexes | yes with care: the ed25519 index is filled when the microdescriptor arrives, the last one wins; `ids_listed` with only an ed25519 id ignores NoEdConsensus. Both copied |
| `pick_relay`, `pick_n_relays`, `relay_weight`, `total_weight`, `frac_*`, `have_enough_paths` | flags Guard/Exit/V2Dir/Fast/Stable, the full bandwidth, the weight set | yes (same `u64` weights, same order: section 4) |
| `known_family_members`, `in_same_family` | family ids, compared **per id** (including unrecognized ids) | yes, with a per-id table (not just deduplicated sets) |
| `hs_time_period`, `hs_dirs_download` | the current ring: 32-byte ring position and row index per HSDir relay; ring parameters | yes (section 4) |
| `circ_target_from_verbatim_linkspecs` | ids, protocols, required protocols | yes |
| `Relay::id`, `rsa_id`, `addrs`, `ntor_onion_key`, `protovers`, `low_level_details()` (all flag predicates, policies) | typed values | yes: the rows store the typed values (`Ed25519Identity`, `RsaIdentity`, `curve25519::PublicKey` are plain byte arrays), side tables hold `Protocols` and `Intern<PortPolicy>`, so references can be handed out |
| `MdReceiver::missing_microdescs`, `add_microdesc`, `n_missing`; `PartialNetDir::new`, `fill_from_previous_netdir`, `unwrap_if_sufficient` | raw documents as **input** | yes: consumed and dropped |
| `Relay::rs()`, `Relay::md()` (`experimental-api`) | references to raw documents | **no** (would need materialised documents); **not compiled in our build**, used only by this study's host tool as its reference |

**Call sites that reach through to raw document types:** none outside tor-netdir. Inside tor-netdir:
`ConsensusRelays::c_relays()` (`lib.rs` 140-156; used by `weight.rs` 266/356 and internals), `md_by_rsidx`
(`hsdir_ring.rs` 178), the `rs`/`md` fields read in `details.rs` (20 methods), `WeightKind::for_rs`
(`weight.rs` 187-245), and `unwrap_if_sufficient`, which reads the raw consensus a second time
(`HsDirParams::compute`, `lib.rs` 994-1004) although `new` already computed the same parameters.

**Found on the way (stock behaviour that costs memory):** tor-dirmgr updates the directory with
`Arc::make_mut` (`shared_ref.rs` 90), which **copies the whole NetDir** whenever another `Arc<NetDir>` is alive,
on every batch of added microdescriptors (`tor-dirmgr/src/lib.rs` 1242-1248) and on reconfigure (888); and
`DirMgr::params()` hands out the whole `Arc<NetDir>` as `AsRef<NetParameters>`, so parameter holders can keep an
old directory alive. Whether this happened in the board's measured peaks is not known. A compact design keeps
the unchanging part behind an `Arc` so a copy is cheap.

## 2. Compact layout (step 2)

**Consensus row** (one per router status, in consensus order; consensus-specific):

| Field | Encoding | Bytes |
| --- | --- | ---: |
| RSA id | `RsaIdentity` | 20 |
| IPv4 address, ORPort | 4 + 2 | 6 |
| Flags | the consensus's `u16` flag set | 2 |
| Bandwidth | `u32` (full value; measured or not in `state`) | 4 |
| Protocols | index into the protocol table | 2 |
| Further addresses | first index into the address table (every further `a` line, in order) | 2 |
| State | microdescriptor present, ed25519 usable, measured, number of further addresses | 2 |
| Microdescriptor | index of its microdescriptor row (none: missing) | 2 |
| **Row** | | **40** |

**Microdescriptor row** (one per microdescriptor; shared by an old and a new consensus during a refresh):
digest 32, ed25519 id 32, ntor key 32, family set 2, IPv4 policy 2, IPv6 policy 2, reference count 2:
**104 B**.

**Side tables** (deduplicated; this directory): protocols 4 distinct sets; exit policies 184 distinct; family
ids 337 distinct in 335 distinct sets (4,933 microdescriptors list any); further addresses 5,433 entries of
18 B. **Indexes:** routers by RSA id need none if the rows are sorted (tor-netdoc does not promise the order,
so the builder checks it and keeps a sorted index of 2 B per row if not); microdescriptor rows by ed25519 id
and by digest, 2 B each. **HSDir ring** (only the current ring: our build has no `hs-service`): 6,449 HSDir
relays × (32-byte position + 2-byte row index). Indexes are `u16`: up to 65,535 relays (6.5 times today's).

| Part (this directory) | Bytes |
| --- | ---: |
| Consensus rows, 10,116 × 40 | 404,640 |
| Microdescriptor rows, 10,116 × 104 | 1,052,064 |
| Indexes (ed25519, digest) | 40,464 |
| Further addresses | 97,794 |
| Protocols, policies, families (as canonical text; binary forms are of the same order) | 54,033 |
| HSDir ring, 6,449 × 34 | 219,266 |
| **Total** | **1,868,261 (185 B per relay)** |
| Option: ring of row indexes only (positions recomputed, one SHA3 per binary-search step: about 13 per replica) | 1,661,893 |

Header values (lifetime, raw parameters, protocol statuses, shared random values, the weight set:
8 × 4 `u32` and a shift): a few KB, not counted. The rows hold no pointers: the bytes are the same on the
board as on the host. All tables can be kept in chunks of 64 KiB (row `i` in chunk `i / rows per chunk`), so no
block above 64 KiB is needed (section 7).

## 3. Measured: compact form against stock NetDir (step 3)

Tool: `host-compact` builds stock Arti's NetDir from the stored texts (the consensus parsed with Arti's own
parser and the router-list hint of #106, every microdescriptor added through `add_microdesc`,
`unwrap_if_sufficient` with the HSDir rings), then the compact form from the same directory. Heap counted by
the lab's counting allocator (requested bytes; no per-block overhead). The 32-bit host build
(`i686-pc-windows-msvc`) has the board's pointer size: its router list is 1,213,920 B = **120 B per router
status, the size the board measured in #112** (1,201,200 B for 10,010 relays).

| Stock NetDir, part | 32-bit host | 64-bit host |
| --- | ---: | ---: |
| Parsed consensus (router list 1,213,920 B and the rest) | 1,394,644 | 1,720,964 |
| `PartialNetDir`: the three HashMaps, the microdescriptor vector, weights | 1,662,936 | 1,965,680 |
| 10,116 microdescriptors (238 B each) | 2,407,040 | 2,666,404 |
| HSDir rings | 294,912 | 327,680 |
| **NetDir** | **5,759,532 (569 B per relay)** | **6,680,728** |
| Peak while building it (the texts not counted) | 5,991,696 | 6,938,688 |
| Heap blocks, with a copy of the parsed consensus the tool keeps for itself | 26,444 | not counted |

| Compact form | Bytes |
| --- | ---: |
| Measured by the tool: 140 B record (the study's first layout), both rings, side tables as text | **2,047,063 exact** (heap 1,679,041 B in 537 blocks: the rings are counted, not built) |
| Proposed layout (section 2) | **1,868,261** |
| Against stock (32-bit) | **3,891,271 B less (68 %)** |

- The 32-bit figures were equal in all three runs; the 64-bit NetDir differed by 180 B between two runs
  (6,680,548 and 6,680,728 B).
- The stock figure is the directory alone, without the texts: the stored consensus text (3,630,677 B) and the
  microdescriptor texts (4,850,916 B) come on top while they are held.
- **Not measured:** the board allocator's overhead per block. Stock NetDir is tens of thousands of blocks (26,444
  with the tool's own copy of the parsed consensus, not counted apart), the compact form a handful, so the board's real saving is larger than the table says.
  The 32-bit host aligns 64-bit fields to 4 bytes, riscv32 to 8: the router status is 120 B on both, other
  structures can differ by a few bytes.

## 4. Differential test (step 4)

**Goal:** prove that a compact NetDir returns exactly what stock Arti returns, and that every random choice
made through it picks the same relays with the same RNG.

**First version, built and run** (`host-compact`, the same run on the 64-bit and the 32-bit host). The compact
side reads only its own rows and side tables (the policies and protocols are parsed back from the table's
encoding, so the encoding is tested to be lossless). The stock side is Arti's own NetDir.

| Check | Result |
| --- | --- |
| v1: every accessor for every usable relay: RSA id, ed25519 id, lookup by RSA id, by ed25519 id, by digest, `by_id`, `identity()` for both id types, ntor key, all addresses in order, flags, protocols, both declared policies, family ids, bandwidth with measured/unmeasured, ed25519 usable | **10,116 relays, 0 differences** |
| v2a: candidate order (`relays()` against the rows in order) | equal |
| v2b: `relay_weight` for 7 roles (Guard, Middle, Exit, BeginDir, HsIntro, HsRend, Unweighted), from a re-implementation of Arti's weight set over the rows | **70,812 of 70,812 equal** |
| v2c: the role predicates tor-relay-selection applies (`is_suitable_as_guard`, `policies_allow_some_port`, `is_dir_cache`, `is_hs_intro_point`, `is_hs_rend_point`) | **0 differences** |
| v2d: `pick_relay` with the same seeded RNG (ChaCha12, seeds 0 to 1,999), per role | **2,000 of 2,000** equal, every role |
| v2e: `pick_n_relays(3)` (weighted sampling without replacement, then Arti's shuffle), per role | **2,000 of 2,000** equal, every role |
| v2f: `hs_dirs_download` for 500 random blinded ids: ring built from the rows (ed25519 id, HSDir flag, the shared random value from the consensus header, the time period), replicas, spread, shuffle | **500 of 500** equal with the previous shared random value (the one Arti uses for this period; the current one gives 0 of 500, as it should) |

The first `pick_n_relays` run matched only 302 to 351 of 2,000: the harness had left out the shuffle Arti does
after sampling. That was a fault of the test, not of the data: with it, 2,000 of 2,000.

**Plan for the real implementation (v3):**

1. **Two NetDirs side by side.** A host test crate depends on the stock tor-netdir (vendored under another
   name) and on the compact one, builds both from the same documents and compares every public method.
   v1 and v2 above become that test; it also covers `known_family_members`, `in_same_family`, `in_same_subnet`,
   `circ_target_from_verbatim_linkspecs`, `ids_listed`, `total_weight`, `frac_*`, `have_enough_paths`,
   `missing_microdescs`, `n_missing`.
2. **Corpora:** the private store copies (several days, cold and refreshed), Arti's own test networks
   (`testnet`), the lab's `arti-corpora`, and generated edge cases: missing microdescriptors,
   NoEdConsensus, unmeasured-only and zero bandwidths (the uniform fallback), duplicate ed25519 ids, relays
   with several `a` lines, unrecognized family ids, relays with no family, BadExit.
3. **Selection:** for every role, 10,000 seeds of `pick_relay`, `pick_n_relays` (n = 1 to 4), the guard
   sample (tor-guardmgr's sampling against a stock and a compact NetDir with the same RNG), vanguards
   (`select_vanguard`), exit and onion paths built by tor-circmgr with a seeded RNG, `hs_dirs_download` for
   both the current and the next period. Equal means the same relays in the same order.
4. **Refresh:** apply a sequence of real consensuses (old, diff-built new) and compare after each step,
   including `fill_from_previous_netdir` (microdescriptors carried over, ring positions reused).
5. **Arti's own tests:** tor-netdir's unit tests, and the tests of tor-guardmgr, tor-circmgr,
   tor-relay-selection and tor-hsclient, run unchanged against the compact tor-netdir.
6. **Each upstream release:** the same test against that release's stock tor-netdir (section 9).

## 5. Streaming: diffs, consensus and microdescriptors (step 5)

**What is in RAM today:** the consensus text (3.63 to 3.67 MB, one block in the region's text place) while it
is downloaded, read from the store or built by a diff; its parse (router list 1.2 MB); the NetDir.

**Diff from card to card.** The lab already applies a diff while its base streams past
(`tor-consdiff` `lab_apply_diff_stream`, #088): the diff's commands come in reverse order, are reversed, and are
applied front to back while the base is read line by line; the base's SHA3-256 is computed as it passes and
compared with the diff's header; every line number is checked against the input as it is read. **No line
index of the base is needed.** What is missing: the result is written into one string. Change: write it to a
`Write` sink (a file on the card) and compute its SHA3-256 as it is written; the check against the digest in
the diff header stays, at the end, before anything uses the result. RAM: the diff (69,981 B as text for a
5-hour diff in #087; 18,358 B compressed), its command list, one line, two 64 KiB card buffers. The base comes
from the store (deflated; 32 KiB window).

**Consensus: check first, then convert.** Order, so that nothing is converted before every check:

1. The body is decoded to a file on the card (section 6 for the window). While it is written, the
   SHA3-256 of the whole text (the key for later diffs) and the signature hashes are computed: parse2 already
   accumulates them per signature as it parses (`SignaturesData::hashes`, "whole keyword line" hashes over
   the signed part through each `directory-signature` line). The same accumulator is fed line by line.
2. The tail (footer and signatures, 4,921 B here after 205 B of footer) and the preamble (4,152 B) are parsed
   with parse2's own section parsers; the signatures are verified with the cached authority certificates by
   the unchanged verify path; the lifetime, the device's floor and clock rule are checked as today.
3. Only then are the router entries parsed, in batches of 256 entries (357 B average, 405 B at most: about
   92 KB of text a batch) with parse2's own router status parser, and appended as consensus rows. A parse error
   discards the rows: the document is refused as stock Arti refuses it.
4. The new table replaces the old one (an `Arc` swap); the old one is freed when its last reader is gone.

Document-level rules that parse2 checks over the whole text (keyword order and multiplicity per section, the
order of the entries if any) are applied by the streaming driver across batches. The differential test runs
both parsers over the corpora and requires the same result or the same refusal.

**Microdescriptors.** Each downloaded or stored microdescriptor is parsed as today, its SHA-256 compared with
the digest the consensus lists (unchanged), its fields put into a microdescriptor row, and its text written to
the card (the store does that today, after the first save). The parsed `Microdesc` is dropped at once.

**What the crates need:**

| Crate | Change |
| --- | --- |
| tor-netdoc | public section parsers for preamble, one router status and footer/signatures (they exist as derived parsers; they need an entry point on a section of text); a streaming signature-hash accumulator (feed lines, get `HashesAccu`) and a constructor of the unverified header from preamble, footer, signatures and hashes without the router list; the whole-document checks exposed or reproduced. About 300 to 500 lines, one new module and `parse2/signatures.rs` |
| tor-consdiff | `lab_apply_diff_stream` writes to a `Write` and digests the result as it writes. About 80 to 150 lines |
| tor-dirclient | the decoded body to a sink (the card) instead of a vector; the xz window bounded (section 6) |
| tor-dirmgr | consensus and diff states that take a card file instead of a string; microdescriptors registered into rows without keeping `MicrodescAndHash`; the store reads and writes files. Already a heavily carried crate |
| tor-netdir | `PartialNetDir` built from a checked header plus a stream of rows (section 9) |

## 6. Download window (step 6)

Fetched once each from one directory authority's DirPort (2026-12-15, about 18:15 local) with the request
bytes Arti sends (`GET /tor/status-vote/current/consensus-microdesc HTTP/1.0`, `accept-encoding: deflate,
identity, x-tor-lzma, x-zstd`, nothing else), and for comparison with `x-zstd` only and with `deflate` only.
Directory caches compress with the same Tor code. Our device asks its Guards over a circuit, not an authority's
DirPort; the encoding chosen for the same header is the same (`x-tor-lzma`, also in #087). Diff requests from
the stored copy's digest were answered with the full consensus (the copy was too old for that authority), so
the diff window rests on #087's numbers. Texts only in the private area.

| Encoding | Bytes | Window the format declares | Window the stream needs (measured) |
| --- | ---: | ---: | ---: |
| `x-tor-lzma` (answer to Arti's header) | 763,550 | 8,388,608 (preset dictionary) | **3,620,121** (liblzma refuses with 3,619,098); the decoded text is 3,624,104 B |
| `x-zstd` (asked alone) | 794,006 | 4,194,304 (frame window) | not measured (a conforming stream decoder must provide the declared window; #087: 4.68 MB for the stream decoder, 96 KB one-shot into the output buffer) |
| `deflate` (asked alone) | 872,514 | 32,768 | 32,768 (the format's maximum) |

How far back the `x-tor-lzma` stream reaches (`lab116/lzdist116.py`, a decoder after the LZMA specification
whose output equals liblzma's): 70,245 matches, 2,855,116 B of the text copied from earlier.

| Window kept in RAM | Matches beyond it | Bytes they copy |
| ---: | ---: | ---: |
| 32 KiB | 50,926 | 2,238,177 |
| 64 KiB | 45,620 | 1,930,076 |
| 256 KiB | 30,674 | 1,234,006 |
| 512 KiB | 20,911 | 846,104 |
| 1 MiB | 10,745 | 447,929 |
| 2 MiB | 2,490 | 108,181 |
| farthest | 3,619,472 B back | |

**Options and memory:**

| Option | RAM for the window | Cost |
| --- | ---: | --- |
| A. `x-tor-lzma`, window = the whole text in RAM (today's paged lzma-rs window) | 3.62 to 3.67 MB | none new; keeps the cold start above 8 MB (section 8) |
| B. `x-tor-lzma`, window of 1 MiB in RAM, farther matches read back from the text already written to the card | 1,048,576 | 10,745 random card reads of 42 B on average per consensus; their time on the board's card is **not measured** |
| B'. the same with 256 KiB | 262,144 | 30,674 card reads |
| C. `deflate` only | 32,768 | about 3.6 MB less than A; the download is 108,964 B (14 %) larger than xz; **the request header changes** |

A diff decoded with `x-tor-lzma` needs at most its own decoded size as window (69,981 B in #087): no issue.
Microdescriptors come as `x-zstd` and are decoded one-shot into their body buffer (96 KB of C heap): no issue.

**What changing the header means (not changed):** every directory cache the device asks (its Guards, and the
fallback directories at a cold start) sees `Accept-Encoding: deflate, identity` instead of stock Arti's
`deflate, identity, x-tor-lzma, x-zstd`. That separates the device from stock Arti clients for those caches,
and a Guard sees it on every directory request. C Tor builds without zstd or lzma also omit those methods, but
how many clients send exactly this header is not known. Option B keeps the header byte-identical and costs card
reads instead. The project rule since #088 is a byte-identical header: B fits it, C would need Sascha's
decision.

## 7. One region for all of Tor's PSRAM (step 7)

**Today:** a 7 MiB region with three fixed places (#114) for blocks of 1 MiB and more; everything else in the
normal PSRAM heap; thread stacks from `heap_caps_malloc(SPIRAM)` through ESP-IDF's pthread layer
(`sg_tor_threads.c`, `stack_alloc_caps`).

**Proposal:**

1. **One heap over the region.** The device reserves the region at boot as now
   (`simplego_tor_set_arena`). The component makes it a TLSF heap (ESP-IDF's `multi_heap` is TLSF:
   `multi_heap_register`) and the archive's global allocator sends **every** Rust allocation there, and the
   archive's C allocations (`tor_c_malloc`, 96,528 B at most in #115) too. No fallback to the normal heap; a
   refused allocation ends the start with BLOCKED reason 6 (memory), as since #112.
2. **No large blocks.** The tables in 64 KiB chunks, the decoder window in 64 KiB pages (as #112 did for
   lzma-rs), card buffers of 64 KiB: then no request above 64 KiB except the stacks, and a TLSF heap of this
   size does not fragment in a way that matters. The fixed places of #114 are no longer needed.
3. **Thread stacks in fixed slots.** Rust's `std::thread` calls `pthread_create`; ESP-IDF's pthread allocates
   the stack with `heap_caps_malloc` and cannot take a given stack. The archive's symbols `pthread_create`,
   `pthread_join`, `pthread_detach`, `pthread_exit`, `pthread_self` are redirected to a component shim
   (`objcopy --redefine-sym`, as already done for `write` since #112). The shim creates the thread with
   `xTaskCreateStaticPinnedToCore`: the stack from a fixed slot at the start of the region (each thread's size
   is known: `sgtor_thread_next`), the task control block (`StaticTask_t`) in internal RAM. Slots: the stack
   sizes of today, **1,253,376 B in all** (#115; the reduction of #115 failed and needs a depth measure first).
   Thread-local storage stays as it is (FreeRTOS's per-task pointers). Risk: the shim must reproduce
   join and detach exactly; it is small but sits under every Tor thread.
4. **After a stop:** every thread joined (its static task deleted), every allocation freed: the heap reports
   the region as free less its own header, the component checks it and hands the region back **as one block**
   (`simplego_tor_arena_stats`). Nothing of Tor points into it; the next start makes a new heap.

**What stays outside the region:**

| What | Where | Size |
| --- | --- | --- |
| Tor's `.data` and `.bss` | internal RAM | about 20 KB (#109) |
| One `StaticTask_t` per Tor thread (about 14 threads, #115's list) | internal RAM | a few hundred bytes each; not measured here |
| The component's own tasks: flash owner `sgtorflash` (4 KiB stack), status `torstat` (6 KiB) | internal RAM | about 10 KiB plus their control blocks |
| lwIP: PCBs, pbufs, the TCP windows of Tor's sockets | lwIP's memory per the image's lwIP configuration | **not measured in this study**; it is the device's, not Tor's heap, and is not counted in any of #102 to #115's Tor figures either |

## 8. Footprint per case (step 8), estimate

**Basis.** Tor's heap at rest besides the directory, `B`, from the board's measured state at rest (t114w):
normal heap 7,636,326 B + the router list in the region (1,213,920 B, the size measured here; the board
measured 1,201,200 to 1,216,920 B) − stock NetDir (5,759,532 B, section 3) = **3,090,714 B** (connections,
circuits, Guards, runtime, TLS, the store's index). `T` = the compact table, 1,868,261 B (section 2).
Stacks and C heap as measured in #115 (stacks per case: all threads 1,253,376; refresh 1,073,152; at rest
942,080). Card and parse buffers `IO` = 262,144 B (decoder input queue up to 44.1 KiB measured in #115, two
64 KiB card buffers, a parse batch of about 92 KB of text; **estimate**). Microdescriptor bodies: #099 measured
20 requests of 500 with 4.70 MB decoded in all, 235,000 B a request, 4 at a time.

| Case | B | Table | Phase-specific | IO | C heap | Stacks | **Total** |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| Cold, consensus, A: xz window = whole text | 3,090,714 | 1,868,261 | 3,670,016 (#114's measured block) | 262,144 | 96,528 | 1,253,376 | **10,241,039** |
| Cold, consensus, B: xz window 1 MiB + card | 3,090,714 | 1,868,261 | 1,048,576 | 262,144 | 96,528 | 1,253,376 | **7,619,599** |
| Cold, consensus, B': xz window 256 KiB + card | 3,090,714 | 1,868,261 | 262,144 | 262,144 | 96,528 | 1,253,376 | **6,833,167** |
| Cold, consensus, C: deflate | 3,090,714 | 1,868,261 | 32,768 | 262,144 | 96,528 | 1,253,376 | **6,603,791** |
| Cold, microdescriptors (4 requests of 235,000 B at once) | 3,090,714 | 1,868,261 | 940,000 | 262,144 | 96,528 | 1,253,376 | **7,511,023** |
| Warm (stored consensus and microdescriptors streamed from the card, 32 KiB inflate window) | 3,090,714 | 1,868,261 | 0 | 262,144 | 368 | 1,253,376 | **6,474,863** |
| Refresh (diff card to card, new consensus rows and ring beside the old, new microdescriptors) | 3,090,714 | 1,868,261 | 752,900 (second set of consensus rows 404,640, addresses 97,794, ring 219,266; about 300 new microdescriptor rows, 31,200, an estimate) + 100,000 (diff) + 235,000 (one microdescriptor request) | 262,144 | 96,528 | 1,073,152 | **7,478,699** |
| At rest | 3,090,714 | 1,868,261 | 0 | 0 | 368 | 942,080 | **5,901,423** |

Today, for comparison (#115, region reserved in full): cold 19,576,988, warm 17,833,433, refresh 18,589,010,
at rest 15,918,806 B.

- **Every case fits under 8 MB except cold option A.** Option A' (decode the whole text into RAM, write it to
  the card, free it, then parse) peaks at about 8.37 MB (B + text + IO + C heap + stacks): above 8 MB, 16 KB
  under 8 MiB; not a safe option.
- **Margins to 8,000,000 B:** cold 0.38 MB (B), 0.49 MB (microdescriptor phase); refresh 0.52 MB; warm 1.53 MB;
  rest 2.10 MB. With the lean ring (section 2) each gains 0.21 MB.
- **Largest uncertainty: B at the cold peak.** B is measured at rest; during a cold start more circuits are
  being built and more connections are open. It is not measured apart from the directory. Measuring it is
  the first board step (section 9): the existing heap counters during a cold start minus the directory's
  own allocations.
- **Not counted:** the board allocator's per-block overhead (fewer blocks than today, so smaller than today's);
  lwIP (outside, section 7); a NetDir copy by `Arc::make_mut` (section 1; with an `Arc`-shared table the copy
  is a few hundred bytes).

## 9. Effort and merge cost (step 9)

Steps in order, each usable on its own; sizes are estimates of changed or new lines.

| # | Step | Size | What it gives |
| --- | --- | --- | --- |
| 1 | Compact rows behind NetDir/Relay (tor-netdir), built from the parsed consensus as today; the v3 differential test | 1,000 to 1,300 + 300 test | at rest about 3.9 MB less (5.76 to 1.87 MB); no change outside tor-netdir |
| 2 | Measure on the board: B at the cold peak, the card's random-read time (for option B) | lab only | the two open numbers of section 8 |
| 3 | One region: TLSF over the region for every Tor allocation, tables and windows in 64 KiB chunks, the pthread shim with stack slots | 300 to 400 C, 100 Rust | the 8 MB region with stacks; no more normal-heap use |
| 4 | Diff card to card (tor-consdiff sink and digest; tor-dirmgr glue) | 150 to 250 | refresh without a text in RAM |
| 5 | Consensus checked, then parsed in batches from the card (tor-netdoc streaming driver and hash accumulator; tor-dirmgr; tor-netdir builder from rows) | 600 to 900 | no consensus text in RAM, warm and cold |
| 6 | Microdescriptors straight to rows and the card | 200 to 300 | no parsed microdescriptor kept |
| 7 | Download window: xz with a 1 MiB window backed by the card (vendored lzma-rs) | 200 to 300 | cold start under 8 MB with a byte-identical header |
| 8 | Board runs: cold, warm, refresh, rest, under the Phone's load; Phone package | lab | the proof on the device |

In all about 3,000 to 4,000 lines. Steps 4 to 7 only matter together: until all of them are in, a text still
lands in RAM somewhere.

**Merge cost.** The lab carries changes in **96 upstream files** today (13,495 lines added, 3,713 removed
against the upstream base), most of them in tor-guardmgr, tor-dirmgr (13 each), tor-proto (10), tor-persist (9),
tor-circmgr (8). This design adds about 8 files: tor-netdir `lib.rs`, `details.rs`, `weight.rs`,
`hsdir_ring.rs`, `hsdir_params.rs`, a new `compact.rs` (the crate is unchanged today), and in tor-netdoc a new
streaming module and `parse2/signatures.rs`. tor-consdiff, tor-dirclient, tor-dirmgr and the vendored lzma-rs
are already carried. The file that will conflict is **tor-netdir `lib.rs`** (about 2,800 lines: the crate's largest file, and the
one every upstream change to NetDir touches). To keep that manageable: the rows sit behind the
crate's existing private helpers (`relay_from_rs_and_rsidx`, `relay_by_rs_idx`, the weight lookup), so the
public methods keep their upstream bodies where possible, and the v3 differential test runs against each new
upstream tor-netdir before a merge is accepted.

## Uncertainties, named

- B at the cold peak (section 8) and the card's random-read time (option B) are not measured.
- The board's allocator overhead per block is not counted on either side.
- The x-zstd stream's actual match distances are not measured (only its declared window); caches answer our
  header with `x-tor-lzma`, so it matters only if that changes.
- One directory (2026-12-14) was measured; sizes scale with the number of relays (10,116 here; the board saw
  10,010 to 10,114 in #112).
- The window numbers are one consensus of 2026-12-15 from one authority.
- No board run: nothing here is proven on the device.

## Checks

| Check | Result |
| --- | --- |
| Differential test v1 and v2 (64-bit and 32-bit host) | PASS (section 4) |
| `lzdist116.py` output equal to liblzma | yes (3,624,104 B) |
| Deflate and xz bodies decode to the same text | yes |
| Archive, main, board | untouched |
| Privacy check on the diff (`privacy092.py`, base `c6e37be`, private folders 086 to 095, 101 and 116) | PASS: 5 published files, 100,608 needles (with every relay id and address of the private copy), 0 failures |

Time: 18:07 to 18:33 (about 26 minutes) of the 3 hours. PR: [#32](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/32) (draft).
