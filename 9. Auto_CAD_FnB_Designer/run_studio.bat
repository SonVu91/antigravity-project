@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo   Auto CAD FnB Designer - Multi-Brand 2D Studio
echo   Khoi dong Server tai http://127.0.0.1:8190
echo ============================================================
if not exist ".venv\Scripts\python.exe" (
    echo [LOI] Khong tim thay moi truong .venv\Scripts\python.exe
    pause
    exit /b 1
)
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8190"
".venv\Scripts\python.exe" -m uvicorn main:app --host 127.0.0.1 --port 8190
pause
