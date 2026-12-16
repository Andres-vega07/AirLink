@echo off
setlocal
cd /d "%~dp0"
if not defined OPENAIRPLAY_PYTHON if exist ".venv\Scripts\python.exe" set "OPENAIRPLAY_PYTHON=%CD%\.venv\Scripts\python.exe"
if not defined OPENAIRPLAY_PYTHON set "OPENAIRPLAY_PYTHON=%LOCALAPPDATA%\OpenAirPlay\dev41\.venv\Scripts\python.exe"
if not exist "%OPENAIRPLAY_PYTHON%" (
    echo No se encuentra el entorno de Python. Consulta LEEME.md.
    exit /b 1
)
if not defined OPENAIRPLAY_BUILD_DIR set "OPENAIRPLAY_BUILD_DIR=%LOCALAPPDATA%\OpenAirPlay\build"
"%OPENAIRPLAY_PYTHON%" build_portable.py
exit /b %errorlevel%
