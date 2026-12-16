@echo off
echo Dang khoi dong Zalo PC voi co chuan --force-renderer-accessibility (Read-Only)...
set "ZALO_EXE=%LOCALAPPDATA%\Programs\Zalo\Zalo.exe"
if exist "%ZALO_EXE%" (
  start "" "%ZALO_EXE%" --force-renderer-accessibility
  echo Da mo %ZALO_EXE% --force-renderer-accessibility
  exit /b 0
)
for /d %%D in ("%LOCALAPPDATA%\Programs\Zalo\*") do (
  if exist "%%D\Zalo.exe" (
    start "" "%%D\Zalo.exe" --force-renderer-accessibility
    echo Da mo %%D\Zalo.exe --force-renderer-accessibility
    exit /b 0
  )
)
echo Khong tim thay Zalo.exe trong %LOCALAPPDATA%\Programs\Zalo.
pause
