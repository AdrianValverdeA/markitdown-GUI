@echo off
REM ============================================================
REM  Build a standalone Windows .exe with PyInstaller.
REM  The result is dist\PDF-to-Markdown.exe (no Python needed to run it).
REM  Output .md files are written next to wherever you put the .exe.
REM ============================================================
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment and installing dependencies...
    python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

".venv\Scripts\python.exe" -m pip install pyinstaller

echo.
echo Building the executable (this takes a few minutes)...
echo.
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --onefile --windowed --name "PDF-to-Markdown" ^
  --collect-all customtkinter ^
  --collect-all tkinterdnd2 ^
  --collect-all magika ^
  --collect-all markitdown ^
  --collect-all pdfminer ^
  --collect-all pdfplumber ^
  --collect-all pypdfium2 ^
  --collect-all onnxruntime ^
  app.py

echo.
echo ============================================================
echo Done. Your app is here:  dist\PDF-to-Markdown.exe
echo Move that .exe anywhere; converted .md files appear next to it.
echo ============================================================
pause
