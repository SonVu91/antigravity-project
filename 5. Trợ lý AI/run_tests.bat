@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [TEST] Dang chay toan bo bo kiem thu chuc nang va bao mat...
".venv\Scripts\python.exe" -m pytest tests -v
pause
