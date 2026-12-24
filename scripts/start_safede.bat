@echo off
setlocal
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
    echo [SafeDE] Creating Python virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [SafeDE] ERROR: Python 3.11+ was not found on PATH.
        echo Install Python from https://www.python.org/downloads/ and check "Add Python to PATH".
        pause
        exit /b 1
    )
    echo [SafeDE] Installing dependencies...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r pc-app\requirements.txt
    if errorlevel 1 (
        echo [SafeDE] ERROR: Failed installing Python dependencies.
        pause
        exit /b 1
    )
)

echo [SafeDE] Launching SafeDE PC...
start "" ".venv\Scripts\pythonw.exe" pc-app\main.py
exit /b 0
