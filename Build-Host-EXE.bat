@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Build-Host-EXE.ps1"
if errorlevel 1 (
  echo.
  echo Host build failed. Read the error above.
) else (
  echo.
  echo Only send dist\Elleson-Host.exe to the host computer.
)
pause
