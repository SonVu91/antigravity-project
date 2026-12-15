# 1-Click Setup Script for a New / Home PC (Windows + Python 3.11 + Multi-Version 3D Bridges)
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\setup_machine.ps1

$ErrorActionPreference = "Stop"
$WorkspaceRoot = Split-Path -Parent $PSScriptRoot
Set-Location $WorkspaceRoot

Write-Host "=== Antigravity Interior AI — Multi-Machine Setup ===" -ForegroundColor Cyan

# 1. Find Python 3.11+
$PythonExe = $null
$Candidates = @(
    "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
    "python"
)
foreach ($cand in $Candidates) {
    try {
        $ver = & $cand --version 2>$null
        if ($LASTEXITCODE -eq 0 -and $ver -match "Python 3\.(1[1-9]|10)") {
            $PythonExe = $cand
            Write-Host "[OK] Found $ver ($cand)" -ForegroundColor Green
            break
        }
    } catch {}
}
if (-not $PythonExe) {
    Write-Host "[ERROR] Python 3.11+ not found. Please install Python 3.11 from python.org first." -ForegroundColor Red
    exit 1
}

# 2. Create .venv if missing & install dependencies
$VenvPython = Join-Path $WorkspaceRoot ".venv\Scripts\python.exe"
$VenvPip = Join-Path $WorkspaceRoot ".venv\Scripts\pip.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[...] Creating virtual environment (.venv)..." -ForegroundColor Yellow
    & $PythonExe -m venv .venv
}
Write-Host "[...] Installing Python dependencies..." -ForegroundColor Yellow
& $VenvPip install -r requirements.txt

# 3. Ensure .env exists
$EnvPath = Join-Path $WorkspaceRoot ".env"
if (-not (Test-Path $EnvPath)) {
    Copy-Item (Join-Path $WorkspaceRoot ".env.example") $EnvPath
    Write-Host "[ACTION NEEDED] Created .env from .env.example." -ForegroundColor Yellow
    Write-Host "  -> Hay copy API Key & Telegram Token tu may cong ty vao file .env nay," -ForegroundColor Yellow
    Write-Host "  -> Dat MACHINE_NAME=PC-O-NHA va MEMORY_DIR=<thu muc Google Drive/OneDrive chung>." -ForegroundColor Yellow
} else {
    Write-Host "[OK] .env already exists." -ForegroundColor Green
}

# 4. Auto-install 3D Bridges for ALL detected SketchUp & 3ds Max (2021-2026+) versions
Write-Host "[...] Installing 3D Bridges for all detected SketchUp & 3ds Max versions..." -ForegroundColor Yellow
& powershell -ExecutionPolicy Bypass -File (Join-Path $WorkspaceRoot "scripts\install_bridges.ps1")

Write-Host ""
Write-Host "=== Setup Complete! ===" -ForegroundColor Green
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "  1. Check .env (MACHINE_NAME, MEMORY_DIR, API keys, Telegram tokens)."
Write-Host "  2. If office PC bot is still running, send /stop_bot on Telegram first."
Write-Host "  3. Double-click start_assistant.bat to start the bot on this machine."
