# Run in the pinned IDF PowerShell with the pinned Rust nightly and rust-src.
param([Parameter(Mandatory)] [string]$Lab,
      [ValidateSet('channel','underlay','fault','held','linger','rx-c','rx-rust','ps-min','ps-none')] [string]$Profile = 'channel')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path $Lab).Path.Replace('\','/')
$buildDir = "$root/idf-$Profile"
$archive = "$root/$Profile.a"
$cfg = "$root/sdkconfig-$Profile"
if ((git -C $env:IDF_PATH rev-parse HEAD) -ne '051e4c4eb20346e043cdd47bc388fde75ff8af63') { throw 'Unexpected IDF revision' }
$fault = if ($Profile -eq 'fault') { 'ON' } else { 'OFF' }
$idfArgs = @('-C',"$root/p4-image",'-B',$buildDir,'-D',"SDKCONFIG=$cfg",'-D','IDF_TARGET=esp32p4',
             '-D',"PROBE_ARCHIVE=$archive",'-D',"PLATFORM_FAULT_PROBE=$fault")
if ($Profile -in 'held','linger') { $idfArgs += @('-D',"SG58_PROFILE=$Profile") }
if ($Profile -in 'rx-c','rx-rust','ps-min','ps-none') { $idfArgs += @('-D',"SG64_PROFILE=$Profile") }
if ($Profile -in 'ps-min','ps-none') {
    # Persist the accepted Hosted board choice before the first reconfigure.
    python -B "$PSScriptRoot/rxdiag/board_choice.py" seed $cfg
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
idf.py @idfArgs reconfigure
if ($LASTEXITCODE) { exit $LASTEXITCODE }
python -B "$PSScriptRoot/verify_config.py" $cfg "$root/p4-image/dependencies.lock"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if ($Profile -in 'ps-min','ps-none') {
    python -B "$PSScriptRoot/rxdiag/board_choice.py" check $cfg "$buildDir/config/sdkconfig.h"
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
$env:RUSTUP_TOOLCHAIN = 'nightly-2026-10-19'
$env:CARGO_NET_OFFLINE = 'true'
$env:CARGO_TARGET_RISCV32IMAFC_ESP_ESPIDF_RUSTFLAGS = '--cfg espidf_time64 --cfg espidf_picolibc'
$env:CC_riscv32imafc_esp_espidf = 'riscv32-esp-elf-gcc'
$env:AR_riscv32imafc_esp_espidf = 'riscv32-esp-elf-ar'
$env:CFLAGS_riscv32imafc_esp_espidf = "@$buildDir/toolchain/cflags -DESP_PLATFORM -D_GNU_SOURCE -I$buildDir/config -I$env:IDF_PATH/components/esp_libc/platform_include"
if (!$env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR = "$root/target" }
$feat = if ($Profile -in 'underlay','rx-c','ps-min','ps-none') { @() } else { @('--features', $Profile) }
Push-Location $root
try {
    cargo build --locked --release -p p4-network @feat --target riscv32imafc-esp-espidf '-Zbuild-std=std,panic_abort'
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    Copy-Item "$env:CARGO_TARGET_DIR/riscv32imafc-esp-espidf/release/libp4_network.a" $archive
    idf.py @idfArgs build
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    if ($Profile -in 'rx-c','rx-rust','ps-min','ps-none') {
        python -B "$PSScriptRoot/rxdiag/audit.py" $Profile "$buildDir/arti_runtime_probe.elf"
        exit $LASTEXITCODE
    }
    python -B "$PSScriptRoot/audit.py" $Profile "$buildDir/arti_runtime_probe.elf"
    exit $LASTEXITCODE
} finally { Pop-Location }
