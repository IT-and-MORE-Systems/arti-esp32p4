<p align="center">
  <img src="assets/native-tor-banner.png" alt="SimpleGo Native Tor. An experimental Arti port for ESP32-P4 and ESP-IDF." width="100%">
</p>

<h1 align="center">SimpleGo Native Tor</h1>

<p align="center">
  <strong>Bringing Arti to the ESP32-P4.</strong><br>
  A standalone Rust and ESP-IDF port developed for SimpleGo.
</p>

<p align="center">
  <a href="docs/OVERVIEW.md">Overview</a> ·
  <a href="#prepare-and-build">Build</a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="docs/ROADMAP.md">Roadmap</a> ·
  <a href="docs/LICENSING.md">Licenses</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

---

An experimental port of [Arti](https://gitlab.torproject.org/tpo/core/arti), the Tor Project's Rust implementation, to ESP32-P4 microcontrollers running ESP-IDF. IT & MORE Systems develops the port for [SimpleGo](https://github.com/IT-and-MORE-Systems/SimpleGo). The goal is to support Tor client connections directly on embedded devices.

**Current milestone.** The offline constructor and resource workload passed on Waveshare ESP32-P4 v1.3. The 16 KiB main-stack build completed the warm-up, ten measured cycles and shutdown. Windows host tests cover allocator failure, state ownership, replacement, readback and SQLite rollback. Synthetic capture replays passed. Live Tor bootstrap and relay streams remain pending. [Hardware report](experiments/arti-p4-resources/waveshare.md)

The opt-in SQLite variant also passed on Waveshare v1.3. Its 2,277,248-byte image saves 363,872 bytes with the same 16 KiB main stack. All ten measured cycles had identical post-drop free heaps, and shutdown restored the starting task count. [Hardware comparison and replay](docs/engineering/033-sqlite-hardware-results.md) · [Build and host measurements](docs/engineering/031-sqlite-footprint-results.md)

## Historical Guition link measurements (#027)

| Profile | What is linked | App bytes (#027) | Static internal bytes (#027) |
| --- | --- | ---: | ---: |
| A | Platform and instrumented allocator | 434,800 | 96,026 |
| B | A plus timer-only Tokio runtime | 550,400 | 96,464 |
| C | B plus specialized Arti constructor, RAM state, private SQLite and workload | 2,624,320 | 115,492 |

The app size is the binary file length. The internal sum covers `.iram0.text`, `.dram0.data` and `.dram0.bss`. C adds 2,073,920 app bytes and 19,028 static internal bytes over B. Its gross XiP PSRAM mapping is 2,555,904 bytes. The Waveshare hardware report uses the measured heaps and stacks from its own profile-C run. C uses neither Wi-Fi nor SD. Tor bootstrap and streams remain disabled. [Accepted evidence](experiments/arti-p4-resources/measurements.json) · [Earlier constructor link](experiments/arti-p4-device/build-evidence.txt)

Two independent C links reproduced 115,492 static internal bytes. The first matched the #027 app length. Using a fresh Cargo home gave a 2,624,000-byte image with 320 fewer read-only data bytes. The ELF contains build and registry paths and the app descriptor embeds the ELF hash and compile time. [Reproduction measurements and hashes](provenance/reproduction-029.json) · [Standalone report #029](https://github.com/IT-and-MORE-Systems/SimpleGo/blob/53254c0d3b382cdb2afce19cfbcf25af1f481474/docs/engineering/outgoing/029-standalone-arti-repository.md)

## Prepare and build

Use Windows x64, MSVC C++ build tools and Windows SDK, Git, Python 3.12+, Rustup and the activated ESP-IDF **6.1.1** Python environment. Install the P4 tools for that IDF version, including GCC **15.2.0** (`esp-15.2.0_20251204`), CMake and Ninja. Start PowerShell at this repository's root. Set `$lab` to a **new short, space-free absolute path** on a local disk. The IDF environment supplies `IDF_PATH`, native tools and the Python interpreter used below. Rustup selects the pinned compiler from your installation.

```powershell
$lab = 'C:/arti-lab'
$experiment = (Resolve-Path experiments/arti-p4-resources).Path
$env:RUSTUP_TOOLCHAIN = 'nightly-2026-10-19'
rustup toolchain install nightly-2026-10-19 --component rust-src
if ($LASTEXITCODE) { throw 'Rust setup failed' }
python "$experiment/prepare.py" $lab
if ($LASTEXITCODE) { throw 'Source preparation failed' }
python "$experiment/fetch.py" $lab
if ($LASTEXITCODE) { throw 'Locked dependency fetch failed' }
```

Preparation obtains Arti at `1feb307b60d84e6e87d5477728d2465b785e2f42` and six checksum-verified crate archives. An existing Arti mirror can be passed as `--source <mirror>` to `prepare.py`. The patches apply in platform → storage → device → resources order. Fetch populates Cargo's registry for the target, host and pinned Rust standard library, using both the prepared workspace lock and rust-src lock. Keep the same Cargo home for the offline step. The Rust target is `riscv32imafc-esp-espidf`, using time64, picolibc, release LTO and one codegen unit. The selected IDF defaults and partition table come from the overlay.

```powershell
python -B provenance/verify.py --lab $lab
if ($LASTEXITCODE) { throw 'Source verification failed' }
$env:CARGO_NET_OFFLINE = 'true'
python "$experiment/build.py" $lab A B C
if ($LASTEXITCODE) { throw 'Profile build failed' }
python "$experiment/measure.py" "$lab/matched"
```

To link C alone, pass `C` in place of `A B C`. The builder writes the ELF, app, map, bootloader, partition table, flash layout and hashes to `matched/<profile>/`. The measurement command compares all three profiles.

For the Waveshare ESP32-P4-WIFI6-POE-ETH, prepare a separate lab for each silicon family and select the same board for capture. [Waveshare configurations and build outputs](experiments/arti-p4-resources/waveshare.md)

## Focused Windows host checks

Use the variables, pinned compiler and prepared lab above. The workload exercises the real constructor, replacement, rollback and ownership transfer. The parser tests use synthetic SG27 frames and include negative cases.

```powershell
$env:SG27_ALLOCATOR_SOURCE = "$lab/p4-runtime-probe/src/allocator.rs"
rustc --edition 2024 --test "$experiment/allocator_failure.rs" -o "$lab/allocator-test.exe"
if ($LASTEXITCODE) { throw 'Allocator test compilation failed' }
& "$lab/allocator-test.exe"
if ($LASTEXITCODE) { throw 'Allocator test failed' }
python -B "$experiment/test_capture.py" -v
if ($LASTEXITCODE) { throw 'Parser tests failed' }
$env:CARGO_TARGET_DIR = "$lab/host-target"
$env:LIBSQLITE3_FLAGS = '-DSQLITE_OMIT_WAL -DSQLITE_MAX_MMAP_SIZE=0 -DSQLITE_OMIT_LOAD_EXTENSION -DSQLITE_ENABLE_MEMSYS5'
Push-Location $lab
try {
    cargo test --locked -p p4-runtime-probe --no-default-features --features constructor --test workload_host
    if ($LASTEXITCODE) { throw 'Constructor workload failed' }
} finally { Pop-Location }
```

For file-only replay, supply a saved log, its matching ELF and a new output directory to [capture.py](experiments/arti-p4-resources/capture.py) with `--replay`, `--elf` and `--out`. [Capture fields](experiments/arti-p4-resources/README.md) · [Current hardware reservation](HARDWARE.md)

## Ownership and evidence

The port owns the Arti patches, runtime, allocation, generic state and private cache, laboratory examples and tests. The messenger owns the adapter, frozen interfaces, SMP cryptography, UI and device lifecycle. [Integration and cutover](INTEGRATION.md) · [Source and commit mapping](provenance/README.md) · [Licenses and dependency notices](NOTICES.md)
