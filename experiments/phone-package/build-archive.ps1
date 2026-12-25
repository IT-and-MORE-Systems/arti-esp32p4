# #105: build the Tor archive of the Phone package (the "source" way to link,
# and the file the "prebuilt" way pins). Production profile: the p4-tor crate
# with feature `board` only (no `lab`: no laboratory hooks or rows), built
# against the Phone's chip and PSRAM settings (the link-check project's
# configuration), source paths remapped, debug sections stripped. Writes
# components/simplego_tor/prebuilt/<file> and its pin (prebuilt/archive.cmake),
# then builds the link check with the pinned archive.
#   pwsh -File build-archive.ps1 -SimpleGo D:/t101/simplego -EspHosted <esp_hosted 3.1.0 folder>
param([string]$Lab = 'D:/t82', [string]$Out = 'D:/t105/phone', [Parameter(Mandatory)][string]$SimpleGo,
      [Parameter(Mandatory)][string]$EspHosted, [string]$Version = '0.105.0')
$ErrorActionPreference = 'Stop'
$env:RUSTUP_HOME = 'D:/SimpleGo/lab/sgtor004c-3ce48f16188347f993c43c333b53af17/rustup'
$env:RUSTUP_TOOLCHAIN = 'nightly-2026-10-19'
$env:CARGO_NET_OFFLINE = 'true'
$env:CARGO_BUILD_JOBS = '8'
$env:CARGO_PROFILE_RELEASE_OPT_LEVEL = 's'
$env:LIBSQLITE3_FLAGS = '-DSQLITE_OMIT_WAL -DSQLITE_MAX_MMAP_SIZE=0 -DSQLITE_OMIT_LOAD_EXTENSION -DSQLITE_ENABLE_MEMSYS5'
$env:CC_ENABLE_DEBUG_OUTPUT = '0'
$env:PYTHONUTF8 = '1'
$env:IDF_TOOLS_PATH = 'D:/SimpleGo/espressif'
$env:IDF_PYTHON_ENV_PATH = 'D:/SimpleGo/espressif/python_env/idf6.1_py3.13_env'
. D:/SimpleGo/esp-idf/v6.1.1/export.ps1 | Out-Null
if ((git -C $env:IDF_PATH rev-parse HEAD) -ne '051e4c4eb20346e043cdd47bc388fde75ff8af63') { throw 'Unexpected IDF revision' }
$repo = (Resolve-Path "$PSScriptRoot/../..").Path.Replace('\','/')
$torDir = "$repo/components/simplego_tor"
foreach ($f in 'arti.rs','board_smp.rs','lossy.rs','mod.rs','status.rs','tokens.rs','transport.rs') {
    Copy-Item "$torDir/rust/$f" "$Lab/p4-tor/src/sgtor/$f" -Force
}
$proj = "$PSScriptRoot/link-check"
$buildDir = "$Out/build"
$idfArgs = @('-C', $proj, '-B', $buildDir, '-D', "SDKCONFIG=$Out/sdkconfig", '-D', "SIMPLEGO_DIR=$SimpleGo", '-D', "ESP_HOSTED_DIR=$EspHosted")
# 1. The Phone's configuration (toolchain flags and sdkconfig.h for the C parts of the archive).
idf.py @idfArgs '-D' 'SIMPLEGO_TOR_ARCHIVE=NONE' reconfigure
if ($LASTEXITCODE) { exit $LASTEXITCODE }
# 2. The archive: production profile, paths of this machine remapped.
$cargoHome = if ($env:CARGO_HOME) { $env:CARGO_HOME } else { "$env:USERPROFILE/.cargo" }
$remap = "--remap-path-prefix=$($Lab.Replace('/','\'))=/arti --remap-path-prefix=$Lab=/arti " +
         "--remap-path-prefix=$($cargoHome.Replace('/','\'))=/cargo --remap-path-prefix=$($env:RUSTUP_HOME.Replace('/','\'))=/rustup " +
         "--remap-path-prefix=$($env:RUSTUP_HOME)=/rustup"
$env:CARGO_TARGET_RISCV32IMAFC_ESP_ESPIDF_RUSTFLAGS = "--cfg espidf_time64 --cfg espidf_picolibc $remap"
$env:CC_riscv32imafc_esp_espidf = 'riscv32-esp-elf-gcc'
$env:AR_riscv32imafc_esp_espidf = 'riscv32-esp-elf-ar'
$env:CFLAGS_riscv32imafc_esp_espidf = "@$buildDir/toolchain/cflags -DESP_PLATFORM -D_GNU_SOURCE -I$buildDir/config -I$env:IDF_PATH/components/esp_libc/platform_include -ffile-prefix-map=$Lab=/arti"
$env:CARGO_TARGET_DIR = "$Lab/target-phone"
# #172: exits are in (a relay without an onion address is reached by its name).
Remove-Item Env:SGTOR_EXIT_OFF -ErrorAction SilentlyContinue
Push-Location $Lab
try {
    cargo build --release -p p4-tor --features board --target riscv32imafc-esp-espidf '-Zbuild-std=std,panic_abort' '-Zbuild-std-features=optimize_for_size'
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
} finally { Pop-Location }
New-Item -ItemType Directory -Force $Out | Out-Null
$archive = "$Out/libsimplego_tor.a"
Copy-Item "$env:CARGO_TARGET_DIR/riscv32imafc-esp-espidf/release/libp4_tor.a" $archive -Force
# 3. As the desk build: the archive's C allocator, entropy and zstd names.
# #112: every libc write() of the archive goes through sgtor_stdio_write
# (sg_tor_threads.c): a failed console write is dropped, never a Rust panic.
riscv32-esp-elf-objcopy --redefine-sym malloc=tor_c_malloc --redefine-sym calloc=tor_c_calloc `
    --redefine-sym realloc=tor_c_realloc --redefine-sym free=tor_c_free `
    --redefine-sym esp_fill_random=simplego_tor_fill_random --redefine-sym esp_random=simplego_tor_random `
    --redefine-sym getrandom=simplego_tor_getrandom `
    --redefine-sym write=sgtor_stdio_write $archive
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$nm = (Get-Command riscv32-esp-elf-nm).Source
python "$repo/experiments/arti-p4-smp/lab/zstd_rename.py" $archive $nm "$Out/zstd.syms"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
riscv32-esp-elf-objcopy --redefine-syms "$Out/zstd.syms" $archive
if ($LASTEXITCODE) { exit $LASTEXITCODE }
# Debug sections and the embedded LLVM bitcode (.llvmbc, .llvmcmd: about 90 %
# of the file, never used by the linker) are not shipped.
riscv32-esp-elf-strip --strip-debug $archive
if ($LASTEXITCODE) { exit $LASTEXITCODE }
riscv32-esp-elf-objcopy --remove-section=.llvmbc --remove-section=.llvmcmd $archive
if ($LASTEXITCODE) { exit $LASTEXITCODE }
# 4. No laboratory export in the production archive.
$lab = & $nm -g --defined-only $archive | Select-String -Pattern ' (sgtor_lab_\w+|sgtor_service_(ignore_dir|dir_update|check_targets|prof_row|hw_row|mem_row|exit_path|reestimate_now|clock_row))$'
if ($lab) { throw "laboratory exports in the production archive: $lab" }
# 5. Pin it.
$file = "libsimplego_tor-$Version-esp32p4-idf6.1.1.a"
$sha = (Get-FileHash -Algorithm SHA256 $archive).Hash.ToLower()
Copy-Item $archive "$torDir/prebuilt/$file" -Force
@"
# #105: the pinned Tor archive of this component (the "prebuilt" way to link;
# CMakeLists.txt). Written by experiments/phone-package/build-archive.ps1; the
# file itself is not in git (prebuilt/*.a): docs/integration-phone.md says
# where it comes from. Built for ESP-IDF v6.1.1 (051e4c4), esp32p4 (rev 3),
# picolibc, Rust nightly-2026-10-19, p4-tor feature board (no lab).
set(SIMPLEGO_TOR_PREBUILT_VERSION "$Version")
set(SIMPLEGO_TOR_PREBUILT_FILE "$file")
set(SIMPLEGO_TOR_PREBUILT_SHA256 "$sha")
"@ | Set-Content -NoNewline -Encoding utf8 "$torDir/prebuilt/archive.cmake"
Write-Output "archive $file $sha $((Get-Item $archive).Length) bytes"
# 6. The link check with the pinned archive (no Rust toolchain in this step).
idf.py @idfArgs '-D' 'SIMPLEGO_TOR_ARCHIVE=' build
exit $LASTEXITCODE
