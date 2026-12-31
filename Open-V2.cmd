@echo off
rem SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
cd /d "%~dp0v2"
".venv\Scripts\python.exe" manager.py
if errorlevel 1 pause
