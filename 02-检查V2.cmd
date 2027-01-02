@echo off
rem SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
setlocal EnableExtensions DisableDelayedExpansion
set "rc=1"
set "batch="
if /i "%~1"=="--no-pause" set "batch=1"
set "PYTHONUTF8=1"
set "PYTHONPATH="
set "PYTHONHOME="
set "PYTHONDONTWRITEBYTECODE=1"
echo NX-Agent-Kit v2.1.0 (0.7.76) ^| Check dependencies and detect UG installations
echo Does not install packages, start UG or change client settings.
if not exist "%~dp0v2\adapt.py" goto incomplete
pushd "%~dp0v2" || goto incomplete
set "py312=.venv\Scripts\python.exe"
if not exist "%py312%" goto missing
if not exist .venv\.nxak-managed-v2 goto missing
for %%F in (.venv\.nxak-managed-v2) do if not "%%~zF"=="5" goto missing
"%SystemRoot%\System32\findstr.exe" /l /c:"NXAK2" .venv\.nxak-managed-v2 >nul
if errorlevel 1 goto missing
"%py312%" -I -B -c "import sys, tkinter, psutil, win32api, win32gui, win32process; from mcp.server.fastmcp import FastMCP; sys.exit(sys.version_info[:2] != (3,12) or sys.prefix == sys.base_prefix)"
if errorlevel 1 goto failed
"%py312%" -I -B -m pip check
if errorlevel 1 goto failed
"%py312%" -B adapt.py
if errorlevel 1 goto failed
echo Dependencies OK. Review the selection field above.
echo unique = one UG found. ambiguous = choose manually. missing = offline preview only.
echo Open v2\Start-V2.cmd and choose 8 for standard MCP setup or 6 for offline preview.
set "rc=0"
goto done
:failed
echo Check failed. Verify Python 3.12 and Tcl/Tk, then run the 01 setup script again.
goto done
:missing
echo Managed V2 environment missing. Run the 01 setup script in the package root first.
goto done
:incomplete
echo Extract the complete ZIP into a writable local folder before checking.
goto finish
:done
popd
:finish
if not defined batch pause
exit /b %rc%
