# Durable offline state laboratory

This overlay selects the accepted early Waveshare configuration and smaller SQLite library, then connects the offline constructor to one NVS snapshot. The standard resources builder and its volatile profiles remain selectable using their original commands. [Measurements and limitations](../../docs/engineering/035-durable-state-results.md)

## Prepare, test and link

Use the Windows MSVC and activated ESP-IDF 6.1.1 development environment from the repository build guide, with the locked Cargo registry and rust-src caches. Use the IDF environment's Python for the build and serial steps. In a fresh short directory, run the following from the repository root.

```powershell
$exp = (Resolve-Path experiments/arti-p4-state).Path
$lab = 'D:/state-lab'
$env:RUSTUP_TOOLCHAIN = 'nightly-2026-10-19'
$env:CARGO_NET_OFFLINE = 'true'
python -B "$exp/prepare.py" $lab
python -B "$exp/test_host.py" $lab
python -B "$exp/build.py" $lab
```

Preparation accepts `--source <local Arti mirror>`. It verifies the accepted SQLite prepared-tree digest before applying the new patch. The six added sources live under `files/`. Use `prepare.py --verify-only <lab>` to check the complete prepared tree. The Rust dependency lock stays at its accepted digest. The Guard test feature enables the existing device state and offline runtime features for the host harness. The directory fixture comes from upstream dev-dependencies.

The writer is in `matched/C` and the ordinary reader in `matched/reader`. Both link the same Rust archive. A CMake definition chooses the harness operation. Each image uses the durable constructor, the volatile SQLite arena, offline providers, entropy source and stack guards. Builds from fresh IDF defaults select the 16 KiB main stack and PSRAM-preferred NVS cache. The retained measurement used the #033 sdkconfig with the NVS allocation option enabled.

## Provision and reopen

The recorder uses COM8 and verifies the silicon revision and flash capacity on every installation. It validates the binary partition table, generated write set and app/ELF pairing. The writer requires a blank 256 KiB range at `0x810000`. The reader verifies the installed partition table and writes only the factory app. Both capture a hard reset from the ROM banner to the final verdict. Use fresh output directories.

```powershell
python -B "$exp/hardware.py" writer "$lab/matched/C" "$lab/write-reset"
python -B "$exp/hardware.py" reader "$lab/matched/reader" "$lab/read-reset" --writer-verdict "$lab/write-reset/verdict.json"
```

On an already provisioned #035 board use the reader with the original writer verdict. The writer refuses to provision an existing snapshot. For independent replay, add `--replay <serial.raw>` to each command and select fresh outputs. Supply the replayed writer verdict to the reader replay. No board is needed for replay.

The Rust owner registry covers the single fixed partition and namespace in one firmware address space. The host file medium uses `ARTI_STATE_TEST_DIR` in sequential test processes. The fault tests explicitly control which bytes survive and whether API completion is certain. The pinned ESP-IDF host suite has its own Linux flash emulator. [Implementation and evidence](../../docs/engineering/035-durable-state-results.md)


## Pinned NVS emulator

With a Linux host checkout of the pinned ESP-IDF, its Python environment, GCC, Ruby and libbsd development headers, use the upstream Linux test application. In the recorded build the Catch2 component was 3.16.0, component hash `36646ba541ba9b7e8ca841f29fc8480ff839f660448834f1925f3fa55f9c3807`. This dependency belongs only to the IDF host test. Use a disposable checkout/build directory since the host suite uses flash emulation files.

```bash
cd "$IDF_PATH/components/nvs_flash/host_test/nvs_host_test"
idf.py --preview -D IDF_TARGET=linux build
cd "$IDF_PATH"
components/nvs_flash/host_test/nvs_host_test/build/nvs_host_test.elf \
  'Failures are handled while storing multi-page blobs,Modification of values for Multi-page blobs are supported,Check that orphaned blobs are erased during init,Recovery from power-off during modification of blob present in old-format*,recovery after failure to write data'
```

The measured WSL build copied the upstream host test project to a separate directory and adjusted its three relative component include directories for that location. The NVS implementation and test cases came from IDF 6.1.1 at `051e4c4eb20346e043cdd47bc388fde75ff8af63`. The test ELF SHA-256 was `dda8caf5b2b35744cd667274572990d1e1a98245d85ac7a5da8778758815e513`.
