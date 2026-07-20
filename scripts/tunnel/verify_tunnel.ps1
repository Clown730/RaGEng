param(
    [string]$TunnelUrl = "",
    [string]$Username = "",
    [string]$Password = "",
    [string]$AccessToken = ""
)

$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
if (-not $TunnelUrl) {
    $UrlFile = Join-Path $Root ".cloudflare-tunnel-url"
    if (Test-Path $UrlFile) {
        $TunnelUrl = (Get-Content $UrlFile | Select-Object -First 1).Trim()
    }
}

if (-not $TunnelUrl) {
    throw "TunnelUrl was not provided and .cloudflare-tunnel-url does not exist."
}

$TunnelUrl = $TunnelUrl.TrimEnd("/")
Write-Host "Verifying $TunnelUrl" -ForegroundColor Cyan

$Health = Invoke-RestMethod -Method Get -Uri "$TunnelUrl/health" -TimeoutSec 20
Write-Host "Health OK: $($Health | ConvertTo-Json -Compress)" -ForegroundColor Green

if ($Username -and $Password) {
    $LoginBody = "username=$([uri]::EscapeDataString($Username))&password=$([uri]::EscapeDataString($Password))"
    $Login = Invoke-RestMethod `
        -Method Post `
        -Uri "$TunnelUrl/login" `
        -ContentType "application/x-www-form-urlencoded" `
        -Body $LoginBody `
        -TimeoutSec 30
    $AccessToken = $Login.access_token
    if (-not $AccessToken) {
        throw "Login response did not include access_token."
    }
    Write-Host "Login OK for role: $($Login.role)" -ForegroundColor Green
}

if ($AccessToken) {
    $Headers = @{ Authorization = "Bearer $AccessToken" }
    $Me = Invoke-RestMethod -Method Get -Uri "$TunnelUrl/me" -Headers $Headers -TimeoutSec 20
    Write-Host "Authenticated /me OK: $($Me.username) [$($Me.role)]" -ForegroundColor Green
} else {
    Write-Host "Skipped authenticated check. Pass -Username/-Password or -AccessToken to verify JWT-protected routes." -ForegroundColor Yellow
}
