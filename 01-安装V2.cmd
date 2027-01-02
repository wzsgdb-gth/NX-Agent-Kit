@echo off
rem SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
setlocal EnableExtensions DisableDelayedExpansion
set "rc=1"
set "batch="
if /i "%~1"=="--no-pause" set "batch=1"
set "PYTHONUTF8=1"
set "PYTHONPATH="
set "PYTHONHOME="
echo NX-Agent-Kit v2.1.1 (0.7.76) ^| Windows setup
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
rem bootstrap install has already checked pip, MCP, Windows modules and run adapt.
".venv\Scripts\python.exe" -I -B -c "import sys, tkinter; sys.exit(sys.version_info[:2] != (3,12) or sys.prefix == sys.base_prefix)"
if errorlevel 1 goto check_failed
set "rc=0"
echo Installation and dependency checks passed. UG licensing and modeling were not tested.
rem The paragraph after the title in 00-*.txt is the setup overview.
".venv\Scripts\python.exe" -I -B -X utf8 -c "from pathlib import Path; guide=Path('../00-\u4f7f\u7528\u8bf4\u660e.txt'); print(guide.read_text(encoding='utf-8').split('\n\n',2)[1])" 2>nul
if errorlevel 1 echo Standard supports NX part modeling. Add your own CAM tools for CNC toolpaths and NC output. See docs/EXTERNAL-SKILLS.md.
echo You can repeat diagnostics with the 02 script. Use v2\Start-V2.cmd option 6 for offline preview.
if defined batch goto done
echo Standard includes modeling extensions. No client settings will be changed.
"%SystemRoot%\System32\choice.exe" /c YCPN /n /m "Verify MCP profile? [Y] Standard (recommended), [C] Compact, [P] Pick packs, [N] Skip: "
if errorlevel 4 goto done
if not errorlevel 1 goto done
if errorlevel 3 (set "mode=--custom") else if errorlevel 2 (set "mode=--compact") else (set "mode=")
".venv\Scripts\python.exe" -I -B auto_setup69.py --menu %mode%
if not errorlevel 1 goto done
echo Profile setup failed. Installation is intact. Retry with v2\Start-V2.cmd option 8.
set "rc=2"
goto done
:check_failed
echo Python check failed. Verify Python 3.12 with Tcl/Tk and retry setup.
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
