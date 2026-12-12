# #107 results: the repaired fit test

Assignment: [#107](107-fit-test.md). COM8, core `2b814e1` (read only). Runs:
[`evidence/runs-107.json`](../../experiments/arti-p4-desk/evidence/runs-107.json). **4 of the 4 granted
boots used** (ledger 70 to 73). Items 3 (XIP-off numbers) were **not run**.

**Step 0**: PR #24 merged with merge commit `6d3f2129` (parents `b37e1b8f`, main before, and
`b16f1692`, the PR head).

**What r106b actually does.** It does not count Tor's thread stacks against the ceiling. It stops with
BLOCKED before the runtime starts if PSRAM cannot hold the runtime's thread stacks. The image
installed here, r107a, is r106b's Tor archive plus two desk commands (`torcancelat`, a fit margin).

**Boots.** Opening COM8 right after the flash reset the board again: 70 (install, cut off about 1 s
later, before the network) and 71. Every `install` run so far very likely booted twice this way, and
only one was counted.

## 1. Fit test, warm, 8.35 MB (item 2): FAIL

Same setup as t106fw (ceiling 8154 KB, margin 1536 KB).

- **The repair works as far as it goes**: BLOCKED (memory) at 4.6 s, before the runtime, no network
  connection, no abort there.
- **Then the board aborted anyway**, about 4 s later: `memory allocation of 940032 bytes failed`.
  One restart followed (73), a normal boot that reached ready; no loop.
- **Cause.** BLOCKED left the boot-time load threads (preload and microdescriptor parse) running. They
  kept allocating into the reserved memory: Tor's heap went from 6.47 MB after the release to 8.02 MB.
  The memory was not given back.
- **Fixed in code, not run.** BLOCKED and the cancel now stop those threads and wait for them before
  releasing (`dirflash::stop_load_and_wait`, `lab107.patch`). Host suites pass; no test covers this
  path (INCONCLUSIVE).

## 2. Fit tests with the XIP-off estimate (item 3): NOT RUN

16.8 MB during the start and 14.7 MB at rest are an **estimate**. Boot budget used up.

From #106's measured peaks (not a test): the warm start (11.8 MB heap plus about 1.1 MB thread
stacks) would fit 16.8 MB with about 3.9 MB to spare. The cold start (17.0 MB heap, 18.0 MB at the
first save, plus stacks) would miss by about 1.3 to 2.3 MB.

## 3. Cancel on the board (item 4): PASS for stopping and giving back, slower than the host

Run on a running board, no boot: Tor stopped, started again in process (warm), cancelled after
`dir_certs` (Tor heap 9.31 MB).

| After the cancel request | |
| --- | --- |
| Arti stopped (`start_stopped`) | 2.9 s |
| `sgtor_start_cancel` returned (rc 0) | 3.2 s |
| Tor heap below 0.5 MB | 4.4 s (0.10 MB 5 s later) |
| PSRAM free | 26.46 MB, as before the start |

The host measured 4 to 48 ms. On the board the bootstrap only notices the stop between stretches of
synchronous work, and it went on into `dir_microdescs` first. **The 3 s reclaim deadline is not met
by the stop itself** (`sgtor_start_cancel` uses 2.4 s internally). The lent block returns when it is
empty, independent of this; no block was lent in this run: INCONCLUSIVE for the lend path.

A first cancel in boot 71 (buffered from the port open) was not recorded.

## Package

Archive **0.107.0** (63,368,760 bytes, SHA-256 `44edf652…b538`) with the stop-and-wait fix; the Phone link
check passes. No desk image with the fix
is installed: the board runs r107a.
