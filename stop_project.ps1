$ErrorActionPreference = "Continue"

$Ports = @(9622, 5173)
$CommandPatterns = @(
    "lightrag.api.lightrag_server",
    "lightrag_server.py",
    "uvicorn",
    "bun run dev",
    "vite"
)

Write-Host "Stopping LightRAG project..." -ForegroundColor Cyan

$ProcessIds = foreach ($Port in $Ports) {
    Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $_.OwningProcess -and $_.OwningProcess -ne 0 } |
        Select-Object -ExpandProperty OwningProcess
}

$ProcessIds = $ProcessIds | Sort-Object -Unique

$CommandLineProcessIds = Get-CimInstance Win32_Process |
    Where-Object {
        $CommandLine = $_.CommandLine
        $CommandLine -and ($CommandPatterns | Where-Object { $CommandLine -match [regex]::Escape($_) })
    } |
    Select-Object -ExpandProperty ProcessId

$ProcessIds = @($ProcessIds; $CommandLineProcessIds) |
    Where-Object { $_ -and $_ -ne $PID } |
    Sort-Object -Unique

if (-not $ProcessIds) {
    Write-Host "No backend/WebUI processes found on ports $($Ports -join ', ')." -ForegroundColor Yellow
    exit 0
}

foreach ($ProcessId in $ProcessIds) {
    try {
        $Process = Get-Process -Id $ProcessId -ErrorAction Stop
        Write-Host "Stopping $($Process.ProcessName) [$ProcessId]..." -ForegroundColor Yellow
        Stop-Process -Id $ProcessId -Force -ErrorAction Stop
    } catch {
        Write-Host "Could not stop process ${ProcessId}: $($_.Exception.Message)" -ForegroundColor Red
    }
}

Write-Host "Stopped LightRAG project ports." -ForegroundColor Green
# Lookups that found nothing leave a non-zero exit code; stopping worked.
exit 0
