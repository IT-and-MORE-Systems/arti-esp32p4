# #086: build the headless SimpleGo device image for COM8 (LAB ONLY).
# -Variant dns|onion picks the private TEST_RELAY fragment (never in the repository).
param([Parameter(Mandatory)][ValidateSet('dns','onion')][string]$Variant, [switch]$Reconfigure)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$env:IDF_TOOLS_PATH = 'D:/SimpleGo/espressif'
$env:IDF_PYTHON_ENV_PATH = 'D:/SimpleGo/espressif/python_env/idf6.1_py3.13_env'
. D:/SimpleGo/esp-idf/v6.1.1/export.ps1 | Out-Null
if ((git -C $env:IDF_PATH rev-parse HEAD) -ne '051e4c4eb20346e043cdd47bc388fde75ff8af63') { throw 'Unexpected IDF revision' }
if ((git -C D:/t86/simplego rev-parse HEAD) -notlike '5232f3f*') { throw 'Unexpected SimpleGo revision' }
if (git -C D:/t86/simplego status --porcelain --untracked-files=no) { throw 'SimpleGo clone has local changes' }
$private = "C:/Projects/SimpleGo-private/086/relay-$Variant.defaults"
$idfArgs = @('-C','D:/t86/dev','-B',"D:/t86/dev/build-$Variant",'-D',"SDKCONFIG=D:/t86/dev/sdkconfig-$Variant",
             '-D',"SDKCONFIG_DEFAULTS=D:/t86/dev/sdkconfig.defaults;$private",'-D','IDF_TARGET=esp32p4',
             '-D','SIMPLEGO_DIR=D:/t86/simplego','-D','SIMPLEGO_TOR_DIR=C:/Projects/SimpleGo/arti-esp32p4-bootstrap/components/simplego_tor',
             '-D','SIMPLEGO_TOR_ARCHIVE=D:/t86/sgtor.a','-D','H78_VARIANT=fix')
if ($Reconfigure) { idf.py @idfArgs reconfigure; exit $LASTEXITCODE }
idf.py @idfArgs build
exit $LASTEXITCODE
