# #092: build the headless desk image for COM8 (LAB ONLY): the Tor archive (the Arti lab,
# default D:/t82 with lab092.patch, and components/simplego_tor/rust as p4-tor/src/sgtor)
# and the device image with the SimpleGo core (read only clone at 5232f3f).
# The relay of the core's queues comes from a private sdkconfig fragment, by path only.
param([string]$Lab = 'D:/t82', [string]$Out = 'D:/t92/desk', [string]$SimpleGo = 'D:/t86/simplego',
      [string]$Core = '5232f3f', [string]$Private = 'C:/Projects/SimpleGo-private/092', [switch]$SkipRust,
      [string]$Relay = 'relay-dns.defaults', [switch]$ExitOff, [switch]$NoXip, [int]$PhoneHeapKB = 0,
      [int]$ArenaKB = 0, [int]$TorPriority = 0, [int]$ArenaBytes = 0, [int]$RegionLargeBytes = 0,
      [switch]$Stacks133, [int]$ZoneLargeBytes = 0, [int]$ZoneMinBytes = 0, [switch]$Tags141, [switch]$Labels145, [switch]$Gens150)
# #141 (LAB ONLY): -ZoneLargeBytes B: two zones in the region, the large one B bytes
# (CONFIG_SIMPLEGO_TOR_ZONES_141, CONFIG_SIMPLEGO_TOR_ZONE_LARGE_BYTES; -ZoneMinBytes: the
# threshold, CONFIG_SIMPLEGO_TOR_ZONE_MIN_BYTES); -Tags141: caller tags and leftover tags
# (CONFIG_SIMPLEGO_TOR_TAGS_141); -Labels145: activity labels (CONFIG_SIMPLEGO_TOR_LABELS_145);
# #150: -Gens150 (with -Labels145): generation tags (CONFIG_SIMPLEGO_TOR_GENS_150).
# Off by default, as in the archive.
# #133: -RegionLargeBytes B (LAB ONLY): the large place at the region's start
# (CONFIG_SIMPLEGO_TOR_REGION_LARGE_BYTES); -Stacks133: Tor's thread stacks at #133's
# sizes (CONFIG_SIMPLEGO_TOR_STACKS_133). Both off by default, as in the archive.
# #130: -ArenaBytes B (LAB ONLY, with -PhoneHeapKB): the region in bytes (all of
# Tor since #130; 8,000,000 is not a whole KiB); wins over -ArenaKB.
# #113: -ArenaKB KB (LAB ONLY, with -PhoneHeapKB): a Phone-like boot first reserves
# a region of KB for Tor (simplego_tor_set_arena), then makes the Phone-like heap
# outside it (blocks of at most 1.0 MB). -TorPriority N: Tor's threads at
# priority N (CONFIG_SIMPLEGO_TOR_TASK_PRIORITY; 0: the Kconfig default). Use a new -Out.
# #112: -PhoneHeapKB KB (LAB ONLY): every power-on or external reset boots with the
# Phone's fragmented PSRAM and the start ceiling KB, as "torphone warm KB" would
# (a panic or watchdog restart boots without it: no loop). Use a new -Out.
# #094: -Relay names the private fragment (relay-onion.defaults: the core's queues on
# our onion relay by its onion address); -ExitOff builds the Tor side with the exit
# path off from the start (SGTOR_EXIT_OFF). Use a new -Out for another fragment: an
# existing sdkconfig keeps its relay.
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
if ((git -C $SimpleGo rev-parse HEAD) -notlike "$Core*") { throw 'Unexpected SimpleGo revision' }
if (git -C $SimpleGo status --porcelain --untracked-files=no) { throw 'SimpleGo clone has local changes' }
$repo = (Resolve-Path "$PSScriptRoot/../../..").Path.Replace('\','/')
$torDir = "$repo/components/simplego_tor"
# The transport's Rust side is built inside the lab's p4-tor crate.
foreach ($f in 'arti.rs','board_smp.rs','lossy.rs','mod.rs','status.rs','tokens.rs','transport.rs') {
    Copy-Item "$torDir/rust/$f" "$Lab/p4-tor/src/sgtor/$f" -Force
}
# The device project is built from a copy outside the repository (the component
# manager writes managed_components and dependencies.lock next to it).
$dev = "$Out/dev"
New-Item -ItemType Directory -Force "$dev/main" | Out-Null
Copy-Item "$PSScriptRoot/../device/CMakeLists.txt","$PSScriptRoot/../device/partitions.csv","$PSScriptRoot/../device/sdkconfig.defaults" $dev -Force
Copy-Item "$PSScriptRoot/../device/main/*" "$dev/main" -Force
# #096: Copy-Item keeps the source's time; a copy older than its object was not rebuilt.
Get-ChildItem "$dev/main" -File | ForEach-Object { $_.LastWriteTime = Get-Date }
$buildDir = "$Out/build"
$archive = "$Out/sgtor-desk.a"
$fragment = "$Private/$Relay"
if (-not (Test-Path $fragment)) { throw 'Private relay fragment missing' }
# #106: -NoXip: code and read-only data run from flash, not copied to PSRAM.
$defaults = "$dev/sdkconfig.defaults;$fragment"
if ($TorPriority -gt 0) {
    Set-Content "$dev/sdkconfig.prio" "CONFIG_SIMPLEGO_TOR_TASK_PRIORITY=$TorPriority"
    $defaults += ";$dev/sdkconfig.prio"
}
if ($RegionLargeBytes -gt 0 -or $Stacks133 -or $ZoneLargeBytes -gt 0 -or $Tags141 -or $Labels145 -or $Gens150) {
    $r133 = @()
    if ($RegionLargeBytes -gt 0) { $r133 += "CONFIG_SIMPLEGO_TOR_REGION_LARGE_BYTES=$RegionLargeBytes" }
    if ($Stacks133) { $r133 += "CONFIG_SIMPLEGO_TOR_STACKS_133=y" }
    if ($ZoneLargeBytes -gt 0) { $r133 += "CONFIG_SIMPLEGO_TOR_ZONES_141=y"; $r133 += "CONFIG_SIMPLEGO_TOR_ZONE_LARGE_BYTES=$ZoneLargeBytes" }
    if ($ZoneMinBytes -gt 0) { $r133 += "CONFIG_SIMPLEGO_TOR_ZONE_MIN_BYTES=$ZoneMinBytes" }
    if ($Tags141) { $r133 += "CONFIG_SIMPLEGO_TOR_TAGS_141=y" }
    if ($Labels145) { $r133 += "CONFIG_SIMPLEGO_TOR_LABELS_145=y" }
    if ($Gens150) { if (-not $Labels145) { throw '-Gens150 needs -Labels145' }; $r133 += "CONFIG_SIMPLEGO_TOR_GENS_150=y" }
    Set-Content "$dev/sdkconfig.r133" ($r133 -join "`n")
    $defaults += ";$dev/sdkconfig.r133"
}
if ($NoXip) {
    Copy-Item "$PSScriptRoot/../device/sdkconfig.noxip" $dev -Force
    $defaults += ";$dev/sdkconfig.noxip"
}
$idfArgs = @('-C', $dev, '-B', $buildDir, '-D', "SDKCONFIG=$Out/sdkconfig", '-D', "SDKCONFIG_DEFAULTS=$defaults", '-D', "DESK_XIP_OFF=$([int][bool]$NoXip)", '-D', "DESK_PHONE_HEAP_KB=$PhoneHeapKB", '-D', "DESK_ARENA_KB=$ArenaKB", '-D', "DESK_ARENA_BYTES=$ArenaBytes",
             '-D', 'IDF_TARGET=esp32p4', '-D', "SIMPLEGO_DIR=$SimpleGo", '-D', "SIMPLEGO_TOR_DIR=$torDir")
if (-not $SkipRust) {
    # 1. Configure without the archive: the Rust build needs the toolchain flags and config.
    # #105: the component refuses to configure without an archive unless told (NONE).
    idf.py @idfArgs '-D' 'SIMPLEGO_TOR_ARCHIVE=NONE' reconfigure
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    $env:CARGO_TARGET_RISCV32IMAFC_ESP_ESPIDF_RUSTFLAGS = '--cfg espidf_time64 --cfg espidf_picolibc'
    $env:CC_riscv32imafc_esp_espidf = 'riscv32-esp-elf-gcc'
    $env:AR_riscv32imafc_esp_espidf = 'riscv32-esp-elf-ar'
    $env:CFLAGS_riscv32imafc_esp_espidf = "@$buildDir/toolchain/cflags -DESP_PLATFORM -D_GNU_SOURCE -I$buildDir/config -I$env:IDF_PATH/components/esp_libc/platform_include"
    $env:CARGO_TARGET_DIR = "$Lab/target-board"
    if ($ExitOff) { $env:SGTOR_EXIT_OFF = '1' } else { Remove-Item Env:SGTOR_EXIT_OFF -ErrorAction SilentlyContinue }
    Push-Location $Lab
    try {
        # #105: the desk image keeps the lab hooks (feature lab); the Phone package does not.
        cargo build --release -p p4-tor --features board,lab --target riscv32imafc-esp-espidf '-Zbuild-std=std,panic_abort' '-Zbuild-std-features=optimize_for_size'
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    } finally { Pop-Location }
    Copy-Item "$env:CARGO_TARGET_DIR/riscv32imafc-esp-espidf/release/libp4_tor.a" $archive -Force
    # #112: every libc write() of the archive goes through sgtor_stdio_write
    # (sg_tor_threads.c): a failed console write is dropped, never a Rust panic.
    # 2. The archive's C allocator goes to the counted PSRAM allocator of lab.c; its
    # entropy to the SimpleGo core (simplego_tor_* in sg_transport_tor.c, fail closed);
    # its zstd gets the prefix sgtor_ so the core's zstd stays apart.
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
}
# 3. The image with the archive.
idf.py @idfArgs '-D' "SIMPLEGO_TOR_ARCHIVE=$archive" build
if ($LASTEXITCODE) { exit $LASTEXITCODE }
# 4. Wi-Fi is not in the image: no esp_wifi or esp_hosted symbol is linked (the IDF
# default CONFIG_ESP_WIFI_REMOTE_ENABLED only declares the option).
$wifi = riscv32-esp-elf-nm "$buildDir/sg_desk_device.elf" | Select-String -Pattern ' (esp_wifi_init|esp_wifi_start|esp_hosted_init|eh_host_init)$'
if ($wifi) { throw "Wi-Fi code linked: $wifi" }
Write-Output 'no Wi-Fi symbols linked'
exit 0
