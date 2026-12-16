# #119 results: keyed MAC for the compact file, cold start A/B, trimmed side tables

Assignment: [#119](119-compact-mac.md). COM8 only (COM14 not touched). Desk images (all with r118a's settings: XIP
off, exit path off, the home relay's onion, Phone-like heap of 12,288 KiB, 7 MiB region, Tor at priority 3):
r117a (staged in #117, main `5b7ad61`'s code, unchanged), r119a (lab `28c1a0b`: the MAC, the trim of unused
entries), r119b (lab `673569f`: each used table value written once), r119d (lab `cc6a7db`: the lab tamper switch
fixed; built with the status task's stack in internal RAM, `SIMPLEGO_TOR_STATUS_STACK_PSRAM=n`, for the A/B).
r119c (r119b with that stack setting) was built and staged but never installed. Lab: `lab119.patch` against
"lab118 state (end of #118)" (`05cced6`). Numbers:
[`evidence/compact-119.json`](../../experiments/arti-p4-desk/evidence/compact-119.json). 1 MB = 10^6 bytes.
Times of day are local (UTC+1).

## Result

| | |
| --- | --- |
| Step 1: keyed MAC | **Built.** HMAC-SHA256 under a 32-byte device key over the whole header (slot, generation, index digest, the SHA-256 of every block and of the payload, CRC), so over every block. Key from the hardware RNG at the first compact save, stored only in Tor's durable state (`tor_state` NVS, with the Guards), committed before use, never on the card or in a row; removed with that state. A file that fails is ignored (stored texts, checked as in stock) and rewritten (section 1) |
| Step 2: tests | **PASS**: `compact_119` (good file; one row changed with every unkeyed digest and the CRC recomputed: passes #118's checks, refused by the MAC; another device key; truncated; #118's format; missing key, then a new key and a rewrite; the key not on the card), `compact_118`, `store_103`, `provision_112`; side-by-side 4 cases, 0 differences (section 2) |
| Step 3: board proofs | **Good file: PASS** (r119b and r119d: MAC verified, 8,593 rows taken, READY 20.4 s / 18.0 s after boot). **Altered file: PASS** (r119d: one byte of a row's ntor key flipped, unkeyed digests and CRC recomputed; refused with `compact: mac`, 0 rows taken, all 10,093 from the texts, READY 31.2 s after boot). A first tamper attempt on r119b did nothing (the switch could not reopen the slot files; fixed in r119d) (section 3) |
| Step 4: cold A/B | **Slowdown reproduced** in the same hour: r117a READY **239.5 s** after `torgo` (microdescriptor phase 85.0 s), r119a **415.4 s** (252.1 s, and a fall back to the certificates). A third cold start, r119d with the status task's stack internal and the frame copy off: 343.7 s (153.2 s). **Cause: INCONCLUSIVE** (section 4) |
| Step 5: trim | Unused entries: **none** on the board (all were used); the waste was **duplicate values** (14,713 policy entries for 10,091 rows). Written once each: **1,374,491 B to 1,142,043 B** for the same directory (10,060 rows, -16.9 %); cold save 1,177,991 B to 979,607 B (8,591 rows, -16.8 %) (section 5) |
| Archive 0.119.0 | 64,098,264 B, SHA-256 `9c1e9cc36a6284232fa821222a4dd02e17ac4c03899957d1463cbfd4dd82b32b`, pinned; no lab symbol; Phone link check **PASS** (build only) |

## 1. The keyed MAC (step 1)

**Key creation.** At the first compact save of a device (`warm::ensure_compact_key`, called by
`write_compact` before anything is written): 32 bytes from the system RNG (`ring::rand::SystemRandom`;
on the board ring's `less-safe-getrandom-espidf` maps it to `esp_fill_random`, the hardware RNG). The key
is stored in Tor's **durable state** as the entry `compact_mac_key` and **flushed to NVS before the first
file is signed with it** (the durable store otherwise coalesces writes for 30 min). No key, no file
(`compact: no key`).

**Storage.** The durable state is the `tor_state` NVS partition in internal flash (the Guards, the circuit
timeouts and the clock floor live there). The key is never written to the card, never printed: the
`guards_loaded` row carries only `compact_key` (present or not) and an error text; the save row only
`key_made` (true when this save made it). `MacKey` has no printing `Debug`, is zeroed when dropped, and is
held in one static while a session runs (`dirflash::set_mac_key`, set from the durable state right after it
is opened, every session).

**Removal.** The key is one entry of the durable state, so whatever removes or replaces that state removes
it: removing the Tor App (its `tor_state` partition erased) or a Guard state reset (erase, then a new
provisioning; `DurableStateMgr::provision` starts empty). Without the key every compact file on the card is
refused (`compact: no key`); the next compact save makes a new key and rewrites the file. Formatting the
card does not touch the key (t119b: the cold start after `sdformat` signed with the existing key).

**What the MAC covers.** Header format `SGTCMP19`: magic, slot, the slot's generation, payload length,
block count, the SHA-256 of the slot's index, the SHA-256 of every 64 KiB block, the SHA-256 of the whole
payload, the CRC; then HMAC-SHA256 under the device key over all of those bytes (domain string
`simplego-tor compact file mac v1`). The block digests are SHA-256, so the MAC binds every byte of every
block and the binding to the very slot and directory.

**When it is checked.** The load at boot opens the file before Tor's durable state is open (the preload
runs while the device brings up its network), so the header's CRC and binding are checked there and the
**MAC at the reader's first read**, before any byte is handed to tor-dirmgr (`CheckedReader::check_mac`);
then each block's digest before its bytes are used, as in #118. A file that fails is ignored: the import
ends with no row taken and the stored texts fill everything through the unchanged path (parse, SHA-256
against the digest the signed consensus lists, `add_microdesc`), exactly as stock Arti checks its cache.
The once-per-session check (`compact_needed`, which reads every block with the MAC) then rewrites it;
the next directory save overwrites it anyway. #118's unkeyed files are refused by their magic
(`compact: old format`).

**Unchanged:** the consensus is still loaded from its text and checked exactly as before; certificates,
signatures, lifetime, the clock rule, every text's microdescriptor digest check, request headers, the public
headers and the frozen transport API.

**Touched code** (lab `05cced6..cc6a7db`, lines added / removed):

| File | + / - | What |
| --- | ---: | --- |
| `p4-tor/src/dirflash.rs` | 178 / 9 | `MacKey`, header `SGTCMP19` with the MAC, check at first read, no file without a key, lab tamper switch (lab and host only), unkeyed reader (host tests only) |
| `p4-tor/src/warm.rs` | 62 / 6 | `load_compact_key`, `ensure_compact_key` (made, stored, flushed), rows `key_made`, `tables` |
| `crates/tor-netdir/src/compact.rs`, `lib.rs` | 70 / 14, 6 / 0 | export: used table values only, each once, in order of first use; the table counter |
| `components/simplego_tor/rust/board_smp.rs` | 23 / 0 | key loaded after the state opens (`guards_loaded.compact_key`); `sgtor_lab_compact_tamper` (lab only) |
| `p4-tor/tests/compact_119.rs` (new), `compact_118.rs` | 180, 2 | section 2 |
| desk `app.c` | 4 / 0 | console `compacttamper` (lab) |

## 2. Tests (step 2)

`cargo test --release -p p4-tor --features host,durable --test compact_119 --test compact_118 --test store_103
--test provision_112`: all pass. `compact_119` (one test, about 1.3 MB of rows, 21 blocks):

| Case | Result |
| --- | --- |
| no key: a save is refused (`compact: no key`) | refused |
| key at first need: none in a new durable state; made, stored, kept; the same key after reopening the state (a warm start) | as stated |
| good file: written, read back with every check, equal; `compact_needed` false | read |
| the key's bytes or text anywhere in the card folder | not found |
| one row changed (last row's ntor key, and a row in the first block), block digest, payload digest and CRC recomputed | `compact_read_unkeyed` (#118's checks) **accepts it**; the keyed read refuses it (`compact: mac`); offered at load but refused before any byte; marked for rewrite; rewritten good |
| one MAC byte changed | `compact: mac` |
| another device's key | `compact: mac`; with the right key read again |
| truncated by 1 byte / header only / 100 bytes | `compact: length` / refused / refused |
| #118's format (`SGTCMP18`) | `compact: old format` |
| missing key (a new state: the Tor App removed or the Guard state reset) | `compact: no key` (the warm start uses the texts); the next save makes a new key; the old file is then refused under it (`compact: mac`) and rewritten |

The fallback itself (an import that ends early, the texts filling the rest) is the side-by-side's case (b) of
#118. Side-by-side (`lab117/side-by-side.ps1`, run twice: after the trim of unused entries and after the
merge of equal values): **4 cases, 0 differences** (private directory 6,021,679 checks, of them 3,812,234 on
compact-loaded directories; three generated networks 125,880 / 121,056 / 125,862), and every re-written
stream byte-identical. Not extended: the MAC sits in the file layer, not in the stream.

## 3. Board proofs (step 3)

| Run | Image | What | Key | Compact file | Rows taken / from texts | READY after boot |
| --- | --- | --- | --- | --- | ---: | ---: |
| t119b (first boot) | r119a | warm from r117a's store (card formatted before): no file | none at start; **made at the catch-up** (`key_made: true`) | written: 10,091 rows, 1,377,953 B, 15.2 s (read-back 5.1 s) | - / all | 20.5 s |
| t119b (cold) | r119a | cold under the load; first save | kept (the key survived `sdformat`) | written: 8,593 rows, 1,179,026 B (`key_made: false`) | - | - |
| **t119w (first boot)** | r119b | **warm with a good MAC file** | loaded | offered, **MAC verified** | **8,593 / 1,500** (the file holds the cold save's rows) | **20.4 s** |
| t119w (second boot) | r119b | `compacttamper` returned -1 (nothing altered): the file was intact | loaded | MAC verified | 8,593 / 1,500 | 21.5 s |
| **t119d (first boot)** | r119d | **warm with a good MAC file** (the same file) | loaded | MAC verified | **8,593 / 1,500** | **18.0 s** |
| **t119d (second boot)** | r119d | **altered**: `compacttamper` flipped payload byte 1,178,978 (the last row's ntor key) and recomputed its block digest, the payload digest and the CRC | loaded | offered (CRC and binding pass), **refused: `compact: mac`** after 148 ms | **0 / 10,093** | **31.2 s** |

After the altered start Tor saved a newer directory to the other slot with a new keyed file (10,060 rows,
1,142,043 B); the altered `compact0.bin` stays next to the older slot until that slot is saved again, and is
refused if ever loaded. No panic, no unexpected boot in any run.

**FAIL, fixed:** the first tamper attempt (t119w) found nothing to alter: the switch reopened the card's slot
files while the stopped session still held them; the open failed and the switch's store fell back to "none".
r119d's switch works on the compact files by path. That boot is booked (warm) and counted as a second good-MAC
start.

## 4. Cold start A/B (step 4)

Same procedure and load as #115/#117/#118 (`sdformat`, `torphone warm 12288`, `dispload on 3000 15000`, `torprio
255 255 0`, `torgo`), cold each, with the CPU rows of `cpusample on`. Shares are per mille of both cores, each
row weighted by its window (`sum119.py`; on t117c and t118c it gives #117's and #118's published figures again, within 1 per
mille).

| Run | Image | Cold boot at | READY after `torgo` | First circuit after `torgo` | Consensus phase | Microdescriptor phase | tor-rt | Load | Idle | Load frames / 10 s | Windows at 0 | WDT reports |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| t117c (#117) | r117a | 19:50 | 262.3 s | 203.7 s | 89.3 s | 95.1 s | 400 | 432 | 2 | 168 | 20/43 | 10 |
| t118c (#118) | r118a | 22:00 | 334.3 s | 298.5 s | 88.4 s | 190.1 s | 307 | 490 | 54 | 211 | 43/87 | 8 |
| **t119a2** | **r117a** | **23:15** | **239.5 s** | **192.6 s** | 87.1 s | **85.0 s** | **406** | **428** | 7 | 172 | 17/40 | 8 |
| **t119b** | **r119a** | **23:26** | **415.4 s** | **362.1 s** | 90.0 s | **252.1 s** (back to certificates at 333.0 s) | **357** | **470** | 27 | 200 | 74/117 | 9 |
| t119d | r119d: status stack internal, frame copy off | 00:01 | 343.7 s | 259.3 s | 86.8 s | 153.2 s | 368 | 451 | 23 | 189 | 36/71 | 6 |

Over the whole start (`torgo` to READY) the shares are alike in all three: tor-rt 323 / 324 / 322, load 476 /
481 / 470, idle 12 / 23 / 17. The consensus came at the same speed in all (87 to 90 s).

**Reproduced:** in the same hour r117a finished the microdescriptor phase in 85 s, r119a needed 252 s and fell
back to the certificates once (as #118's t118c2 did). Every cold start of an image from #118 on (four now: 190,
268, 252, 153 s) was slower than both of r117a's (95, 85 s).

**Which change: not established (INCONCLUSIVE).** Between r117a and r119a there are three changes on a cold
start: (1) the desk copies each received Ethernet frame into PSRAM (#118); (2) the status task's stack is in
PSRAM (#118, desk only); (3) the compact store's code, which on a cold start does nothing before the first save
(no file is offered; tor-dirmgr's new branch only runs when one is). The configs of r117a and r119b differ in (2)
only. #118's t118c2 had (1) off and was slow (268 s); t119d had (1) off and (2) off and was in between (153 s).
With one run per image and a run-to-run spread this large, that neither clears nor convicts (2): a fast r119d
would have pointed at the status stack, a slow one at the Tor side; 153 s is neither. What the rows show in
every slow run: during the microdescriptor phase Tor's runtime gets less CPU while there is more idle time and
the receive windows sit at 0 more often, so the downloads wait on Tor while a core idles. Next step, named: an
interleaved series (A B A B) of r117a and r119d with the frame copy on and off, and the status stack, before
looking at Tor's code.

## 5. Trim (step 5)

The export writes only the table values rows use, **each value once** (by its text form, which the export
already checks reads back equal), numbered in order of first use: the order a directory loaded from the stream
interns them in, so its stream written again is byte-identical (side-by-side). The row `dir_saved.compact.tables`
gives, for the very directory written: family lists (all, written), policies (all, written), table bytes
(untrimmed, written); the size before is the written size plus the difference.

| Run | Directory | Rows | Families all / written | Policies all / written | Table bytes before / after | **File before / after** |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| t119b catch-up (r119a: unused entries only) | warm start from texts | 10,091 | 343 / 343 | 14,713 / 14,713 | 288,109 / 288,109 | 1,377,953 / 1,377,953 |
| t119b cold save (r119a) | cold | 8,593 | 328 / 328 | 12,523 / 12,523 | 250,966 / 250,966 | 1,179,026 / 1,179,026 |
| **t119d save after the altered start (r119d)** | warm from texts, then a newer consensus | 10,060 | 341 / 341 | 14,713 / **185** | 287,995 / 55,547 | **1,374,491 / 1,142,043** (-16.9 %) |
| **t119d cold save (r119d)** | cold | 8,591 | 332 / 332 | 12,567 / **168** | 250,147 / 51,763 | **1,177,991 / 979,607** (-16.8 %) |

What was found: the tables held no unused entries in these runs (step 5's literal ask removes nothing here); a
directory built from texts keeps **one policy entry per parsed microdescriptor** (its table finds a policy by the
interned value's address, and parsed microdescriptors do not share it), 14,713 entries for 185 distinct values.
Writing each value once is what shrinks the file; the loaded directory then holds each value once too.

## Checks

| Check | Result |
| --- | --- |
| Host: `compact_119`, `compact_118`, `store_103`, `provision_112` | PASS |
| Side-by-side, 4 cases (twice) | PASS, 0 differences, streams written again byte-identical |
| Board: good MAC file | PASS (twice) |
| Board: altered file | PASS (r119d); FAIL of the first tamper attempt on r119b (the switch, not the MAC; fixed) |
| Board: cold start A/B | slowdown reproduced; cause INCONCLUSIVE |
| Board: panics, unexpected boots, boot loops | none |
| Archive: no lab export | PASS (the script's `sgtor_lab_*` check; `lab_tamper` not in the archive) |
| Phone link check with 0.119.0 | PASS (build only) |
| The key in the repo, rows, logs, this report | not present (it is printed nowhere; only presence and `key_made`) |
| Privacy check on the diff | PASS (`privacy092.py`, base `5b7ad61`, private folders 086 to 095, 101 and 116): 20 published files, 100,608 needles, 0 failures |

## Boots (budget 6 warm, 3 cold)

Each image was installed with `--hold` (no boot at the install) and started by the run's first step. The first
step of t119a was `comopen`, which does not reset a board waiting in the ROM loader: its ledger entry was booked,
nothing started, and the run was stopped before any further step. `console114.py` got a `comreset` step (books
the boot, then pulses EN on the open port, so the capture has the whole boot).

| Ledger | Run | What | Booked |
| --- | --- | --- | --- |
| 150 | t119a | `comopen` on a held board: **no start** (stopped) | - |
| 151 | t119a2 | r117a's first boot (warm from #118's card store), watched to READY | warm 1 |
| 152 | t119a2 | cold (r117a) | cold 1 |
| 153 | t119b | r119a's first boot, watched to READY (20.5 s, no panic) | warm 2 |
| 154 | t119b | cold (r119a) | cold 2 |
| 155 | t119w | r119b's first boot, watched (READY 20.4 s): good MAC | warm 3 |
| 156 | t119w | warm after a tamper that did nothing | warm 4 |
| 157 | t119d | r119d's first boot, watched (READY 18.0 s): good MAC | warm 5 |
| 158 | t119d | warm after the tamper: MAC refused, texts | warm 6 |
| 159 | t119d | cold (r119d, frame copy off) | cold 3 |
| - | - | install r113a with `--hold` (no boot) | - |

**6 of 6 warm, 3 of 3 cold** (the runner's cap was raised by one for entry 150, which started nothing). No panic,
no unexpected boot, no boot loop. **COM8:** r113a (main's normal image) written and verified with `--hold`; it
runs at its next reset or power-on. tor_state was verified unchanged by every install (it now holds the key).

Time: 22:49 to 00:17 (about 1 h 28 min) of the 2 h 30 min. Code commit `d72debc`. PR: [#34](https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/34) (draft).
