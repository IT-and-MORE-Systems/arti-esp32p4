# #106 results: Tor's PSRAM gap on the Phone

Assignment: [#106](106-psram-gap.md). COM8, core `2b814e1` (read only). Runs:
[`evidence/runs-106.json`](../../experiments/arti-p4-desk/evidence/runs-106.json). 5 of the 6
granted bootstraps (ledger 65 to 69); every boot is counted, including the restart after the abort of
t106fw (69). 70 is unused.

**Step 0**: PR #23 merged with merge commit `b37e1b8f` (parents `044156cc`, main before, and
`0fb705dc`, the PR head).

**Result: the gap is not closed.**

| Phone budget for Tor's heap (19f) | During the start | At rest |
| --- | --- | --- |
| Available | 8.35 MB | 6.2 MB |
| Warm start needs | 11.76 MB (**short by 3.4 MB**) | 8.36 MB (**short by 2.2 MB**) |
| Cold start needs | 17.0 MB, 18.0 MB with the first save (**short by 8.7 to 9.7 MB**) | 8.24 MB (**short by 2.0 MB**) |

XIP off would add **5.6 MB** to both columns (item 2), giving 13.96 and 11.8 MB. The warm start would
then fit with about 2.2 MB to spare, or about 1 MB once Tor's PSRAM thread stacks are counted. The
cold start would still be 3.0 MB short (4.1 MB with the save). These are estimates, not run.

## 1. Arti's second consensus read (PASS)

- **Cause.** `DirMgr::bootstrap` loads the directory from the cache (`load_directory`, which takes the
  preloaded text). Its download loop then starts over with a new consensus state that loads and
  parses the same consensus again, from the slot. On the board that parse runs at idle priority while
  the start goes on, so the text stays for about 24 s.
- **Fix (tor-dirmgr, lab).** The download loop goes on from the state the cache load ended in, with
  every check of that load done, and may download from then on. A switch restores the old way.
- **Board.** Arti now counts the consensus as usable once instead of twice. Tor's heap at Tor ready
  fell from 11.19 MB (#105) to **7.99 MB (−3.2 MB)**. The warm start peak fell only a little:
  **11.76 MB** against 12.04 to 12.05 MB, because the peak lies earlier in the bootstrap. Warm at
  rest: 8.36 MB (#105: 7.81 MB, one run each: INCONCLUSIVE). Cold: start peak 17.0 MB, 18.03 MB
  with the first save, 8.24 MB at rest. These match #103.
- **Host.** Warm peak 15.96 to 12.91 MB, heap at ready 12.50 to 9.80 MB. Cold unchanged (18.3 MB).
  Suites pass: tor-dirmgr 53, tor-netdoc 102, p4-tor sgtor 22, store_103, lend_105.

## 2. Code in PSRAM (measured, not decided)

| | r106a, XIP on (now) | r106x, XIP off |
| --- | --- | --- |
| PSRAM heap | 27.94 MB | **33.55 MB (+5.61 MB)** |
| Lowest free PSRAM (warm) | 13.86 MB | 19.47 MB |
| First circuit (Tor ready) | 14.4 s | 14.9 s |
| Relay online | 22.6 s | 28.3 s |
| Stored directory read and parse | 335 ms and 3.53 s | 339 ms and 3.30 s |
| Directory phases: certs, microdescs | 8.2 s, 13.6 s | 10.0 s, 14.2 s |

- ESP-IDF has no split: XIP from PSRAM is one switch for the whole image (`CONFIG_SPIRAM_XIP_FROM_PSRAM`).
- XIP off frees the whole image's copy in PSRAM. In exchange, code runs through the flash cache:
  while flash is written (NVS, OTA), every task that runs code from flash waits.
- The times are one run each and differ by less than this board's usual spread: INCONCLUSIVE. The
  relay-online time depends on the onion connection.

## 3. Peak top 10 after item 1

| Start | Largest blocks at the peak |
| --- | --- |
| Warm (11.76 MB) | parsed microdescriptors held for Arti 2.23 MB, store index 1.19 MB, 1.06 MB (load), then 0.61 MB and smaller (netdir tables, download buffers). The large blocks are 4.6 of the 11.76 MB; the rest is many small allocations of the netdir. |
| Cold (17.0 MB) | consensus text 3.57 MB (kept until the first save), store index 1.19 MB, 1.06 MB, 0.64 MB and smaller |

- **Cut made.** The router list is reserved once from a count of `r` lines instead of doubling
  (tor-netdoc, lab; parsing unchanged). Host and board: no measurable change of the peak, because
  the doublings do not fall on the peak.
- **Not cut, as candidates.** Hand the parsed microdescriptors to Arti in chunks (−2 MB warm, at
  most). Save texts to the SD card while the cold start downloads, so the cold peak no longer holds
  the 3.6 MB consensus and 4.7 MB of microdescriptors until the first save. Neither is built.

## 4. Fit test (FAIL)

- **Warm (t106fw).** PSRAM free was cut to 8.35 MB plus a 1.5 MB margin, with the start ceiling at
  8.35 MB. The load of the stored directory alone took Tor's heap to 8.63 MB at 4.4 s, which already
  misses by 0.3 MB. With Tor's thread stacks, which are PSRAM but not heap, only 283 KB were left.
  Tokio could not create a worker thread, and Rust **aborted** instead of stopping cleanly with
  BLOCKED. One restart followed, counted as 69; it was a normal boot, not a loop.
  - **Fix built, not run.** With a start ceiling, the session now stops with BLOCKED (MEMORY) before
    it builds the runtime if the ceiling is already crossed or PSRAM cannot hold the runtime's stacks.
- **Cold.** Not run: by item 1 it misses by about 8.7 MB, and the same abort cause would have spent
  a restart beyond the budget (stop rule).
- **At rest.** Measured 8.24 to 8.36 MB against 6.2 MB. Not enforced on the board; doing so would
  invite an abort.

## 5. Cancel stops Arti's bootstrap (PASS, host)

- `client::until_stopped` drops the guarded future as soon as stop is set. The session uses it for
  the clock probe, the join of the load at boot and Arti's bootstrap.
- On a stop the runtime is waited for 0.2 s, not 3 s.
- Host test `stop_106` passes. The host twin stopped a cold bootstrap at 1.5 s within 4 ms and a
  warm one within 48 ms; the lent block was empty afterwards.
- No board run of a reclaim (budget).

## 6. New circuits on the board (PASS)

On the running board (t106c, no restart), `tornewcirc` gave this sequence:
- `sgtor_new_circuits` returned 0;
- the phase went to RECONNECTING after 0.36 s, then back to READY 11.4 s later;
- `reconnects` stayed 0;
- open circuits went from 5 to 1, built new.

## What is left for the Phone (decisions, not mine)

- Warm start: 3.4 MB short during the start and 2.2 MB at rest. With XIP off it would fit (estimate),
  at the cost of code running from flash.
- Cold start: 8.7 MB short, 3.0 MB with XIP off. It needs the texts saved during the download (a
  larger change).
- Alternatively the Phone's UI or Tor's start sequence could leave Tor more PSRAM.

## Package

- Archive **0.106.0**: 63,366,032 bytes, SHA-256 `b6fe6b36…c01b`. It contains items 1, 3 and 5 and
  the stop before the runtime. The Phone link check passes with it.
- The desk image with the stop before the runtime (r106b) is built, not installed. The board runs
  r106a.
- `lab106.patch` changes tor-dirmgr (the download loop goes on from the loaded state), tor-netdoc (the
  list hint), p4-tor (`until_stopped`, host-twin switches) and adds the test `stop_106`.

