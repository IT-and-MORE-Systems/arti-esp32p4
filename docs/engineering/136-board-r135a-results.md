# #136 results: board series for r135a (#135)

COM8 only (COM14 not touched), 2026-12-18, local time UTC+1, 08:56 to 09:51. Image **r135a** of
[#135](135-save-eta-stack-results.md) (SHA-256 `a626f8dcad322a57e16632e2cd0fd87897d07908e337557049d33c36e9d2d2db`,
checked before staging and the install; region 8,000,000 B, tor-main 20 KiB). No code changes: runner
[`series136.py`](../../experiments/arti-p4-desk/series136.py) (plans `refresh` with a start wait and `leak` added),
summarizer [`sum136.py`](../../experiments/arti-p4-desk/sum136.py) (`dir_save_deferred` row counted; #135's foreign
verdict), the boot ledger's cap raised by 4 in `run092.py`. Evidence:
[`board-136.json`](../../experiments/arti-p4-desk/evidence/board-136.json) (sizes, counts, times, thread names only).
1 MB = 10^6 bytes.

## Result

| | |
| --- | --- |
| Cases | O (first boot), A, C, B, D, L all ran in the assigned order. No panic, no stack overflow, no unexpected boot, no boot loop |
| Region peak | **Below 8,000,000 B in every case**, highest **7,354,516 B** (the A/C boot), margin 645,484 B |
| Refused, escapes, `rust_outside` | **0 in O, A, B, D, L. FAIL in C**: one request of **244,116 B refused** at READY after the refresh (`warmup_end`; region largest free block 249,856 B, below the 262,144 B reserve), one escape of 245,760 B (live to the end), `rust_outside` 1 block of 244,116 B. #134: 0 in every case |
| Stacks outside | 0 in every case |
| Foreign verdict (#135) | **PASS in every case**: 0 in every exact row (O 26, A 28, C 96, B 51, D 18, L 70 exact rows), inexact rows counted: 8, 22, 13, 37, 5, 35 |
| Every save done | **Met**: A 44 s after READY, B 252 s after READY, C 742 s (12 min 22 s) after the refresh's READY (18 min 14 s after the request) |
| ETA never more than 2 equal values | **Met**: longest run 0 (A, B, O) or 1 (D, L). Error size in section 4 |
| Leak check, RAM after cycle 5 within 2 KB of cycle 1 | **FAIL**: internal RAM free after READY falls 2.1 KB per cycle, **-8,512 B** from cycle 1 to cycle 5 (section 5) |
| `torwipe` while Tor runs | **Refused** (rc 259, 8 threads alive, 0 B wiped), Tor stayed running |
| Archive 0.135.0 | **Not built** (C's refusal and escape, the leak check). 0.127.0 stays pinned |

## 1. The cases

Region peak is `peak_boot` (per boot; C shares A's boot, L shares D's). All cases: `foreign` verdict PASS, task-watchdog
reports counted in column `wdt`, card files peak 2 in every case.

| Case | Run | READY / refresh | Saved | Region peak | **Margin** | Largest free, lowest | Refused / escapes / `rust_outside` | Internal RAM lowest | wdt |
| --- | --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| **O** first boot, warm from the card (#134's last save) | t136a | READY 67.1 s | not waited | 7,072,620 | **927,380** | 704,512 | 0 / 0 / 0 | 210,120 | 0 |
| **A** cold, no load | t136b | READY **101.1 s** after `torgo` | **yes, 44 s** after READY | 6,961,204 | **1,038,796** | 770,048 | 0 / 0 / 0 | 205,008 | 0 |
| **C** refresh, load, request 09:05:53 | t136c | dir update at the request, **READY again 352 s** later | **yes, 742 s after READY** (1,094.6 s after the request) | 7,354,516 | **645,484** | 249,856 | **1 / 1 / 244,116 B in 1 block** (FAIL) | 186,736 | 0 |
| **B** cold, load | t136d | READY **345.1 s** after `torgo` | **yes, 252 s** after READY | 7,239,316 | **760,684** | 262,144 | 0 / 0 / 0 | 177,596 | 8 |
| **D** warm from B's save | t136e | READY **38.0 s** after boot | no save due | 5,902,088 | **2,097,912** | 1,835,008 | 0 / 0 / 0 | 216,260 | 0 |
| **L** five stop/wipe/start cycles on D's boot | t136f | each to READY | - | 5,929,764 | **2,070,236** | 1,703,936 | 0 / 0 / 0 | 211,752 | 0 |

- **`dir_save_deferred` rows: none in any case** (the #135 filter never put a due save off). C's save came 742 s after
  READY without a deferred, `md_wait` or error row; why it took 12 min after the refresh was not examined (no code change).
  Measured from the refresh's READY (about 09:11:45) it is inside the 15 min asked; measured from the request it is 18 min.
- **C's window**: A's consensus was valid-after 08:00 local; the 09:00 consensus came with the refresh, request at
  09:05:53 (inside 5 to 25 min past). One wait, no second wait needed.
- **C's refusal**: the request (244,116 B, tag `warmup_end`) came at ms 585,666, right after the refresh's READY, with the region at
  7,354,516 B peak and fragmentation 914 permille. The largest free block (249,856 B) was above the request but below
  request plus the 262,144 B reserve, so it was refused and went outside the region, where it stays live (245,760 B). Recorded as
  measured, in Tor's code path; not fixed. C's save and refresh both completed afterwards, nothing failed on the board.
- B's 8 task-watchdog reports: the idle task starved under the #115 load (#134: 6).

## 2. Expected values

| Expected | O | A | C | B | D | L |
| --- | --- | --- | --- | --- | --- | --- |
| Refused 0 | PASS | PASS | **FAIL** (1) | PASS | PASS | PASS |
| Escapes 0 | PASS | PASS | **FAIL** (1, 245,760 B) | PASS | PASS | PASS |
| `rust_outside` 0 | PASS | PASS | **FAIL** (244,116 B) | PASS | PASS | PASS |
| Stacks outside 0 | PASS | PASS | PASS | PASS | PASS | PASS |
| Foreign verdict | PASS | PASS | PASS | PASS | PASS | PASS |
| No stack overflow | PASS | PASS | PASS | PASS | PASS | PASS |
| Save done | not waited | PASS | PASS (within 15 min of the refresh's READY) | PASS | no save due | - |
| Region peak < 8,000,000 B | PASS | PASS | PASS | PASS | PASS | PASS |
| Internal RAM after cycle 5 within 2 KB of cycle 1 | | | | | | **FAIL** (-8,512 B) |

## 3. Stack high-water per Tor thread

Fewest bytes free over the series (`SG131 tor_stacks`), used = size - free.

| Thread | Stack | Fewest free | Most used |
| --- | ---: | ---: | ---: |
| `tor-main` | **20,480** | 14,360 | 6,120 (x 2.62 = 16,034: 22 % margin) |
| `tor-dirpre` | 36,864 | 29,248 | 7,616 |
| `tor-dirsnap` | 36,864 | 22,784 | 14,080 |
| `tor-dirsnap` | 12,288 / 12,292 | 9,952 | 2,336 |
| `tor-dirsnap` | 204,800 | 189,376 | 15,424 |
| `tor-rt` | 204,800 | 42,576 | 162,224 |
| `tor-rt` | 32,768 | 25,844 | 6,924 |
| `tor-rt` | 12,288 | 9,936 | 2,352 |

No stack overflow, no guard fault in the series. tor-main's 20 KiB keeps the mark where #134 had it.

## 4. ETA

`eta_s` against the real time left to the start's READY row. "Unchanged" is the longest run of consecutive rows with the same value.

| Start | Rows | Unchanged | First estimate (real left) | Error per phase (shown minus real left; mean) |
| --- | ---: | ---: | --- | --- |
| O warm (old card) | 11 | 0 | 26 s (55) | stored -22 s, certs -18, first circuit +3, relay +12 |
| **A cold, no load** | 19 | **0** | 343 s (91) | consensus **+252 s**, certs +139, microdescs +77, relay +37 (the cold table is the loaded one; the unloaded start took 91 s here) |
| **B cold, load** | 57 | **0** | **346 s (333)** | clock +13, consensus **+12**, certs +10, microdescs **+48**, first circuit -7, relay **-6**; 31 rows `uncertain` |
| D warm | 5 | 1 | 27 s (25) | stored +8, certs +12, relay +11 |
| L cycle 1 to 5 (warm) | 5, 6, 6, 6, 6 | 1, 0, 0, 0, 0 | 27 (24), 29 (25), 31 (30), 28 (26), 30 (28) | stored +8 to +11, relay +10 to +13 |

The plateau of #134 (6, 20 and 19 rows at 34 s) is gone: no run longer than 1 in any start. The loaded cold start follows within
about 5 % in the consensus phase and 15 % over the whole start; the unloaded cold start (A) is 2.8 to 3.7 times too high at the
start (the table carries the loaded timing). Error size does not block the archive.

## 5. L: leak check on D's boot

Five times `torarenastop` (stop, wipe, start in the same boot) to READY. Internal RAM from the `mem` row after each READY
(free / lowest ever / largest block, bytes), region figures from `SG131 region_wipe` / `region_left` of each stop.

| | Internal RAM free | Lowest | Largest block | Wipe (B, ms) | `region_left` blocks / bytes |
| --- | ---: | ---: | ---: | --- | --- |
| Before cycle 1 (D's READY) | 225,000 | 216,260 | 163,840 | - | - |
| After cycle 1 | 222,676 | 216,260 | 155,648 | 7,966,772 in 205 | 368 / 26,092 |
| After cycle 2 | 220,488 | 216,260 | 155,648 | 7,960,548 in 207 | 424 / 31,164 |
| After cycle 3 | 218,400 | 215,960 | 155,648 | 7,958,792 in 206 | 442 / 32,320 |
| After cycle 4 | 216,284 | 214,728 | 155,648 | 7,875,188 in 204 | 475 / 115,392 |
| After cycle 5 | **214,164** | 211,752 | 147,456 | 7,951,604 in 205 | 508 / 38,540 |

Every wipe: rc 0, `not_wiped` 0, `intact` 1, `threads_alive` 0, `escaped_live` 0. **Internal RAM free after cycle 5 is 8,512 B
below cycle 1 (limit 2,048 B): FAIL.** The loss is steady: -2,188, -2,088, -2,116, -2,120 B per cycle; the lowest ever and the
largest internal block fall with it. The region's leftover blocks grow too (368 to 508, +140), though its bytes stay near 26 to
39 KB (cycle 4: one 80 KB block left over). Source not examined (no code change). The last cycle took 32 s from stop to READY.
`torwipe` while Tor runs: **refused**, rc 259, 8 threads alive, 0 B wiped, 10 ms; Tor stayed READY (tor_state 4).

## 6. Boots

| Ledger | Run | What | Booked |
| --- | --- | --- | --- |
| 207 | t136a | O: first boot after the `--hold` install (`comreset`), warm from the card | warm 1 |
| 208 | t136b | A: `sdformat16`, `torphone warm 12288`, `torgo` (C on this boot) | cold 1 |
| - | t136c | C: refresh on A's boot | - |
| 209 | t136d | B: as A under the load | cold 2 |
| 210 | t136e | D: warm start from B's save (L on this boot) | warm 2 |
| - | t136f | L: five restarts in the same boot, `torwipe` | - |
| - | - | r113a installed with `--hold` (no boot) | - |

**4 boots on r135a: 2 of 2 cold, 2 of 2 warm.** The cold starts cleared only the desk card's stored directory; no guard state touched.

## 7. Archive

Not built. Expected values failed on C (refused, escape, `rust_outside`) and L (internal RAM after cycle 5). Where C's save,
ETA, foreign verdict and the stacks held, the first two are Tor-side findings recorded as measured. 0.127.0 stays pinned;
`docs/integration-phone.md` unchanged.

## Follow-ups (named, not done)

- C: a 244,116 B request at READY after a refresh found 249,856 B largest free (reserve 262,144 B): refused and escaped. Needs
  the refresh's fragmentation (914 permille) looked at, or the reserve rule for fallible requests.
- L: 2.1 KB of internal RAM lost per stop/start of Tor; and a growing count of leftover region blocks. Find which owner keeps
  it (the Rust side's internal allocations, FreeRTOS objects of the stopped threads).
- A's ETA: the cold table is the loaded one; an unloaded start is 3 times over at the start.

**COM8:** r113a (main's normal image) written and verified with `--hold`; it runs at its next reset or power-on.

Time: 08:50 to about 09:55 (about 1 h 05 min) of the 2 h.
