@echo off
setlocal
pushd "%~dp0" || exit /b 1
echo NX-Agent-Kit V2 ^| External Python 3.12
echo 1. Check environment
echo 2. Install or repair V2 dependencies
echo 3. Customize MCP modeling packs
echo 4. Run offline tests
echo 5. Retire managed environment
echo 6. Open the V2 desktop manager
echo 7. Select NX and verify a separate background profile
echo 8. Auto-detect UG and verify an isolated standard MCP profile
echo Q. Exit
set "NXAK_PY=py -3.12"
where py.exe >nul 2>&1
if not errorlevel 1 goto menu
if not exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    echo Python 3.12 was not found. Install Python 3.12 with the Windows launcher.
    pause
    popd
    exit /b 1
)
set NXAK_PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
:menu
choice /c 12345678Q /n /m "Select: "
if errorlevel 9 goto end
if errorlevel 8 goto auto
if errorlevel 7 goto candidate
if errorlevel 6 goto manager
if errorlevel 5 goto retire
if errorlevel 4 goto test
if errorlevel 3 goto profile
if errorlevel 2 goto install
if errorlevel 1 goto check
goto end
:check
%NXAK_PY% -I bootstrap.py check
goto done
:install
%NXAK_PY% -I bootstrap.py install
goto done
:profile
%NXAK_PY% -I -B auto_setup69.py --menu --custom
goto done
:test
%NXAK_PY% -I bootstrap.py test
goto done
:auto
%NXAK_PY% -I -B auto_setup69.py --menu
goto done
:candidate
%NXAK_PY% -I bootstrap.py candidate
goto done
:manager
%NXAK_PY% -I bootstrap.py manager
goto done
:retire
choice /c YN /n /m "Move the managed V2 environment aside? [Y/N] "
if not errorlevel 1 goto end
if errorlevel 2 goto end
%NXAK_PY% -I bootstrap.py retire
goto done
:done
if errorlevel 1 echo V2 action failed. Check the output above.
pause
:end
popd
endlocal
