@echo off
setlocal
if exist "%~dp0..\..\ready_nn\.venv\Scripts\python.exe" (
    "%~dp0..\..\ready_nn\.venv\Scripts\python.exe" "%~dp0iniciar_visao.py" %*
) else (
    python "%~dp0iniciar_visao.py" %*
)
exit /b %errorlevel%
