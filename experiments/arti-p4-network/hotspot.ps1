# Windows PowerShell 5.1. Use a user-private directory outside Git.
param([Parameter(Mandatory)][ValidateSet("start","stop","inventory")][string]$Action,
      [Parameter(Mandatory)][string]$Private)
$ErrorActionPreference = 'Stop'
$Private = (Resolve-Path -LiteralPath $Private).Path
$ErrorActionPreference = 'Continue'
& git -C $Private rev-parse --git-dir *> $null
$tracked = $LASTEXITCODE -eq 0
$ErrorActionPreference = 'Stop'
if ($tracked) { throw 'Use an access-restricted directory outside Git' }
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
$null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
$profile = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
if ($profile.NetworkAdapter.IanaInterfaceType -ne 6) { throw 'Active Internet profile is not Ethernet' }
$m = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($profile)
$prior = $m.GetCurrentAccessPointConfiguration()
$band = [Windows.Networking.NetworkOperators.TetheringWiFiBand]::TwoPointFourGigahertz
$resultType = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult]
function Wait-Operation($op) {
    $method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Length -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    }
    $task = $method.MakeGenericMethod($resultType).Invoke($null,@($op))
    if (!$task.Wait(60000)) { throw 'Tethering operation timed out' }
    if ($task.Result.Status -ne 'Success') { throw ('Tethering operation returned ' + $task.Result.Status) }
}
function Settings-Record {
    $cfg = $m.GetCurrentAccessPointConfiguration()
    ConvertTo-Json -Compress @($cfg.Ssid,$cfg.Passphrase,[int]$cfg.Band,[int]$cfg.AuthenticationKind)
}
$marker = Join-Path $Private 'owned-session'
$snapshot = Join-Path $Private 'before.dpapi'
if ($Action -eq 'start') {
    if ($m.TetheringOperationalState -ne 'Off' -or (Test-Path $marker)) { throw 'Existing hotspot or pending session' }
    $cap = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::GetTetheringCapabilityFromConnectionProfile($profile)
    if ($cap -ne 'Enabled') { throw ('Mobile Hotspot capability is ' + $cap) }
    if (!$prior.IsBandSupported($band)) { throw '2.4 GHz unavailable' }
    $credentials = Join-Path $Private 'temporary.json'
    if (!(Test-Path -LiteralPath $credentials)) {
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        try {
            $bytes = New-Object byte[] 32
            $rng.GetBytes($bytes)
            $key = [Convert]::ToBase64String($bytes)
            $rng.GetBytes($bytes)
            $name = 'Lab-' + [BitConverter]::ToString($bytes,0,8).Replace('-','')
            $text = ConvertTo-Json -Compress @{ssid=$name; password=$key}
            $stream = [IO.File]::Open($credentials,'CreateNew','Write','None')
            try {
                $data = [Text.Encoding]::UTF8.GetBytes($text)
                $stream.Write($data,0,$data.Length)
            } finally { $stream.Dispose() }
        } finally { $rng.Dispose() }
    }
    $cfg = Get-Content -Raw $credentials | ConvertFrom-Json
    $session = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringSessionAccessPointConfiguration,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]::new()
    $session.Ssid = $cfg.ssid
    $session.Passphrase = $cfg.password
    $session.Band = $band
    $session.AuthenticationKind = [Windows.Networking.NetworkOperators.TetheringWiFiAuthenticationKind]::Wpa2
    ConvertFrom-SecureString (ConvertTo-SecureString (Settings-Record) -AsPlainText -Force) | Set-Content $snapshot
    $profile.NetworkAdapter.NetworkAdapterId.ToString() | Set-Content $marker
    Wait-Operation ($m.StartTetheringAsync($session))
    if ($m.TetheringOperationalState -ne 'On') { throw 'Hotspot did not start' }
    Write-Output 'Session-only hotspot started on Ethernet'
} elseif ($Action -eq 'stop') {
    if (!(Test-Path $marker)) { throw 'No campaign session marker' }
    if ((Get-Content $marker) -ne $profile.NetworkAdapter.NetworkAdapterId.ToString()) { throw 'Upstream profile changed' }
    if ($m.TetheringOperationalState -eq 'On') { Wait-Operation ($m.StopTetheringAsync()) }
    $sec = ConvertTo-SecureString (Get-Content $snapshot)
    $saved = [Net.NetworkCredential]::new('prior',$sec).Password
    if ($m.TetheringOperationalState -ne 'Off' -or $saved -cne (Settings-Record)) { throw 'Original state not verified' }
    Remove-Item -LiteralPath $marker
    Write-Output 'Hotspot off and prior settings verified'
} else {
    $clients = @($m.GetTetheringClients() | ForEach-Object {
        @{ mac=$_.MacAddress; addresses=@($_.HostNames | ForEach-Object { $_.CanonicalName }) }
    })
    $up = $profile.NetworkAdapter.NetworkAdapterId.ToString()
    @{ state=[string]$m.TetheringOperationalState; upstream=$up; clients=$clients } |
        ConvertTo-Json -Depth 4 | Set-Content (Join-Path $Private 'clients.json') -Encoding UTF8
}
