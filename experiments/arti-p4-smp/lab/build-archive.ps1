# #086: cross-build the Tor archive with the SimpleGo transport (feature board) and
# rename its C allocator and entropy imports (LAB ONLY).
param([string]$BuildDir = 'D:/t86/dev/build', [string]$Out = 'D:/t86/sgtor.a')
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
$env:CARGO_TARGET_RISCV32IMAFC_ESP_ESPIDF_RUSTFLAGS = '--cfg espidf_time64 --cfg espidf_picolibc'
$env:CC_riscv32imafc_esp_espidf = 'riscv32-esp-elf-gcc'
$env:AR_riscv32imafc_esp_espidf = 'riscv32-esp-elf-ar'
$env:CFLAGS_riscv32imafc_esp_espidf = "@$BuildDir/toolchain/cflags -DESP_PLATFORM -D_GNU_SOURCE -I$BuildDir/config -I$env:IDF_PATH/components/esp_libc/platform_include"
$env:CARGO_TARGET_DIR = 'D:/t82/target-board'
Push-Location D:/t82
try {
    cargo build --locked --release -p p4-tor --features board --target riscv32imafc-esp-espidf '-Zbuild-std=std,panic_abort' '-Zbuild-std-features=optimize_for_size'
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    Copy-Item "$env:CARGO_TARGET_DIR/riscv32imafc-esp-espidf/release/libp4_tor.a" $Out
    # C code in the archive allocates from PSRAM (tor_c_* in lab.c, #082). Its entropy
    # comes from the SimpleGo core (sg_entropy_fill, fail closed): simplego_tor_* in
    # sg_transport_tor.c.
    riscv32-esp-elf-objcopy --redefine-sym malloc=tor_c_malloc --redefine-sym calloc=tor_c_calloc `
        --redefine-sym realloc=tor_c_realloc --redefine-sym esp_fill_random=simplego_tor_fill_random `
        --redefine-sym esp_random=simplego_tor_random --redefine-sym getrandom=simplego_tor_getrandom $Out
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    # The core's zstd and the archive's zstd stay apart (prefix sgtor_).
    $nm = (Get-Command riscv32-esp-elf-nm).Source
    python D:/t86/zstd_rename.py $Out $nm D:/t86/zstd.syms
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    riscv32-esp-elf-objcopy --redefine-syms D:/t86/zstd.syms $Out
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
} finally { Pop-Location }
