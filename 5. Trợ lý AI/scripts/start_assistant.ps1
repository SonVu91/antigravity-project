# Bulletproof Windows PowerShell launcher for Antigravity Interior AI Ecosystem
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root

$Host.UI.RawUI.WindowTitle = "Antigravity Interior AI Ecosystem (v1.5.0)"
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  ANTIGRAVITY INTERIOR AI ECOSYSTEM (v1.5.0)" -ForegroundColor Cyan
Write-Host "  Dashboard: http://127.0.0.1:8000/ui" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

$EnvPath = Join-Path $Root ".env"
$EnvExample = Join-Path $Root ".env.example"
if (-not (Test-Path -LiteralPath $EnvPath)) {
    Copy-Item -LiteralPath $EnvExample -Destination $EnvPath
    Write-Host "[INFO] Da tao file .env tu .env.example." -ForegroundColor Yellow
}

$VenvPy = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VenvPy)) {
    Write-Host "[SETUP] Dang khoi tao .venv bang Python 3.11..." -ForegroundColor Yellow
    $SysPy = Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe"
    & $SysPy -m venv (Join-Path $Root ".venv")
    & (Join-Path $Root ".venv\Scripts\pip.exe") install -r (Join-Path $Root "requirements.txt")
}

Write-Host "[INFO] Dang mo Web Control Panel: http://127.0.0.1:8000/ui" -ForegroundColor Green
Start-Job -ScriptBlock { Start-Sleep -Seconds 2; Start-Process "http://127.0.0.1:8000/ui" } | Out-Null

Write-Host "[INFO] Dang khoi dong FastAPI Server & Telegram Bot (Nhan Ctrl+C de dung)..." -ForegroundColor Cyan
& $VenvPy (Join-Path $Root "main.py")
Read-Host "Nhan Enter de dong cua so"
