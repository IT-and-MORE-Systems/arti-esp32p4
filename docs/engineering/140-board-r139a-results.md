# #140 results: board series for r139a (#139)

COM8 only (COM14 not touched), 2026-12-18, local time UTC+1, 13:54 to 15:15 (about 1 h 21 min of the 2 h). Image **r139a**
(SHA-256 `8479f7658389bcf9c9ac4ff79f2e66a5a4230794b3c4a484490d1a00136dd3ac`, checked before staging and install; settings as r137a).
No code changes: runner [`series140.py`](../../experiments/arti-p4-desk/series140.py) (from `series138.py`: label r139a, 15 leak cycles,
the raw-capture fallback also marks `torphone` boots), summarizer [`sum140.py`](../../experiments/arti-p4-desk/sum140.py) (adds the `tls` row
key and Tor's Rust heap blocks per region row), boot ledger cap 218 in `run092.py` (ledger read from `attempts.json`: 214 before, **217 after**).
Captures stay private. 1 MB = 10^6 bytes.

## Result

| | |
| --- | --- |
| Boots | 3: first boot r139a (warm, hold; READY 36.0 s, no stack overflow), A cold, B cold. L's restarts and C ran inside boots. No panic, no boot loop |
| Region peak | **Below 8,000,000 B in every case**, highest **7,467,088 B** (B+C boot), margin 532,912 B |
| Leak (L) | **Mutexes/condvars: 61/8 over cycles 1 to 5, 66/9 from cycle 6 on (flat, was +9 condvars per cycle in #138). Internal RAM flat: free 254,012 to 253,912 B (-100 B over 15 cycles), lowest 242,132 to 238,740. TLS wrap works: made-freed stays 6, 0 spilled, 0 foreign.** **Region leftovers still grow: 430 to 698 blocks, 32,824 to 69,904 B (+20 blocks per cycle) -> expectation FAIL** |
| Case C | **FAIL on a Tor fault: 88 refused, 88 escaped (5,313,248 B), `rust_outside` max [412,948, 11, 412,948]**, requests of 65,536 B, region largest free block down to 58,368 B. Recorded, not fixed |
| Archive 0.139.0 | **Not built** (C's refusals/escapes, region leftovers growing, requests of 128 KiB or more still occur). 0.127.0 stays pinned |

## 1. The cases

| Case | Run | READY / refresh | Saved | Region peak | Margin | Largest free, lowest | Refused / escapes / `rust_outside` | Stacks outside | Foreign | Internal RAM lowest (#138) | wdt | Card files |
| --- | --- | --- | --- | ---: | ---: | ---: | --- | --- | --- | ---: | ---: | ---: |
| L (first boot, warm) | t140b | each restart READY (35.1 s last) | - | 7,353,348 | 646,652 | - | 0 / 0 / 0 | 0 | PASS | 238,740 (232,480 end of #138 L) | 0 | 2 |
| A cold, no load | t140c | READY **107.6 s** after `torgo` (boot ms 140,178) | **yes, 37.1 s after READY** | 6,718,752 | 1,281,248 | 950,272 | 0 / 0 / 0 | 0 | PASS | 238,060 (239,532) | 0 | 2 |
| B cold, load | t140d | READY **354.5 s** after `torgo` (#138: 656) | **yes, 258.9 s after READY** | 7,347,368 | 652,632 | 385,024 | 0 / 0 / 0 | 0 | PASS | 216,924 (220,796) | 6 | 2 |
| C refresh under load, request about 15:07 (7 min past) | t140e | `dir_update` at boot ms 2,762,472, READY again at 2,886,265 (123.8 s) | **yes, 350.2 s after the request** | 7,467,088 (shared boot with B) | 532,912 | **58,368** | **88 / 88 / [412,948, 11, 412,948] FAIL** | 0 | PASS (74 exact rows, 0 nonzero) | 216,924 (B's boot) | 0 | 2 |

Internal RAM lowest is 1.5 KB (A) and 3.9 KB (B) *below* #138's, which is not "above"; recorded as measured. `tor_failed`, `dir_save_error`,
`dir_save_deferred`: none. C's refresh ran against the 15:00 consensus (B's start held the 14:00 one).

- C's refusals: the first came after READY during the save (16 refused at boot ms 2,902,734, 43 at 3,024,453 when the largest free block was
  58,368 B, 88 at 3,085,262). Every refused size is **65,536 B** (not the zstd 262,144 B); the raw largest block at the last refusal row was 62,644 B,
  below the request. The region held 7.47 MB of live data from B's boot plus the refresh. Tor's code path, not fixed.
- **Requests of 128 KiB or more** (region row `large_last` / `large` max): A 262,144; 319,072; 393,216; 417,224; 420,040; 429,752; 452,624 to 456,496 B (nine);
  B 262,144; 319,136; 335,872; 408,893; 409,136; 419,928; 431,416; 452,776 to 459,400 (about 15); 671,744; C 262,144 (also from B's boot).
  `large` live peak 1,400,832 (A, B) and 1,605,632 (L). `large_refused` 0. The zstd 262,144 B request is the known open point (not refused here).
  The lzma md decode of 450 KB is **still seen** (#139's decode in pieces did not remove the 450 KB figures).

## 2. Expected values

| Expected | L | A | B | C |
| --- | --- | --- | --- | --- |
| Refused 0 | PASS | PASS | PASS | **FAIL** (88) |
| Escapes 0 | PASS | PASS | PASS | **FAIL** (88) |
| `rust_outside` 0 | PASS | PASS | PASS | **FAIL** |
| Stacks outside 0 | PASS | PASS | PASS | PASS |
| Foreign PASS | PASS | PASS | PASS | PASS |
| No stack overflow | PASS | PASS | PASS | PASS |
| Every save done | - | PASS | PASS | PASS |
| Region peak < 8,000,000 B | PASS | PASS | PASS | PASS |
| Mutexes/condvars flat | PASS from cycle 6 (61/8 then 66/9) | | | |
| Internal RAM within 1 KB after cycle 1 | **PASS** (-100 B) | | | |
| Region leftovers flat | **FAIL** (+268 blocks, +37 KB) | | | |
| ETA at most 2 equal in a row | - | PASS (0) | PASS (0) | no `eta` rows |

## 3. ETA

| Start | Rows | Longest equal run | First estimate vs real left | Error by phase (mean / worst) |
| --- | ---: | ---: | --- | --- |
| A cold | 20 | **0** | 98 s vs 98 | consensus -5 / -7, certs -4, microdescs +5 / 19, relay_connect -3 |
| B cold, load | 57 | **0** | 343 s vs 340 | consensus +4 / 15, certs +8, **microdescs +47 / 101**, relay_connect -10 |

No plateau (#138's 26 equal values and 65,535 "blocked" rows are gone); B's microdescriptor phase overestimates the time left by up to 101 s.
Warm starts: first boot READY 36.0 s, L's restarts 35.1 s.

## 4. L: the leak trace

15 times `torarenastop` on the first boot, each to READY; all rc 0, `intact` 1, `threads_alive` 0, `not_wiped` 0. After each stop (internal free from the
`after_wipe` row; mutexes/condvars live after the stop; `tls` made / freed; Rust heap = blocks / Tor block bytes in the region at the next start):

| Cycle | Internal free after stop | Internal lowest | Region left: blocks / bytes | Rust heap blocks / bytes | Mutexes / condvars | TLS tables made / freed |
| ---: | ---: | ---: | --- | --- | --- | --- |
| 1 | 254,012 | 242,132 | 430 / 32,824 | 502 / 37,776 | 61 / 8 | 17 / 11 |
| 2 | 253,944 | 241,316 | 477 / 38,024 | 548 / 42,488 | 61 / 8 | 28 / 22 |
| 3 | 253,944 | 241,316 | 490 / 40,500 | 560 / 45,000 | 61 / 8 | 39 / 33 |
| 4 | 253,944 | 241,316 | 497 / 40,332 | 569 / 44,824 | 61 / 8 | 50 / 44 |
| 5 | 253,944 | 241,316 | 530 / 44,732 | 602 / 49,196 | 61 / 8 | 61 / 55 |
| 6 | 253,912 | 238,740 | 555 / 51,548 | 627 / 56,052 | 66 / 9 | 75 / 69 |
| 7 | 253,912 | 238,740 | 563 / 50,540 | 635 / 55,008 | 66 / 9 | 86 / 80 |
| 8 | 253,912 | 238,740 | 596 / 53,612 | 668 / 58,084 | 66 / 9 | 97 / 91 |
| 9 | 253,912 | 238,740 | 602 / 55,348 | 672 / 59,816 | 66 / 9 | 108 / 102 |
| 10 | 253,912 | 238,740 | 611 / 55,360 | 683 / 59,784 | 66 / 9 | 119 / 113 |
| 11 | 253,912 | 238,740 | 644 / 61,148 | 714 / 65,628 | 66 / 9 | 130 / 124 |
| 12 | 253,912 | 238,740 | 652 / 61,072 | 724 / 65,488 | 66 / 9 | 141 / 135 |
| 13 | 253,912 | 238,740 | 661 / 66,400 | 733 / 70,824 | 66 / 9 | 152 / 146 |
| 14 | 253,912 | 238,740 | 692 / 69,224 | 764 / 73,688 | 66 / 9 | 163 / 157 |
| 15 | 253,912 | 238,740 | 698 / 69,904 | 770 / 74,376 | 66 / 9 | 174 / 168 |

- `tls` keys without a destructor 3, spilled 0, foreign-freed 0, most turns at a thread's end 4, late sets 0 in every row. Tables made minus freed stays **6** (live tables of
  tasks still there). The wrap holds on the board: the condvar leak of #138 (+9 per cycle) is gone; the step at cycle 6 (+5 mutexes, +1 condvar) is a one-time change.
- Internal RAM no longer falls (-1,036 B per cycle in #138). The lowest value fell once, at cycle 6, 2.6 KB: a transient low, not a leak.
- Region leftovers and Tor's Rust heap blocks still grow by about 20 blocks (about 2.5 KB) per cycle, and so does the Rust heap after the start
  (502 to 770 blocks). The owner is not the Thread handles, the mutexes or the condvars. Not examined further here (no code changes).
- `torwipe` while Tor runs: **refused** (rc 259, 8 threads alive, 0 B wiped).

## 5. Archive

Not built: C's refusals and escapes (Tor fault, recorded), region leftovers not flat, requests of 128 KiB or more not gone. 0.127.0 stays pinned.

## 6. Boots and ledger

| Ledger | Run | Boot |
| --- | --- | --- |
| 215 | t140a | install r139a `--hold`, `comreset`, warm (L runs t140b on this boot) |
| 216 | t140c | A: `sdformat16`, cold |
| 217 | t140d | B: `sdformat16`, cold, load (C = t140e on this boot, 15:07 request) |

COM8 was left on **main's normal image (r113a), installed with `--hold`** (identity, 32 MiB flash, `nvs_keep`, phy_init, core NVS unchanged). Guard state and eFuses
untouched; cold starts cleared only the desk card's stored directory. Time used: about 1 h 21 min.
