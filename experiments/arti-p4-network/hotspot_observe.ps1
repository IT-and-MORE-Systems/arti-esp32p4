# Read-only tethering client history. The caller keeps this output private.
param([Parameter(Mandatory)][string]$Folder)
$ErrorActionPreference = 'Stop'
$null = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
$null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
$profile = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
if ($profile.NetworkAdapter.IanaInterfaceType -ne 6) { throw 'Ethernet upstream required' }
$m = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($profile)
$stop = Join-Path $Folder 'observer.stop'
$path = Join-Path $Folder 'tether.jsonl'
$timer = [Diagnostics.Stopwatch]::StartNew()
$writer = [IO.StreamWriter]::new($path,$false,[Text.UTF8Encoding]::new($false))
try {
    while (!(Test-Path $stop) -and $timer.Elapsed.TotalSeconds -lt 485) {
        if ($m.TetheringOperationalState -ne 'On') { throw 'Hotspot is not active' }
        $clients = @($m.GetTetheringClients() | ForEach-Object { $_.MacAddress })
        $writer.WriteLine((ConvertTo-Json -Compress @{ms=[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds(); clients=$clients}))
        $writer.Flush()
        Start-Sleep -Milliseconds 200
    }
} finally { $writer.Dispose() }
