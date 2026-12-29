# Run on the workstation with the native Docker renderer. Ctrl+C stops the foreground supervisor.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Destination,
    [Parameter(Mandatory)][string]$Identity,
    [string]$BindAddress = "",
    [ValidateRange(1,65535)][int]$RemotePort = 18446,
    [ValidateRange(1,65535)][int]$LocalPort = 8080,
    [string]$BindInterface = "",
    [switch]$Check
)
$ErrorActionPreference = 'Stop'
if ($Destination -notmatch '^[a-zA-Z0-9_][a-zA-Z0-9._-]*@[a-zA-Z0-9.-]+$') { throw 'Expected user@host' }
if ($BindAddress -and $BindInterface) { throw 'Choose either BindAddress or BindInterface' }
$key = (Resolve-Path -LiteralPath $Identity).Path
$ssh = (Get-Command ssh.exe).Source
$common = @(
    '-T', '-x', '-a', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes',
    '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=12',
    '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3', '-i', $key
)

function Get-RendererBinding {
    if (!$BindInterface) { return $BindAddress }
    # Re-resolve on every reconnect. If the interface is down, never fall
    # back to the default route or a different interface with a similar name.
    $selected = Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred -ErrorAction SilentlyContinue |
        Where-Object { $_.InterfaceAlias -eq $BindInterface -and !$_.SkipAsSource } |
        Select-Object -First 1
    return $selected.IPAddress
}

if ($Check) {
    # Probe the existing forward without acquiring a renderer slot or creating another tunnel.
    $local = Invoke-RestMethod -Uri "http://127.0.0.1:${LocalPort}/readyz" -TimeoutSec 6 -SkipHttpErrorCheck
    if ($local.ready -ne $true) { throw 'Local renderer is not ready yet' }
    $address = Get-RendererBinding
    if ($BindInterface -and !$address) { throw 'Selected interface has no available IPv4 address' }
    $probe = $common + @('-o', 'ClearAllForwardings=yes')
    if ($address) { $probe += @('-b', $address) }
    $json = & $ssh @probe $Destination "curl -sS --max-time 6 http://127.0.0.1:${RemotePort}/readyz"
    if ($LASTEXITCODE) { throw 'Cannot reach the renderer over the existing SSH bridge' }
    $remote = $json | ConvertFrom-Json
    if ($remote.ready -ne $true) { throw 'Renderer is not ready through the existing SSH bridge' }
    if ([bool]$remote.liveKeyboard -ne [bool]$local.liveKeyboard) { throw 'Renderer capabilities differ' }
    [pscustomobject]@{
        LocalReady = $local.ready
        BridgeReady = $remote.ready
        Busy = $remote.busy
        LiveKeyboard = [bool]$remote.liveKeyboard
    }
    return
}

$connect = $common + @(
    '-N', '-o', 'ExitOnForwardFailure=yes',
    '-R', "127.0.0.1:${RemotePort}:127.0.0.1:${LocalPort}"
)
$delay = 5
while ($true) {
    $started = Get-Date
    $address = Get-RendererBinding
    if (!$BindInterface -or $address) {
        $options = $connect
        if ($address) { $options += @('-b', $address) }
        & $ssh @options $Destination
    }
    if (((Get-Date) - $started).TotalSeconds -gt 60) { $delay = 5 }
    Start-Sleep -Seconds $delay
    $delay = [Math]::Min(60, $delay * 2)
}
