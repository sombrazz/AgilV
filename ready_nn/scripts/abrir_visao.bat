@echo off
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" servidor_visao.py %*
) else (
    python servidor_visao.py %*
)
if errorlevel 1 pause
