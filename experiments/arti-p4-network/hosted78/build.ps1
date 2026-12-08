# #078: build one Hosted variant of the #055 channel image in a lab made by
# generate.py. The Rust archive is the lab's copied #055 channel.a; no Cargo run.
param([Parameter(Mandatory)] [string]$Lab,
      [Parameter(Mandatory)] [ValidateSet('base','count','fix','updater')] [string]$Variant)
$ErrorActionPreference = 'Stop'
if (-not $env:IDF_PATH) { throw 'Run in the pinned IDF environment' }
if ((git -C $env:IDF_PATH rev-parse HEAD) -ne '051e4c4eb20346e043cdd47bc388fde75ff8af63') { throw 'Unexpected IDF revision' }
$root = (Resolve-Path $Lab).Path.Replace('\','/')
$exp = Split-Path $PSScriptRoot -Parent
$archive = "$root/channel.a"
# The #055 channel archive. 'base' rebuilds the unmodified #055 image to show it matches.
if ((Get-FileHash $archive -Algorithm SHA256).Hash.ToLower() -ne '6bf3a6f26a53c8cb0d781b0c4c250da25e74e533b2d4582ed8f220233c7a2784') {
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
    if ($Variant -ne 'base') { $idfArgs += @('-D',"H78_VARIANT=$Variant") }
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
