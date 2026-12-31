@echo off
rem SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
setlocal EnableExtensions DisableDelayedExpansion
set "rc=1"
set "batch="
if /i "%~1"=="--no-pause" set "batch=1"
set "PYTHONUTF8=1"
set "PYTHONPATH="
set "PYTHONHOME="
echo NX-Agent-Kit V2 Beta ^| Windows setup
echo Installs MCP and WorkBuddy dependencies into v2\.venv. Requires internet or a local package source.
echo Does not change client settings, V1 or UG.
if not exist "%~dp0v2\bootstrap.py" goto incomplete
pushd "%~dp0v2" || goto incomplete
if not exist requirements.txt goto incomplete_dir
set "py312="
for %%F in ("%LocalAppData%\Programs\Python\Python312\python.exe" "%ProgramFiles%\Python312\python.exe") do if not defined py312 if exist "%%~fF" set "py312=%%~fF"
if defined py312 goto local
for %%F in (py.exe) do set "launcher=%%~$PATH:F"
if not defined launcher goto missing
"%launcher%" -3.12 -I -B -c "import sys; sys.exit(sys.version_info[:2] != (3,12))" >nul 2>&1
if errorlevel 1 goto missing
"%launcher%" -3.12 -I -B bootstrap.py install --workbuddy
goto installed
:local
"%py312%" -I -B bootstrap.py install --workbuddy
:installed
if errorlevel 1 goto failed
set "rc=0"
echo Installed. Run the 02 check script in the package root for diagnostics.
echo Next time open v2\Start-V2.cmd, choose 6, select your UG installation and verify MCP.
if defined batch goto done
choice /c YN /n /m "Open the V2 manager now? [Y/N] "
if errorlevel 2 goto done
if not errorlevel 1 goto done
".venv\Scripts\python.exe" -I -B bootstrap.py manager
if not errorlevel 1 goto done
echo Manager failed. Verify Tcl/Tk is installed with Python 3.12.
set "rc=2"
goto done
:missing
echo Please install Python 3.12 for Windows with the py launcher and Tcl/Tk.
goto done
:failed
echo Setup failed. Check the error above, folder permissions and package source.
goto done
:incomplete_dir
popd
:incomplete
echo Extract the complete ZIP into a writable local folder before running setup.
goto finish
:done
popd
:finish
if not defined batch pause
exit /b %rc%
