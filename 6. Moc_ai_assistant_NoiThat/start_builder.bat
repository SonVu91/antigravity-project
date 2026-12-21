@echo off
setlocal EnableExtensions
chcp 65001 >nul

set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"

set "VENV_PYTHON=%PROJECT_DIR%\.venv\Scripts\python.exe"
set "VENV_UVICORN=%PROJECT_DIR%\.venv\Scripts\uvicorn.exe"
set "HEALTH_URL=http://127.0.0.1:8000/health"

if not exist "%VENV_PYTHON%" (
    echo [LOI] Khong tim thay moi truong .venv tai "%VENV_PYTHON%".
    echo Hay khoi tao .venv va cai requirements-moc.txt truoc khi chay.
    pause
    exit /b 1
)

echo [MOC] Dang kiem tra server tai %HEALTH_URL% ...
powershell -NoProfile -Command "try { $r = Invoke-RestMethod -Uri '%HEALTH_URL%' -TimeoutSec 2; if ($r.app -eq 'moc_builder') { exit 0 } else { exit 2 } } catch { exit 1 }"
set "CHECK_CODE=%ERRORLEVEL%"

if "%CHECK_CODE%"=="0" (
    echo [MOC] Server moc_builder dang chay san tren cong :8000. Bo qua khoi dong chong.
    pause
    exit /b 0
)

if "%CHECK_CODE%"=="2" (
    echo [CANH BAO] Cong :8000 dang duoc mot ung dung khac su dung ^(khong phai moc_builder^).
    echo Vui long kiem tra lai tien trinh dang chiem cong :8000.
    pause
    exit /b 1
)

echo [MOC] Khoi dong MOC 3ds Max 2023 Builder API tren http://127.0.0.1:8000 ...
cd /d "%PROJECT_DIR%"
"%VENV_UVICORN%" main:app --host 127.0.0.1 --port 8000
set "RUN_CODE=%ERRORLEVEL%"

if not "%RUN_CODE%"=="0" (
    echo [LOI] Server dung voi ma loi %RUN_CODE%.
    pause
)
exit /b %RUN_CODE%
