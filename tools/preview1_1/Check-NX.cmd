@echo off
setlocal
if "%~1"=="" (
  powershell.exe -NoProfile -File "%~dp0Discover-NX.ps1"
) else (
  powershell.exe -NoProfile -File "%~dp0Discover-NX.ps1" -Root "%~f1"
)
set "rc=%errorlevel%"
pause
exit /b %rc%
