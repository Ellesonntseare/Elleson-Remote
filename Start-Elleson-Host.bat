@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0Elleson-Host.exe" (
  "%~dp0Elleson-Host.exe" %*
  exit /b %errorlevel%
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-Elleson-Host.ps1" %*
exit /b %errorlevel%
