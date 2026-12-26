@echo off
chcp 65001 >nul
title AI Interior Studio - Local Server (http://localhost:3000)
cd /d "%~dp0"

echo ========================================================
echo   AI INTERIOR STUDIO - KHOI DONG NHANH TREN MAY TINH
echo ========================================================
echo.

if not exist "node_modules" (
    echo [1/2] Lan dau chay: dang cai thu vien (npm install)...
    call npm.cmd install
    if errorlevel 1 (
        echo [LOI] Khong cai duoc thu vien. Kiem tra Node.js tren may.
        pause
        exit /b 1
    )
)

echo [2/2] Dang mo trinh duyet tai http://localhost:3000 ...
echo       LUU Y: Giu cua so den nay mo trong suot luc dung App.
echo       Muon tat App chi can dong cua so nay hoac bam Ctrl+C.
echo.

start "" cmd /c "timeout /t 3 /nobreak >nul && start http://localhost:3000"
call npm.cmd run dev
pause
