# ESP32-P4 offline resource controls (#027)

Use the [standalone setup and locked cache preparation](../../README.md#prepare-and-build) for the full A/B/C chain. The [#025 overlay](../arti-p4-device/README.md) precedes the resource patch and its lockfile delta. In the examples below, use the same lab and experiment variables as in the root README.

The measured build used `D:/sg27lab` with a separate copy of the #025 Cargo target cache. Cargo validates fingerprints. Keep the IDF build and generated `sdkconfig` in the new lab. Use the IDF Python interpreter to run the build script. Its explicit target, Rust flags, SQLite defines, common generated configuration, compiler response file and release profile apply to all three images. A selects `platform`, B selects `scheduler`, C selects `constructor`. Choose one or more profile letters on the command line. Each Rust invocation selects exactly one profile. The tool records the locked normal/build feature tree, compiler/link output, app, ELF, map, bootloader, partition table, SDK configuration, map attribution, sorted symbols, image validation and SHA-256 manifest under `matched/<letter>`. The flasher JSON records the laboratory layout.

## Focused host checks

```powershell
$env:SG27_ALLOCATOR_SOURCE = (Resolve-Path "$lab/p4-runtime-probe/src/allocator.rs").Path
rustc --edition 2024 --test "$experiment/allocator_failure.rs" -o "$lab/allocator-test.exe"
if ($LASTEXITCODE) { throw 'allocator test build failed' }
& "$lab/allocator-test.exe"
python -B "$experiment/test_capture.py" -v
Push-Location $lab
$env:CARGO_TARGET_DIR = "$lab/host-target"
cargo test --locked -p p4-runtime-probe --no-default-features --features constructor --test workload_host
Pop-Location
```

The Windows integration test runs the real workload on a constructed client, checks the peak callback, observes the replaced record and reacquires the namespace after client teardown. The allocator test injects a failed replacement at the C allocation boundary. The parser fixtures exercise fragmented serial input, image identity, reset, missing phases, completion and retained memory. The target runs the separate successful alignment, zeroing and cross-heap realloc check.

## Target selection and restoration

For a dedicated lab board, identify the board, match the images to the validated flash layout and agree on recovery with its owner. The lab bootloader, table and application start at 0x2000, 0x8000 and 0x10000 respectively. The phone uses 0x10000 for its partition table. See the [current board reservation](../../HARDWARE.md) before any device action.

## Serial capture

After installing C on the agreed target, start capture before a single manual reset. Replace `COMx` with the identified port and select a new private output directory. The 120-second host deadline also covers a stalled executor or silent reset. The image arms a separate 90-second IDF timer before entering Rust.

```powershell
python "$experiment/capture.py" --port COMx --elf "$lab/matched/C/arti_runtime_probe.elf" --out "$lab/run-C-01"
python "$experiment/capture.py" --replay "$lab/run-C-01/serial.raw" --elf "$lab/matched/C/arti_runtime_probe.elf" --out "$lab/replay-C-01"
```

Keep `serial.raw`, `records.jsonl` and `status.json` together. A valid run starts at the ROM banner, identifies the ELF by its embedded SHA-256 and reaches a successful final record with every required phase. Validation checks worker progress, both core IDs, SQLite contention, 64-bit atomic operations, client/provider controls, stack placement, allocation failures, post-warm-up heap/task variation and runtime shutdown. Investigate a rejection using the saved raw bytes.

Each phase's `internal` and `psram` array contains current free bytes, IDF's sum of regional lifetime low-water marks, current largest block in bytes and cumulative allocation failures for that capability request. `other_fail` counts unclassified requests. Heap observations are sequential. The SQLite suballocator separately reports current and lifetime high-water usage within its reserved arena and a count of logged out-of-memory events. The stack low-water mark is in **bytes**. Phases 1/2 cover initialization and timer/join, 3/4/5 cover ownership, an open rollback transaction and teardown, and 6 follows SQLite and executor shutdown. Phase 20 samples the spawned timer task and 21 samples the contention task on the same worker. Cycle zero warms up the single runtime. Cycles 1 through 10 replace the same keys.

See the [measured comparison and outstanding target observations](https://github.com/IT-and-MORE-Systems/SimpleGo/blob/4ee1e391c66a862c43bcc7a1a42eaa3b2624821e/docs/engineering/outgoing/027-arti-p4-runtime-and-resources.md).
