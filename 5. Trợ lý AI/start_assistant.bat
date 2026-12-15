@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Antigravity Interior AI Assistant (v1.4.1)

echo ============================================================
echo   ANTIGRAVITY INTERIOR AI ECOSYSTEM (v1.4.1)
echo   SketchUp 2023 + 3ds Max 2023 (Chaos Corona) + Dual-Bot
echo ============================================================
echo.

if not exist ".env" (
    echo [SETUP] Chua co file .env - dang tao tu .env.example...
    copy ".env.example" ".env" >nul
    echo [HUONG DAN] Hay dien API Key mien phi (Gemini/Groq) va Telegram Bot Token vao file .env vua mo, sau do luu lai va chay lai file nay!
    notepad ".env"
    pause
    exit /b 0
)

if not exist ".venv\Scripts\python.exe" (
    echo [SETUP] Dang khoi tao moi truong ao Python 3.11...
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" -m venv .venv
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

echo [INFO] Dang khoi dong FastAPI Server (http://127.0.0.1:8000/ui) & Telegram Bot...
echo [INFO] Tu dong mo Web Control Panel sau 2 giay. Nhan Ctrl+C de dung he thong.
echo.
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8000/ui"
".venv\Scripts\python.exe" main.py
pause
