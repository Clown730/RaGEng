param(
    [string]$PidFile = "",
    [switch]$KeepUrl
)

$ErrorActionPreference = "Continue"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
if (-not $PidFile) {
    $PidFile = Join-Path $Root ".cloudflare-tunnel.pid"
}
$UrlFile = Join-Path $Root ".cloudflare-tunnel-url"

$ProcessIds = @()
if (Test-Path $PidFile) {
    $ProcessIds += Get-Content $PidFile -ErrorAction SilentlyContinue
}

$ProcessIds += Get-CimInstance Win32_Process |
    Where-Object {
        $_.CommandLine -and
        $_.CommandLine -match "cloudflared" -and
        $_.CommandLine -match "tunnel" -and
        $_.CommandLine -match "--url"
    } |
    Select-Object -ExpandProperty ProcessId

$ProcessIds = $ProcessIds |
    Where-Object { $_ } |
    ForEach-Object { [int]$_ } |
    Sort-Object -Unique

if (-not $ProcessIds) {
    Write-Host "No cloudflared quick tunnel process found." -ForegroundColor Yellow
} else {
    foreach ($ProcessId in $ProcessIds) {
        try {
            $Process = Get-Process -Id $ProcessId -ErrorAction Stop
            Write-Host "Stopping $($Process.ProcessName) [$ProcessId]..." -ForegroundColor Yellow
            Stop-Process -Id $ProcessId -Force -ErrorAction Stop
        } catch {
            Write-Host "Could not stop process ${ProcessId}: $($_.Exception.Message)" -ForegroundColor Red
        }
    }
}

Remove-Item -LiteralPath $PidFile -Force -ErrorAction SilentlyContinue
if (-not $KeepUrl) {
    Remove-Item -LiteralPath $UrlFile -Force -ErrorAction SilentlyContinue
}

Write-Host "Quick tunnel stopped." -ForegroundColor Green
