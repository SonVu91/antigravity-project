<#
.SYNOPSIS
  1-Click Auto-Sync & Setup for Home PC (PC-O-NHA) -> LAN Cloud 24/24.
  Safe to commit to GitHub: contains ZERO secrets. Reads private handoff keys from
  the user's synced Google Drive folder (Antigravity_AI_Memory\.private_worker_handoff.env).
#>
param(
  [string]$MachineName = "PC-O-NHA",
  [string]$CloudUrl = "https://lan-cloud-orchestrator.vercel.app",
  [string]$WorkerToken = "",
  [string]$Passphrase = "",
  [switch]$SkipGitPull,
  [switch]$SkipSetupMachine
)

$ErrorActionPreference = "Stop"

$ProjectDir = Resolve-Path (Join-Path $PSScriptRoot "..")
$RepoRoot = Resolve-Path (Join-Path $ProjectDir "..")

Write-Host "=== [1/5] Syncing latest code from GitHub ===" -ForegroundColor Cyan
if (-not $SkipGitPull) {
  Push-Location $RepoRoot
  try {
    git pull --rebase origin main
  } finally {
    Pop-Location
  }
}

Write-Host "=== [2/5] Finding synced Google Drive memory folder ===" -ForegroundColor Cyan
$candidateMemoryDirs = @(
  "G:\My Drive\Antigravity_AI_Memory",
  "H:\My Drive\Antigravity_AI_Memory",
  "D:\My Drive\Antigravity_AI_Memory",
  "E:\My Drive\Antigravity_AI_Memory",
  "$env:USERPROFILE\Google Drive\Antigravity_AI_Memory",
  "$env:USERPROFILE\OneDrive\Antigravity_AI_Memory"
)

# Also scan all mounted filesystem drives for "\My Drive\Antigravity_AI_Memory"
foreach ($drv in (Get-PSDrive -PSProvider FileSystem)) {
  $p = Join-Path $drv.Root "My Drive\Antigravity_AI_Memory"
  if ($candidateMemoryDirs -notcontains $p) {
    $candidateMemoryDirs += $p
  }
}

$foundMemoryDir = $null
foreach ($dir in $candidateMemoryDirs) {
  if (Test-Path $dir) {
    $foundMemoryDir = $dir
    break
  }
}

if ($foundMemoryDir) {
  Write-Host "Found synced MEMORY_DIR: $foundMemoryDir" -ForegroundColor Green
} else {
  Write-Warning "Could not auto-detect Google Drive folder 'Antigravity_AI_Memory'. Continuing with local ./memory."
}

Write-Host "=== [3/5] Running machine setup (.venv + SketchUp/3ds Max Bridges) ===" -ForegroundColor Cyan
$setupScript = Join-Path $PSScriptRoot "setup_machine.ps1"
if (-not $SkipSetupMachine -and (Test-Path $setupScript)) {
  powershell -ExecutionPolicy Bypass -File $setupScript
}

Write-Host "=== [4/5] Merging .env securely for $MachineName (RUN_MODE=worker) ===" -ForegroundColor Cyan
$envPath = Join-Path $ProjectDir ".env"
$envExamplePath = Join-Path $ProjectDir ".env.example"
$encHandoffPath = if ($foundMemoryDir) { Join-Path $foundMemoryDir ".private_worker_handoff.enc" } else { "" }
$pyExe = Join-Path $ProjectDir ".venv\Scripts\python.exe"
$cryptoScript = Join-Path $PSScriptRoot "handoff_crypto.py"

function Parse-DotEnvText([string]$rawText) {
  $map = [ordered]@{}
  if ([string]::IsNullOrWhiteSpace($rawText)) { return $map }
  foreach ($line in ($rawText -split "`r?`n")) {
    $t = $line.Trim()
    if (-not $t -or $t.StartsWith("#")) { continue }
    $idx = $t.IndexOf("=")
    if ($idx -le 0) { continue }
    $k = $t.Substring(0, $idx).Trim()
    $v = $t.Substring($idx + 1).Trim()
    $map[$k] = $v
  }
  return $map
}

function Parse-DotEnvFile($path) {
  if (-not $path -or -not (Test-Path $path)) { return [ordered]@{} }
  return Parse-DotEnvText (Get-Content $path -Raw -Encoding UTF8)
}

$handoffMap = [ordered]@{}
if ($encHandoffPath -and (Test-Path $encHandoffPath) -and (Test-Path $pyExe) -and (Test-Path $cryptoScript)) {
  $pw = $Passphrase
  if ([string]::IsNullOrWhiteSpace($pw)) { $pw = $env:HANDOFF_PASSPHRASE }
  if ([string]::IsNullOrWhiteSpace($pw)) {
    $sec = Read-Host "Nhap mat khau giai ma Google Drive handoff (mat khau Dashboard)" -AsSecureString
    $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try { $pw = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr) } finally { [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
  }
  $env:HANDOFF_PASSPHRASE = $pw
  $decryptedText = (& $pyExe $cryptoScript decrypt --in $encHandoffPath) -join "`n"
  Remove-Item Env:\HANDOFF_PASSPHRASE -ErrorAction SilentlyContinue
  if ($LASTEXITCODE -ne 0) {
    throw "Failed to decrypt $encHandoffPath. Please check your passphrase."
  }
  $handoffMap = Parse-DotEnvText $decryptedText
  Write-Host "Decrypted AES-256-GCM handoff in memory successfully (zero plaintext on Drive)." -ForegroundColor Green
}

$merged = [ordered]@{}
foreach ($kv in (Parse-DotEnvFile $envExamplePath).GetEnumerator()) { $merged[$kv.Key] = $kv.Value }
foreach ($kv in $handoffMap.GetEnumerator()) {
  if (-not [string]::IsNullOrWhiteSpace($kv.Value)) { $merged[$kv.Key] = $kv.Value }
}
foreach ($kv in (Parse-DotEnvFile $envPath).GetEnumerator()) {
  if (-not [string]::IsNullOrWhiteSpace($kv.Value)) { $merged[$kv.Key] = $kv.Value }
}

# Always enforce target machine settings, Cloud Worker mode & Hardened Zalo.exe Whitelist
$merged["MACHINE_NAME"] = $MachineName
$merged["RUN_MODE"] = "worker"
$merged["CLOUD_CONTROL_PLANE_URL"] = $CloudUrl
if (-not $merged.Contains("ZALO_PC_LISTENER_ENABLED") -or [string]::IsNullOrWhiteSpace($merged["ZALO_PC_LISTENER_ENABLED"])) {
  $merged["ZALO_PC_LISTENER_ENABLED"] = "true"
}
if (-not $merged.Contains("ZALO_PC_WHITELIST") -or [string]::IsNullOrWhiteSpace($merged["ZALO_PC_WHITELIST"])) {
  $merged["ZALO_PC_WHITELIST"] = "3s,3s decor"
}
if ($foundMemoryDir) {
  $merged["MEMORY_DIR"] = $foundMemoryDir
}
if (-not [string]::IsNullOrWhiteSpace($WorkerToken)) {
  $merged["WORKER_AUTH_TOKEN"] = $WorkerToken
}

$outLines = @(
  "# Auto-configured by sync_home_worker.ps1 for $MachineName",
  "# DO NOT COMMIT THIS FILE TO GITHUB"
)
foreach ($kv in $merged.GetEnumerator()) {
  $outLines += "$($kv.Key)=$($kv.Value)"
}
$outLines | Set-Content $envPath -Encoding UTF8
Write-Host "Updated $envPath (MACHINE_NAME=$MachineName, RUN_MODE=worker, ZALO_PC_WHITELIST=$($merged['ZALO_PC_WHITELIST']))" -ForegroundColor Green

Write-Host "=== [5/5] Testing live PC Worker <-> LAN Cloud 24/24 handshake ===" -ForegroundColor Cyan
if (-not (Test-Path $pyExe)) {
  throw "Python virtualenv not found at $pyExe. Please ensure Python 3.11 is installed and re-run setup_machine.ps1."
}

Push-Location $ProjectDir
try {
  & $pyExe -c "import asyncio; from dotenv import load_dotenv; load_dotenv(); from agents.orchestrator import Orchestrator; from worker.cloud_worker import CloudWorkerAgent; o = Orchestrator(); w = CloudWorkerAgent(o); ok = asyncio.run(w.send_heartbeat()); synced = asyncio.run(w.sync_project_index()); print(f'LIVE_HEARTBEAT={ok} WORKER_ID={w.worker_id} INDEX_SYNCED={synced}'); assert ok, 'Heartbeat failed! Check WORKER_AUTH_TOKEN and internet.'"
  if ($LASTEXITCODE -ne 0) {
    throw "Live Cloud handshake test failed!"
  }
} finally {
  Pop-Location
}

Write-Host ""
Write-Host "=== DONE! $MachineName is synced and connected to LAN Cloud 24/24 ===" -ForegroundColor Green
Write-Host "You can now start the worker anytime by running: start_worker.bat" -ForegroundColor Yellow
