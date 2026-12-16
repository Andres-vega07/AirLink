@echo off
setlocal
cd /d "%~dp0"
if not defined AIRLINK_PYTHON if exist ".venv\Scripts\python.exe" set "AIRLINK_PYTHON=%CD%\.venv\Scripts\python.exe"
if not defined AIRLINK_PYTHON set "AIRLINK_PYTHON=%LOCALAPPDATA%\AirLink\dev41\.venv\Scripts\python.exe"
if not exist "%AIRLINK_PYTHON%" (
    echo No se encuentra el entorno de Python. Consulta LEEME.md.
    exit /b 1
)
if not defined AIRLINK_BUILD_DIR set "AIRLINK_BUILD_DIR=%LOCALAPPDATA%\AirLink\build"
"%AIRLINK_PYTHON%" build_portable.py
exit /b %errorlevel%
