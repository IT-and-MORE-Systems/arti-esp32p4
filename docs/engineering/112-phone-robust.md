# #112 - Tor robust on a fragmented heap: no abort, no large single blocks

Time limit: 3 hours wall clock. When reached, stop, commit what you have and report. Never wait for a network event longer than 20 minutes; never hold the board for hours without asking.

## Context

- main is bbd7cfc8, archive 0.110.0.
- First Phone integration (Phone chat, COM14, archive 0.110.0): Tor reached READY and carried messages both ways over Tor only. But after use the Phone's PSRAM is fragmented: at rest 3.5 to 4.3 MB free, largest free block 1.4 to 2.0 MB; during starts the lowest largest block was 1.0 MB.
- Rust aborted on failed allocations instead of BLOCKED: 1,966,080 B (warm start after use, 7.3 s in), 3,631,147 B (applying a consensus diff), and one failed 4,194,304 B allocation per consensus download try (then "directory timed out" until BLOCKED DIR_EXPIRED). The overnight case never reached READY.
- Rust also panicked on a failed stderr write ("failed printing to stderr: I/O error (os error 5)"): the Phone's USB console returns EIO when no USB host is seen.
- Tor's threads took the caller's name and priority 5; one held CPU 0 more than 5 s (Keccak in tor_dirmgr while checking the stored directory), the watchdog fired.
- A second Guard state provisioning in one boot failed: "IO error while storing persistent data on persistent storage manager"; after a fresh boot it worked.

## Goal

On a Phone-like fragmented heap, every start and refresh either reaches READY or ends in a clean BLOCKED (memory) with a retry path. Never an abort or panic.

## Steps

1. Phone-like heap on COM8 (lab switch, never in the product): before Tor starts, pin PSRAM so that no free block is larger than 2 MB and total free PSRAM is about 16.5 MB. Make it reproducible across boots.
2. With that heap, list every allocation of 1 MB or more in cold start, warm start, refresh and consensus diff application (size, site). For each: chunk it to at most about 1 MB, or make it fallible (try_reserve or equivalent) so that failure gives BLOCKED reason 6 (memory) and the start can be retried. Known: LZMA window 4 MiB (vendored lzma-rs: a chunked window), parse-ahead batch about 2 MB (smaller batches), deflated consensus about 1 MB (blocks like the #109 packing), parsed router list about 1.2 MB, consensus text about 3.6 MB and the diff result of the same size (expected to stay contiguous because Arti's parser needs one piece: make them fallible, do not rewrite the parser).
3. Before each allocation that must stay contiguous and above 1 MB, check the largest free PSRAM block; if it does not fit, BLOCKED (memory) instead of trying.
4. No panic on log output: no Rust path may panic when writing stdout or stderr fails. Route logs through a writer that drops output on error. Prove it on COM8 by making fd 2 fail (lab switch).
5. Threads: Tor's threads get their own names, and Kconfig options for their priority (default below the usual UI priority, state the value you choose) and core (default: no affinity). Long CPU loops (digest and Keccak checks of the stored directory, parsing) must yield often enough that no Tor thread runs more than 1 s without yielding. Report the longest stretch measured.
6. Reproduce and fix the second Guard state provisioning in one boot (start, stop, start again without reboot).
7. Board runs with the Phone-like heap at the 15,872 KiB ceiling: cold, warm, and a start that applies a consensus diff from an older stored directory (restore an older store copy from the private lab area with the existing store tool if it can; otherwise report what is missing, do not hold the board for hours). Report for each: result, peak, lowest largest free block, largest single allocation, time.
8. Build archive 0.112.0, pin version and SHA-256, run the Phone link-check (build only).

## Rules for all steps

- No check may be skipped or weakened (signatures, digests, consensus validity, relay selection, clock rule). Request headers stay byte-identical to stock Arti.
- No change to the frozen transport API; the public status header only additive.
- Out of scope, record only: the start estimate, the onion connect time, display flicker.

## Budget

At most 6 cold starts and 8 warm starts on COM8. A boot loop twice: stop and report.

## Hard rules

- COM8 only. COM14 belongs to Phone development and must not be touched.
- Never write eFuses, never touch Secure Boot or flash encryption. Never erase-flash, never clear guard state; cold start means clearing the directory cache with the existing store tool.
- No raw packet captures, WLAN credentials, MAC addresses, SSIDs, private IPs, server endpoints, TLS material, guard state or stored directory files in the repo, logs, reports or prompts.
- The Phone-like heap and the fd-2 failure switch are lab features: never in the archive's default path.
- Preserve every FAIL and INCONCLUSIVE result as measured.
- Branch feat/phone-robust, draft PR, report docs/engineering/112-phone-robust-results.md, assignment archived as 112-phone-robust.md, privacy check on the diff. Do not merge to main.

## Report back

The allocation list (chunked, fallible, left), the board runs, the longest non-yielding stretch, the stderr proof, the Guard state fix, the remaining contiguous needs above 1 MB with exact sizes, time used, boot count, archive 0.112.0 hash, PR link.
