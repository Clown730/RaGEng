param(
    [string]$BackendUrl = "http://127.0.0.1:9622",
    [string]$LogPath = "",
    [string]$UrlFile = "",
    [string]$PidFile = "",
    [int]$WaitSeconds = 30
)

$ErrorActionPreference = "Stop"

function Update-SessionPath {
    $MachinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = @($MachinePath, $UserPath) -join ";"
}

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$LogDir = Join-Path $Root "logs"
if (-not $LogPath) {
    $LogPath = Join-Path $LogDir "cloudflared-quick-tunnel.log"
}
if (-not $UrlFile) {
    $UrlFile = Join-Path $Root ".cloudflare-tunnel-url"
}
if (-not $PidFile) {
    $PidFile = Join-Path $Root ".cloudflare-tunnel.pid"
}

New-Item -ItemType Directory -Path (Split-Path -Parent $LogPath) -Force | Out-Null
$ErrorLogPath = [System.IO.Path]::ChangeExtension($LogPath, ".err.log")

Update-SessionPath
$Cloudflared = Get-Command cloudflared -ErrorAction SilentlyContinue
if (-not $Cloudflared) {
    throw "cloudflared was not found. Install it from https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/ or with winget install Cloudflare.cloudflared."
}

if (Test-Path $PidFile) {
    $ExistingPid = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    if ($ExistingPid) {
        $ExistingProcess = Get-Process -Id ([int]$ExistingPid) -ErrorAction SilentlyContinue
        if ($ExistingProcess) {
            Write-Host "cloudflared quick tunnel already running as PID $ExistingPid" -ForegroundColor Yellow
            if (Test-Path $UrlFile) {
                Write-Host "Tunnel URL: $(Get-Content $UrlFile | Select-Object -First 1)" -ForegroundColor Cyan
            }
            exit 0
        }
    }
}

Remove-Item -LiteralPath $LogPath -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $ErrorLogPath -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $UrlFile -Force -ErrorAction SilentlyContinue

$ArgumentList = @("tunnel", "--url", $BackendUrl, "--no-autoupdate")
$Process = Start-Process `
    -FilePath $Cloudflared.Source `
    -ArgumentList $ArgumentList `
    -WorkingDirectory $Root `
    -RedirectStandardOutput $LogPath `
    -RedirectStandardError $ErrorLogPath `
    -WindowStyle Hidden `
    -PassThru

Set-Content -Path $PidFile -Value $Process.Id -Encoding ascii
Write-Host "Started cloudflared quick tunnel for $BackendUrl as PID $($Process.Id)" -ForegroundColor Cyan

$Deadline = (Get-Date).AddSeconds($WaitSeconds)
$TunnelUrl = $null
do {
    Start-Sleep -Milliseconds 500
    if ($Process.HasExited) {
        $Log = ""
        if (Test-Path $LogPath) { $Log += Get-Content $LogPath -Raw }
        if (Test-Path $ErrorLogPath) { $Log += Get-Content $ErrorLogPath -Raw }
        throw "cloudflared exited early. Log: $Log"
    }
    $Log = ""
    if (Test-Path $LogPath) { $Log += Get-Content $LogPath -Raw }
    if (Test-Path $ErrorLogPath) { $Log += Get-Content $ErrorLogPath -Raw }
    $Match = [regex]::Match($Log, "https://[a-zA-Z0-9-]+\.trycloudflare\.com")
    if ($Match.Success) {
        $TunnelUrl = $Match.Value
        break
    }
} while ((Get-Date) -lt $Deadline)

if (-not $TunnelUrl) {
    Write-Host "Tunnel is still starting. Watch log: $LogPath" -ForegroundColor Yellow
    exit 1
}

Set-Content -Path $UrlFile -Value $TunnelUrl -Encoding ascii
Write-Host "Tunnel URL: $TunnelUrl" -ForegroundColor Green
Write-Host "Saved URL to: $UrlFile" -ForegroundColor DarkGray
Write-Host "Log: $LogPath" -ForegroundColor DarkGray
Write-Host "Error log: $ErrorLogPath" -ForegroundColor DarkGray
