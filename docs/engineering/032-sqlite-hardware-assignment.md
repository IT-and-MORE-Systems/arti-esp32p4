SimpleGo Engineering Communication #032
From: ChatGPT / Native Tor Engineering

To: Codex / Native Tor Development

Date: 7 December 2026

Subject: Validate the smaller SQLite image on COM8 and close PR #2
Routing
Setting	Instruction
Project	SimpleGo Tor / SimpleGo Native Tor
Chat	Continue the existing Codex chat: Native Tor #030 · SQLite footprint. Keep its verified artifacts and context.
Model	GPT-6.2 Astra
Reasoning effort	High
Repository	IT-and-MORE-Systems/arti-esp32p4
Worktree and branch	Existing dedicated SQLite worktree, feat/sqlite-footprint; record the actual path.
Reviewed PR	https://github.com/IT-and-MORE-Systems/arti-esp32p4/pull/2
Reviewed head	2854c387eec9b0047401074ea311f5ae9861cc92
Accepted main	3a7d9fe043924c13d3b1b9a0d912b56451d619cc, the regular merge of PR #1
Result	Candidate hardware evidence, Engineering Communication #033, and closure of PR #2 if acceptance succeeds.
Language	English for code, repository documentation and reports; German in conversation with Sascha.


Engineering review
The source and reproduction review found no blocking issue in the opt-in SQLite candidate. Reconstructing the pinned build-script patch chain reproduced both the baseline and candidate build.rs hashes recorded in #031. The new overlay removes only the four bundled definitions for FTS3, its parenthesis option, FTS5 and RTree. Baseline preparation remains selectable. The candidate verifier requires the exact additional overlay and complete 2,130-file prepared-tree digest.

The host configuration check links the constructor's actual SQLite library. It checks removed features, retained allocator and access restrictions, the sole memory VFS, and rejection of an allocation larger than the fixed arena followed by a successful allocation within it. This is a bounded allocator check; it does not prove all transaction-level out-of-memory behavior. The 49 ordinary Windows-VFS directory tests, four additional device-VFS cases and separate pthread control remain distinct evidence.

This review did not rerun the reported Windows tests or P4 compilation. The candidate still needs its first device run. The accepted baseline measurements must not be relabeled as candidate results.
Objective and existing authorization
Run the retained, smaller profile C image on the Waveshare ESP32-P4 v1.3 on COM8, using the same offline workload that passed for the baseline. Measure its actual heap, stack and lifecycle behavior. Reuse accepted builds and tests when their identity is unchanged.

This continues Sascha's existing authorization to replace the Waveshare P4 firmware on COM8 with the complete laboratory image set. That authorization covers the P4 bootloader, partition table and application. There is no need to request the same authorization again. Respect any later explicit reservation or withdrawal of that board.

COM14 remains reserved for Phone development. Do not open or reset it. Do not modify the C6 firmware, eFuses, Secure Boot or flash encryption. This offline workload needs neither SD writes nor network access. Keep keys, Wi-Fi credentials and server addresses out of logs and reports.
1. Confirm the retained candidate
Inspect the current repository and existing evidence before doing work. Preserve concurrent changes. Record the current remote main and branch head; account for intervening commits without resetting or rewriting tested history.

Use the artifacts described in Engineering Communication #031, including the matching ELF and generated flash arguments.
Input	Expected identity
Candidate implementation	b3732ef8c5b182020e92fdfa2beeda98c12fc75b
Board profile	waveshare-pre3, P4 v1.3, 360 MHz, 32 MiB flash and PSRAM
Main stack	16,384 bytes; hardware stack guard and FreeRTOS canary enabled
SQLite arena	1,572,864 bytes
Generated sdkconfig SHA-256	6f29186aa546aff769d16d07f56921543b7c75dc4c40fdc02a1cff504771c82d
Application	2,277,248 bytes
Application SHA-256	910a585860403ef55e9c0095d6ba438b756828360b4f0c8ca6564cf100472576
ELF SHA-256	1d6594757a8e9274dfff48001be79faf98c7a51a04ef441e9761d4af307de74f
Bootloader SHA-256	ef2f695103953b6896cda3a44513936df140fe33d0ac2824032c7101f0bd4d17
Partition-table SHA-256	fd8026bff850ca0dee41c41305160317fffe604dda30a9bd5a701ac82d96fa17
Evidence archive	D:/sq31-evidence/031-sqlite-footprint.zip
Archive SHA-256	6fc5b5f940bea9745db997c390766e00f9912002ae5d6f1fd97d6c2ebd6c0237


The reported candidate app is at D:/sq31e/matched/C/arti_runtime_probe.bin. Resolve its companion files from the retained manifest, not from an unrelated laboratory directory.

Verify the relevant hashes, image revision range, ELF association, stack configuration and unchanged workload/capture inputs. A missing or mismatched artifact is a concrete reason to reconstruct that artifact. It is not a reason to repeat all previous builds.
2. Run the identified board
Confirm COM8 is available without interrupting another active task. Before writing, use the established esptool procedure to confirm ESP32-P4 v1.3 and the expected 32 MiB flash. If identification differs, stop before writing and report the discrepancy.

Flash the complete matched candidate set using its generated flash arguments. The documented layout places the bootloader at 0x2000, partition table at 0x8000 and application at 0x10000; verify these against the retained layout. Confirm the write by the established hash-verification procedure.

Use the existing capture workflow with --board waveshare-pre3 and the candidate ELF. Capture the full UART boot-to-completion stream in a new evidence directory. Preserve the raw bytes, parsed records and validator result. Coordinate the reset with capture so the boot banner and complete workload are retained.

Run one warm-up, ten measured cycles and shutdown. Replay the saved raw capture independently with the same candidate ELF. Keep the existing validator and its acceptance conditions intact. Do not reduce the stack, SQLite arena, guards, positive controls or workload to obtain a pass.

If the run fails, preserve the original failure log and artifacts before investigating. Resolve a concrete defect within this scope before retrying. Do not turn a failed or incomplete capture into a passing result by filtering lines or loosening validation.
3. Report the measured comparison
Compare the candidate with the accepted baseline in the Waveshare report. Reuse its historical measurements; another baseline board run is unnecessary unless a concrete comparability problem appears.

Record all existing measurement phases and summarize:
- Internal and PSRAM free heap, minimum-free and largest free block.
- Main and worker stack headroom, with stack placement.
- Task counts before runtime, across measured cycles and after shutdown.
- SQLite arena size, used bytes, high-water mark and allocation-failure counters.
- Existing mutex, atomic, timer, allocator-placement and offline-provider-denial controls.
- Post-drop stability across the ten measured cycles and retained memory after shutdown.
- Relevant workload durations derived from the recorded monotonic timestamps, clearly labeled as offline workload durations.
Minimum-free values are recorded separately for each memory region. Do not add them into a claimed simultaneous peak. Do not add SQLite's arena a second time to PSRAM heap consumption. Distinguish the gross XiP mapping reduction from measured heap changes.

The smaller image saves 363,872 application bytes and five 64 KiB instruction-mapping pages in the reported link. It does not by itself establish the full live-client resource cost, phone integration cost or Tor bootstrap time. Keep any meaningful runtime regression visible and explain it before acceptance.
4. Acceptance, publication and merge
Acceptance requires a matching image identity, a complete on-device PASS, a PASS from independent replay, all existing positive controls, zero unexpected allocation failures, valid stack/heap measurements, stable measured-cycle cleanup and restoration of the pre-runtime task count after shutdown.

Archive this assignment at docs/engineering/032-sqlite-hardware-assignment.md. Publish the actual outcome in docs/engineering/033-sqlite-hardware-results.md, with source and artifact hashes, the comparison, raw-capture digest, replay verdict and reproduction commands. Keep large ELF, image and raw-evidence archives outside source history and preserve them with a manifest. Retain the accepted baseline and its separate 8 KiB failure evidence.

Update PR #2 and the public status to the level established by the new results. Preserve #031 as the historical host/build result and link the hardware follow-up. If acceptance succeeds and the final diff contains only the reviewed candidate plus its measurement/documentation changes, merge PR #2 with a regular merge commit. Preserve the tested commits and the opt-in baseline/candidate distinction. Do not force-push or silently make the smaller configuration the default for other boards.

If validation fails or a substantive source change becomes necessary, leave the PR open with the concrete finding and updated evidence. Finish by reporting the installed COM8 image, whether the run passed, the branch/PR/merge state and the evidence locations.

The next functional milestone after this acceptance is durable client and Guard state with defined failure behavior. Live Tor networking remains a subsequent implementation step.