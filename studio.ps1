# Run the complete offline application on the prepared Ubuntu worker.
# Arguments are forwarded as argv without evaluating shell expressions.
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $Forwarded = @($args | ForEach-Object {
        $Argument = ([string]$_).Replace('\', '/')
        if ($Argument -match '^([A-Za-z]):/(.*)$') {
            '/mnt/' + $Matches[1].ToLowerInvariant() + '/' + $Matches[2]
        } else {
            $Argument
        }
    })
    & wsl.exe -d Ubuntu-24.04 --exec bash -c 'exec "$HOME/.cache/telegramchat/venv/bin/python" -m studio "$@"' studio @Forwarded
    $Code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $Code
