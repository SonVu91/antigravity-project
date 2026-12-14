@echo off
setlocal
set "PATH=C:\Program Files\nodejs;%PATH%"
cd /d "%~dp0"
if not exist "node_modules" (
  echo [Interior Portfolio Studio] Dang cai dat thu vien lan dau...
  call npm.cmd install
)
echo [Interior Portfolio Studio] Dang khoi dong may chu cuc bo tai http://localhost:5173 ...
start "" "http://localhost:5173"
call npm.cmd run dev
endlocal
