# #090: build the Tor-over-Ethernet image with the trusted clock for COM8 (LAB ONLY).
# The Arti lab (default D:/t82 with lab090.patch applied on its #088 state) is cross-built as the
# Tor archive; its C allocator calls are renamed to the counted PSRAM
# allocator of app.c (malloc, calloc, realloc and free).
param([string]$Lab = 'D:/t82', [string]$Out = 'D:/t90/eth', [switch]$SkipRust)
$ErrorActionPreference = 'Stop'
$env:RUSTUP_HOME = 'D:/SimpleGo/lab/sgtor004c-3ce48f16188347f993c43c333b53af17/rustup'
$env:RUSTUP_TOOLCHAIN = 'nightly-2026-10-19'
$env:CARGO_NET_OFFLINE = 'true'
$env:CARGO_BUILD_JOBS = '8'
# Size: opt-level s overall; hot crates get opt-level 3 in the lab's Cargo.toml (#082).
$env:CARGO_PROFILE_RELEASE_OPT_LEVEL = 's'
$env:LIBSQLITE3_FLAGS = '-DSQLITE_OMIT_WAL -DSQLITE_MAX_MMAP_SIZE=0 -DSQLITE_OMIT_LOAD_EXTENSION -DSQLITE_ENABLE_MEMSYS5'
$env:CC_ENABLE_DEBUG_OUTPUT = '0'
$env:PYTHONUTF8 = '1'
$env:IDF_TOOLS_PATH = 'D:/SimpleGo/espressif'
$env:IDF_PYTHON_ENV_PATH = 'D:/SimpleGo/espressif/python_env/idf6.1_py3.13_env'
. D:/SimpleGo/esp-idf/v6.1.1/export.ps1 | Out-Null
if ((git -C $env:IDF_PATH rev-parse HEAD) -ne '051e4c4eb20346e043cdd47bc388fde75ff8af63') { throw 'Unexpected IDF revision' }
$device = (Resolve-Path "$PSScriptRoot/../device").Path.Replace('\','/')
New-Item -ItemType Directory -Force $Out | Out-Null
$buildDir = "$Out/build"
$archive = "$Out/tor-time.a"
$idfArgs = @('-C', $device, '-B', $buildDir, '-D', "SDKCONFIG=$Out/sdkconfig", '-D', 'IDF_TARGET=esp32p4',
             '-D', "PROBE_ARCHIVE=$archive")
idf.py @idfArgs reconfigure
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if (-not $SkipRust) {
    $env:CARGO_TARGET_RISCV32IMAFC_ESP_ESPIDF_RUSTFLAGS = '--cfg espidf_time64 --cfg espidf_picolibc'
    $env:CC_riscv32imafc_esp_espidf = 'riscv32-esp-elf-gcc'
    $env:AR_riscv32imafc_esp_espidf = 'riscv32-esp-elf-ar'
    $env:CFLAGS_riscv32imafc_esp_espidf = "@$buildDir/toolchain/cflags -DESP_PLATFORM -D_GNU_SOURCE -I$buildDir/config -I$env:IDF_PATH/components/esp_libc/platform_include"
    $env:CARGO_TARGET_DIR = "$Lab/target-board"
    Push-Location $Lab
    try {
        cargo build --release -p p4-tor --features board --target riscv32imafc-esp-espidf '-Zbuild-std=std,panic_abort' '-Zbuild-std-features=optimize_for_size'
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
        Copy-Item "$env:CARGO_TARGET_DIR/riscv32imafc-esp-espidf/release/libp4_tor.a" $archive -Force
        riscv32-esp-elf-objcopy --redefine-sym malloc=tor_c_malloc --redefine-sym calloc=tor_c_calloc `
            --redefine-sym realloc=tor_c_realloc --redefine-sym free=tor_c_free $archive
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    } finally { Pop-Location }
}
idf.py @idfArgs build
exit $LASTEXITCODE
