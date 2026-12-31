@echo off
rem SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
setlocal EnableExtensions DisableDelayedExpansion
set "rc=1"
set "batch="
if /i "%~1"=="--no-pause" set "batch=1"
if not exist "%~dp0v2\community_wizard.py" goto missing
pushd "%~dp0v2" || goto missing
set "py312=.venv\Scripts\python.exe"
if not exist "%py312%" goto install
if not exist .venv\.nxak-managed-v2 goto install
for %%F in (.venv\.nxak-managed-v2) do if not "%%~zF"=="5" goto install
"%SystemRoot%\System32\findstr.exe" /l /c:"NXAK2" .venv\.nxak-managed-v2 >nul
if errorlevel 1 goto install
if defined batch goto check
"%py312%" -I -B -X utf8 community_wizard.py
set "rc=%errorlevel%"
goto done
:check
"%py312%" -I -B -X utf8 community_wizard.py --check
set "rc=%errorlevel%"
goto done
:install
echo Managed V2 environment missing. Run the 01 setup script first.
:done
popd
goto finish
:missing
echo Extract the complete V2 package before opening the wizard.
:finish
if not defined batch pause
exit /b %rc%
