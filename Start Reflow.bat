@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" scripts\bootstrap.py %*
) else (
    python scripts\bootstrap.py %*
)
if errorlevel 1 pause
