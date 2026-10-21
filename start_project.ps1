$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendPort = 9622
$WebUiPort = 5173
$LogDir = Join-Path $Root "logs"
$BackendLog = Join-Path $LogDir "backend.log"
$WebUiLog = Join-Path $LogDir "webui.log"
$WorkingDir = Join-Path $Root "data\rag_storage_dbr"
$InputDir = Join-Path $Root "data\inputs"

New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
New-Item -ItemType Directory -Path $WorkingDir -Force | Out-Null
New-Item -ItemType Directory -Path $InputDir -Force | Out-Null

function Test-PortInUse {
    param([int]$Port)
    return [bool](
        Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
            Where-Object { $_.OwningProcess -and $_.OwningProcess -ne 0 }
    )
}

# PowerShell 5.1 drops the inner quotes of a -Command argument, so a project
# path with a space ("RAG LM") broke "cd". -EncodedCommand passes it intact.
function ConvertTo-EncodedCommand {
    param([string]$Command)
    return [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($Command))
}

function Wait-ForPort {
    param(
        [int]$Port,
        [int]$TimeoutSeconds = 30
    )

    $Deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        if (Test-PortInUse -Port $Port) {
            return $true
        }
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $Deadline)

    return $false
}

Write-Host "Starting LightRAG project..." -ForegroundColor Cyan

if (Test-PortInUse -Port $BackendPort) {
    Write-Host "Backend port $BackendPort is already in use. Skipping backend start." -ForegroundColor Yellow
} else {
    $BackendCommand = @"
cd "$Root"
`$env:PYTHONUTF8 = "1"
`$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
.\.venv\Scripts\python.exe -m lightrag.api.lightrag_server --host 0.0.0.0 --port $BackendPort --working-dir "$WorkingDir" --input-dir "$InputDir" *>&1 | Out-File -FilePath "$BackendLog" -Encoding utf8
"@
    Start-Process powershell.exe -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", (ConvertTo-EncodedCommand $BackendCommand) -WorkingDirectory $Root -WindowStyle Hidden
    Write-Host "Backend starting on http://localhost:$BackendPort" -ForegroundColor Cyan

    if (Wait-ForPort -Port $BackendPort -TimeoutSeconds 40) {
        Write-Host "Backend ready on http://localhost:$BackendPort" -ForegroundColor Green
    } else {
        Write-Host "Backend did not become ready. Check: $BackendLog" -ForegroundColor Red
    }
}

# The bun installer puts bun in %USERPROFILE%\.bun\bin, which is not always
# on PATH for a new shell. Use the full path when it is missing from PATH.
$Bun = "bun"
if (-not (Get-Command bun -ErrorAction SilentlyContinue)) {
    $BunExe = Join-Path $env:USERPROFILE ".bun\bin\bun.exe"
    if (Test-Path $BunExe) { $Bun = "& `"$BunExe`"" }
}

if (Test-PortInUse -Port $WebUiPort) {
    Write-Host "WebUI port $WebUiPort is already in use. Skipping WebUI start." -ForegroundColor Yellow
} else {
    $WebUiDir = Join-Path $Root "lightrag_webui"
    $WebUiCommand = @"
cd "$WebUiDir"
`$env:PYTHONUTF8 = "1"
`$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Bun run dev *>&1 | Out-File -FilePath "$WebUiLog" -Encoding utf8
"@
    Start-Process powershell.exe -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", (ConvertTo-EncodedCommand $WebUiCommand) -WorkingDirectory $WebUiDir -WindowStyle Hidden
    Write-Host "WebUI starting on http://localhost:$WebUiPort" -ForegroundColor Cyan

    if (Wait-ForPort -Port $WebUiPort -TimeoutSeconds 30) {
        Write-Host "WebUI ready on http://localhost:$WebUiPort" -ForegroundColor Green
    } else {
        Write-Host "WebUI did not become ready. Check: $WebUiLog" -ForegroundColor Red
    }
}

Write-Host ""
Write-Host "Open: http://localhost:$WebUiPort" -ForegroundColor Cyan
Write-Host "Backend log: $BackendLog" -ForegroundColor DarkGray
Write-Host "WebUI log:   $WebUiLog" -ForegroundColor DarkGray
