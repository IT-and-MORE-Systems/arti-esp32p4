# #135 - Code only: save after a refresh, ETA without plateau, tor-main stack, foreign row definition

Time limit: 1 hour 15 minutes wall clock. When reached, stop, commit what you have and report.
This session writes code and runs host tests only. No board, no COM8, no COM14. No archive.

Branch feat/one-region (draft PR #42, head db0b863 or later); commit there. No merge.

## Context (#134 on the desk board with r133a; docs/engineering/134-board-r133a-results.md)

- Passed: region peak below 8,000,000 B in every case (highest 7,538,660 B), 0 refused, 0 escapes, rust_outside 0,
  stacks outside 0, warm start from a 2 h old save READY 55.4 s, wipe and restart, new stacks without overflow.
- C: a refresh under load was applied (two diff updates, READY again) but no dir_saved, dir_save_* or md_wait row
  came in 26 minutes. #132's C saved only after about 20.5 minutes.
- ETA in cold starts: eta_s stood at 34 s for up to 20 rows of 5 s (100 s) during the consensus download under load,
  then jumped to 482 s with 173 s left; the first estimate is far too low (47 s with 353 s left).
- tor-main at 16 KiB: most used 6,112 B; 6,112 x 2.62 = 16,013, 2 % under the stack.
- foreign: every exact reading was 0; 9 to 38 % of rows were inexact because Tor was allocating in all 64 tries.

## Steps

1. Save after a refresh: find on the host why no save follows an applied refresh (save check decision, the md wait
   and its 300 s limit, the save/refresh phase lock, the card gate). Fix it so the save follows a refresh within a
   few minutes, with every check as before. Host test: a refresh with a diff followed by the save, under the #127
   concurrency.
2. ETA: no plateau in any phase. When the progress rate is not usable, the estimate must still move (grow with
   elapsed time without progress, shrink with progress), and the first estimate of a cold start must come from the
   measured phase times of a cold start under load, not from the old warm-based constants. The uncertain flag stays.
   Host test: replay the eta inputs of #134's A, B and E (from board-134.json) and show no run of more than 2 equal
   values while the real time left changes, and the error per phase.
3. tor-main stack: 20 KiB under SIMPLEGO_TOR_STACKS_133.
4. foreign row: keep the exact reading; define the row's verdict as "0 in every exact row, inexact rows counted",
   and document why the region cannot receive foreign allocations by construction (#131), with the host test
   reference. Do not add a pause of Tor's threads.
5. Host tests: the #130 to #133 tests, the new tests, side-by-side suite (0 differences), regression suite #103 to
   #134 run serially, tor-dirmgr, tor-consdiff, tor-dirclient.
6. Build the desk lab image r135a (settings as r133a, tor-main 20 KiB) and stop. Do not flash.

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- Public headers only additive. The SimpleGo core stays read only.
- No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the repo, logs,
  reports or prompts.
- Lab features never in the archive's default path.
- experiments/arti-p4-warm/upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch stays where
  it is.
- No software installs on the PC without asking Sascha first.
- Privacy check on the diff before every push.
