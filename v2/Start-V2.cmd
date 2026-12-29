@echo off
setlocal
pushd "%~dp0" || exit /b 1
echo NX-Agent-Kit V2 ^| External Python 3.12
echo 1. Check environment
echo 2. Install or repair V2 dependencies
echo 3. Generate verified MCP profile
echo 4. Run offline tests
echo 5. Retire managed environment
echo 6. Open the V2 desktop manager
echo Q. Exit
choice /c 123456Q /n /m "Select: "
if errorlevel 7 goto end
if errorlevel 6 goto manager
if errorlevel 5 goto retire
if errorlevel 4 goto test
if errorlevel 3 goto profile
if errorlevel 2 goto install
if errorlevel 1 goto check
goto end
:check
py -3.12 -I bootstrap.py check
goto done
:install
py -3.12 -I bootstrap.py install
goto done
:profile
py -3.12 -I bootstrap.py profile
goto done
:test
py -3.12 -I bootstrap.py test
goto done
:manager
py -3.12 -I bootstrap.py manager
goto done
:retire
choice /c YN /n /m "Move the managed V2 environment aside? [Y/N] "
if not errorlevel 1 goto end
if errorlevel 2 goto end
py -3.12 -I bootstrap.py retire
:done
if errorlevel 1 echo V2 action failed. Check the output above.
pause
:end
popd
endlocal
