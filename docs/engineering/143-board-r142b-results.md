# #143 results: board series for r142b (#142)

COM8 only (COM14 not touched), 2026-12-18, local time UTC+1, about 22:35 to 23:50 (about 1 h 15 min of the 2 h). Image **r142b**
(SHA-256 `9ffcafb6d6b3a84a14d324bc2ac8c64b595e817a9c6213d5094d29cd26a478ee`, checked before staging and after staging, installed with `--hold`;
settings as r139a, zones off, caller tags on, save chunk 16 KiB, other pieces 32 KiB). No code changes: runner
[`series143.py`](../../experiments/arti-p4-desk/series143.py) (from `series140.py`: label r142b, L = 10 cycles), summarizer
[`sum143.py`](../../experiments/arti-p4-desk/sum143.py) (adds the SG141 rows `tag_site`, `zones`, `left_new`, `left_group` per boot),
tags resolved with `tags141.py` against r142b's ELF. Boot ledger cap 221 (217 before, **221 after**). Captures stay private. 1 MB = 10^6 bytes.

## Result

| | |
| --- | --- |
| Boots | 4 (install/first boot, one warm start, A cold, B cold); L and C ran inside boots. No panic, no stack overflow, no boot loop |
| **O** | **PASS.** Warm start from #140's save: READY in 71.0 s. The old slot (`SGTDIR04`, generation 2, slot 1, 10,038 microdescriptors, 2,303,988 B stored, streamed) was read and used; the old compact file (18 blocks of 64 KiB, 1,131,464 B) was checked (4 ms) and **offered**; `rejected` empty. The next save (generation 3, slot 0) wrote 147 chunks of 32 KiB (`SGTDIR05`) and a compact file of 35 blocks (1,130,435 B, `SGTCMP20`); the following warm start (extra, 38.2 s) read both: slot generation 3, compact 35 blocks offered, `rejected` empty |
| Region peak | Below 8,000,000 B in every case, highest **7,310,184 B** (O/L boot), margin 689,816 B |
| **C** | **FAIL on a Tor fault: refused 5 (36,864 B each, raw largest block 36,556 B), escaped 5 (184,320 B), `rust_outside` max [184,320, 5, 184,320].** Recorded, not fixed. The save finished 14.1 min after the request |
| L | Internal RAM flat, mutexes/condvars flat, TLS wrap holds, `torwipe` while Tor runs refused. **Region leftovers still grow: 445 to 605 blocks over 10 cycles** (known small leak) |
| Archive 0.142.0 | **Not built** (C refused and escaped). 0.127.0 stays pinned |

## 1. The cases

| Case | Run | READY / refresh | Saved | Region peak | Margin | Largest free, lowest | Refused / escapes / `rust_outside` | Stacks outside | Foreign | Internal RAM lowest | wdt reports | Card-file peak |
| --- | --- | --- | --- | ---: | ---: | ---: | --- | --- | --- | ---: | ---: | ---: |
| O (first boot, warm from r139a's files) | t143a | READY 71.0 s (boot ms 69,080) | yes, 31.6 s save (about 100 s into Tor's run) | 7,310,184 | 689,816 | 507,904 | 0 / 0 / 0 | 0 | PASS (23 exact rows) | 238,716 | 0 | 2 |
| L (same boot, 10 stop/wipe/start) | t143b | each restart READY, 35.2 s last | - | 7,310,184 (boot peak) | 689,816 | 606,208 | 0 / 0 / 0 | 0 | PASS | 238,716 | 0 | 2 |
| warm start (extra, new files) | t143c | READY 38.2 s | no save needed | 5,910,796 | 2,089,204 | 1,900,544 | 0 / 0 / 0 | 0 | PASS | 240,992 | 0 | 2 |
| A cold, no load | t143d | READY **104.6 s** after `torgo` (boot ms 137,699) | **yes, 52.1 s after READY** | 7,066,496 | 933,504 | 655,360 | 0 / 0 / 0 | 0 | PASS | 236,968 | 0 | 2 |
| C refresh under load (on A's boot) | t143e | request 23:05:40 (5 to 25 min past the hour: yes), `dir_update` at ms 308,016, READY again at ms 852,210 (**544 s**; #140: 124 s) | **yes, 844 s (14.1 min) after the request** | 7,300,996 | 699,004 | **35,840** | **5 / 5 / [184,320, 5, 184,320] FAIL** | 0 | PASS (59 exact rows, 0 nonzero) | 220,268 | 0 | 2 |
| B cold, load | t143f | READY **388.7 s** after `torgo` (boot ms 427,790) | **yes, 316.1 s after READY** | 6,921,988 | 1,078,012 | 737,280 | 0 / 0 / 0 | 0 | PASS (61 exact rows) | 216,784 | **6** (36 lines) | 2 |

`tor_failed`, `dir_save_error`, `dir_save_deferred`: none in any run. C's refresh was a diff (35 requests); the new consensus's save used generation 2 slot 1,
145 chunks, `saved.ms` 250,482 (readback 19,269 ms). The refusals came during C's refresh and save; every refused size is **36,864 B (32 KiB + 4 KiB)**, not 64 KiB:
the 64 KiB refusals of #140 are gone, a 36 KiB one replaced them (largest free block fell to 35,840 B with 7.3 MB live). Not resolved to a caller (section 3).

## 2. Expected values

| Expected | O | L | A | C | B |
| --- | --- | --- | --- | --- | --- |
| O reads old files, reaches READY | PASS | | | | |
| Refused 0 / escapes 0 / `rust_outside` 0 | PASS | PASS | PASS | **FAIL** (5 / 5 / 184,320) | PASS |
| Stacks outside 0, foreign PASS, no stack overflow | PASS | PASS | PASS | PASS | PASS |
| Every save done | PASS | - | PASS | **PASS (14.1 min, within 15)** | PASS |
| Region peak < 8,000,000 B | PASS | PASS | PASS | PASS | PASS |
| Internal RAM flat over L | | **PASS** (252,872 to 252,812 B free, lowest 238,716 constant) | | | |
| Region leftovers flat | | **grows** (known): +160 blocks over 10 cycles (445 to 605); bytes 92,900 to 52,284 (cycle 1 is inflated by the first boot), +12 KB from cycle 2 on (see below) | | | |

C is the failure of this series: it does not meet "refused 0 and escapes 0". Every other expected value holds, so no archive.

## 3. L: the leak trace (10 cycles on the first boot, all rc 0, `intact` 1, `threads_alive` 0, `not_wiped` 0)

| Cycle | Internal free after stop | Lowest | Region left: blocks / bytes | Rust heap blocks / Tor block bytes after start | Mutexes / condvars | TLS made / freed |
| ---: | ---: | ---: | --- | --- | --- | --- |
| 1 | 252,872 | 238,716 | 445 / 92,900 | 517 / 97,460 | 66 / 9 | 20 / 14 |
| 2 | 252,812 | 238,716 | 489 / 40,080 | 559 / 44,200 | 66 / 9 | 31 / 25 |
| 3 | 252,812 | 238,716 | 498 / 40,840 | 568 / 44,968 | 66 / 9 | 42 / 36 |
| 4 | 252,812 | 238,716 | 505 / 42,016 | 577 / 46,236 | 66 / 9 | 53 / 47 |
| 5 | 252,812 | 238,716 | 540 / 45,260 | 611 / 49,448 | 66 / 9 | 64 / 58 |
| 6 | 252,812 | 238,716 | 546 / 46,136 | 618 / 50,324 | 66 / 9 | 75 / 69 |
| 7 | 252,812 | 238,716 | 557 / 49,500 | 627 / 53,716 | 66 / 9 | 86 / 80 |
| 8 | 252,812 | 238,716 | 592 / 52,752 | 664 / 56,924 | 66 / 9 | 97 / 91 |
| 9 | 252,812 | 238,716 | 596 / 52,132 | 666 / 56,336 | 66 / 9 | 108 / 102 |
| 10 | 252,812 | 238,716 | 605 / 52,284 | 674 / 56,432 | 66 / 9 | 119 / 113 |

Cycle 1 includes what the O boot's start left (92,900 B); from cycle 2 on about +9 blocks and +1 to 3 KB per cycle on average (about +16 blocks, about +1.3 KB per cycle over cycles 2 to 10),
as in #140 (+20 blocks). `torwipe` while Tor runs: **refused** (rc 259, 0 B wiped). TLS made minus freed stays 6.

**What each start left (`left_new` / `left_group`, resolved):** per start 315 to 326 blocks, 18.8 to 24.7 KB in 5 to 7 groups (the first 434 / 90,853 B).
By resolved caller: about 280 to 335 blocks of 2 to 5,120 B (about 13 to 25 KB) and about 28 blocks of 100 to 104 B (about 2.8 KB), both resolving only to
`large_made (sg_tor_arena.c:532)`, the allocator's own tag function, so **not to a Tor function**; 2 to 4 blocks of 22 B at `region_realloc (sg_tor_arena.c:649)`; once or twice a 100 B block at
`<std::sys::pal::unix::sync::mutex::Mutex>::init`, `pthread_mutexattr_settype (pthread.c:848)` or `__wrap_pthread_cond_init (sg_tor_sync.c:159)` (one block each, not growing);
the rest (3 blocks of 64 B, a few of 8 B) have no frame outside the allocator. **Owner of the leak: not resolved to a function.** The leftovers are many small blocks (mean about 60 B), allocated through
the Rust allocator shim; the stack scan found no return address of Tor code (see below).

## 4. Caller tags (requests of 64 KiB or more, newest row per site; site numbers are per boot)

| Boot | Task | Resolved function | Size max (n) | Longest life |
| --- | --- | --- | --- | --- |
| O | tor-dirsnap (site 7) | no frame outside the allocator | 119,460 B (622) | 32,315 ms |
| O | tor-dirpre (0) | unresolved | 504,009 B (27) | 209 ms |
| O | tor-rt (3, 4) | unresolved | 408,524 B (48); 671,744 B (47) | 46,677 ms; 2,194 ms |
| O | tor-dirsnap (6) | `large_made (sg_tor_arena.c:532)` | 110,592 B (1) | live |
| O | tor-dirsnap (9) | `region_realloc (sg_tor_arena.c:649)` | 98,304 B (1) | 101 ms |
| L | tor-dirpre (0) | unresolved | 519,657 B (307) | 231,173 ms |
| L | tor-main (1) / tor-rt (2) | unresolved | 204,800 B (22 / 33) | 227,909 / 202,047 ms |
| L | tor-rt (3) / (4) | unresolved | 408,524 B (310); 671,744 B (462) | 185,176 ms; 42,431 ms |
| A | tor-rt (2) / (4) | unresolved | 459,400 B (167); 671,744 B (77) | 46,498 ms; 43,409 ms |
| A | tor-dirsnap (9) | unresolved | 119,460 B (599) | 34,291 ms |
| A | tor-rt (5, 8) | `large_made` / `region_realloc (sg_tor_arena.c:635)` | 116,000 B; 131,072 B (1 each) | 432 / 64 ms |
| C | tor-dirsnap (9) | unresolved | **119,556 B (1,204)**, 10 live | **256,871 ms** |
| C | tor-rt (2) / (4) | unresolved | 459,400 B (171); 671,744 B (85) | 779,670 ms; 319,566 ms |
| C | tor-dirsnap (3, 11) | unresolved | 95,816 B (22); 81,920 B (7) | 55 ms; 8,380 ms |
| B | tor-dirsnap (3) | unresolved | 119,556 B (603) | 291,502 ms |
| B | tor-rt (1) / (2) | unresolved | 671,744 B (262); 116,000 B (46) | 244,541 / 8,958 ms |

**Owner of the largest live block** (`zones` row): 204,800 B from tor-main/tor-rt site 0 or 1 in O, A (before wipe), C and B, age up to 1,197 s (a long-lived table, a startup allocation); 524,288 B from tor-rt site 4 in
L and A after a cancel.

**Caller tags do not resolve:** for the sites above, the return addresses the stack scan found lie in ROM (0x4001xxxx) or in no instruction of the image after a call (e.g. 0x4ff010e2); only the
allocator's own helpers (`large_made`, `region_realloc`) appear as functions. So #141/#142's tag idea works as counting (sizes, counts, lifetimes, tasks) but does not name Tor's functions on the board. Not fixed here (no code changes).
Requests of 64 KiB or more still occur (tor-dirsnap 119 KB, tor-rt 459 KB / 671 KB, the 262,144 B zstd request), as expected by #142's replay.

## 5. Archive

Not built: C refused 5 and escaped 5 (Tor fault, recorded). 0.127.0 stays pinned; no Phone link check, `docs/integration-phone.md` unchanged.

## 6. Boots and ledger

| Ledger | Run | Boot |
| --- | --- | --- |
| 218 | t143a | install r142b `--hold`, `comreset`, warm from #140's files (O); L = t143b on this boot |
| 219 | t143c | extra warm start (new `SGTDIR05` / `SGTCMP20` read) |
| 220 | t143d | A: `sdformat16`, cold; C = t143e on this boot (23:05:40 request) |
| 221 | t143f | B: `sdformat16`, cold, load |

Budget: 2 cold, 2 warm. COM8 was left on **main's normal image (r113a), installed with `--hold`** (identity, 32 MiB flash, `nvs_keep`, phy_init and core NVS unchanged). Guard state and eFuses untouched; cold starts
cleared only the desk card's stored directory. Time used: about 1 h 15 min.
