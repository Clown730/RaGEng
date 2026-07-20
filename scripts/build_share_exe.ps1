param(
    [string]$BackendUrl = "",
    [switch]$StartTunnel,
    [switch]$VerifyTunnel,
    [switch]$SkipWebuiBuild
)

$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$TunnelUrlFile = Join-Path $Root ".cloudflare-tunnel-url"
$BundledBackendUrlFile = Join-Path $Root "dist-electron\backend-url.txt"
$ReleaseDir = Join-Path $Root "dist-electron\release"

function Get-CurrentTunnelUrl {
    if ($BackendUrl) {
        return $BackendUrl
    }

    if ((-not (Test-Path $TunnelUrlFile)) -or $StartTunnel) {
        & (Join-Path $Root "scripts\tunnel\start_quick_tunnel.ps1") -BackendUrl "http://127.0.0.1:9622"
    }

    if (-not (Test-Path $TunnelUrlFile)) {
        throw "No tunnel URL found. Start the backend, then run scripts\tunnel\start_quick_tunnel.ps1 or pass -BackendUrl."
    }

    return (Get-Content $TunnelUrlFile | Select-Object -First 1).Trim()
}

$TunnelUrl = (Get-CurrentTunnelUrl).Trim().TrimEnd("/")
if ($TunnelUrl -notmatch '^https://') {
    throw "BackendUrl must be an https Cloudflare tunnel URL. Got: $TunnelUrl"
}

if ($VerifyTunnel) {
    & (Join-Path $Root "scripts\tunnel\verify_tunnel.ps1") -TunnelUrl $TunnelUrl
}

New-Item -ItemType Directory -Path (Split-Path -Parent $BundledBackendUrlFile) -Force | Out-Null
Set-Content -Path $BundledBackendUrlFile -Value $TunnelUrl -Encoding ascii
Write-Host "Bundled backend URL: $TunnelUrl" -ForegroundColor Green

if (-not $SkipWebuiBuild) {
    Push-Location (Join-Path $Root "lightrag_webui")
    try {
        bun run build:electron
    } finally {
        Pop-Location
    }
}

Push-Location (Join-Path $Root "electron")
try {
    npm run build
    npm run dist -- --publish never
} finally {
    Pop-Location
}

$Installer = Get-ChildItem -Path $ReleaseDir -Filter "*.exe" -File |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1

if (-not $Installer) {
    throw "Build finished but no installer exe was found in $ReleaseDir."
}

Write-Host ""
Write-Host "Share this installer:" -ForegroundColor Cyan
Write-Host $Installer.FullName -ForegroundColor Green
Write-Host "It will connect to: $TunnelUrl" -ForegroundColor Cyan
