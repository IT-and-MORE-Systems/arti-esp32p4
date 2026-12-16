# #121 results: the save check decides first, the refresh streamed through the card

Assignment: [#121](121-stream-refresh.md). COM8 only (COM14 not touched). Desk image r121a (lab `136a326`, the
settings of r120c: XIP off, exit path off, the home relay's onion, Phone-like heap of 12,288 KiB with the largest
free block outside the region 983,040 B, 7 MiB region, Tor at priority 3). Lab:
[`lab121.patch`](../../experiments/arti-p4-desk/lab/lab121.patch) against "lab120 state (r120c)" (`86b3c3f`).
1 MB = 10^6 bytes. Times of day are local (UTC+1).

## Result

| | |
| --- | --- |
| Step 0: merge | PR #35 heads checked (head `52b25672`, base `49b6e35f`, both as named), marked ready, merged with a merge commit: **`05adee61da7b03297410af491b29e66ebc6b3a28`**, parents `49b6e35f` (main) and `52b25672` (feat/stream-consensus). Branch kept |
| Step 1: save check decides first | **Built.** The 60 s check decides from the store's newest usable valid-after (read under the store's lock, no export), the policy and the once-per-session compact check whether a save is due, and takes the text place only then. Host test `save_check_121` PASS. **Board: of 36 checks, 32 decided without the place**; it was taken only for the 2 saves and the once-per-session compact check (2); the region empty in every sample outside them (section 4) |
| Step 2: refresh through the card | **Built, on the board.** The diff's base is streamed from the card, the result is written to a new file on the card (`/sdcard/tor/cnsN.txt`) with its SHA3-256 computed while writing and checked against the diff's target digest; the new consensus is then checked and parsed from a stream of that file by #120's path (two reads, stock parser, batches into compact rows) and the store keeps the file as its text until the save copies it into a slot. Largest text in RAM: the diff and one 64 KiB batch (section 2) |
| Step 3: side-by-side, mutation | **PASS.** Side-by-side (a real consensus as the result, an older base made from it, stock's diff): **1,291,389 checks, 0 differences**; whole suite 4 cases, 0 differences. Mutation: **240 of 240** diff changes get stock's verdict; **160 of 160** base changes refused (3 of them stock accepts: the changed line is removed by the diff; the lab refuses them by the base digest, as since #088); **80 of 80** result-file changes refused (stream and save copy); **20 of 20** changes between the two reads refused (section 3) |
| Step 4: board | **PASS.** Two refreshes through the card, both saved: one during the first boot's start (diff 112,152 B, 36.5 s), one under the load (diff 32,455 B, **124.2 s**, against 13.9 s in #120: the cost). **Region during both: 0 B** (#120: 4.85 MB). Peak outside the region 6.54 MB under the load. Save after the refresh: in the text place 1.41 MB, outside +0.21 MB, slot generation 4. Warm start from that save: READY 34.0 s after boot, 10,091 compact rows, region empty. Tor's total: **refresh under load 7,893,672 B, met** (#120: 14,050,276); warm 6,674,293; rest 5,461,540 (sections 4, 5) |
| Step 5: region | Refresh, warm start, rest: **nothing**; a save: at most 1.41 MB of the text place (span 1.54 MB); only the cold start still needs the text place at full size and a list place. Allowed with today's layout: **6,553,600 B (6.25 MiB)**, or 5,111,808 B (4.875 MiB) with one list place; about 1.5 MiB once the cold download is streamed. Kept at 7 MiB as asked (section 5) |
| Archive 0.121.0 | 64,766,000 B, SHA-256 `62da452d050fa6e7d00eb9122731a6469d979e1fca02602f7df17770f79a5bf0`, pinned; no lab row or hook in it; Phone link check **PASS** (build only) |

## 1. The save check decides first (step 1)

**Before** (#120): every 60 s check opened the save's scope first (the whole idle text place of the region), took
the store's snapshot, and only then decided from the snapshot's summary whether a save was due; a check that
saved nothing held the place for 1 to 10 s each minute, and a refresh starting in such a window had its text
block refused once.

**Now** (`p4-tor/src/warm.rs`): `warm::decide` decides before anything is taken, from

- the store's newest usable microdesc consensus (valid-after, read under the store's lock without an export:
  `dir_snapshot::newest_usable_va`, a new store method `lab_newest_usable_va`),
- the save policy (the valid-after of the last save, the time since it, the interval), the same rule the summary
  was checked by (newer and due, or forced),
- whether the once-per-session compact check is still left.

`Due::Nothing` returns at once (the place is not touched, no snapshot); `Due::Save` and `Due::CompactCheck` take
the place and go on exactly as before (the snapshot's summary is still checked; nothing the save writes or checks
changed). A store that cannot say (`None`) keeps the rule of #120. The board's loop (`board_smp.rs`) waits for an
idle place only when a save is due. Counters `warm::save_checks()`: [checks, decided without the place, took it for
a save, took it for the compact check], in the `dir_saved` row (`checks`) and the lab's `mem_tor` row (with
`place_idle`).

**Host test** `save_check_121`: nothing new, nothing new after the interval, newer within the interval: no place;
newer after the interval, the first save of a session, forced: a save; the compact check left: the place once for
it; a save due wins over the compact check; a store that cannot say: the #120 rule. PASS.

## 2. The refresh through the card (step 2)

**Where** (lab `136a326`):

1. **Apply** (`tor-consdiff::lab_apply_diff_to`): the #088 streamed apply, its core now shared
   (`lab_apply_core`) by the string output (`lab_apply_diff_stream`, unchanged for a device without a card) and a
   writer output. Same checks in the same order: the diff header, the base digest named by the diff against the
   store's signed digest, the command syntax and order, every line number against the base as it streams past,
   both size rules, and the result's SHA3-256 against the diff's target digest, here computed over the bytes as
   they are written ("line\n" per line: `DiffResult::check_digest`'s rule). The base's whole SHA3-256 read must be
   the store's (as since #088).
2. **To the card** (`DirMgr::lab_expand_diff_to_file`, on a blocking task): the base streamed from the store
   (the slot on the card, inflated as it is read), the result written through a 16 KiB buffer to a new file in
   the store's folder (`/sdcard/tor/cnsN.txt`, 8.3 names), flushed and synced. Any error removes the file.
3. **Check and parse** (`bootstrap::lab_refresh_to_file`, on a blocking task): #120's
   `tor_netdir::lab_stream::stream_consensus` on the file (first read: UTF-8, digests, layout, header and footer
   parsed by stock Arti's parser with the streamed signature hashes; second read: the router entries in batches
   of about 64 KiB, each parsed by the same stock parser into compact rows; the whole digest of both reads must be
   equal). The streamed whole digest must be the one computed while writing.
4. **Into the state** (`GetConsensusState::lab_add_downloaded_stream`): `add_from_download`'s checks in its order:
   the requested cutoff (older than requested: refused), the device's floor (#100), then
   `lab_accept_unverified` (Arti's code: the authorities, then the certificate state, the signature check with the
   streamed hashes, the lifetime and tolerance, all unchanged). The store keeps the file as the consensus's text
   (`ConsText::File`); the directory is built from the rows (`PartialNetDir::lab_new_streamed`) with the previous
   directory's microdescriptors carried over (`fill_from_previous_netdir`, unchanged).
5. **The base stays in use** until the new directory replaces it (Arti's `AttemptReplace`, after every check and
   the missing microdescriptors); a refused result leaves the store and the directory in use as they were, and
   removes the file.
6. **The save** copies the file into the next slot (deflated as it is read, its length and SHA3-256 checked
   against the write's again: a file changed on the card fails the save, nothing is committed); the slot's commit
   re-points the store to the slot, and the file is removed when its last reference goes. Files a previous session
   left are removed at boot (`refresh_dir`, counted).

**Switch:** `dirflash::REFRESH_TO_CARD` (on; the archive's default path). Without a card folder (the flash store)
or without a streamable base, the refresh goes the #088 way as before.

**Errors:** a result that fails the stream's checks is reported as `Unwanted` (the cache is blamed, as stock
blames a consensus that does not parse; stock's `ParseError` kind carries the parser's position, the stream's error
text is kept in the row `refresh_stream`). Arti retries as for any refused consensus.

**Rows:** the `update` row: `to_file` (diffs whose result went to the card), `refresh_stream` (the stream's
figures: bytes, entries, batches, header and footer, largest text parsed at once, times, or the error),
`leftovers`; a refresh during a start shows in `start_stages`.

## 3. Side-by-side and mutation (step 3)

**Base and diff.** The private directory copy holds one consensus only (the store's and `consensus-md.txt` are the
same document). The base is therefore made from it (`older_base`, in the side-by-side crate and the mutation test
alike): valid-after one second later, every 37th router entry missing (the diff adds it), every 41st with a
neighbour the real one lacks (the diff removes it), every 11th with another bandwidth, every 29th with another
microdescriptor digest. The diff is stock Arti's (`gen_cons_diff`) from that base to the real consensus: 149,894 B,
6,331 lines; base 3,619,016 B with 10,083 entries, result 3,630,677 B with 10,116. The result is the real,
signed consensus, so the signature checks run on real signatures.

**Side-by-side** (`check_refresh` in `private_directory`, `lab117/side-by-side.ps1`'s suite): stock applies the
diff (`apply_diff`, `check_digest`), the result is parsed whole, and stock's directory is made with the previous
directory (from the base, every microdescriptor) carried over; the lab streams the base through a 1,000-byte
reader, writes the result to a file, streams the file (1,000-byte reads) into rows, and makes its directory with
its previous directory carried over. Equal: the result bytes, both digests, the signature hashes and items, the
row count, `n_missing` after the carry-over (614 microdescriptors to fetch: the changed digests and the added
entries), every `add_microdesc` answer, `n_missing` and `have_enough_paths` per batch of 500, then every comparison
of #117 on the finished directories (accessors, ids, families, subnets, weights of 7 roles, 2,000 seeded
`pick_relay` and 500 `pick_n_relays` per role, 500 HSDir lookups, link specifiers). **1,291,389 checks, 0
differences.** Whole suite: 4 cases (private: streamed 1,772,469, refresh 1,291,389, compact 3,812,234, the rest as
before; generated networks 125,880 / 121,056 / 125,862), **0 differences**.

The first run failed before comparing: the base's neighbour identities changed the last base64 character of a
20-byte identity, which holds 2 bits only, and stock's parser refused the base. The neighbour now changes the
character before it. A fault of the test, kept as measured.

**Mutation** (`p4-tor/tests/refresh_121.rs`, feature `host-compact`, the private store copy's authority
certificates; stock: `apply_diff` with the store's signed digest, `check_digest`, the whole result parsed,
`verify`; the lab: `lab_apply_diff_to` to a file, the base's whole digest against the store's, the stream of the
file, its whole digest against the write's, `verify`):

| | Count | Lab's verdict |
| --- | ---: | --- |
| Unchanged base and diff | 1 | accepted, as stock; the file is the real consensus byte for byte; the save's checked copy accepts it |
| One changed byte in the **diff** (240 positions, evenly spread) | 240 | **240 equal to stock's** (all refused by both) |
| One changed byte in the **base** (the store's text; 160 positions) | 160 | **160 refused**; stock refuses 157 of them; **3 stock accepts** (the changed byte lies in a line the diff removes, so stock's result is still the signed consensus); the lab refuses those 3 by the base's whole digest (the #088 check), nothing else differs |
| One changed byte in the **result file** after it was written (80 positions) | 80 | **80 refused** by the stream (its digest is not the write's), **80** by the save's checked copy; stock's rule for a result (its SHA3-256 must be the diff's target) refuses all 80 |
| The file changes **between the two reads** (20 positions) | 20 | **20 refused** |

The lab is stricter than stock in one place only (a changed base line that the diff removes), kept as since #088.

**Other host tests:** Arti's tor-dirmgr tests (`--lib`, lab features): 63 PASS; tor-consdiff: 19 PASS;
`save_check_121`, `save_place_120`, `stream_120`, `store_103`, `compact_118`, `compact_119`, `arena_114`,
`provision_112`: PASS.

## 4. Board: the refresh with its save, the warm start after it (steps 1 and 4)

Image r121a (installed with `--hold`, started by `comreset`, first boot watched to READY), Phone-like heap (the
largest free block outside the region **983,040 B** in every sample), 7 MiB region, the #115 load (`cpusample on`,
`dispload on 3000 15000`) where named. Runner [`series121.py`](../../experiments/arti-p4-desk/series121.py), plans
`first` (t121a), `load-late` (t121b, a console session on the running board, no boot), `warm` (t121c).

**Two refreshes went through the card, both applied, both saved:**

| | t121a: during the first boot's start (no load) | t121b: under the load |
| --- | --- | --- |
| How | natural: the stored consensus was 5 h old, Arti fetched a diff during the start | requested (`torupdate` at 10:04, the hour's new consensus); 1 wait of 20 min used, the save came after 6 min |
| Diff | 112,152 B | 32,455 B |
| Response after the request | 1.6 s | 0.9 s |
| Apply, base streamed from the slot, result written to the card | **15.7 s** | **42.1 s** |
| Result | 3,630,602 B, 10,093 entries | 3,632,940 B, 10,099 entries |
| Streamed check and parse of the file (first read / second read) | **17.2 s** (7.5 / 9.6) | **74.7 s** (30.3 / 44.3) |
| Largest text parsed at once | 75,367 B | 75,333 B |
| Signatures checked, new directory in use, complete | 35.3 / 36.1 / 36.5 s | 119.8 / 123.3 / **124.2 s** |
| **Region during the refresh** | **0 B** (no block at all from the start to the save) | **0 B** (every sample from the request to the save) |
| Tor's heap outside the region, peak | 6,417,521 B (the start, both directories) | 6,543,748 B (the new directory beside the one in use) |
| Saved | **yes**: slot generation 3, 43.6 s, consensus deflated from the file (898,022 B) | **yes**: slot generation 4, 234.9 s under the load, consensus from the file (898,545 B); compact file 1,145,490 B, 10,091 rows |
| The save in the text place: peak / span / place | 1,404,656 / 1,535,728 / 4,456,448 | 1,405,552 / 1,536,624 / 4,456,448 |
| Blocks cut / overflow / alive at end / place held after | 554 / 0 / 0 / no | 554 / 0 / 0 / no |
| Tor's heap outside during the save: at its start, peak | 4,376,661, 4,505,603 (**+128,942**) | 4,227,889, 4,440,003 (**+212,114**) |
| Refresh files left at the next boot | 0 (t121b's start) | **0** (t121c's start: the file was removed after the save) |

**The cost:** under the load the refresh took **124 s** from request to a complete directory, against 13.9 s with
the whole text in the region (#120 t120e: applied 7.2 s, parsed 10.5 s). Without the load the same work took
36.5 s. The two reads of the file and the slot's inflate under the display load at Tor's priority dominate (42 s
and 75 s); where the time goes inside (card I/O or parse) is not yet measured (`cpusample` shares per phase: next
step). The directory in use stays in use meanwhile, so circuits are not held up; a refresh is only later.

**The save check between saves** (`mem_tor` rows every 30 s with `save_checks` and `place_idle`, `arena` rows):

| Run | Checks | Decided without the place | Saves | Compact checks | Region samples empty between saves |
| --- | ---: | ---: | ---: | ---: | ---: |
| t121a + t121b (one boot, 45 min, load from minute 28) | 33 | **30** | 2 | 1 | 81 of 92 `arena` samples empty; the 11 others all inside the two saves. Rest window (14 min): 35 of 35; the refresh under load: 4 of 4; after the second save: 12 of 12 |
| t121c (warm start, 4 min) | 3 | **2** | 0 | 1 | 13 of 13 |

The place was taken only for the saves (55 s, and about 280 s under the load) and the once-per-session compact check (4.5 s, at the
first check after a start); **never for a check that did nothing**. #120's r120c took it at every check (1 to 10 s
every 60 s). The compact check could decide first too (whether the newest slot lacks its compact file): named as a
follow-up.

**The warm start from the save after the refresh** (t121c, `torphone warm 12288`): slot generation 4 (the refreshed
consensus) loaded, the consensus streamed from the card (3,632,940 B, 10,099 entries, 15.4 s), **10,091 compact
rows taken**, 8 microdescriptors left to fetch; **READY 34.0 s after boot** (21.2 s after Tor's start); the region
empty in every sample; Tor's heap outside peak 5,420,621 B. **PASS.** With t121b this proves the save after a
refresh on the board (#120's INCONCLUSIVE item).

Every run: no panic, no unexpected boot, no `task_wdt` report; internal RAM lowest **205,720 B** (t121b, under the
load), 227,784 B (t121a), 228,320 B (t121c).

## 5. Region and the 8 MB target (step 5)

**What the region holds now:**

| Case | Text place (4,456,448 B) | List places (2 x 1,441,792 B) | Region in use, peak |
| --- | --- | --- | ---: |
| Refresh (at a start, or under load) | **empty** (#120: the diff's result, 3,633,578 B) | **empty** (#120: the router list, 1,212,120 B) | **0** (#120: 4,845,173) |
| Warm start, also one that refreshes during the start | empty | empty | 0 |
| A save (after a refresh or a start) | the whole place while it runs; used at most 1,405,552 B (span 1,536,624 B) | - | (place) |
| The compact check, once per session | the whole place for about 4.5 s; used about 0.24 MB | - | (place) |
| At rest, and every save check that decides nothing | empty | empty | 0 |
| Cold start (not run here: unchanged since #120) | the downloaded text, 3,633,578 B | the router list, 1,212,240 B | 4,845,818 |

**The size the measurements allow** (not changed, as asked): only a cold start still needs the text place at its
full size. With today's layout that keeps the smallest region at **6,553,600 B (6.25 MiB)** (a text place of
3,670,016 B for the 3.63 MB text, two list places of 1,441,792 B), or **5,111,808 B (4.875 MiB)** with one list
place (no case used both). Every other case now needs at most **1,536,624 B** of the region (the save's span):
once the cold download is streamed too, a region of about **1.5 MiB** for the save would do (the next assignment).

**Tor's actual use per case** (as #117 and #120: the region's peak in use, Tor's heap outside the region at its
peak, the archive's C heap at its peak, and #115's figure for all of Tor's thread stacks at once, 1,253,376 B):

| Case | Run | Region in use | Heap outside, peak | C heap | Stacks | **Total** | 8 MB (8,000,000 B) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| **Refresh under load** | t121b | **0** | 6,543,748 | 96,548 | 1,253,376 | **7,893,672** | **met** (106,328 to spare; #120: 14,050,276) |
| Warm start with a refresh during the start | t121a | 0 | 6,417,521 | 96,548 | 1,253,376 | **7,767,445** | **met** (232,555 to spare) |
| Save after the refresh under load | t121b | 1,405,552 (in the place) | 4,440,003 | 96,548 | 1,253,376 | **7,195,479** | **met** |
| Save after the start's refresh | t121a | 1,404,656 (in the place) | 4,505,603 | 96,548 | 1,253,376 | **7,260,183** | **met** |
| **Warm start from the refreshed save** | t121c | **0** | 5,420,621 | 296 | 1,253,376 | **6,674,293** | **met** |
| **At rest** after the refresh and its save (load off) | t121b | 0 | 4,208,164 | 0 | 1,253,376 | **5,461,540** | **met** |
| Cold start | not run (#120 t120d) | 4,845,818 | 8,324,124 | 96,388 | 1,253,376 | 14,519,706 | not met (the cold download: next assignment) |

The refresh under load is the tightest case: the new directory is built beside the one in use (Arti's design: the
base stays in use until the new one has passed), 6.54 MB outside the region at that moment.

## Against the four criteria

| Criterion | Now | Status |
| --- | --- | --- |
| (1) All of Tor's PSRAM, stacks included, at most 8 MB in one region, every case | Refresh under load 7.89 MB, warm start 6.67 to 7.77 MB, saves 7.20 to 7.26 MB, rest 5.46 MB, all in actual use; cold start 14.52 MB (#120); Tor's heap is still outside the region | **met in actual use for every case but the cold start**; not met as "one region" (the heap is outside) |
| (2) Cold start and refresh clean 100 of 100 on the Phone | not measured here (desk: 2 of 2 refreshes applied through the card, 2 of 2 saved, 2 of 2 starts READY) | open |
| (3) UI 60 fps, never below 50 | desk load model only | not measured |
| (4) Internal RAM never below 100 KB | lowest 205,720 B (under the load) | met on the desk |

## Checks

| Check | Result |
| --- | --- |
| Step 0: heads, merge commit, branch kept | PASS (`05adee6`, parents `49b6e35` and `52b2567`) |
| Host: `save_check_121`, `refresh_121`, `save_place_120`, `stream_120`, `store_103`, `compact_118`, `compact_119`, `arena_114`, `provision_112`; Arti's tor-dirmgr tests (63) and tor-consdiff tests (19) | PASS |
| Side-by-side, 4 cases with the refresh case | PASS, 0 differences (first run: the test's base refused by the parser, fixed) |
| Mutation: diff 240, base 160, result 80, changed between reads 20 | PASS (diff: 240 of 240 with stock's verdict; base: 160 refused, 3 of them accepted by stock, refused by the base digest; result 80 of 80; between reads 20 of 20) |
| Board: refresh during a start, through the card, saved | PASS (t121a) |
| Board: refresh under load, through the card, saved | PASS (t121b), 124 s (cost, section 4) |
| Board: warm start from the save after the refresh | PASS (t121c) |
| Board: the text place free between saves | PASS (taken only for saves and the compact check) |
| Board: panics, unexpected boots, boot loops, watchdog reports | none |
| Archive 0.121.0: no lab rows or hooks; Phone link check | PASS |
| Privacy check on the diff | PASS (`privacy092.py`, base `05adee6`, private folders 086 to 095, 101 and 116): 9 published files, 100,610 needles, 0 failures |

## Boots (budget 1 cold, 5 warm)

| Ledger | Run | What | Booked |
| --- | --- | --- | --- |
| 170 | t121a | r121a's first boot (warm; a diff applied during the start), READY 58.0 s after Tor's start | warm 1 |
| - | t121b | console session on the running board (rest, load, the refresh, its save): no boot | - |
| 171 | t121c | warm start from the save after the refresh | warm 2 |
| - | - | r113a (main's normal image) installed with `--hold` (no boot) | - |

**0 of 1 cold, 2 of 5 warm**, no unexpected boot. **COM8:** r113a written and verified with `--hold`; it runs at its
next reset or power-on. tor_state verified unchanged by every install.

Evidence: [`refresh-121.json`](../../experiments/arti-p4-desk/evidence/refresh-121.json) (`sum120.py` per run:
sizes, counts and times only).

## Follow-ups (named, not done)

- **Refresh time under load** (124 s): measure where it goes (card writes and reads against the batch parse, with
  `cpusample` per phase), then decide (a larger read buffer, one read instead of two with the digest kept, the
  parse at a higher priority for its batches only).
- **The compact check** takes the text place once per session (4.5 s) before it knows whether the newest slot
  lacks its compact file; it could decide first too.
- **The cold download** (#116 step 4's other half): the last case over 8 MB and the last user of the text place.

Time: 09:12 to 10:22 (about 1 h 10 min) of the 2 h 30 min. Code: lab `136a326` (r121a). PR: [#36](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/36) (draft).
