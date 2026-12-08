# #078: build one Hosted variant of the #055 channel image, the #060 held or
# linger image, or the C6 updater, in a lab made by generate.py. The Rust
# archives are the copied lab archives; no Cargo run.
param([Parameter(Mandatory)] [string]$Lab,
      [Parameter(Mandatory)] [ValidateSet('base','count','fix','updater','held','linger')] [string]$Variant)
$ErrorActionPreference = 'Stop'
if (-not $env:IDF_PATH) { throw 'Run in the pinned IDF environment' }
if ((git -C $env:IDF_PATH rev-parse HEAD) -ne '051e4c4eb20346e043cdd47bc388fde75ff8af63') { throw 'Unexpected IDF revision' }
$root = (Resolve-Path $Lab).Path.Replace('\','/')
$exp = Split-Path $PSScriptRoot -Parent
# The #055 channel archive, or the #060 held/linger archives in a lab made from
# the #060 stress lab. 'base' rebuilds the unmodified #055 image to show it matches.
$archives = @{ 'channel' = '6bf3a6f26a53c8cb0d781b0c4c250da25e74e533b2d4582ed8f220233c7a2784'
               'held'    = '5072767c8822cecec0e3cf69562c4b12f181c605c00fa1e975ffc7cf442eaec7'
               'linger'  = 'fcaaa59523c910a6085564025a8271bc1a567c38cd5849537ec5febc6519726c' }
$kind = if ($Variant -in 'held','linger') { $Variant } else { 'channel' }
$archive = "$root/$kind.a"
if ((Get-FileHash $archive -Algorithm SHA256).Hash.ToLower() -ne $archives[$kind]) {
    throw 'Unexpected Rust archive'
}
$buildDir = "$root/idf-$Variant"
$cfg = "$root/sdkconfig-$Variant"
python -B "$exp/rxdiag/board_choice.py" seed $cfg
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if ($Variant -eq 'updater') {
    # The C6 updater: its own project, the fix variant of the Hosted overlay, the C6 image embedded.
    $idfArgs = @('-C',"$root/updater",'-B',$buildDir,'-D',"SDKCONFIG=$cfg",'-D','IDF_TARGET=esp32p4','-D','H78_VARIANT=fix')
} else {
    $idfArgs = @('-C',"$root/p4-image",'-B',$buildDir,'-D',"SDKCONFIG=$cfg",'-D','IDF_TARGET=esp32p4',
                 '-D',"PROBE_ARCHIVE=$archive",'-D','PLATFORM_FAULT_PROBE=OFF')
    if ($kind -ne 'channel') { $idfArgs += @('-D',"SG58_PROFILE=$kind",'-D','H78_VARIANT=fix') }
    elseif ($Variant -ne 'base') { $idfArgs += @('-D',"H78_VARIANT=$Variant") }
}
idf.py @idfArgs reconfigure
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$project = if ($Variant -eq 'updater') { 'updater' } else { 'p4-image' }
python -B "$exp/verify_config.py" $cfg "$root/$project/dependencies.lock"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
python -B "$exp/rxdiag/board_choice.py" check $cfg "$buildDir/config/sdkconfig.h"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
idf.py @idfArgs build
exit $LASTEXITCODE
