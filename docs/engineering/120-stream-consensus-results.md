# #120 results: the save in the region's text place, the stored consensus streamed at a warm start, cold start A/B

Assignment: [#120](120-stream-consensus.md) with its addendum (the save fix first). COM8 only (COM14 not
touched). Desk images (all with r119b's settings: XIP off, exit path off, the home relay's onion, Phone-like heap
of 12,288 KiB with the largest free block outside the region about 1.0 MB, 7 MiB region, Tor at priority 3):
r117a (staged in #117, main `5b7ad61`'s code), r120a (lab `a632892`: the save fix), r120b (lab `6f78cc6`: the
save fix and the streamed warm start). Lab: [`lab120.patch`](../../experiments/arti-p4-desk/lab/lab120.patch)
against "lab119 state (r119d)" (`cc6a7db`). 1 MB = 10^6 bytes. Times of day are local (UTC+1).

## Result

| | |
| --- | --- |
| Step 0: merge | PR #34 heads checked (head `3ed793b4`, base `5b7ad615`, both as named), marked ready, merged with a merge commit: **`49b6e35fc026bf01a09f7b976f0b1929e4e0b327`**, parents `5b7ad615` (main) and `3ed793b4` (feat/compact-store). Branch kept |
| Addendum 1: save in the text place | **Built.** The save thread takes the whole idle text place of the region for the save (snapshot, slot write, index, compact file export) and cuts its blocks of 4 KiB or more from it; the place goes back as one block at the end. The save rule with a region is now only "the text place is idle" (checked every 0.5 s while a start or refresh holds it); the free-memory rule stays for a device without a region (section 1) |
| Addendum 2: proof on COM8 | **Save after a cold start: PASS** (t120d, r120b, Phone-like heap, largest block outside 983,040 B): peak **1,393,568 B inside** the text place, **+388,684 B outside** (all threads; r117a's same save: +1,089,709 B); **warm start from that save: PASS** (READY 31.8 s, 9,602 compact rows). **FAIL found after a refresh** (t120e/f, r120b): a policy check left 93,256 B in the place, which then stayed held for at least 28 minutes (to the end of the capture), and the save of the refreshed directory waited all that time. Cause found and fixed in r120c / archive 0.120.1 (section 4.1) |
| Step 1: streamed warm start | **Built, on the board.** The stored consensus is read twice from the card as a stream (never whole in RAM): first its digests (SHA3-256 of the whole and of the signed part, SHA-1 and SHA-256 of the signed part) and its layout; header and footer are parsed by stock Arti's parser with the stream's signature hashes, and its signatures, certificates and lifetime are then checked by stock code unchanged; the second read cuts the router entries into batches of about 64 KiB, each parsed by the same stock parser and turned into compact rows at once. Largest text in RAM at once: **75 KB** (was 3.63 MB) (section 2) |
| Step 2: diff to the card | **Not done** (time; section 5) |
| Step 3: side-by-side, mutation | **PASS.** Side-by-side 4 cases, 0 differences; the streamed case adds **1,772,469** checks (hashes, signatures, digests, header, footer, every directory answer, seeded picks, HSDir, a refresh from it). Mutation: **280 of 280** single-byte changes get stock's verdict; all **220** in the signed part are refused by the parse or the signatures; all 280 by the store's digest; a text that changes between the two reads is refused (section 3) |
| Step 4: region | Warm start: **nothing** (was the text 3.63 MB and the router list 1.21 MB). Refresh: unchanged (the diff result 3.63 MB, the router list 1.21 MB: step 2 not done). Cold start: unchanged (4.85 MB). A save: the whole text place while it runs (used: up to 1.39 MB, span 2.47 MB). The measurements allow **6,553,600 B (6.25 MiB)** with today's layout (text place for the 3.67 MB text, two list places); kept at 7 MiB as asked (section 5) |
| Step 5: board against 8 MB | Tor's actual use (region in use + heap outside at its peak + C heap + stacks): **warm start 6,823,404 B, at rest 5,840,340 B: under 8 MB.** Refresh under load 14,050,276 B and cold start 14,519,706 B: **not met** (the refresh and the cold download still hold the whole text and its parse: step 2 and the next assignment) (section 5) |
| Step 6: cold A/B | A1 254.7 s, B1 **FAIL** (a panic in the desk lab's idle-gap watcher at Tor's start, cause INCONCLUSIVE), A2 308.4 s, B2 263.5 s after `torgo`. The same image varied by 54 s within 22 minutes; B2 lies between the two A runs. The #118/#119 slowdown is **not reproduced**; the series points to no change (section 6) |
| Archive 0.120.0 | 64,338,448 B, SHA-256 `4b060844a7e0c8ad091b2a7fa7f73bfea311ce66f6ddbfbeb2bf594081bf8b08`, Phone link check **PASS**; contains the save fix and the streamed warm start, **and the defect of section 4.1: do not ship** |
| Archive 0.120.1 | 64,340,976 B, SHA-256 `f56158b01abcd42071cab633c7f1eeaa5acb36e9bbe58942a25cbb0edc05959f`, pinned; no lab symbol; Phone link check **PASS** (build only); the save fix with the fix of section 4.1 and the streamed warm start |

## 1. The save in the region's text place (addendum, step 1)

**What it does.** `alloc::save_place` (p4-tor's allocator). `warm::maybe_save` opens a scope before the snapshot
is taken: it asks the region for its whole text place (4,456,448 B with the 7 MiB region; only if it is idle,
that is no start or refresh holds a text there and no save holds it). While the scope is open, every block of
**4 KiB or more** that **the save's own thread** asks for is cut from that place (a bump allocation: the blocks
form a stack, a block freed on top goes back at once, blocks freed out of order are reclaimed as soon as those
above them are gone; the newest block grows and shrinks in place). Smaller blocks (rows, a mutex made at first
use, values the durable state keeps) and every other thread's blocks stay where they always were. At the end of
the scope the place goes back to the region as one block.

- **What outlives the save stays outside the place** (`save_place::outside`): the slot's block table, the store's
  re-pointed entries (`commit`), the stored time floor and the device key (durable state).
- **If the place is full**, a block goes to the normal heap as before the fix (counted as `overflow`); never an
  abort, never a refusal the save did not have before.
- **Safety net:** a block of the place still alive at the end keeps the place held until it is freed (counted as
  `alive_at_end`); a start that finds the place still held does not lay the region out again (counted). Neither
  happened in any test or board run.
- **The save rule** (`board_smp.rs`): with a region, the save runs when its time has come and the text place is
  idle; while a start or refresh holds the place it checks again every 0.5 s and runs right after
  (`waited_text_place` counts the checks). Without a region the #114 rule (2 MiB free, a 768 KiB block) applies
  as before. Nothing the save writes or checks changed (same slot format, same read-back, same compact file and
  MAC).
- **Rows:** every save row (`dir_saved`, `dir_compact_saved`) has `place`: `peak` (bytes alive in the place at
  most), `span` (the place's bytes used), `size`, `cut` (blocks), `overflow`, `alive_at_end`, `normal_before` /
  `normal_peak` (Tor's heap outside the region at the scope's start and its peak during the scope),
  `held_after`; and `waited_text_place`.

**Host test** `save_place_120` (the pretended region of `arena_114`): no region, no scope; a held text place makes
the save wait; inside the scope this thread's big blocks go to the place, a growing vector stays the newest block
and grows in place, small blocks and another thread's blocks stay outside, `outside` keeps a block outside; a full
place sends a block to the normal heap (counted); the place goes back at once; a block alive at the end keeps the
place, a start meanwhile does not lay the region out again, and the place goes back with the last block; then a
**whole slot save (8,000 microdescriptors) and a compact file of 900,000 B** inside the scope: place peak
969,632 B, Tor's heap outside **+2,339 B**, nothing alive at the end, the slot reads back. `arena_114`,
`store_103`, `compact_118`, `compact_119`, `provision_112`: PASS.

## 2. The stored consensus streamed at a warm start (step 1)

**Where.** `tor_netdir::lab_stream::stream_consensus` (new), called by tor-dirmgr's cache path
(`load_and_apply_documents`): when the state wants the newest stored microdesc consensus and the store can stream
it (`lab_latest_consensus_signed`, then `lab_consensus_reader`, the #088 reader that inflates the slot's stream
from the card), the consensus state takes it through `lab_add_consensus_stream` instead of a text. The boot-time
loader (`dirflash::load`) no longer inflates the stored text (row `dir_loaded.loaded.streamed`).

**The checks, in order.**

1. **First read:** every line must be UTF-8 (the whole text is, as stock requires). The SHA3-256 of the whole
   text and of the signed part, and the SHA-1 and SHA-256 of the signed part, are computed over the stream; the
   signed part ends after the first `directory-signature ` token (a first signature item without arguments is
   refused, as stock's boundary check refuses it). The header (everything before the first router entry) and the
   footer (from `directory-footer`) are kept (4 to 5 KB each); router entries are counted.
2. **Header and footer:** parsed together by **stock Arti's parser** (`parse2::parse_netdoc`), as a consensus
   without router entries. Its signature boundary must fall exactly where the stream found it, and it must have
   no router entry. The signature hashes that parse computed over its own short text are replaced by the streamed
   ones over the real signed part (only those the signature items asked for).
3. **Second read:** the router entries are cut into batches at entry boundaries (about 64 KiB of text each);
   each batch is parsed as header + batch + footer by the same stock parser (every entry checked exactly as in
   the whole document) and its router statuses become compact rows at once (`LabStreamRows`, the #117 row builder
   fed batch by batch). The second read's whole digest must equal the first's (the card's text did not change
   between the reads), and the number of entries must equal the count of the first read.

4. **The store's digests:** the streamed SHA3-256 of the signed part and of the whole text must equal the
   store's index (the slot's own index, read and checked at load), as the loader checked the inflated text
   before.
5. **Signatures, certificates, lifetime:** unchanged stock code (`can_verify`, the certificate download or load,
   `verify` with the streamed hashes, the tolerance and the clock), in the same states as before. The consensus
   object they check is the header and footer; its router entries are in the rows.
Any failure rejects the stored consensus (`CacheCorruption`), and Tor fetches one as it does for a stored
consensus that does not parse or check. `PartialNetDir::lab_new_streamed` builds the directory from the rows
with the same parameters, the same weights (the same bandwidth function, total and validation, computed over the
rows) and the same HSDir parameters as `PartialNetDir::new` from the whole consensus. Switch:
`dir_pre::set_stream` (on; it is the default path of the archive). Row: `tor_ready.stream_load` (time, bytes,
entries, batches, header and footer size, the largest text parsed at once, the three phases' times, or the
error).

**Not covered by the stream:** a consensus that is not on the card (a download, the refresh's diff result: step 2)
still goes through the text path.

## 3. Side-by-side and mutation (step 3)

**Side-by-side** (`lab117/side-by-side.ps1`'s suite, worktree of the lab): new case `check_streamed` in
`private_directory` (the private directory copy, 10,116 relays): the stored text streamed through a reader with a
1,000-byte buffer (lines cross every read's edge) against stock from the whole text. Equal: both signature hashes,
the signature items, SHA3-256 of the signed part and of the whole, the header and the footer (their hash maps
compared sorted: their Debug order is HashMap order), no router entry left in the consensus, the row count; then a
streamed directory and stock's, microdescriptors added in batches of 500 (every `add_microdesc` answer,
`n_missing`, `have_enough_paths`), finished, and every comparison of #117 (accessors, `by_id`, `by_ids`, families,
subnets, 7 roles' weights, 2,000 seeded `pick_relay` and 500 `pick_n_relays` per role, 500 HSDir lookups,
linkspec targets), then a refresh from it. **1,772,469 checks, 0 differences.** Whole suite: 4 cases (private
7,794,148 checks; three generated networks 125,880 / 121,056 / 125,862), **0 differences**. The streamed load took
39 + 0 + 65 ms on the host; 56 batches; largest text parsed at once 75,180 B.

The first run differed in 2 checks (header and footer): their Debug text lists hash maps in HashMap order; compared
sorted, equal. A fault of the test, kept as measured.

**Mutation** (`p4-tor/tests/stream_120.rs`, feature `host-compact`): the real consensus with the private store
copy's authority certificates; stock's `verify` with the certificates' identities. The unchanged text: stock and
the streamed path both accept. **280** single-byte changes, spread over header (40), router entries (160), footer
before the signatures (20) and the signature section (60):

| | Count |
| --- | ---: |
| Changes | 280 |
| Streamed verdict equal to stock's (parse + signature check) | **280** |
| In the signed part: refused by the streamed parse | 43 |
| In the signed part: refused by the signature check over the streamed digest | 177 |
| In the signed part: accepted | **0** (of 220) |
| In the signature section: accepted by the signature check (stock too: one broken signature, enough authorities left) | 52 |
| Refused by the store's whole-text digest (checked before use) | **280** |
| Text changed between the two reads | refused (`changed between reads`) |

The first version of the test expected every change to fail the signature check and failed on the 52 signature
section changes, which stock accepts too; the test now asserts stock's verdict, every signed-part change refused,
and the store digest for every change. Kept as measured.

**Other host tests:** Arti's own tor-dirmgr tests (`--lib`, lab features): PASS; `store_103`, `compact_118`,
`compact_119`, `arena_114`, `provision_112`, `save_place_120`: PASS.

## 4. Board: the save proof (addendum, step 2)

Phone-like heap on every run: the largest free block outside the region was **983,040 B** in every sample of every
run (the fragmented heap of `torphone`), the region 7 MiB. Rows `dir_saved` / `dir_compact_saved`.

| Run | Image | Save | Inside the text place: peak / span used / place | Blocks / overflow / alive at end | Tor's heap outside: at the save's start, peak during it | Waited | Written |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| t120b first boot | r120a | compact file of a warm start (catch-up) | 944,876 / 949,284 / 4,456,448 | 13 / 0 / 0 | 5,299,529, 5,383,077 (**+83,548**) | 0 | 1,145,721 B compact |
| t120d first boot | r120b | the same | 945,660 / 950,068 / 4,456,448 | 13 / 0 / 0 | 5,312,208, 5,395,372 (**+83,164**) | 0 | 1,146,693 B compact |
| **t120d cold** | **r120b** | **slot and compact file right after a cold start** (10,102 relays) | **1,393,568 / 2,472,560 / 4,456,448** | 765 / 0 / 0 | 7,407,137, 7,795,821 (**+388,684**) | 0 | slot 2,470,973 B in 128.0 s, compact 1,091,010 B |
| t120c cold (A, before the fix) | r117a | slot right after a cold start, all on the normal heap | - | - | 8,489,858, 9,579,567 (**+1,089,709**) | - | slot 2,471,766 B in 125.4 s |

- **Inside the region:** the cold start's save used at most 1.39 MB of the 4.46 MB text place (2.47 MB of its span,
  with the holes the stack order leaves); nothing went to the normal heap because the place was full, nothing was
  alive when it ended, the place was given back each time (`held_after` false; `region_used` 0 afterwards).
- **Outside the region:** +388,684 B during the cold start's save, and that peak is every thread's (Tor runs on
  during the 128 s); the same save before the fix (r117a, same heap, same hour) needed +1,089,709 B and a 768 KiB
  block. The save's own blocks outside are the small ones (on the host: +2,339 B for a whole save).
- **The warm start from that save** (t120d, third boot): the slot and the compact file of the cold start's save
  were loaded: **9,602 compact rows taken**, 500 microdescriptors from the texts, the consensus streamed from the
  card; READY **31.8 s** after boot. **PASS.**
- **Old rule at these moments:** free outside the region 6.96 to 9.09 MB, largest block 983,040 B: the old rule
  (2 MiB, 768 KiB) would also have let these saves run on the desk. The desk does not reproduce the Phone's
  deferral (its lowest free there was about 2.4 MB); what the runs show is that the save now needs neither, and
  that its peak outside dropped by 0.7 MB.
- **What holds the text place and for how long** (`arena_block` rows): the cold start's save 297.5 to 495.5 s
  after boot (snapshot, slot, read-back, compact file and its read-back: 198 s), then 16.4 s (the once-per-session
  compact check); in the warm boot 4.4 s at 46 s (the first policy check with its compact check). A refresh that
  begins inside such a window gets its text block refused once and Arti retries it (as for any refused region
  block); none happened here. Opening the scope only once a save is due would shorten this (follow-up).

### 4.1 FAIL after a refresh, cause and fix (r120c, archive 0.120.1)

**Seen** (t120e and t120f, console sessions on the running r120b board, no reset): Arti applied a diff on its own
schedule at 03:20 (30,411 B, `x-tor-lzma`; base streamed from the card, applied 7.2 s, parsed 10.5 s, complete
13.9 s after its request). 1.5 s after the refresh freed the text place, the save thread took it (row
`arena_block`, made at 1,420,542 ms) and **never gave it back**: still held at 3,106,590 ms (28 minutes later), no
save row, the bytes alive in the place constant at **93,256 B** (`mem_tor.arena`), the CPU 88 % idle with the load
off. That was a policy check (no save due yet: no row), and blocks it made in the place **outlived the scope**;
by design they keep the place held until they are freed, and these are kept by the store. With the place held,
every save waits for an idle place, and a refresh or start needing the text place would be refused. The blocks
were freed at some point after the capture ended: r120c's first boot (03:55) found the refreshed directory saved
(10,101 relays streamed, 10,078 compact rows taken). The save proof before it (t120d) and the host test had not shown it: a cold start's save copies RAM
texts, and the host test saved RAM texts only.

**Cause** (two sites, both in code that keeps a block it made during a save or a check):

1. the slot's block cache (`Dir::with_block`: the last inflated 64 KiB block of a v4 slot stays cached): a save
   after a refresh copies its texts from the old slot through it, so the save leaves the cached block in the place;
2. the store's snapshot export (`lab_export`, run by every policy check): with packing on it can make blocks the
   store keeps (most likely the open packed-text block); 93,256 B is consistent with one packed block and its
   table.

**Fix** (lab `86b3c3f`, image r120c, archive 0.120.1): the block cache is always made outside the place
(`save_place::outside`); the snapshot export cuts only blocks of **256 KiB or more** from the place
(`save_place::large_only`: the snapshot's own vectors), everything smaller it makes stays on the normal heap.
Host test `save_place_120` gained case 5: a save whose texts come from the stored slot (the after-refresh case,
1,627,586 B copied): nothing alive at the end, place peak 614,238 B, normal heap +195,082 B (the block cache and
the slot reads outside). **Checked to catch the fault:** with the block cache fix reverted, case 5 fails with 1
block alive at the end. The policy check itself still takes the place for 1 to 10 s every 60 s (the snapshot is
taken before the decision): a refresh starting inside such a window has its text block refused once and Arti
retries; to be removed by deciding before taking the place (follow-up).

**On the board** (t120g, r120c, installed with `--hold`, first boot watched): warm start READY **32.3 s** after
boot (consensus streamed: 3,633,053 B, 10,101 entries, 15.7 s; 10,078 compact rows), region empty during the
start, Tor's heap outside peak 5,419,390 B. Then 15 minutes of policy checks with the display load on and off:
the region empty in **37 of 37** samples and the bytes alive in the place **0** in **33 of 33** samples (r120b:
93,256 B, place held). A requested update under the load found no newer consensus at the caches in that window
(2 attempts, 0 bytes; the 10-minute wait ended), so the save after a refresh on r120c is shown by the host test
(case 5) only: **INCONCLUSIVE on the board**.

## 5. Region and the 8 MB target (steps 4 and 5)

**What the region holds now** (rows `arena_block`, places of section 15 of integration-phone.md):

| Case | Text place (4,456,448 B) | List places (2 x 1,441,792 B) | Region peak |
| --- | --- | --- | ---: |
| Warm start, stored consensus streamed (t120d, r120b) | **empty** (r120a, whole text: the text 3,630,548 B) | **empty** (r120a: the parsed router list 1,211,160 B) | **0** (r120a: 4,841,708) |
| Refresh under load (t120e) | the diff result 3,633,578 B (base streamed, result whole: step 2 not done) | the parsed router list 1,212,120 B | 4,845,173 |
| Cold start (t120d) | the downloaded text 3,633,578 B | the parsed router list 1,212,240 B | 4,845,818 |
| A save (t120d) | the whole place while it runs; used at most 1,393,568 B (span 2,472,560 B) | - | (place) |
| At rest | empty | empty | 0 |

**The size the measurements allow** (not changed, as asked): the largest text needs a text place of 3,670,016 B
(its step size; texts 3.63 MB), the router list a list place of 1.21 MB; with today's layout of two list places
of 1,441,792 B the smallest region is **3,670,016 + 2 x 1,441,792 = 6,553,600 B (6.25 MiB)**. No run used both
list places at once (one router list per case now that the warm start keeps none): with one list place it would
be **5,111,808 B (4.875 MiB)**. With step 2 and the next assignment (cold download window) the text place's 3.6 MB
goes too.

**Tor's actual use per case** (as #117: the region's peak in use, Tor's heap outside the region at its peak, the
archive's C heap at its peak, and #115's figure for all of Tor's thread stacks at once, 1,253,376 B):

| Case | Run | Region in use | Heap outside, peak | C heap | Stacks | **Total** | 8 MB (8,000,000 B) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| **Warm start**, streamed, from the compact file | t120d (third boot) | **0** | 5,569,712 | 316 | 1,253,376 | **6,823,404** | **met** (1,176,596 to spare) |
| **At rest** after the warm start | t120d | **0** | 4,586,648 | 316 | 1,253,376 | **5,840,340** | **met** |
| Save right after a cold start | t120d | 1,393,568 (in the place) | 7,795,821 | 96,388 | 1,253,376 | 10,539,153 | not met (the fresh directory's texts are still outside until the save frees them) |
| Refresh under load (a diff) | t120e | 4,845,173 | 7,855,379 | 96,348 | 1,253,376 | **14,050,276** | not met (step 2) |
| Cold start under load | t120d | 4,845,818 | 8,324,124 | 96,388 | 1,253,376 | **14,519,706** | not met (next assignment) |
| Warm start, r120a (whole text in the region), for comparison | t120b (first boot) | 4,841,708 | 8,151,078 | 372 | 1,253,376 | 14,246,534 | not met |

The warm row's heap peak includes the 500 microdescriptors parsed from texts; the warm start of t120d's first boot
(no compact file on the card, all 10,102 texts parsed) peaked at 8,078,579 B outside, 9,332,259 B in all, still
with the region empty.


## 6. Cold start A/B series (step 6)

Same procedure and load as #115 to #119 (`sdformat`, `torphone warm 12288`, `cpusample on`, `dispload on 3000
15000`, `torprio 255 255 0`, `torgo`), cold each, back to back between 02:10 and 02:50; `sum119.py` for every run
(B2's capture cut before its third boot, so the tool sees the cold boot). A = r117a (main before step 0), B = the
new image.

| Run | Image | Cold boot at | READY after `torgo` | First circuit after `torgo` | Consensus phase | Microdescriptor phase | tor-rt | Load | Idle | Load frames / 10 s | Windows at 0 | WDT reports | Internal RAM, lowest |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| t120a (A1) | r117a | 02:11 | **254.7 s** | 218.8 s | 87.4 s | **111.9 s** | **411** | **421** | 4 | 170 | 28/52 | 9 | 113,460 |
| t120b (B1) | r120a | 02:27 | **FAIL**: panic at Tor's start (below) | - | - | - | - | - | - | - | - | - | - |
| t120c (A2) | r117a | 02:33 | **308.4 s** | 262.8 s | 89.1 s | **154.7 s** | **346** | **464** | 33 | 198 | 37/71 | 8 | 81,104 |
| t120d (B2) | r120b | 02:46 | **263.5 s** | 229.4 s | 88.5 s | **120.7 s** | **394** | **436** | 15 | 173 | 27/55 | 7 | 184,960 |

Shares in per mille of both cores during the microdescriptor phase; over the whole start (`torgo` to READY): A1
rt 326 / load 471, A2 309 / 482, B2 328 / 475.

**B1 (FAIL, kept as measured):** r120a's first boot ran to READY (20.4 s) and saved its compact file in the text
place; after `sdformat` and the cold boot, right after Tor's start began (`tor_preload`), FreeRTOS reported **"A
stack overflow in task idlegap0"** and the board restarted (reset reason 4, panic). `idlegap0` is the desk lab's
idle-gap watcher (`lab112.c`, 3,072 B stack, high-water mark about 2,670 B free in every other run); the save code
does nothing at that moment (no save runs before READY) and the streaming code was not in r120a. Not seen in any
other run of #112 to #120. The series runner stopped and held the board; the cold start budget then allowed one
more B, run with r120b (whose cold path is the same as r120a's: the streamed load only runs when a stored
consensus is loaded). **Cause: INCONCLUSIVE.**

**Conclusion.** The two A runs of the same image, 22 minutes apart, differ by **54 s** in READY and 43 s in the
microdescriptor phase; B2 lies between them (263.5 s, 120.7 s) with the CPU shares of A1. The #118/#119
slowdown (r119a 415.4 s, a microdescriptor phase of 252 s) is **not reproduced** by an image that carries every
change since r117a (#118's compact store, #119's MAC, this assignment's). With one valid B run and a same-image
spread of 54 s the series **points to no change** as the cause; the earlier slow runs lie within or near the
spread of the conditions of the hour (the microdescriptor phase waits on the network and the relays). Named for
the next step: more runs per image in one session (A A B B A A B B), and the per-request times of the
microdescriptor downloads (`dl_live` rows) side by side.

## 7. Step 2 (the refresh's diff written to the card): not done

Not started, for time: the addendum's save fix came first, and its defect (section 4.1) took the time left. What
it needs, from what this assignment built: `lab_apply_diff_stream` already streams the base from the card (row
stage `base`); its output must go to a new file on the card with the SHA3-256 computed while writing (instead of
one string in the text place), the store must keep that file as the new consensus's text (a fourth `ConsText`
kind), the save must copy it into the slot, and the new consensus is then loaded through this assignment's
streamed path (two reads, stock parser, rows). The base stays valid until the new one passes. Measured here
(t120e): the refresh still holds the diff result (3.63 MB) and the parsed router list (1.21 MB) in the region,
and Tor's heap outside peaks at 7.86 MB.

## Against the four criteria

| Criterion | Now | Status |
| --- | --- | --- |
| (1) All of Tor's PSRAM, stacks included, at most 8 MB in one region, every case | Warm start 6.82 MB and rest 5.84 MB in actual use, region empty; refresh 14.05 MB, cold 14.52 MB; Tor's heap is still outside the region | not met (warm start and rest are under 8 MB in use) |
| (2) Cold start and refresh clean 100 of 100 on the Phone | not measured here (desk: 2 of 3 cold starts of the new code clean, the third a lab watcher panic; 1 of 1 refresh applied; the save after it blocked the text place: fixed in 0.120.1) | open |
| (3) UI 60 fps, never below 50 | desk load model only (frames per 10 s as in #115 to #119) | not measured |
| (4) Internal RAM never below 100 KB | lowest 184,960 B in the new image's cold start under load; r117a's cold start went to 81,104 B (no frame copy to PSRAM on that image) | met for the new image on the desk |

## Checks

| Check | Result |
| --- | --- |
| Step 0: heads, merge commit, branch kept | PASS (`49b6e35`, parents `5b7ad61` and `3ed793b`) |
| Host: `save_place_120` (5 cases; case 5 checked to fail without the fix), `arena_114`, `store_103`, `compact_118`, `compact_119`, `provision_112`, `stream_120`, Arti's tor-dirmgr tests | PASS |
| Side-by-side, 4 cases with the streamed case | PASS, 0 differences (first run: 2 differences from HashMap order in the test, fixed) |
| Mutation of the streamed verify | PASS (280 of 280 with stock's verdict; signed part 220 of 220 refused; store digest 280 of 280) |
| Board: save after a cold start in the text place | PASS (t120d) |
| Board: warm start from that save, streamed | PASS (t120d) |
| Board: refresh under load | PASS (a diff, t120e); the save after it: **FAIL** (place held, section 4.1), fixed in r120c (host case 5; on the board the place stayed free through 15 min of checks, no refresh came: INCONCLUSIVE) |
| Board: cold A/B | B1 **FAIL** (lab watcher panic, INCONCLUSIVE); A1, A2, B2 clean |
| Board: panics, unexpected boots, boot loops | one panic restart (B1), no loop |
| Archive: no lab export; Phone link check | PASS for 0.120.0 and 0.120.1 |
| Privacy check on the diff | PASS (`privacy092.py`, base `49b6e35`, private folders 086 to 095, 101 and 116): 11 published files, 100,610 needles, 0 failures |

## Boots (budget 4 cold, 6 warm, plus 1 warm for the save proof)

Each image was installed with `--hold` (no boot) and started by the run's first step (`comreset`), its first
boot watched to READY. Ledger `PRIVATE/attempts.json` (cap raised to 170 for this assignment).

| Ledger | Run | What | Booked |
| --- | --- | --- | --- |
| 160 | t120a | r117a's first boot (warm), READY | warm 1 |
| 161 | t120a | cold (A1) | cold 1 |
| 162 | t120b | r120a's first boot (warm), READY 20.4 s, compact file saved in the text place | warm 2 |
| 163 | t120b | cold (B1): **panic** at Tor's start (idlegap0 stack overflow report), one panic restart (not booked: unexpected), series stopped, board held | cold 2 |
| 164 | t120c | r117a's first boot (warm) | warm 3 |
| 165 | t120c | cold (A2) | cold 3 |
| 166 | t120d | r120b's first boot (warm, streamed) | warm 4 |
| 167 | t120d | cold (B2), the save proof | cold 4 |
| 168 | t120d | warm from that save (streamed, compact rows) | warm 5 |
| 169 | t120g | r120c's first boot (warm), the fix of section 4.1 | warm 6 |
| - | t120e, t120f | console sessions on the running r120b board (refresh, its save): no boot | - |
| - | - | r113a (main's normal image) installed with `--hold` (no boot) | - |

**4 of 4 cold, 6 of 7 warm**, one unexpected panic restart (B1), no boot loop. **COM8:** r113a written and verified
with `--hold`; it runs at its next reset or power-on. tor_state verified unchanged by every install.

Time: 01:44 to 04:15 (about 2 h 31 min) of the 3 hours. Code: lab `a632892` (r120a), `6f78cc6` (r120b), `86b3c3f`
(r120c). PR: [#35](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/35) (draft).
