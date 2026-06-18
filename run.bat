@echo off
REM ============================================================
REM  PDF to Markdown - Windows launcher
REM  Double-click this file to open the app.
REM ============================================================
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo First run: creating the virtual environment and installing dependencies.
    echo This can take a couple of minutes the first time only...
    echo.
    python -m venv .venv
    if errorlevel 1 (
        echo.
        echo [ERROR] Python was not found. Install it from https://www.python.org/downloads/
        echo Tick "Add Python to PATH" during installation.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

".venv\Scripts\pythonw.exe" app.py
