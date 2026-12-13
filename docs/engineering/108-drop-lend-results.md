# #108 results: the lend path is removed

Assignment: [#108](108-drop-lend.md). No board run, no bootstrap.

**Step 1**: PR #25 merged with merge commit `55e3f5ce` (parents `6d3f2129`, main before, and
`d1109e06`, the PR head).

## Removed (not compiled out)

- Component: `sg_tor_lend.c`, the lender, reclaim callback and lend counters in
  `simplego_tor_start.h`, the take and give-back calls, the lend exports of the Rust service.
- Lab (`lab108.patch`): the arena in the allocator, the download buffer hook, the start buffers of
  the directory loader, `P4TOR_LEND` of the host twin, the test `lend_105`.
- Desk app: `lendsim.c`, `torreclaimat`, `lendreclaim`; `lendagain` is now `torstart`.
- Kept: the start ceiling, `sgtor_release_start_memory`, `sgtor_start_cancel` (now declared in
  `simplego_tor_start.h`; before it was reached only through the reclaim), new circuits, status v2.

**For the Phone, breaking:** `simplego_tor_set_lender` and `simplego_tor_lend_stats` no longer exist,
and Tor never calls `lend_return`. A Phone build that still calls them does not compile.

## Checks

| Check | Result |
| --- | --- |
| NEVER test (12), now also: no lending and no struct in the start header | PASS |
| p4-tor: sgtor 22, store_103, stop_106, stop_load_107, xz_099, sha3_098 | PASS |
| tor-dirmgr lib (53) | PASS |
| tor-dirclient lib | 21 pass, `decomp_xz_bad` FAILS (fails since before #105 too; not looked into) |
| Archive **0.108.0** (63,352,736 bytes, SHA-256 `d68ef6c6…d37b`), no lend symbol | PASS |
| Phone link check with 0.108.0 | PASS (build only) |
| Desk image | builds; first attempt FAILED (my edit had removed the fit-test declarations in `app.c`) |

Memory and timing were not measured: without a lent block the start path is the one of the runs
without it, but the two download buffers and the slot read buffers are allocated as before #105:
INCONCLUSIVE until a board run.

## Correction to #107

`stop_load_107`, which #107 names as covering the second part of the fix, was **missing from
`lab107.patch`** (left out of the export list): the test ran in the lab but was not in the repository.
It is in `lab108.patch`.

The briefing the assignment names (`phone-tor-comm-023.md`) was not found in the briefings folder.
