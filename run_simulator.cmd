@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "simulator\main.py" %*
) else (
    py -3 "simulator\main.py" %*
)
