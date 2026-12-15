# #117 - Compact directory, step 1: compact rows behind NetDir, permanent side-by-side test, board measurement

Time limit: 3 hours wall clock. When reached, stop, commit what you have and report. Never wait for a network event longer than 20 minutes.

## Context

- main is c6e37beb (archive 0.115.0). #116 (draft PR #32, docs/engineering/116-compact-directory-design.md, lab 0442433): compact form 1,868,261 B in the proposed layout (185 B per relay) against 5,759,532 B for stock NetDir (32-bit); the host differential test passes on 10,116 relays (accessors, 70,812 weights, seeded picks, HSDir lookups). The change stays inside tor-netdir.
- Sascha 2026-12-15 18:36: Tor runs on the same single ESP32-P4 as the Phone, no other path. Acceptance criteria (not to be lowered): (1) all of Tor's PSRAM, stacks included, at most 8 MB in one region in every case; (2) cold start and refresh clean 100 of 100 on the Phone; (3) UI 60 fps, never below 50, during Tor's heavy phases; (4) internal RAM never below 100 KB with Tor running. Every step is planned and reported against these four.

## Goal of step 1

Replace the representation behind tor-netdir's NetDir / Relay with the compact rows from #116, keeping today's parsing (parse as today, convert, drop the stock per-relay objects). Same public interface, same answers.

## Steps

1. Implement the compact layout of #116 behind NetDir / Relay: consensus order kept, full bandwidth values, every address line in order, family checks per id, the two ed25519 index quirks, the HSDir ring. No change outside tor-netdir except what the build needs; list every touched upstream file.
2. Handle the directory manager's copy of NetDir on each microdescriptor batch (named in #116): make sure the compact form does not double its memory there; say how.
3. Make the side-by-side test permanent: stock NetDir and compact NetDir built from the same directory, every accessor, weights for all roles, seeded pick_relay and pick_n_relays (with Arti's shuffle), HSDir lookups. It must run in the lab host suite and fail loudly on any mismatch. Use the private directory copy; never put it in the repo.
4. Board on COM8, Phone-like heap, 7 MiB region as today: warm start, cold start, one requested update (torupdate), and at rest after READY. For each: Tor heap outside the region, region peak, total with stacks, time to READY. Compare with #115.
5. After every new image install, watch the first boot until READY or 60 s. On a boot loop stop at once and hold the board in the ROM loader; never leave a loop running.
6. Archive 0.117.0, pin version and SHA-256, Phone link check (build only). Extend docs/integration-phone.md (extend, do not delete).

## Rules

- Every security check stays exactly as in stock Arti (signatures, digests, validity, Guard logic, path selection, vanguards, onion client). Request headers byte-identical.
- For any measurement that needs live directory data from the network, use the board or the lab through Tor or a directory cache, never a directory authority directly.
- No stored directory files, guard state, relay ids, addresses, keys or captures in the repo, logs, reports or prompts.
- Never rebuild an archive under a version that already has a pinned SHA-256.

## Budget

At most 3 cold starts and 8 warm starts on COM8.

## Hard rules

- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state.
- Lab features never in the archive's default path. Preserve every FAIL and INCONCLUSIVE as measured.
- Leave COM8 on a normal image at the end.
- Branch feat/compact-netdir, draft PR, report docs/engineering/117-compact-netdir-results.md, assignment archived as 117-compact-netdir.md, privacy check on the diff. Do not merge to main.

## Report back

What changed (files, lines), the NetDir copy handling, the side-by-side test result, the board table against #115 and against the four criteria, time used, boot count, archive 0.117.0 hash, PR link.
