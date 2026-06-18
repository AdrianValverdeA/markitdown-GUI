#!/usr/bin/env bash
# ============================================================
#  PDF to Markdown - Linux / macOS launcher
#  Run:  ./run.sh
# ============================================================
set -e
cd "$(dirname "$0")"

PY="$(command -v python3 || command -v python || true)"
if [ -z "$PY" ]; then
    echo "[ERROR] Python 3 not found. Install it with your package manager."
    echo "  Debian/Ubuntu:    sudo apt install python3 python3-venv python3-tk"
    echo "  macOS (Homebrew): brew install python-tk"
    exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
    echo
    echo "First run: creating the virtual environment and installing dependencies."
    echo "This can take a couple of minutes the first time only..."
    echo
    "$PY" -m venv .venv
    .venv/bin/python -m pip install --upgrade pip
    .venv/bin/python -m pip install -r requirements.txt
fi

if ! .venv/bin/python -c "import tkinter" 2>/dev/null; then
    echo "[ERROR] 'tkinter' is missing. Install it and run again:"
    echo "  Debian/Ubuntu:    sudo apt install python3-tk"
    echo "  Fedora:           sudo dnf install python3-tkinter"
    echo "  macOS (Homebrew): brew install python-tk"
    exit 1
fi

.venv/bin/python app.py
