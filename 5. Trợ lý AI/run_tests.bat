@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& '%~dp0.venv\Scripts\python.exe' -m pytest '%~dp0tests' -v; Read-Host 'Press Enter to close'"
