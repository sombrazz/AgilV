@echo off
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" detector.py %*
) else (
    python detector.py %*
)
if errorlevel 1 pause
