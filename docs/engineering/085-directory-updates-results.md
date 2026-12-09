# Engineering Communication #085 — Directory updates fit: diffs work, the 4 h warm soak passes

**4 h warm soak: PASS.** Run `e5-soak1` started warm, ran 4 h 01 min on one boot (reset reason 1, no reconnect, no panic, no watchdog line). 50 of 50 streams passed (25 exit, 25 onion); one needed the application retry after 5 s (exit stream 31, right after the second WLAN loss). Both WLAN losses recovered in 2.5 s. Three real directory updates succeeded, all diffs, 0 failed allocations. Board bootstraps used: 16 of 30.

Targets: 3 of 5 met. Settled heap, warm peak and warm internal RAM are met. The diff-update peak, cold internal RAM and the warm start time are missed (table 2).

## 1. Before and after (#083 → #084, board, live Tor)

| | #083 cold / warm | #084 cold | #084 warm |
|---|---|---|---|
| Tor heap peak until ready | 20.1 / 24.8 MB | 18.9–19.0 MB | 13.4–13.7 MB |
| Tor heap settled, after a snapshot save | 19.0 / 18.7 MB | 10.9–11.0 MB | 10.2–10.8 MB |
| Lowest free PSRAM / lowest largest block | 8.05 / 7.73 MB; warm 2.85 / 1.67 MB | 7.49–7.56 / 7.47–7.60 MB | 10.7–11.1 / 9.96 MB (soak: 8.03 / 5.24 MB, see below) |
| Internal RAM above idle Wi-Fi, peak | 59.4 / 37.8–42.3 KB | 47.5–48.5 KB | 32.3–44.8 KB (soak 46.0 KB) |
| Start to ready | 48–53 s / 34.6–34.9 s | 53.4–55.4 s | 35.1–35.9 s (36.3–36.4 s in two later runs) |

Between an update and the next snapshot save (600 s later) the heap stands at 13.9–14.7 MB, because the new text is held in RAM until it is saved. After the save it is back at 10.2–10.5 MB.

## 2. Targets

| Target | Result | |
|---|---|---|
| Settled heap ≤ 11 MB | 10.2–10.8 MB warm, 10.9–11.0 MB cold | met |
| Warm start peak ≤ 16 MB | 13.4–13.7 MB (to ready) | met |
| Diff update peak ≤ 19 MB | **20.1 MB** in the update window (includes the snapshot save that follows) | **missed by 1.1 MB** |
| Internal RAM above idle Wi-Fi ≤ 45 KB | warm 32–44.8 KB, **soak 46.0 KB, cold 47.5–48.5 KB**, full update with streams 56 KB | **missed** (cold, soak) |
| Warm start ≤ 35 s | **35.1–35.9 s** | **missed by 0.1–0.9 s** |

## 3. Directory updates (board)

| Run | Kind | Bytes | Duration | PSRAM free before | Largest before | Lowest | Free after | Failed allocs | Streams in window |
|---|---|---|---|---|---|---|---|---|---|
| e2-full1, first update (base 13 h old) | diff | 183,959 | 58.9 s | 14.95 MB | 13.37 MB | 7.81 MB | 13.69 MB | 0 | stream bursts (run marked FAIL, see section 5) |
| e2-full1, forced full on the warm running board | **full** | 3,569,023 | 27.7 s | 13.65 MB | 3.60 MB | 6.40 MB | 13.67 MB | 0 | stream bursts (run marked FAIL, see section 5) |
| soak update 1 (t = 56 min) | diff | 23,671 | 28.9 s | 17.85 MB | 9.96 MB | 8.03 MB | 18.02 MB | 0 | 0 |
| soak update 2 (t = 104 min) | diff | 24,647 | 30.3 s | 17.92 MB | 13.11 MB | 8.03 MB | 17.96 MB | 0 | 1 ok |
| soak update 3 (t = 156 min) | diff | 23,455 | 30.5 s | 17.82 MB | 13.89 MB | 8.03 MB | 17.96 MB | 0 | 1 retried, ok |

Diffs are 0.7 % of a full consensus. The PC twin (A3) applied real diffs of 40,392 B (old store) and 33,975 B (new store), verified by Arti's unchanged checks (`evidence/a3-diff-084.json`). The soak's first update row (requests = 0) is the cache load at start, not a download; it is marked `cache_load` in `runs-084.json`. The 8.03 MB low point comes from the snapshot save inside the window. The window peak of 20.1 MB is the same save: the sampled heap before it is at most 14.7 MB. Which part of the save is the 5 MB is not attributed yet.

## 4. What changed

- **Diff digest.** Arti 0.49.0 hashed the consensus up to the newline before `directory-signature`. Tor caches index diffs by the digest through the token (with its space), so they never found one and always sent 3.57 MB. The fix hashes through the token; a fixed-vector test fails on the old code. The digest is recomputed from the text on load from flash. Draft upstream report and patch: `experiments/arti-p4-warm/upstream/` (not submitted; Sascha decides).
- **Text out of PSRAM.** After a committed snapshot the store keeps only locators into the slot (`SGTDIR03`). The consensus is read from flash only as a diff base. Legacy slots (`SGTDIR02`, `SGDIRC1`) still load and are migrated before bootstrap; this was needed because the first warm run on a legacy slot ran out of memory during the diff (e1-warm1).
- **No big block at runtime.** Downloads are chunked with `try_reserve_exact`, a failed or oversized download is retried, flash reads go in 2 KB pieces. A full consensus on a warm running board worked (e2).
- **Warm start.** Arti loads microdescriptors in hash order, which cost one flash job per text (186–256 s). They are now sorted by flash position and read in 64 KB runs (109 reads instead of 8,739). Tor's path rules and checks are untouched.
- **Small items.** `esp_reset_reason` is printed at every boot. The runner reconnects after a serial loss without moving DTR or RTS. Streams get one application retry after 5 s; the first failure stays on record.

## 5. Other runs

- **E3:** one cold start, then five warm starts with the same Guards: all passed (warm ready 35.1–35.9 s, Guards matched).
- **E4:** reset during a directory write at chunks 4, 2 and 5. The older slot stayed valid each time, and the following start passed.
- **Failed runs kept on record:** e1-warm1 (out of memory with legacy text in RAM, fixed by the migration), e2-full1 and e3-warm1 (a single remote stream reset or TLS EOF; the retry was added afterwards). The image label `c5` holds the binary of `c4`; the build for `c5` failed, and all E3b/E4/E5 runs used `c6`.

## 6. Flash method and wear

Install writes bootloader, partition table and app only; `nvs` and `phy_init` are kept, there is no chip erase and no eFuse change. `tor_state` and `tor_dir` were erased only for the cold runs. A snapshot writes one slot of about 6.1 MB (94 chunks of 64 KiB, header last, readback 3.7 s) in 53–63 s; text is stored uncompressed so it can be addressed. With one change per hour (24 saves a day, alternating two slots) each sector sees 12 erases a day, about 22 years at 100,000 cycles; the written volume is about 147 MB a day. The longest flash job was 0.43 s.

## 7. Still open

1. **Diff-update peak 20.1 MB (target 19):** the snapshot save after an update. Writing the slot straight from the old slot plus the new texts, without staging, is the next step.
2. **Internal RAM 46 KB (soak) and 47.5–48.5 KB (cold):** the cold figure is the readback after a save. Not attributed per task yet.
3. **Warm start 35.1–35.9 s:** about 33 s of it is CPU work on stored text (parse and signature checks); not weakened.
4. **Shrink candidates** (host twin, settled 12.7 MB; see `evidence/heap-by-type-084.json`): microdescriptors 5.2 MB; relay entries 4.7 MB (a 2.49 MB Vec with about 1.2 MB growth slack, `shrink_to_fit` is a candidate); store index 1.2 MB (a compact array); circuits and channels 1.05 MB; buffers 0.46 MB. Not built.
5. **Upstream:** the digest report states the diff result of this run (diff of 23.5–184 KB applied and verified). Not submitted.

## Notes added 2026-12-09 (review in [#086](086-smp-over-tor.md))

The report above is unchanged. These two points add to it.

1. **Diff digest test vectors: confirmed.** Both fixed vectors of the digest fix were recomputed independently in the review and are correct.
2. **Accept-Encoding: the board asks for deflate only.** This changed in #084 and is listed in the lab README, but not in this report. Since #084 the board's directory requests carry `Accept-Encoding: deflate, identity` instead of Arti's usual list with `x-tor-lzma` and `x-zstd`. Reason: the xz decoder can need a dictionary of up to 16 MiB and the zstd decoder up to 2 MiB, in one block each, which a fragmented PSRAM next to the running client may not have; deflate needs a 32 KiB window. Cost: every directory cache the board asks (its Guards and the fallback directories) can see this header, and it differs from a standard Arti or C Tor client, so it marks the board as an unusual client to those caches. Whether the board can accept xz and zstd again like a standard client is measured in [#087](087-smp-over-tor-results.md).
