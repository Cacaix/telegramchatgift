# Run on the workstation with the native Docker renderer. Ctrl+C stops the foreground supervisor.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Destination,
    [Parameter(Mandatory)][string]$Identity,
    [string]$BindAddress = "",
    [int]$RemotePort = 18446,
    [int]$LocalPort = 8080
)
$ErrorActionPreference = 'Stop'
if ($Destination -notmatch '^[a-zA-Z0-9._-]+@[a-zA-Z0-9.-]+$') { throw 'Expected user@host' }
$key = (Resolve-Path -LiteralPath $Identity).Path
$ssh = (Get-Command ssh.exe).Source
$connect = @(
    '-N', '-T', '-x', '-a', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes',
    '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=12', '-o', 'ExitOnForwardFailure=yes',
    '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3', '-i', $key,
    '-R', "127.0.0.1:${RemotePort}:127.0.0.1:${LocalPort}"
)
if ($BindAddress) { $connect += @('-b', $BindAddress) }
$delay = 5
while ($true) {
    $started = Get-Date
    & $ssh @connect $Destination
    if (((Get-Date) - $started).TotalSeconds -gt 60) { $delay = 5 }
    Start-Sleep -Seconds $delay
    $delay = [Math]::Min(60, $delay * 2)
}
