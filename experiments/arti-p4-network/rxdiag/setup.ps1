# Windows PowerShell. Inventory and credentials are written only under the private root.
param([Parameter(Mandatory)][string]$Root, [Parameter(Mandatory)][string]$Previous,
      [Parameter(Mandatory)][ValidateSet("start","sample","stop")][string]$Action)
$ErrorActionPreference = 'Stop'
$folder = Join-Path $Root 'hotspot'
$manager = Join-Path (Split-Path $PSScriptRoot) 'hotspot.ps1'
if ($Action -eq 'stop') {
    & $manager stop $folder
    Remove-Item -LiteralPath (Join-Path $folder 'temporary.json')
    return
}
if ($Action -eq 'start') {
    & $manager start $folder
} elseif (!(Test-Path -LiteralPath (Join-Path $folder 'owned-session'))) {
    throw 'No owned hotspot session'
}
& $manager inventory $folder
$clients = Get-Content -Raw (Join-Path $folder 'clients.json') | ConvertFrom-Json
if ($clients.state -ne 'On' -or @($clients.clients).Count -ne 0) { throw 'Unexpected client before capture' }
$ip = @()
for ($i=0; $i -lt 45; $i++) {
    $found = @(Get-NetAdapter -IncludeHidden | Where-Object {
        $_.Status -eq 'Up' -and $_.InterfaceDescription -like 'Microsoft Wi-Fi Direct Virtual Adapter*'
    })
    if ($found.Count -gt 1) { throw 'Ambiguous hotspot adapter' }
    if ($found.Count -eq 1) {
        $adapter = $found[0]
        $ip = @(Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $adapter.ifIndex -ErrorAction SilentlyContinue |
            Where-Object { $_.AddressState -eq 'Preferred' -and $_.IPAddress -notlike '169.254.*' })
        if ($ip.Count -eq 1) { break }
    }
    Start-Sleep -Seconds 1
}
if ($ip.Count -ne 1) { throw 'No unique preferred hotspot IPv4 address before deadline' }
$cfg = Get-Content -Raw (Join-Path $Previous 'hotspot/app.json') | ConvertFrom-Json
$cfg.interface_index = $adapter.ifIndex
$cfg.interface_guid = $adapter.InterfaceGuid.ToString()
$cfg.host = $ip[0].IPAddress
$cfg.dhcp_server = $cfg.host
$cfg.bssid = $adapter.MacAddress.Replace('-',':').ToLowerInvariant()
$bytes = [Net.IPAddress]::Parse($cfg.host).GetAddressBytes()
for ($i=0; $i -lt 4; $i++) {
    $bits = [Math]::Max(0,[Math]::Min(8,[int]$ip[0].PrefixLength - 8*$i))
    $bytes[$i] = $bytes[$i] -band ((255 -shl (8-$bits)) -band 255)
}
$cfg.approved_lan = ([Net.IPAddress]::new($bytes)).ToString() + '/' + $ip[0].PrefixLength
$old = Get-Content -Raw (Join-Path $Previous 'hotspot/held/manifest.json') | ConvertFrom-Json
$cfg | Add-Member -NotePropertyName port -NotePropertyValue $old.port
$dump = 'C:/Program Files/Wireshark/dumpcap.exe'
$devices = @(& $dump -D)
$devices | Set-Content (Join-Path $folder 'components.txt')
$guid = ([guid]$adapter.InterfaceGuid).ToString('B')
$match = @($devices | Where-Object { $_ -match [regex]::Escape(('\Device\NPF_'+$guid)) })
if ($match.Count -ne 1 -or $match[0] -notmatch '^(\d+)\. ') { throw 'Capture ordinal unavailable' }
$ordinal = $Matches[1]
$sampleName = 'sample-' + [DateTime]::UtcNow.Ticks + '.pcapng'
$sample = Join-Path $folder $sampleName
# Redirect native stderr outside the Windows PowerShell error stream.
$psi = [Diagnostics.ProcessStartInfo]::new()
$psi.FileName = $dump
$psi.Arguments = '-i ' + $ordinal + ' -s 0 -a duration:8 -w "' + $sample + '"'
$psi.CreateNoWindow = $true
$psi.UseShellExecute = $false
$psi.RedirectStandardError = $true
$p = [Diagnostics.Process]::Start($psi)
$log = $p.StandardError.ReadToEndAsync()
# A single host-originated subnet broadcast supplies a known packet on an idle
# interface. This is before any diagnostic boot and is separate from case evidence.
for ($i=0; $i -lt 40 -and !(Test-Path $sample) -and !$p.HasExited; $i++) {
    Start-Sleep -Milliseconds 100
}
if ((Test-Path $sample) -and !$p.HasExited) {
    $broadcast = $bytes.Clone()
    for ($i=0; $i -lt 4; $i++) {
        $bits = [Math]::Max(0,[Math]::Min(8,[int]$ip[0].PrefixLength - 8*$i))
        $broadcast[$i] = $bytes[$i] -bor (255 -shr $bits)
    }
    $udp = [Net.Sockets.UdpClient]::new([Net.IPEndPoint]::new([Net.IPAddress]::Parse($cfg.host),0))
    try {
        $udp.EnableBroadcast = $true
        $udp.Ttl = 1
        $null = $udp.Send([byte[]]@(0),1,[Net.IPEndPoint]::new([Net.IPAddress]::new($broadcast),9))
    } finally { $udp.Dispose() }
}
if (!$p.WaitForExit(15000)) { throw 'Sample capture timed out' }
[IO.File]::WriteAllText(($sample + '.stderr'),$log.Result)
if ($p.ExitCode -ne 0) { throw 'Sample capture failed' }
$cfg.sample = 'hotspot/' + $sampleName
$cfg.sample_sha256 = (Get-FileHash $sample).Hash.ToLowerInvariant()
[IO.File]::WriteAllText((Join-Path $folder 'app.json'), ($cfg | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
Write-Output 'Private hotspot inventory and sample ready'
