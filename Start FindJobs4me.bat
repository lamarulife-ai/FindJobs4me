@echo off
setlocal
title FindJobs4me
cd /d "%~dp0"

set "PY=python"
python --version >nul 2>nul
if errorlevel 1 (
    py -3 --version >nul 2>nul
    if errorlevel 1 goto nopython
    set "PY=py -3"
)

if not exist ".venv\Scripts\python.exe" goto setup
fc /b "requirements.txt" ".venv\requirements.installed" >nul 2>nul
if errorlevel 1 goto setup
goto run

:setup
echo.
echo  First time setup - installing required files.
echo  This may take a few minutes and needs internet. Please wait...
echo.
if not exist ".venv\Scripts\python.exe" (
    %PY% -m venv .venv
    if errorlevel 1 goto setuperror
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto setuperror
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto setuperror
copy /y "requirements.txt" ".venv\requirements.installed" >nul
echo.
echo  Setup complete. Starting FindJobs4me...
echo.

:run
".venv\Scripts\python.exe" main.py %*
if errorlevel 1 (
    echo.
    echo  The app closed because of an error. See the data\logs folder for details.
    pause
)
exit /b 0

:nopython
echo.
echo  Python is not installed on this computer.
echo.
echo  1. Open this link in your browser:
echo       https://www.python.org/downloads/windows/
echo  2. Download "Windows installer (64-bit)" and run it.
echo  3. IMPORTANT: tick "Add python.exe to PATH" during installation.
echo  4. Then double-click Start FindJobs4me.bat again.
echo.
pause
exit /b 1

:setuperror
echo.
echo  Setup failed. Please check your internet connection and try again.
echo  If the problem continues, delete the .venv folder and double-click this file again.
echo.
pause
exit /b 1
