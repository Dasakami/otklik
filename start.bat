@echo off
setlocal
cd /d "%~dp0"
title Otklik - setup and run

echo ==============================================
echo   Otklik - feedback platform (Django)
echo ==============================================
echo.

rem --- 1. Find Python 3.10+ ---------------------------------------------
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo [ERROR] Python was not found. Install Python 3.10+ from https://www.python.org/downloads/
    echo         and tick "Add python.exe to PATH" during installation.
    pause
    exit /b 1
)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
    echo [ERROR] Python 3.10 or newer is required.
    pause
    exit /b 1
)

rem --- 2. Virtual environment --------------------------------------------
if not exist ".venv\Scripts\python.exe" (
    echo [1/5] Creating virtual environment...
    %PY% -m venv .venv
    if errorlevel 1 goto :fail
)
set "VPY=.venv\Scripts\python.exe"

rem --- 3. Dependencies (only when requirements.txt changed) ---------------
fc /b requirements.txt .venv\requirements.installed >nul 2>nul
if errorlevel 1 (
    echo [2/5] Installing dependencies...
    "%VPY%" -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 goto :fail
    copy /y requirements.txt .venv\requirements.installed >nul
) else (
    echo [2/5] Dependencies are already installed.
)

rem --- 4. Secrets, database, demo data -------------------------------------
echo [3/5] Preparing .env ...
"%VPY%" scripts\init_env.py
if errorlevel 1 goto :fail

echo [4/5] Applying migrations...
"%VPY%" manage.py migrate --noinput
if errorlevel 1 goto :fail

echo [5/5] Loading demo data (skipped if it already exists)...
"%VPY%" manage.py seed_demo
if errorlevel 1 goto :fail

rem --- 5. Run ----------------------------------------------------------------
echo.
echo Server is starting at http://127.0.0.1:8000/  (press Ctrl+C to stop)
echo.
start "" /min cmd /c "timeout /t 3 /nobreak >nul & start http://127.0.0.1:8000/"
"%VPY%" manage.py runserver 127.0.0.1:8000
goto :eof

:fail
echo.
echo [ERROR] Something went wrong. See the messages above.
pause
exit /b 1
