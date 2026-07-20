$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

& (Join-Path $Root "stop_project.ps1")

$Ports = @(9622, 5173)
$Deadline = (Get-Date).AddSeconds(10)
do {
    $ListeningPorts = foreach ($Port in $Ports) {
        Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
            Where-Object { $_.OwningProcess -and $_.OwningProcess -ne 0 }
    }

    if (-not $ListeningPorts) {
        break
    }

    Start-Sleep -Milliseconds 500
} while ((Get-Date) -lt $Deadline)

& (Join-Path $Root "start_project.ps1")
