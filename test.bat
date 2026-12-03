@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run start.bat first to create the environment.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" manage.py test -v 2
pause
