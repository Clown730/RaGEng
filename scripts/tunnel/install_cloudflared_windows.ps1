$ErrorActionPreference = "Stop"

function Update-SessionPath {
    $MachinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = @($MachinePath, $UserPath) -join ";"
}

if (Get-Command cloudflared -ErrorAction SilentlyContinue) {
    Write-Host "cloudflared is already installed." -ForegroundColor Green
    cloudflared --version
    exit 0
}

$Winget = Get-Command winget -ErrorAction SilentlyContinue
if (-not $Winget) {
    throw "winget was not found. Install cloudflared manually from https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/"
}

winget install --id Cloudflare.cloudflared --accept-package-agreements --accept-source-agreements

Update-SessionPath

if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
    Write-Host "cloudflared installed, but this PowerShell session cannot see it on PATH yet." -ForegroundColor Yellow
    Write-Host "Open a new PowerShell window and run: cloudflared --version" -ForegroundColor Cyan
    exit 0
}

cloudflared --version
