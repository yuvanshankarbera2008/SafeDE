@echo off
setlocal
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
    echo [SafeDE] Creating Python virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [SafeDE] ERROR: Python 3.11+ was not found on PATH.
        pause
        exit /b 1
    )
)

echo [SafeDE] Installing/verifying build dependencies...
".venv\Scripts\python.exe" -m pip install -r pc-app\requirements.txt
if errorlevel 1 (
    echo [SafeDE] ERROR: Failed installing dependencies.
    pause
    exit /b 1
)

echo [SafeDE] Running automated PC tests before packaging...
".venv\Scripts\python.exe" -m pytest pc-app\tests -v
if errorlevel 1 (
    echo [SafeDE] ERROR: Tests failed. Aborting build to protect safety.
    pause
    exit /b 1
)

echo [SafeDE] Building SafeDE.exe with PyInstaller...
cd pc-app
"..\.venv\Scripts\pyinstaller.exe" --clean --noconfirm safede_pc.spec
if errorlevel 1 (
    echo [SafeDE] ERROR: PyInstaller build failed.
    pause
    exit /b 1
)

echo.
echo [SafeDE] Build complete!
echo Executable location: %CD%\dist\SafeDE\SafeDE.exe
pause
