@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
  "$f = '%~1'; if (-not $f) { $f = Read-Host 'Nhap ten hoac duong dan file APK' };" ^
  "if (-not (Test-Path $f)) { Write-Host '[X] Khong tim thay file: ' $f -ForegroundColor Red; pause; exit };" ^
  "$resolved = (Resolve-Path $f).Path;" ^
  "$hash = (Get-FileHash -Path $resolved -Algorithm SHA256).Hash.ToLower();" ^
  "Write-Host ''; Write-Host 'Tep tin:   ' (Split-Path -Leaf $resolved) -ForegroundColor Cyan;" ^
  "Write-Host 'SHA-256:  ' $hash -ForegroundColor Yellow;" ^
  "$sums = Join-Path (Split-Path -Parent $resolved) 'SHA256SUMS-v2.0.18.txt';" ^
  "if (-not (Test-Path $sums)) { $sums = Join-Path $PSScriptRoot 'SHA256SUMS-v2.0.18.txt' };" ^
  "if (Test-Path $sums) {" ^
  "    $matched = Get-Content $sums | Select-String $hash;" ^
  "    if ($matched) { Write-Host '[V] XAC THUC THANH CONG: Ma bam KHOP 100%% voi ban phat hanh chinh thuc!' -ForegroundColor Green }" ^
  "    else { Write-Host '[!] CANH BAO: Ma bam KHONG KHOP voi SHA256SUMS-v2.0.18.txt!' -ForegroundColor Red }" ^
  "};" ^
  "Write-Host ''; pause"
