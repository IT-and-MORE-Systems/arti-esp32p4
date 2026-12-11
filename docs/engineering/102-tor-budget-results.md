# #102 results: the Tor side's memory and flash budget

Assignment: [#102](102-phone-budget-assignment.md). One-page table for the Phone chat:
[102-phone-budget.md](102-phone-budget.md). COM8, core `2b814e1` (read only), Arti lab with
[`lab102.patch`](../../experiments/arti-p4-desk/lab/lab102.patch). Runs:
[`evidence/runs-102.json`](../../experiments/arti-p4-desk/evidence/runs-102.json). 4 of the 4
granted bootstraps (ledger 52).

**Step 0**: PR #20 merged with merge commit `6714efe2` (parents `fb4af99e`, main before, and
`f7c24c8f`, the PR head).

## FAIL, kept as is: three bootstraps lost to a boot loop

The first probe image (r102a) put a `std::sync::Mutex` into the global allocator. On ESP-IDF its
pthread mutex is created on first use, which allocates, which enters the allocator again: a
recursion until the main task's stack overflowed, right after the radio was switched off. The
install, the cold start and the 30 min run (ledger 49, 50, 51) all boot-looped before the network
came up; Tor never started (no `tor_start` row), so no Tor network contact happened. Fixed with a
spin lock that never allocates (r102b). The one bootstrap left (52) was spent on the install of
r102b as the warm start; the 30 min run then ran on the running board without a reset (runner
option `--attach`). **No cold start was measured with the #102 probes**: its figures come from
#101's two cold starts (same code without the new probes; Tor heap peak and lowest free memory are
exact, the split and the top allocations are missing): INCONCLUSIVE for those.

## 1. Runtime (t102w2 warm start, t102s2 30 min: diff update at 5 min, forced full update at 15 min, link loss at 25 min)

| | Tor heap | Lowest free PSRAM | Largest free block | Lowest free internal |
| --- | --- | --- | --- | --- |
| Clock (preload running) | 7.4 MB | 19.0 MB | 18.9 MB | 261 KB |
| Warm start peak | **16.6 MB** | **9.2 MB** | 7.3 MB | 222 KB |
| At rest | 8.0 to 8.2 MB | 17.5 MB | 11.5 MB | 232 to 240 KB |
| Update 1 (diff, 20 s) | window peak 14.8 MB | 11.3 MB (sampled) | 4.1 MB | 192 KB |
| Update 2 (asked full, came as diff: 3 requests, 30 s) | window peak 15.0 MB | 10.9 MB (sampled) | 8.0 MB | 192 KB |
| Link loss 30 s | 7.4 to 7.8 MB | 17.6 MB | 11.5 MB | 232 KB |
| Cold start (#101, two runs) | 17.5 / 18.2 MB | 7.8 / 7.3 MB | 7.2 / 6.6 MB | 114 / 87 KB |

PSRAM heap: 28.06 MB. At rest 10.4 to 10.5 MB are used: Tor 8.0 to 8.2 MB (C heap of the archive
below 0.1 MB), the rest 2.3 to 2.4 MB (the core, the firmware, task stacks in PSRAM, lwIP).
**INCONCLUSIVE: the core's own share** — the desk build has `CONFIG_SG_MEM_TRACK` off (the Phone
has it on), so the core's heap is not counted apart; it is inside these 2.3 to 2.4 MB. The forced
full update was answered with a diff, so a full update during a run is covered only by the cold
starts. Messages during the run: 6 in, 10 out, all once.

**The 10 largest Tor blocks at the warm peak (16.57 MB)**, with the step they were made in:
3.56 MB and 3.54 MB (bootstrap: the consensus text and its parse buffer), 1.19 MB and 1.06 MB
(preload: the parse-ahead tables), then 0.61, 0.54, 0.52, 0.52, 0.41, 0.41 MB (bootstrap). Large
blocks the table could not follow: 0. At rest 24 large blocks hold 4.2 MB.

**Stacks** (lowest free bytes after 32 min; stack size where known): Tor: `sg92tor` 28.0 KB free
of 48 KB (PSRAM), `torstat` 5.2 KB of 6 KB, Rust threads (all named "main" on the board, PSRAM):
192 KB free (a 200 KB Tokio thread), 44, 42, 42, 39 KB free (48 KB threads), two at 10 KB free
(size unknown): INCONCLUSIVE which thread is which. Core: `net_task` 29.8 KB free (PSRAM),
`pq_crypto` 67.8 KB free (PSRAM), the app on `main` 27.3 KB free of 32 KB (internal). Desk and IDF
tasks: `sg92evt` 5.3 KB, `sg92con` 4.6 KB, `flashown` 2.7 KB, `sg92mem` 2.5 KB, `ipc0/1` 0.7 KB free.

## 2. Static

Image 5.60 MB; Tor archive 4.30 MB (code 3.57 MB, read-only data 0.71 MB, internal RAM 19 KB);
by symbol: Arti 1.15 MB, runtime and std 1.11 MB, TLS 0.24 MB, crypto 0.22 MB, serde/time/tracing
0.22 MB, lab and transport 0.12 MB, decompression 0.07 MB, 0.83 MB not attributed (generic and
compiler code). The core with wolfSSL, libsodium, sntrup761 and zstd: 0.67 MB. With
SPIRAM_XIP_FROM_PSRAM the code and read-only data are copied to PSRAM at start: the PSRAM heap is
28.06 MB of 32 MiB, i.e. **5.49 MB for code, 4.28 MB of it Tor**. Directory: tor_dir 16 MiB, two
slots of 8 MiB; a slot holds 6.1 MB and each save writes 6.1 MB. Guard state: 14.4 KB of a
256 KiB NVS partition. The Phone's 16 MB flash cannot hold today's 16 MiB of slots.

## 3. Shrink options

See the table in [102-phone-budget.md](102-phone-budget.md). Measured: the consensus text is
already freed by the snapshot save (3.58 MB); the microdescriptors of a stored slot compress from
4.26 to 0.77 MB with deflate level 4 (0.66 MB with xz), so a slot would hold about 2.1 MB and two
slots fit a 5 MiB partition. The rest is estimated: one consensus copy at the warm start
(-3.5 MB peak), freeing the preload tables after ready (up to -2.3 MB peak), one slot with
recovery (-8 MiB flash, a failed save costs a cold start), slots on the SD card (-16 MiB flash),
a release build without lab code and rows (-0.3 MB), memquota 4 MiB (no saving at rest).
