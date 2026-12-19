# #142 - Code only: 32 KiB chunks instead of 64 KiB, zones off, tags on

Time limit: 1 hour wall clock. When reached, stop, commit what you have and report.
This session writes code and runs host tests only. No board, no COM8, no COM14. No archive.

Branch feat/one-region (draft PR #42, head 8438151 or later); commit there. No merge.

## Context

#141 ([results](141-zones-tags-leak-results.md)):

- Host replay of #140 C: two zones reduce refusals (62 to 45 over 6 runs) but never reliably to 0; with 32 KiB or
  16 KiB save chunks, 0 refusals in all 24 runs, one zone or two.
- The 64 KiB requests are most likely the save's chunk in p4-tor `dirflash.rs`; other 64 KiB buffers exist since #122
  to #125 (CardWriter and CardReader buffers, the md spool pieces, the LZMA page windows, the save's index pieces).
- r141a's bootloader hash differs from r139a's (305a1124 vs df75ee85), not examined.

## Steps

1. Change every chunk or buffer of 64 KiB that Tor allocates while running (save chunks, card writer and reader
   buffers, spool and decode pieces, index pieces, any other found by a search for 64 KiB constants) to 32 KiB,
   keeping alignment rules (card DMA alignment of #137) and every check unchanged. List each site changed with its
   old and new size and the expected card time cost (measured on the host where possible).
2. Zones off in the lab image (the code stays, Kconfig default off). Caller tags (#141) and the left_new / left_group
   rows stay on.
3. Host replay of #140 C with the new chunk sizes and one zone: 0 refusals in every seed and split assumption. Other
   host tests: the #130 to #141 tests, side-by-side suite (0 differences), regression suite #103 to #141 run serially,
   tor-netdir, tor-dirmgr, tor-consdiff, tor-dirclient.
4. Explain the bootloader hash difference between r139a and r141a (build input, timestamp, config); the board
   installer must not change the bootloader unless it is identical in function.
5. Build the desk lab image r142a (settings as r139a, zones off, tags on) and stop. Do not flash.

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- Public headers only additive. The SimpleGo core stays read only.
- No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the repo, logs,
  reports or prompts.
- Lab features never in the archive's default path.
- `experiments/arti-p4-warm/upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch` stays where it
  is.
- No software installs on the PC without asking Sascha first.
- Privacy check on the diff before every push.

## Report back, short

The sites changed, the replay result, the bootloader explanation, host test results, r142a path and hash, time used.
