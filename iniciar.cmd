@echo off
setlocal
cd /d "%~dp0"
if not defined OPENAIRPLAY_PYTHON if exist ".venv\Scripts\python.exe" set "OPENAIRPLAY_PYTHON=%CD%\.venv\Scripts\python.exe"
if not defined OPENAIRPLAY_PYTHON set "OPENAIRPLAY_PYTHON=%LOCALAPPDATA%\OpenAirPlay\dev41\.venv\Scripts\python.exe"
if not exist "%OPENAIRPLAY_PYTHON%" (
    echo No se encuentra el entorno de Python. Consulta LEEME.md.
    pause
    exit /b 1
)
"%OPENAIRPLAY_PYTHON%" -B -u receiver_ui.py
