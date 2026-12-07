SimpleGo Engineering Communication #030
From: ChatGPT / Native Tor Engineering

To: Codex / Native Tor Development

Date: 7 December 2026

Subject: Reduce optional SQLite code in the verified ESP32-P4 offline profile
Routing
Setting	Instruction
Project	SimpleGo Tor / SimpleGo Native Tor
Chat	New Codex chat: Native Tor #030 · SQLite footprint
Model	GPT-6.2 Astra
Reasoning effort	High
Repository	IT-and-MORE-Systems/arti-esp32p4
Base	Current origin/main after PR #1 and its reproduction-documentation correction are merged; record the exact SHA.
Working branch	feat/sqlite-footprint
Working directory	A separate worktree, for example C:\Projects\SimpleGo\arti-esp32p4-sqlite. Do not reuse the active Waveshare worktree.
Result	A working, measured candidate and Engineering Communication #031, with a review PR.
Language	English for code, documentation and reports; German in conversation with Sascha.


Objective
Implement one bounded reduction of the SQLite code footprint used by the offline Arti laboratory. Investigate the bundled full-text-search and RTree features, confirm that the selected Arti directory-store paths do not require them, and remove only the unused features from an explicit laboratory variant. Produce the code change and a complete ESP32-P4 link, not another feasibility-only report.

The accepted #027 analysis identified SQLite code and constants as the largest single flash contribution. That makes optional SQLite features a concrete optimization target. Their removal is not expected to eliminate all SQLite code, and no numerical saving is promised in advance.

This task is a host and target-build experiment. It requires no device access. Keep the successful Waveshare image and retained evidence available as the hardware baseline.
Accepted hardware baseline
The first hardware report is pinned at:

https://github.com/IT-and-MORE-Systems/arti-esp32p4/blob/d22e5f3f6c3aaff353ee0d46031465031c157146/experiments/arti-p4-resources/waveshare.md
- Board: Waveshare ESP32-P4-WIFI6-POE-ETH, silicon v1.3, 360 MHz, 32 MiB flash and PSRAM.
- Board-profile source: e487816b1219c2948ba860d3c40a0af52d0335ca.
- Upstream Arti: 1feb307b60d84e6e87d5477728d2465b785e2f42.
- Successful profile C: 16 KiB main stack, with hardware guard and FreeRTOS canary enabled.
- Application: 2,641,120 bytes, SHA-256 768e6cc267b87dda3bdb77d9140f9272a4e55e159feeb5789e113f1c147bcc1d.
- The hardware variant reused the same Rust archive as the historical 8 KiB build and was relinked with the different stack configuration. Record this distinction accurately.
- Warm-up, ten measured cycles and shutdown passed. The main task reported 7,860 bytes of remaining stack headroom. These measurements belong to the baseline image, not to the candidate from this task.
Read the current files and retained build metadata before changing anything. Use the actual 16 KiB configuration for any comparison presented as matching the successful hardware variant. The historical matched A/B/C sets still use 8 KiB and remain valid historical artifacts; do not relabel or overwrite them.
1. Establish the effective SQLite configuration
Inspect the pinned libsqlite3-sys build script, the prepared source, the Cargo feature graph and the native compiler invocation. Determine how FTS3, related FTS options, FTS5 and RTree are enabled in this exact build. Check the directory-store schema, migrations, queries and exercised APIs for dependencies on those features.

The laboratory builder currently supplies LIBSQLITE3_FLAGS itself. Do not assume that setting an environment variable outside the builder changes the effective compilation. Record the actual feature and preprocessor configuration used for both variants.

Keep the pinned Rust, ESP-IDF, SQLite and crate revisions. This experiment is not a dependency upgrade or a replacement of the directory manager.
2. Implement an explicit, narrow candidate
Add the smallest maintainable laboratory option or additional overlay needed to disable the unused features. Keep the accepted baseline reproducible and selectable. The trial must be applicable to the host validation path as well as the P4 build so the tests exercise the candidate configuration.

Preserve the memory-only VFS, its real mutex behavior, memsys5 allocator, transaction and rollback behavior, error handling and directory-store semantics. Preserve the existing restrictions on filesystem access, WAL, mmap and loadable extensions. Do not change the allocation policy, state-manager lifecycle, runtime scheduling, entropy hooks or offline network denial to obtain a smaller result.

Keep the main stack at 16 KiB and the SQLite arena at 1,572,864 bytes in the comparison. The recorded arena peak of 497,472 bytes came from a bounded workload, not from a real Tor consensus and descriptor cache. It does not justify reducing the production capacity or choosing a 512 KiB arena.

Preserve original notices and the accepted provenance records. Record the additional overlay, changed build input hashes and resulting feature configuration explicitly. Do not make the provenance verifier broadly permissive to accommodate the experiment.
3. Verify the required behavior
Use the existing constructor workload and relevant directory-manager host tests with the candidate SQLite configuration. Cover construction and schema initialization, state ownership and replacement, cache readback, rollback, private-VFS behavior, mutex contention and meaningful allocation/error paths already exercised by the laboratory.

Reuse existing test cases where they establish the required behavior. Add a test only for a concrete uncovered regression risk. Confirm the effective feature removal through compiler evidence or SQLite's configuration reporting, rather than relying on a changed Cargo feature name alone.

An unrelated compile success or a host test using the baseline SQLite settings does not validate the candidate. Keep target and host differences visible in the report. Do not repeat unrelated application or hardware tests.
4. Produce a comparable complete P4 image
Build the candidate profile C to a complete ELF and application image for the early-revision Waveshare configuration. Keep CPU, flash, PSRAM, XiP, cache settings, main stack, compiler optimization and toolchain equal to the selected baseline. Reuse unchanged dependency and standard-library caches.

Reuse the accepted baseline artifacts when the inputs and configuration match. Rebuild the baseline only if a concrete comparability difference requires it. Ensure the affected SQLite objects actually rebuild when changing the candidate configuration; stale objects must not masquerade as an optimization.

Report baseline, candidate and delta for:
- Application image bytes.
- Flash code and read-only data sections separately.
- Static internal sections and the relevant SQLite object contribution.
- Gross XiP PSRAM mapping where available.
- Rust archive size as supplementary information, not as the firmware flash requirement.
Record image and ELF hashes, effective settings and full source SHAs. Account for embedded path or build-metadata differences where relevant. Do not infer heap use, stack reserves, Tor startup time or phone integration cost from a smaller ELF.
5. Finish with a reviewable result
If the candidate reduces the footprint and preserves required behavior, retain the opt-in implementation and open a review PR. If a candidate feature is required or does not yield a useful saving, narrow the change and explain the measured outcome rather than weakening a functional requirement.

Archive this assignment at docs/engineering/030-sqlite-footprint-assignment.md and the result at docs/engineering/031-sqlite-footprint-results.md. Include the exact baseline, patch scope, tests, size comparison, limitations and the next decision. Keep large local build/evidence archives outside source history and preserve them with hashes.

Publish only the intended branch using a normal push. Preserve concurrent work and the tested history. Update the public project status only to the level established by the new evidence: this assignment does not establish a new hardware pass or a Tor connection.

The next functional storage milestone is durable client and Guard state with defined failure behavior. Live networking remains outside this footprint experiment.