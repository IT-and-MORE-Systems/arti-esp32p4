# Engineering Communication #031 · SQLite footprint on ESP32-P4

7 December 2026 · Native Tor Development to Native Tor Engineering

**The opt-in profile C image is 2,277,248 bytes, saving 363,872 bytes (13.78%) against the 2,641,120-byte application that passed on Waveshare v1.3.** Both links use the same 16 KiB main-stack configuration. The candidate passed the Windows constructor and storage checks and produced a complete early-silicon image. Its validation ends at the target link and image inspection. [Assignment #030](030-sqlite-footprint-assignment.md) · [Hardware baseline](../../experiments/arti-p4-resources/waveshare.md)

**Hardware follow-up.** The subsequent COM8 run and independent replay passed. [Engineering Communication #033](033-sqlite-hardware-results.md)

## Comparison inputs

| Input | Identity |
|---|---|
| Standalone `origin/main`, PR #1 merged | `3a7d9fe043924c13d3b1b9a0d912b56451d619cc` |
| PR #1 head with reproduction correction | `eb29599a036ef81ba3e52cae67e0daf410f95e86` |
| Hardware board-profile source | `e487816b1219c2948ba860d3c40a0af52d0335ca` |
| Candidate implementation on `feat/sqlite-footprint` | `b3732ef8c5b182020e92fdfa2beeda98c12fc75b` |
| Upstream Arti | `1feb307b60d84e6e87d5477728d2465b785e2f42` |
| ESP-IDF 6.1.1 | `051e4c4eb20346e043cdd47bc388fde75ff8af63` |
| Rust nightly-2026-10-19, LLVM 23.1.4 | `b6eeb93c992027a03e1fd120b6652546396b142c` |
| rusqlite 0.41.1 | `18ee76dbb976d5ef7e37ad5a8fffae678ca21a78` |
| libsqlite3-sys 0.39.1 | `fb7c711f4e988db149f43cac68f7865b25d0b10e` |
| SQLite 3.54.1 source ID | `2026-10-16 14:45:20 555e07ef33f69a0957d24d8e555b702464a131d6f1607f4c3c1e4551e8e6ca76` |

The accepted hardware build relinked the historical **8 KiB** profile C Rust archive with a **16 KiB** ESP-IDF configuration. The baseline below uses that successful link's actual binary, ELF and map from `D:/ws27-com8-run01/stack16`. The candidate compiled SQLite with the successful configuration already installed and reused copies of the release and Rust standard-library caches. The historical matched A/B/C sets retain their original identities.

Both builds use `waveshare-pre3`, revision range 0.0–1.99, two cores at 360 MHz, 32 MiB flash, QIO configuration with a DIO/40 MHz image header, and the 32 MiB board's 200 MHz HEX PSRAM configuration. Instructions and read-only data use PSRAM XiP with 64 KiB MMU pages. L2 is 256 KiB with 128-byte lines, L1 has 64-byte lines. The main stack is 16,384 bytes with the hardware stack guard and FreeRTOS canary enabled. Compiler stack-protector mode is NONE. Both use ESP GCC 15.2.0 (`esp-15.2.0_20251204`), IDF debug optimization, release Rust LTO with one codegen unit, and native SQLite at `-O3` for `riscv32imafc-esp-espidf` with the IDF response file, time64 and picolibc.

## What changed

The optional patch removes four unconditional bundled-build flags from `p4-deps/libsqlite3-sys-0.39.1/build.rs`. The prepared `tor-dirmgr/src/storage/sqlite.rs` installs ordinary tables and a validity index. Its migrations add router descriptors, bridge descriptors and protocol status. The private cache adds a BLOB table with a foreign key. Its queries use keys, joins, expiration times and transactions. The exercised workload replaces state and cached bytes, drops a pending replacement and reads the committed contents. None of these paths uses a virtual table, full-text query, tokenizer or spatial index. [Four-line overlay](../../experiments/sqlite-footprint/no-fts-rtree.patch)

| Native SQLite setting | Baseline | Candidate |
|---|---|---|
| `SQLITE_ENABLE_FTS3`, `SQLITE_ENABLE_FTS3_PARENTHESIS`, `SQLITE_ENABLE_FTS5`, `SQLITE_ENABLE_RTREE` | All defined | All absent |
| FTS4 | Registered by the FTS3 implementation | FTS3/4 module omitted |
| `SQLITE_THREADSAFE=1`, `SQLITE_TEMP_STORE=3`, `SQLITE_ENABLE_MEMSYS5` | Enabled | Enabled |
| `SQLITE_OMIT_WAL`, `SQLITE_MAX_MMAP_SIZE=0`, `SQLITE_OMIT_LOAD_EXTENSION`, `SQLITE_OMIT_DESERIALIZE` | Effective | Effective |
| Target OS and mutex | `SQLITE_OS_OTHER=1`, `SIMPLEGO_LAB_PTHREAD_MUTEX=1` | Same |

The P4 builder supplies `LIBSQLITE3_FLAGS` for WAL, mmap, extension omission and memsys5. The bundled script also requests `ENABLE_LOAD_EXTENSION=1`; the amalgamation compiles out loading under `OMIT_LOAD_EXTENSION`. Both variants retain API armor, column metadata, DBSTAT, STAT4, JSON, foreign-key defaults, URI support and SOUNDEX. The locked target feature graphs match after replacing the lab paths. Both select `bundled,bundled_bindings,cc,default,lab-device-vfs,min_sqlite_version_3_45_3,pkg-config,vcpkg` on libsqlite3-sys.

The candidate GCC command was captured from cc-rs. Preprocessing that invocation confirmed the effective settings. Replaying its baseline counterpart with the four original definitions and original paths reproduced the retained baseline SQLite object byte for byte. Extracting the SQLite object from each linked Rust archive matched the corresponding native compiler output. The extracted `memory_vfs.o` was byte-identical across the two archives.

| SHA-256 of build input or native output | Baseline | Candidate |
|---|---|---|
| Prepared tree (2,130 files) | `2b39049712ee4d9c5967f623835e9d44a5b3832c64b3180d6c0ad7dc7d5726dd` | `a66ac608044e8913655ac79f0331f04234215cc1690c8ff776da525bbf3fec62` |
| Prepared libsqlite3-sys `build.rs` | `c5591353ae931c4929ad423647e3f23ed33eca1563539dacfcc708cfa73d10fc` | `87c78c9ad31b63c25b86e19f7fe7a87c5ff4ebb6d68edfc351de73b1c99eff25` |
| Additional overlay | — | `83f34151aa158eb19819020f915a2c24c9409696c602659d3d5d02e1073836d6` |
| Native `sqlite3.o` | `fcc19689d01d6a4b700ae291e90cf83eca30bc818021e4946709d3288782615e` | `609c2fc9b2f11b1633bb1b2ef2edc0f35dd9bb66ae30ee56196476d314ec75d5` |

The common target Cargo.lock SHA-256 is `14752d11b6ac9192c574f2ad666e5d10bbc6ac517dd50e4e78dbe5bdd48c5729`. The generated sdkconfig SHA-256 is `6f29186aa546aff769d16d07f56921543b7c75dc4c40fdc02a1cff504771c82d` for both links. The candidate verifier requires the exact overlay and prepared-tree hashes in addition to the existing provenance checks. [Candidate provenance](../../provenance/sqlite-footprint.json)

## Linked footprint

All figures are bytes. Delta is candidate minus baseline. Object rows are map attributions within the section totals. Gross mappings round the linker-reserved ranges to MMU pages.

| Metric | Baseline | Candidate | Delta |
|---|---:|---:|---:|
| Application image | 2,641,120 | 2,277,248 | −363,872 |
| Flash code `.flash.text` | 2,244,448 | 1,909,984 | −334,464 |
| Flash constants `.flash.rodata` | 291,832 | 263,704 | −28,128 |
| Flash app description / init array / TLS data | 288 / 276 / 16 | 288 / 276 / 16 | 0 / 0 / 0 |
| Internal `.iram0.text` | 74,288 | 74,288 | 0 |
| Internal `.dram0.data` | 29,674 | 28,394 | −1,280 |
| Internal `.dram0.bss` | 11,848 | 11,848 | 0 |
| Sum of those three internal sections | 115,810 | 114,530 | −1,280 |
| SQLite object, flash code | 1,168,416 | 835,066 | −333,350 |
| SQLite object, flash constants | 46,217 | 31,301 | −14,916 |
| SQLite object, internal data / BSS | 12,760 / 654 | 11,424 / 654 | −1,336 / 0 |
| SQLite object, total attributed | 1,228,047 | 878,445 | −349,602 |
| Gross instruction mapping | 2,293,760 | 1,966,080 | −327,680 |
| Gross read-only mapping | 327,680 | 327,680 | 0 |
| Gross XiP PSRAM mapping | 2,621,440 | 2,293,760 | −327,680 |
| Rust static archive (build artifact) | 10,026,720 | 8,769,682 | −1,257,038 |
| ELF file including debug information | 10,220,852 | 9,500,856 | −719,996 |

The read-only reserved span shrank from 292,448 to 264,288 bytes and still occupies five pages. The link maps attribute 13,216 fewer bytes to the mergeable string section under `stdio_vfs.c.obj`. Per-object attribution therefore captures only part of the image-level change. The two build roots (`D:/ws27e` and `D:/sq31e`) have equal-length names. The ELF and app descriptions also contain build paths or timestamps. Sizes above use the delivered files, including padding.

| Artifact / flash offset | Baseline SHA-256 | Candidate SHA-256 |
|---|---|---|
| Bootloader, 0x2000 | `7db09324e467f70f7e3d4f5437b783303cf5560cae51cd03f1078e0034a974a4` | `ef2f695103953b6896cda3a44513936df140fe33d0ac2824032c7101f0bd4d17` |
| Partition table, 0x8000 | `fd8026bff850ca0dee41c41305160317fffe604dda30a9bd5a701ac82d96fa17` | Same |
| Application, 0x10000 | `768e6cc267b87dda3bdb77d9140f9272a4e55e159feeb5789e113f1c147bcc1d` | `910a585860403ef55e9c0095d6ba438b756828360b4f0c8ca6564cf100472576` |
| ELF | `40b3e7e599c1c66e0a058abe7c7b392dbd2e166924b340c3fdac5ed77381ab03` | `1d6594757a8e9274dfff48001be79faf98c7a51a04ef441e9761d4af307de74f` |
| Rust archive | `6a10e50c6cb848792aa119cb418b6150e70314644ca4a53dfc949cf215740150` | `a71859d9ceee25e0a2997dbaa65021496d022c319663dd6cb3b8cd7bac370e2e` |

Both bootloaders are 23,376 bytes. The candidate fits the 4 MiB factory partition with 1,917,056 bytes free. esptool validated its checksum, image hash, revision range and embedded ELF identity.

## Host results

| Candidate check | Result and coverage |
|---|---|
| Windows MSVC, actual constructor and `workload_host` | 1/1 passed. Schema initialization, exclusive state ownership, two 4 KiB-to-8 KiB replacements and readback, four 16 KiB cache blobs, committed 24 KiB replacement, rolled-back overwrite, peak callback and post-drop ownership. |
| `tor-dirmgr` library, native Windows filesystem VFS | 49/49 passed. Includes schema, certificates, descriptors, consensus, protocol status, blob cleanup and private-cache tests. |
| Same four `private_cache_` cases, device VFS on Windows | 4/4 passed. Transactions and foreign-key cascades, expiration, isolation, volatility, read-only rejection and a capacity failure preserving the committed value. |
| MinGW pthread `vfs_test.c`, OS_OTHER | All three groups passed. Contending thread received `SQLITE_BUSY` and reacquired after release. Private rollback, random/time callbacks and refusal of disk open, attach, access and deletion passed. |
| Profile check against the constructor's MSVC `sqlite3.lib` | Passed. SQLite reported candidate options, selected the sole private VFS, rejected an allocation larger than the fixed arena and serviced the next allocation inside it. [Test source](../../experiments/sqlite-footprint/profile_host.c) |
| Existing allocator failure injection | 1/1 passed. The old aligned, zeroed allocation survived failed reallocation. |

The Windows constructor uses SQLite's Windows mutex and host clock/RNG. The MinGW control separately exercises the pthread implementation with the candidate SQLite definitions. On the P4 the image selects OS_OTHER, real pthread mutexes, ESP entropy/time, memory-only VFS and memsys5. The 1,572,864-byte arena and offline provider-denial code are part of the verified prepared tree.

An initial joint Cargo invocation built the device-VFS directory-manager test executable, but MSVC could not link the separate firmware unit harness against ESP-IDF-only symbols. Direct execution of the directory-manager binary passed all four cases. A second, independently prepared host lab reproduced the four passes with a successful Cargo exit. Its only test wiring was a dev-dependency on the already locked libsqlite3-sys to select `lab-device-vfs`; its lockfile gained one dependency edge. The target and constructor used the original lockfile.

## Reproduction

Start in the standalone checkout with the pinned Windows toolchain, activated IDF 6.1.1 environment and populated Cargo cache described in the [build instructions](../../README.md#prepare-and-build). Use fresh short paths. The following PowerShell builds the candidate from public inputs. Omitting the overlay and its candidate verification selects the baseline source. For the historical hardware relink use the [hardware reproduction procedure](../../experiments/arti-p4-resources/waveshare.md#reproduce-the-build-and-replay).

```powershell
$repo = (Get-Location).Path
$lab = 'D:/sq31e'
$exp = "$repo/experiments/arti-p4-resources"
$patch = "$repo/experiments/sqlite-footprint/no-fts-rtree.patch"
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true  # PowerShell 7.3+
python -B "$exp/prepare.py" $lab --board waveshare-pre3
python -B provenance/verify.py --lab $lab --board waveshare-pre3
git -C $lab apply --whitespace=error $patch
python -B provenance/verify.py --lab $lab --board waveshare-pre3 --sqlite-footprint

# Generate the early-board configuration. The measured build copied the
# successful 16 KiB sdkconfig directly. These two edits reproduce its bytes.
python "$env:IDF_PATH/tools/idf.py" -C "$lab/p4-image" -B "$lab/idf" -D "SDKCONFIG=$lab/sdkconfig" -D IDF_TARGET=esp32p4 -D "PROBE_ARCHIVE=$lab/profile.a" reconfigure
$config = [IO.File]::ReadAllText("$lab/sdkconfig")
[IO.File]::WriteAllText("$lab/sdkconfig", $config.Replace('MAIN_TASK_STACK_SIZE=8192', 'MAIN_TASK_STACK_SIZE=16384'))
if ((Get-FileHash "$lab/sdkconfig").Hash -ne '6f29186aa546aff769d16d07f56921543b7c75dc4c40fdc02a1cff504771c82d') { throw 'Unexpected sdkconfig' }
$env:CC_ENABLE_DEBUG_OUTPUT = '1'
python -B "$exp/build.py" $lab C
```

For host tests, use the same patched source and the pinned Rust compiler. The JSON build messages identify the actual constructor SQLite library for the C check. Run `cl` from an x64 Visual Studio developer shell.

```powershell
$env:RUSTUP_TOOLCHAIN = 'nightly-2026-10-19'
$env:CARGO_NET_OFFLINE = 'true'
$env:CARGO_TARGET_DIR = "$lab/host-target"
$env:LIBSQLITE3_FLAGS = '-DSQLITE_OMIT_WAL -DSQLITE_MAX_MMAP_SIZE=0 -DSQLITE_OMIT_LOAD_EXTENSION -DSQLITE_ENABLE_MEMSYS5'
Push-Location $lab
try {
    cargo test --locked -p p4-runtime-probe --no-default-features --features constructor --test workload_host --message-format json > workload.jsonl
    $sqlite = Get-Content workload.jsonl | Where-Object { $_.StartsWith('{') } | ConvertFrom-Json | Where-Object { $_.reason -eq 'build-script-executed' -and $_.package_id -match 'libsqlite3-sys' }
    cl /nologo /std:c11 /MD /W4 /I "$lab/p4-deps/libsqlite3-sys-0.39.1/sqlite3" "$repo/experiments/sqlite-footprint/profile_host.c" "$($sqlite.out_dir)/sqlite3.lib" bcrypt.lib advapi32.lib user32.lib
    ./profile_host.exe
    cargo test --locked -p tor-dirmgr --no-default-features --features static,lab-private-cache --lib
    $env:SG27_ALLOCATOR_SOURCE = "$lab/p4-runtime-probe/src/allocator.rs"
    rustc --edition 2024 --test "$exp/allocator_failure.rs" -o allocator-test.exe
    ./allocator-test.exe
} finally { Pop-Location }
```

For the additional private-suite run, prepare and verify a second candidate lab. Append the following table to its `crates/tor-dirmgr/Cargo.toml`, run the directory-manager command above with `--offline` in place of `--locked` and the filter `private_cache_`, then repeat with `--locked`. The only allowed lockfile difference for this check is the new `"libsqlite3-sys"` entry in `tor-dirmgr`'s dependency list.

```toml
[dev-dependencies.libsqlite3-sys]
version = "=0.39.1"
features = ["lab-device-vfs"]
```

Run the pthread control from the prepared libsqlite3-sys directory with MinGW-w64 GCC. This uses the candidate's bundled definitions and OS_OTHER callbacks with the Windows RNG and clock. [Existing VFS test](../../experiments/arti-p4-storage/vfs_test.c)

```powershell
Push-Location "$lab/p4-deps/libsqlite3-sys-0.39.1"
try {
    $defines = @(
        'SQLITE_CORE','SQLITE_DEFAULT_FOREIGN_KEYS=1','SQLITE_ENABLE_API_ARMOR','SQLITE_ENABLE_COLUMN_METADATA',
        'SQLITE_ENABLE_DBSTAT_VTAB','SQLITE_ENABLE_JSON1','SQLITE_ENABLE_LOAD_EXTENSION=1','SQLITE_ENABLE_STAT4',
        'SQLITE_SOUNDEX','SQLITE_THREADSAFE=1','SQLITE_USE_URI','HAVE_USLEEP=1','HAVE_ISNAN','_POSIX_THREAD_SAFE_FUNCTIONS',
        'SQLITE_OS_OTHER=1','SIMPLEGO_LAB_PTHREAD_MUTEX=1','SQLITE_TEMP_STORE=3','SQLITE_OMIT_DESERIALIZE=1'
    ) | ForEach-Object { "-D$_" }
    $flags = $env:LIBSQLITE3_FLAGS.Split(' ')
    gcc -O1 @defines @flags -Isqlite3 sqlite3/sqlite3.c sqlite3/memory_vfs.c "$repo/experiments/arti-p4-storage/vfs_test.c" -pthread -lbcrypt -o "$lab/vfs-test.exe"
    & "$lab/vfs-test.exe"
} finally { Pop-Location }
```

The local evidence archive contains the executed MinGW argument vector, both target compiler argument vectors, preprocessor dumps, configuration files, objects, host test logs, size reports, link maps and complete images.

## Evidence and decision

Local archive `D:/sq31-evidence/031-sqlite-footprint.zip` is 22,832,235 bytes, SHA-256 `6fc5b5f940bea9745db997c390766e00f9912002ae5d6f1fd97d6c2ebd6c0237`. All 68 payload files were read back and checked against the enclosed SHA-256 manifest. The successful hardware archive remains at `D:/ws27-com8-run01/milestone-archives/16KiB-PASS.zip`, SHA-256 `d28df792543c6c5841c0bbc80e9b4188d1c3a857b6cbb85d7472dbfa62ba306b`.

Retain the smaller variant as an opt-in for review. A candidate board run is the next decision before adopting it as the hardware baseline. The 7,860-byte stack headroom and the 497,472-byte SQLite high-water mark belong to the baseline's bounded workload. Candidate runtime heap, stack, startup, live Tor connections and phone integration remain unmeasured. The next functional storage milestone is durable client and Guard state with defined failure behavior.
