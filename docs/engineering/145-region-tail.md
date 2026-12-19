# #145: activity labels, save after the old directory is gone, lower refresh peak, leak owner

Code and host tests only (no board, no COM8, no COM14, no archive). Time limit 1 h 45 min.
Branch `feat/region-tail` from `main` (8906fb00, archive 0.142.0); draft PR, no merge.

## Context (#143, r142b, [results](143-board-r142b-results.md))

- After a refresh under load, 5 requests of 36,864 B were refused (raw largest block 36,556 B) and
  served outside the region; the save came 14.1 min after the request. Earlier rounds refused
  64 KiB (#140) and 244 KiB (#136): shrinking chunks only moves the refused size, because during a
  refresh the old and the new directory are both live and the region is nearly full.
- The caller tags of #141 do not resolve on this chip (ROM addresses, or no call before them).
- Small region leak: leftovers 445 to 605 blocks over 10 cycles, about 320 small blocks (mean about
  60 B) per start, resolved only to the allocator shim. Internal RAM flat.

## Steps

1. Activity labels instead of return-address tags: Tor's code sets a current activity at its phase
   boundaries, per thread; the region's allocator records per activity requests, bytes, live
   blocks, live bytes, peak, and the activity and size of every refused request. Lab rows only;
   the archive keeps counters only. Cheap enough for a full board series.
2. Save after a refresh: only after the previous directory has been released and the region's
   free space and largest block are above stated thresholds; otherwise put off with a
   `dir_save_deferred` row naming the reason, and retried. Never while old and new are both live.
3. Refresh peak: from the host replay of #140/#143 C, find what is live while the new directory
   is built and swapped, and lower the peak. Every check exactly as stock. Host peak before/after.
4. Leak owner: with the labels, which activity leaves blocks after a stop; fix it; say what only
   the board can prove.
5. Host tests: #130 to #142, a replay of #143 C with 0 refused, side-by-side (0 differences),
   regression #103 to #143 serially, tor-netdir, tor-dirmgr, tor-consdiff, tor-dirclient.
6. Build the desk lab image r145a (settings as r142b, labels on, return-address tags off); do not
   flash.

Rules as before: stock checks and request headers unchanged; public headers only additive; the
SimpleGo core read only; no stored directory files, keys, guard state, relay ids, addresses or
captures in the repo; lab features never in the archive's default path; the
`0001-dirmgr-hash-the-signed-part-through-directory-signature.patch` stays where it is; no
installs; build from PowerShell; privacy check before every push.
