@echo off
cd /d "%~dp0"
.\.venv\Scripts\python.exe tools\get_telegram_ids.py
pause
