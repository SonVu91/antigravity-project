@echo off
cd /d "%~dp0"
set RUN_MODE=worker
echo Starting Antigravity PC Worker (Outbound Mode -> LAN Cloud 24/24)...
".venv\Scripts\python.exe" main.py
pause
