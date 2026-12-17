# #132 results: board series for r131a (#130, #131), all of Tor in one region of 8,000,000 B

COM8 only (COM14 not touched), 2026-12-17, local time UTC+1. Image **r131a** of [#131](131-region-closed-results.md)
(SHA-256 `f8180d92fac7dfa70d6dcb492fe93710d1a34573cc9b8d92e14d9ac277b897b3`, checked before the install; region
8,000,000 B). No code changes: runner [`series132.py`](../../experiments/arti-p4-desk/series132.py), summarizer
[`sum132.py`](../../experiments/arti-p4-desk/sum132.py), the boot ledger's cap raised by 6 in `run092.py`. Evidence:
[`board-132.json`](../../experiments/arti-p4-desk/evidence/board-132.json) (sizes, counts and times only).
1 MB = 10^6 bytes.

## Result

| | |
| --- | --- |
| Cases | A, D, C, B, W, E ran. No panic, no unexpected boot |
| Saves | **4 of 4 done** (A, C, B, E), no `dir_save_error` |
| Region peak | **Below 8,000,000 B in every case**, highest **7,690,960 B** (margin 309,040 B, D's boot with C's refreshes) |
| Allocations refused, escapes | **Not met.** A's save (549,328 B), E after READY (539,968 B) and C's boot (3 requests) did not fit in the region and were served outside it. So was one on the install's first boot, which ended **BLOCKED 6** (section 3) |
| `rust_outside` 0 | **Not met.** 200 B in 10 blocks outside the region on every boot from the first row on (208 B in 11 at first), more while an escape lives |
| Stacks outside 0 | **Met**, every row of every case |
| `foreign` 0 | **Met in every reading with Tor idle**; readings taken while Tor allocates go both ways (section 2, note) |
| W: stop, wipe, start | **All met**: 7,958,068 B wiped in 210 ms, `not_wiped` 0, `intact` 1, `torwipe` refused while Tor ran, next start READY |
| Archive 0.131.0 | **Not built** (expected values not met). 0.127.0 stays pinned |

## 1. The cases

Region peak is `peak_boot` (heap overhead and fragmentation included; per boot, so C shares D's boot and W shares B's).
Largest free block: the lowest value in any row of the run. Overhead: the highest `heap_meta` (TLSF) and the highest
`frag_permille` (1000 - 1000 * largest free / free) of the run's rows. Refused / reserve / escapes: the boot's counters
at the end of the case.

| Case | Run | READY / refresh time | Saved | Region peak | **Margin** | Largest free, lowest | Overhead: meta / frag | Refused | Reserve crossings | Escapes | Internal RAM lowest | `task_wdt` | Card files, peak |
| --- | --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **A** cold, no load | t132b | **111 s** after `torgo` | yes, 25 s after READY | 7,265,136 | **734,864** | 434,176 | 19,076 B / 732 | **1** ¹ | **1** | **1** (557,056 B) ¹ | 207,048 | 0 | 2 |
| **D** warm from A's save | t132c | **32.8 s** after boot | - | 6,157,620 | **1,842,380** | 1,769,472 | 16,064 B / 333 | 0 | 0 | 0 | 217,864 | 0 | 2 |
| **C** refresh, load, 1st wait | t132d | no newer consensus in 18 min: **INCONCLUSIVE** | - | 6,157,620 | 1,842,380 | 1,769,472 | 18,508 B / 398 | 0 | 0 | 0 | 196,940 | 0 | 2 |
| **C** refresh, load, 2nd wait | t132e, t132f | diff applied, update **556 s**; READY **895 s** after the request | yes, about 20.5 min after the request ² | 7,690,960 ³ | **309,040** | 311,296 | 21,012 B / 797 | **3** ³ | **3** ³ | **3** (786,432 B) ³ | 188,148 | 0 | 2 |
| **B** cold, load | t132g | **334 s** after `torgo` | yes, 250 s after READY | 7,209,160 | **790,840** | 589,824 | 22,140 B / 747 | 0 | 0 | 0 | 177,020 | 3 | 2 |
| **W** stop, wipe, start | t132h | **33 s** after `torarenastop` | - | 7,209,160 (B's boot; 6,132,536 for the second start) | 790,840 | 622,592 | 21,576 B / 747 | 0 | 0 | 0 | 177,020 | 0 | 2 |
| **E** cold, load, second | t132i | **369 s** after `torgo` | yes, 241 s after READY | 7,097,044 | **902,956** | 294,912 | 22,016 B / 720 | **1** ⁵ | **1** | **1** (540,672 B) ⁵ | 178,576 | 6 | 2 |

¹ Both first appear in the save's `dir_saved` row: the start itself had none. The request was 549,328 B.

² The update's own save waited its 301 s for 5 microdescriptors (`md_wait` [5, 301183, 15, 1]). It had not finished when
the plan's 1,095 s wait ended and was found 57 s into a second look at the same boot. `save_heap.peak` 5,671,268.

³ Counters of D's boot. One refusal, one crossing, one escape (551,920 B) and the 7,690,960 B peak happened **between
the two waits, 17:27 to 18:05, while no capture was open** (Tor running, no request from us; what it was doing is not
recorded). The other two refusals, crossings and escapes (229,376 B together) happened during the second wait, in
which two diff updates ran (556 s and 106 s, the second with `alloc_failed` 2). 106,496 B were live outside the region
at one point; all of it had been freed by the end of t132f.

⁵ Not during the start: both first appear after READY, in the rows before `dir_saved`. The request was 539,968 B.

"Refused" counts a request the region could not serve. All of them were under 1 MiB, so by #130's rule each was then
served from the device's PSRAM heap and counted as an escape.

## 2. Expected values

| Expected | A | D | C | B | W | E |
| --- | --- | --- | --- | --- | --- | --- |
| Escapes 0 | **FAIL** (1) | PASS | **FAIL** (3) | PASS | PASS | **FAIL** (1) |
| Nothing refused | **FAIL** (1) | PASS | **FAIL** (3) | PASS | PASS | **FAIL** (1) |
| `rust_outside` 0 | **FAIL** | **FAIL** (200 B) | **FAIL** | **FAIL** (200 B) | **FAIL** (200 B) | **FAIL** |
| Stacks outside 0 | PASS | PASS | PASS | PASS | PASS | PASS |
| `foreign` 0, Tor idle | PASS | PASS | PASS | - ⁴ | PASS | PASS |
| `foreign` 0, every row | INCONCLUSIVE | INCONCLUSIVE | INCONCLUSIVE | INCONCLUSIVE | INCONCLUSIVE | INCONCLUSIVE |
| Save done | PASS | no save | PASS | PASS | no save | PASS |
| Region peak < 8,000,000 B | PASS | PASS | PASS | PASS | PASS | PASS |

⁴ B's idle reading is W's first row (same boot, before the stop): 0.

**Note on `foreign`.** It is computed as all block bytes minus Tor's block bytes minus Tor's stacks. Every `torarena`
reading with Tor idle is 0. Rows printed while Tor runs are sometimes not 0, in both directions (from -656 B to
+19,668 B in this series). Negative values cannot be foreign blocks, so the figures look like counters read at
different moments; that is an inference, and the rows cannot exclude a short-lived foreign block. Recorded as
INCONCLUSIVE.

**Note on `rust_outside`.** The 200 B in 10 blocks are there before Tor's start begins and stay after every stop; they
do not grow in a clean case. This series does not show what they are.

## 3. The install's first boot: BLOCKED 6

Not one of the named cases, recorded as measured. After the `--hold` install the card still held #128's last save,
about 5 hours old. The warm start from it loaded the directory, built a circuit at 24.9 s, fetched on, and stopped with
**BLOCKED, reason MEMORY (6) at 55.4 s** (`tor_failed`: "the start needs a larger free memory block"):

- region peak 7,536,572 B, largest free block down to 901,120 B
- 1 request refused (806,320 B), 1 reserve crossing, 1 escape (819,200 B), 806,520 B of Rust heap outside at the worst
- no Tor stack outside; internal RAM lowest 220,340 B; no task-watchdog report

No fix and no retry: the case was stopped there, and A's cold start replaced the stored directory. A warm start from a
save this old was not run again.

## 4. Case W

On B's running boot (t132h), `torarenastop`, then `torwipe`.

| | |
| --- | --- |
| Stop | rc 0, 1,447 ms |
| Wipe | rc 0, **7,958,068 B wiped in 210 ms**, 3,768 B of heap words kept (314 free blocks), **`not_wiped` 0, `intact` 1**, `threads_alive` 0, `escaped_live` 0 |
| `region_left` | **399 blocks, 33,008 B**, no stack. The row lists the first 64 sizes: 12 B x 30, 16 B x 6, 20 B x 14, 24 B x 4, 28 B, 32 B x 2, 52 B, 64 B, 68 B, 72 B, 128 B, 224 B x 2 (small statics, as #131's table expects; the other 335 sizes are not printed) |
| Next start | `start_rc` 0, **READY** 33 s after the command, `starts` 2, `used_at_start` 36,904 B (first start: 2,316 B), its peak 6,132,536 B |
| `torwipe` while Tor runs | **refused**: rc 259, `threads_alive` 8, 0 B wiped, 11 ms. Tor stayed READY (`torstatus` afterwards: `tor_ready` true), the region's figures unchanged |

## 5. Stack high-water marks (report only)

The fewest bytes ever free per Tor thread over all runs of the series (`SG131 tor_stacks`, sampled with the region
rows, so a thread that lived only between rows is missing). No stack is resized from these.

| Thread | Stack | Fewest bytes ever free | Most used |
| --- | ---: | ---: | ---: |
| `tor-dirpre` | 49,152 | 35,176 | 13,976 |
| `tor-dirsnap` | 204,800 | 189,408 | 15,392 |
| `tor-dirsnap` | 49,152 | 35,332 | 13,820 |
| `tor-dirsnap` | 12,288 | 9,956 | 2,332 |
| `tor-main` | 49,152 | 43,060 | 6,092 |
| `tor-rt` | 204,800 | 42,580 | 162,220 |
| `tor-rt` | 32,768 | 25,888 | 6,880 |
| `tor-rt` | 12,288 | 9,872 | 2,416 |

One `tor_stacks` row (E, t132i) held one entry with an unreadable name and an impossible stack size (1,868,708,408 B). It is
left out of the table; it looks like the census read a task record that was going away, which this series did not examine.

## 6. Boots (budget 3 cold, 3 warm)

| Ledger | Run | What | Booked |
| --- | --- | --- | --- |
| 197 | t132a | r131a's first boot (`comreset` after the `--hold` install): warm from #128's save, BLOCKED 6 | warm 1 |
| 198 | t132b | A: `sdformat16`, `torphone warm 12288`, `torgo` | cold 1 |
| 199 | t132c | D: warm start from A's save | warm 2 |
| - | t132d, t132e, t132f | C: console sessions on the running board, requested 17:08 and 18:05 | - |
| 200 | t132g | B: as A, under the load | cold 2 |
| - | t132h | W: on the running board, restart of Tor in the same boot | - |
| 201 | t132i | E: as B | cold 3 |
| - | - | r113a installed with `--hold` (no boot) | - |

**5 boots on r131a: 3 of 3 cold, 2 of 3 warm**, no boot loop.

## Checks

| Check | Result |
| --- | --- |
| Image SHA-256 before the install | PASS |
| Cold starts to READY | PASS, 3 of 3 |
| Warm starts to READY | PASS for D (and W's restart in the same boot); **FAIL** for the first boot from a 5-hour-old save (BLOCKED 6) |
| Saves | PASS, 4 of 4 (A, C, B, E) |
| Refresh under load applied | PASS on the second wait; first wait INCONCLUSIVE (no newer consensus) |
| Region peak below 8,000,000 B | PASS, every case |
| No allocation refused, no escape | **FAIL** (first boot, A's save, C's boot, E after READY) |
| `rust_outside` 0 | **FAIL** (200 B standing; more during escapes) |
| Tor stacks outside the region 0 | PASS |
| `foreign` 0 | PASS with Tor idle; INCONCLUSIVE while Tor runs |
| #131: wipe after a stop, refusal while running, usable for the next start | PASS |
| Internal RAM never below 100 KB | PASS (lowest 177,020 B) |
| Privacy check on the diff before the push | PASS (`privacy092.py`, base `e342283`, private folders 086, 088, 090, 092, 095, 101, 116 and 122): 0 failures |

## Follow-ups (named, not done)

- A single request of about 550 KB during or around a save or refresh does not fit in the fragmented region (549,328 B
  in A's save, 551,920 B in C's boot, 539,968 B in E) although the peak is below 8,000,000 B. This is what stands between r131a and
  "nothing refused".
- A warm start from a save some hours old ran the region out (806,320 B refused, BLOCKED 6).
- The 200 B of Rust heap outside the region: find the 10 blocks, or decide that "`rust_outside` 0" excludes them.
- `foreign` cannot be judged while Tor runs until its three terms are read at one moment.

**COM8:** r113a (main's normal image) written and verified with `--hold`; it runs at its next reset or power-on.

Time: 16:58 to 18:57 (about 1 h 59 min, of it about 37 min waiting for the second refresh window) of the 2 h 30 min.
