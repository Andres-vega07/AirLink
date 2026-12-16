@echo off
setlocal
cd /d "%~dp0"
if not defined AIRLINK_PYTHON if exist ".venv\Scripts\python.exe" set "AIRLINK_PYTHON=%CD%\.venv\Scripts\python.exe"
if not defined AIRLINK_PYTHON set "AIRLINK_PYTHON=%LOCALAPPDATA%\AirLink\dev41\.venv\Scripts\python.exe"
if not exist "%AIRLINK_PYTHON%" (
    echo No se encuentra el entorno de Python. Consulta LEEME.md.
    pause
    exit /b 1
)
"%AIRLINK_PYTHON%" -B -u receiver_ui.py
