# #113 - Tor region (arena) for the Phone: API, allocator, exact size

Time limit: 3 hours wall clock. When reached, stop, commit what you have and report. Never wait for a network event longer than 20 minutes; never hold the board for hours without asking.

## Context

- main is a68d274c, archive 0.112.0 (no abort, BLOCKED reason 6 on memory, chunked LZMA window, parse batches, deflate chunks, thread names, priority and core Kconfig, Guard state fix).
- Sascha decided: the Phone reserves one contiguous PSRAM region for Tor at boot, before its heap fragments. Tor's alone from start to stop. The Phone's 9.2 MB Argon2id block is not shared.
- Phone heap facts: outside the region the largest free PSRAM block can be as low as 1.0 MB during a start, 1.4 to 2.0 MB at rest.
- Remaining single needs of 1 MiB or more (#112): decoder first reservation 4,194,304 B, consensus diff result up to about 3.83 MB, consensus text 3,632,137 to 3,634,420 B, router list about 1.2 MB, an unidentified block of 1,263,616 to 1,284,096 B seen only on the board (after READY at the onion connect, and at the refresh peak).
- The Phone will run Tor's threads at priority 2 (LVGL 4, draw units 3).
- COM8 still runs the lab image r112d (Phone-like heap pinned at every boot).

## Step 0

Install a normal desk image built from main a68d274c (r110a options: home relay onion, exit path off, XIP off). This counts as 2 warm boots.

## Goal

An arena API so that every Tor allocation of 1 MiB or more comes from a region the device hands over, and the exact region size with margin, measured.

## Steps

1. API, additive only, in the start header:
   `esp_err_t simplego_tor_set_arena(void *base, size_t len);` (before the first start; PSRAM, 8-bit, 16-byte aligned)
   `esp_err_t simplego_tor_arena_stats(simplego_tor_arena_stats_t *out);` (len, used, peak, largest_free, refused)
   Publish `SIMPLEGO_TOR_ARENA_MIN_BYTES`. Without set_arena, behaviour is exactly 0.112.0.
2. Allocator: a separate heap over the region (for example ESP-IDF multi_heap_register). Every Tor allocation at or above a Kconfig threshold (default 1024 KiB) goes to the region; it never falls back to the normal heap; if it does not fit: BLOCKED reason 6, never an abort. Reallocs of region blocks stay in the region and shrink in place. Smaller allocations stay on the normal PSRAM heap.
3. Lifetime: the region is empty at every start; after simplego_tor_stop or sgtor_start_cancel returns, no Tor pointer into it remains (prove it with a test: stats used == 0 after stop and after cancel). The device may zero it after stop.
4. Start ceiling: decide whether it counts the region or only the normal heap, implement it consistently, and state the value the Phone must set together with the region size.
5. Identify the unidentified 1.26 to 1.28 MB block (site, lifetime, whether it can be chunked). Chunk it if that is safe, otherwise it goes to the region.
6. Lab: a Phone-like heap outside the region (largest free block at most 1.0 MB, total free close to the Phone's), and the region from a separate reserved block. Lab only, never in the archive's default path.
7. Lab tool to restore an older stored directory to the board's directory store from the private lab area (directory store only; never guard state, never NVS of the guard partition). Use it for the diff run.
8. Board runs on COM8 with the Phone-like heap and a provisional region of 8 MiB: cold start, warm start, a start that applies a consensus diff from an older stored directory, and one hourly refresh while READY if it comes within 20 minutes. For each: result, region peak (simultaneous), normal-heap peak, lowest largest free block outside the region, largest single allocation, time to READY. Run one warm start with Tor's threads at priority 2 and report the time difference.
9. From the measurements: the final region size (region peak plus a stated margin, rounded to 64 KiB), the matching start ceiling, and how much of the region is in use at rest after READY.
10. Archive 0.113.0, pin version and SHA-256, Phone link-check (build only). Extend docs/integration-phone.md with the arena section (extend, do not delete). Also correct its CAPS_ALLOC line: SPIRAM_USE_MALLOC works, Tor allocates PSRAM explicitly (phone.defaults too, extend with a note).

## Rules for all steps

- No check may be skipped or weakened (signatures, digests, consensus validity, relay selection, clock rule). Request headers stay byte-identical to stock Arti.
- No change to the frozen transport API; public headers only additive.

## Budget

At most 4 cold starts and 10 warm starts on COM8, including step 0. A boot loop twice: stop and report.

## Hard rules

- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state; cold start means clearing the directory cache with the existing store tool.
- No raw packet captures, WLAN credentials, MAC addresses, SSIDs, private IPs, server endpoints, TLS material, guard state or stored directory files in the repo, logs, reports or prompts.
- Lab features (Phone-like heap, restore tool) never in the archive's default path.
- Preserve every FAIL and INCONCLUSIVE result as measured.
- Leave COM8 on a normal image at the end.
- Branch feat/tor-arena, draft PR, report docs/engineering/113-tor-arena-results.md, assignment archived as 113-tor-arena.md, privacy check on the diff. Do not merge to main.

## Report back

API as built, the 1.26 MB block, the board runs, the final region size with margin, the start ceiling to set, region use at rest, the priority 2 timing, time used, boot count, archive 0.113.0 hash, PR link.
