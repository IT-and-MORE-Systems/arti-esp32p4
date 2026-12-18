# #141 - Code only: two zones inside the region, caller tags for large requests, second small leak

Time limit: 2 hours wall clock. When reached, stop, commit what you have and report.
This session writes code and runs host tests only. No board, no COM8, no COM14. No archive.

Branch feat/one-region (draft PR #42, head cfe3fa2 or later); commit there. No merge.

## Context

#140 on the desk board, r139a ([results](140-board-r139a-results.md)):

- Leak fix of #139 proven: internal RAM -100 B over 15 cycles, mutexes and condvars flat.
- Still growing per stop/start cycle: region leftovers about 20 blocks (430 to 698 blocks, 32,824 to 69,904 B over
  15 cycles) and Tor's Rust heap blocks (502 to 770).
- C (save after a refresh under load): 88 requests of 65,536 B refused and served outside (`rust_outside` up to
  412,948 B) while the region had more than 0.5 MB free but its largest free block fell to 58,368 B. Fragmentation,
  not shortage.
- On the board, requests of 452,624 to 459,400 B still appear nine or more times per cold start although #139
  changed the md decode on the host; a live block of 1,400,832 B (A, B) and 1,605,632 B (L) is unexplained; a
  262,144 B zstd buffer appears in every case.
- Host censuses in #137 and #139 did not match the board. From now on the board names the caller of every large
  request.

## Steps

1. Caller tags: for every request of 64 KiB or more in the region, record a short caller identity (two or three
   return addresses) and its size and lifetime in a board row; add a script that resolves the addresses against the
   image's ELF. Also report the owner of the largest live block in each row. Lab rows only; the archive keeps only
   counters.
2. Two zones: split the region into a large zone and a small zone, both inside the one region (total unchanged at
   8,000,000 B), each its own heap under Tor's capability. Requests at or above a size threshold go to the large
   zone, the rest to the small zone. Derive the threshold and the zone sizes from #140's captures (peak of concurrent
   large buffers, peak of small objects, with margins) and state them. Define what happens when a zone is full (fall
   back to the other zone, counted; BLOCKED 6 only on a real shortage of the whole region). The wipe covers both
   zones. Keep every guarantee of #130/#131 (no foreign allocation, stacks and sync objects as now).
3. Second small leak: from #140 L's rows (block sizes left per cycle) find what Tor's Rust heap keeps per cycle
   (about 20 blocks) and fix it. Host test where possible; say what only the board can prove.
4. Host test: replay #140 C's allocation pattern (sizes and order from the captures, as close as possible) against
   one zone and against two zones; show the 65,536 B requests refused with one zone and served with two.
5. Host tests: the #130 to #139 tests, the new tests, side-by-side suite (0 differences), regression suite #103 to
   #140 run serially, tor-netdir, tor-dirmgr, tor-consdiff, tor-dirclient.
6. Build the desk lab image r141a (settings as r139a, two zones on, caller tags on) and stop. Do not flash.

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- Public headers only additive. The SimpleGo core stays read only.
- No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the repo, logs,
  reports or prompts. Code addresses from the image's own ELF in rows are fine.
- Lab features never in the archive's default path.
- experiments/arti-p4-warm/upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch stays where
  it is.
- No software installs on the PC without asking first.
- Privacy check on the diff before every push.

Results: [141-zones-tags-leak-results.md](141-zones-tags-leak-results.md).
