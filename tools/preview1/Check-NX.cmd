@echo off
setlocal
set "NXROOT=D:\Program Files\Siemens\NX1872"
if not "%~1"=="" set "NXROOT=%~f1"
"%~dp0..\runtime\Scripts\python.exe" -I -B -X utf8 "%~dp0check.py" "%NXROOT%"
set "rc=%errorlevel%"
if /i not "%~2"=="--batch" pause
exit /b %rc%
