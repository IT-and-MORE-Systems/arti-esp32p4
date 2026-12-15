# #114 - Tor region: fixed layout, exact download buffer, save after cold start, total budget

Time limit: 3 hours wall clock. When reached, stop, commit what you have and report. Never wait for a network event longer than 20 minutes; never hold the board for hours without asking.

## Context

- Continue on branch feat/tor-arena (draft PR #31, head ce423e1b, archive 0.113.0, not merged). main is a68d274c.
- #113 measured: region simultaneous peak 6,071,696 B, but 8 MiB failed because the router list (about 1.21 MB) stays in the region right behind the first big block, so the 4 MiB download buffer needs room above it (3.64 + 1.21 + 4.19 = 9.04 MB). #113 therefore set SIMPLEGO_TOR_ARENA_MIN_BYTES to 12 MiB. Sascha does not want 12 MiB: the layout is the problem, not the need.
- #113 also found: after a cold start on the Phone-like heap the directory is never saved (the save waits for 5 MiB of free PSRAM; 4.97 MB were free outside the region), so the next start would be cold again.
- Desk image stores its directory on the SD card (sdformat for a cold start, dirrestore plus sdseed for an older store), as found in #113.

## Goal

The smallest region that passes every case without fragmentation, a directory that is saved after every start, and one honest total budget per case for the Phone.

## Steps

1. Fixed layout inside the region instead of one shared heap: a text place for the single large text buffer (download buffer, consensus text, diff result; only one at a time; verify that, and if two ever coexist, say when and size for it) and a list place for the router lists (old and new at the same time during a refresh). Route by size or by allocation site, whichever is safe. A block that does not fit its place: BLOCKED reason 6, never an abort, never a fallback to the normal heap.
2. Exact download buffer: reserve the download buffer from the known size (response length or decoded size where Arti knows it) instead of the 4 MiB first guess, falling back to chunked growth inside the text place. No check may change.
3. Region size = text place + list place + a stated small margin, rounded to 64 KiB. Update SIMPLEGO_TOR_ARENA_MIN_BYTES. Target about 7 to 7.5 MiB; if the honest number is higher, say why.
4. Save after cold start: find out what the directory save really needs outside the region, and replace the fixed 5 MiB free-PSRAM rule with a rule based on that need (big save buffers may use the region's free space while the region is otherwise idle, if that is safe). Prove on the board that the directory is saved after a cold start on the Phone-like heap, and that the next start is warm.
5. Board runs on COM8, Phone-like heap outside the region (largest free block about 1.0 MB), region at the new size: cold start (with save, then a warm start from that save), warm start, a start from an older stored directory (dirrestore plus sdseed with the newest older copy you can make; report whether a diff or a full consensus came), and one requested update (torupdate) as the refresh case. For each: result, region peak, normal-heap peak, time to READY, saved yes or no.
6. Total budget table for the Phone: for cold, warm, refresh and at rest: region size + Tor's simultaneous peak outside the region + Tor's thread stacks. This is the number the Phone must keep free for Tor. Also the start ceiling to set (normal heap only).
7. Archive 0.114.0, pin version and SHA-256, Phone link check (build only). Extend docs/integration-phone.md (arena section with the new size and the budget table; extend, do not delete).

## Rules for all steps

- No check may be skipped or weakened (signatures, digests, consensus validity, relay selection, clock rule). Request headers stay byte-identical to stock Arti.
- No change to the frozen transport API; public headers only additive (the arena API from #113 may change before it is merged, say what changed).

## Budget

At most 4 cold starts and 10 warm starts on COM8. A boot loop twice: stop and report.

## Hard rules

- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state.
- No raw packet captures, WLAN credentials, MAC addresses, SSIDs, private IPs, server endpoints, TLS material, guard state or stored directory files in the repo, logs, reports or prompts.
- Lab features (Phone-like heap, restore tool) never in the archive's default path.
- Preserve every FAIL and INCONCLUSIVE result as measured.
- Leave COM8 on a normal image at the end.
- Commit to feat/tor-arena, update draft PR #31, report docs/engineering/114-arena-layout-results.md, assignment archived as 114-arena-layout.md, privacy check on the diff. Do not merge to main.

## Report back

Layout as built, the new region size, whether only one large text exists at a time, the save rule and its proof, the board runs, the total budget table, the start ceiling, time used, boot count, archive 0.114.0 hash, PR head.
