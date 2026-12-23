@echo off
rem One-click start for Image3D Studio. The first start also installs what it needs.
setlocal
title Image3D Studio
cd /d "%~dp0"
set "VENV_PY=.venv\Scripts\python.exe"
set "INSTALLED=.venv\installed-requirements.txt"

if exist "%VENV_PY%" goto packages

echo.
echo   First start: setting up Image3D Studio. This can take a few minutes.
echo.
set "PY=py -3"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 goto create
set "PY=python"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 goto create
echo   Python 3.11 or newer was not found.
echo   Install it from https://www.python.org/downloads/
echo   and tick "Add python.exe to PATH". Then start this file again.
goto failed

:create
%PY% -m venv .venv
if errorlevel 1 goto setup_failed

:packages
rem Install only when requirements.txt changed since the last good install.
fc /b requirements.txt "%INSTALLED%" >nul 2>&1
if not errorlevel 1 goto start
echo   Installing packages...
rem Keep the temporary files of pip inside the project.
set "OLD_TEMP=%TEMP%"
set "OLD_TMP=%TMP%"
set "TEMP=%~dp0Temporary Files"
set "TMP=%~dp0Temporary Files"
if not exist "%TEMP%" mkdir "%TEMP%"
"%VENV_PY%" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto setup_failed
set "TEMP=%OLD_TEMP%"
set "TMP=%OLD_TMP%"
copy /y requirements.txt "%INSTALLED%" >nul

:start
echo.
echo   Starting. The browser opens by itself.
echo   Keep this window open while you use the app. Close it to stop the app.
"%VENV_PY%" run.py --open
if errorlevel 1 goto run_failed
exit /b 0

:setup_failed
echo.
echo   The setup did not finish. Check the internet connection and start this file again.
echo   If it fails again, delete the .venv folder and start this file once more.
goto failed

:run_failed
echo.
echo   The app stopped with an error. Read the message above.
echo   If the port is in use, set IMAGE3D_PORT in the .env file to another number.

:failed
echo.
pause
exit /b 1
