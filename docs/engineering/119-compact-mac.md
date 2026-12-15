# #119 - Keyed integrity for the compact file, cold start A/B, trim side tables

Time limit: 2 hours 30 minutes wall clock. When reached, stop, commit what you have and report. Never wait for a network event longer than 20 minutes.

## Context

- main is 5b7ad615 (archive 0.117.0). Draft PR #34 (feat/compact-store, head 0cec455e, archive 0.118.0): compact microdescriptor rows stored on SD next to each slot; warm start READY 18.0 s, peak outside region 5.40 MB.
- Found in #118 (CC's own finding): the compact file is protected by unkeyed SHA-256 only. Someone who can write the SD card can replace rows (for example a relay's ntor key or family) and recompute the digests. Stock Arti re-hashes each stored microdescriptor against the digest in the signed consensus; the compact rows lost that binding. This is a weakening against stock and against our rule that nothing security-relevant on the removable card is trusted without protection. PR #34 must not be merged before this is closed.
- #118 cold start under load was slower than #117 (READY 334 s vs 262 s after torgo); cause not found, INCONCLUSIVE.

## Steps

1. Keyed integrity: protect every compact file with HMAC-SHA256 (or an equally strong keyed MAC) under a per-device key. The key is generated on the device from the hardware RNG at first need, stored only in the tor_state NVS partition (internal flash, same place as the Guard state), never on SD, never in logs. The MAC covers the header (including slot generation and index digest) and every block. A file whose MAC fails is ignored and deleted or overwritten at the next save; the warm start then falls back to the stored texts, which are checked as in stock Arti. Removing the Tor App (or a Guard state reset) must also remove the key.
2. Tests: host tests for a good file, a file with one changed row and a recomputed unkeyed digest (must be rejected), a file from another device key (must be rejected), a truncated file, and a missing key (fallback to texts). Extend the side-by-side suite only if needed.
3. On COM8: one warm start with a good MAC file (READY, rows taken), and one with a deliberately altered file (lab switch: flip one byte of a row and recompute the unkeyed digests) that must fall back to the texts and reach READY. Report both.
4. Cold start A/B in the same hour: r117a-equivalent (main 5b7ad615 code) and the new image, same Phone-like heap, same 7 MiB region, same display load, back to back, cold each. Report READY time, first circuit, CPU share of tor-rt and of the load, microdescriptor phase time. Say whether the #118 slowdown is reproduced and, if yes, which change causes it.
5. Trim the compact file: write only the side tables that rows still use. Report the size before and after.
6. Archive 0.119.0, pin version and SHA-256, Phone link check (build only). Extend docs/integration-phone.md (section on the compact file and its key).

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- The device key never leaves the device: not on SD, not in the repo, logs, reports or prompts.
- Live directory data only through the board or through Tor or a directory cache, never a directory authority directly.
- Never rebuild an archive under a version that already has a pinned SHA-256.
- Watch the first boot of every new image until READY or 60 s; on a boot loop stop at once and hold the board.

## Budget

At most 3 cold starts and 6 warm starts on COM8.

## Hard rules

- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state (the key may be created in tor_state; do not erase anything there).
- No stored directory files, compact files, guard state, keys, relay ids, addresses or captures in the repo, logs, reports or prompts.
- Lab features never in the archive's default path. Preserve every FAIL and INCONCLUSIVE as measured.
- Leave COM8 on a normal image at the end.
- Commit to feat/compact-store, update draft PR #34, report docs/engineering/119-compact-mac-results.md, assignment archived as 119-compact-mac.md, privacy check on the diff. Do not merge to main.

## Report back

The MAC design (key creation, storage, removal), the tests, the two board proofs, the cold start A/B with its conclusion, the trimmed size, time used, boot count, archive 0.119.0 hash, PR head.
