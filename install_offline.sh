#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "============================================================"
echo "  Daily Finance Collection — 100% Offline Installer"
echo "  (Parrot OS / Debian / Linux Mint — No Internet Required)"
echo "============================================================"

if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: python3 is not installed on this machine." >&2
    echo "Copy the python3 .deb package (or install from Parrot OS DVD/ISO) first." >&2
    exit 1
fi

PY_VER="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
echo "[1/5] Found Python ${PY_VER} ($(command -v python3))"

if ! python3 -c "import sqlite3" >/dev/null 2>&1; then
    echo "ERROR: Python sqlite3 module is missing." >&2
    exit 1
fi

if ! python3 -c "import tkinter" >/dev/null 2>&1; then
    echo "ERROR: python3-tk (Tkinter) is not installed on this machine." >&2
    echo "On an online PC, download python3-tk and its dependencies (.deb) for your Parrot OS version," >&2
    echo "transfer via USB, and install with:  sudo dpkg -i *.deb" >&2
    exit 1
fi
echo "      sqlite3 and tkinter are available."

WHEELS_DIR="$SCRIPT_DIR/offline_wheels"
if [ ! -d "$WHEELS_DIR" ]; then
    echo "ERROR: offline_wheels/ folder not found in $SCRIPT_DIR" >&2
    exit 1
fi

PYTHON_BIN=""
echo "[2/5] Setting up offline Python environment..."
if python3 -m venv "$SCRIPT_DIR/.venv" 2>/dev/null; then
    echo "      Virtual environment created at .venv"
    echo "[3/5] Installing openpyxl and reportlab from offline_wheels/ (no internet)..."
    "$SCRIPT_DIR/.venv/bin/pip" install --no-index --find-links="$WHEELS_DIR" --no-build-isolation -r "$SCRIPT_DIR/requirements.txt"
    PYTHON_BIN="$SCRIPT_DIR/.venv/bin/python"
elif python3 -m pip --version >/dev/null 2>&1; then
    echo "      Note: python3-venv is unavailable; installing packages into .pydeps/ instead."
    rm -rf "$SCRIPT_DIR/.venv"
    mkdir -p "$SCRIPT_DIR/.pydeps"
    echo "[3/5] Installing openpyxl and reportlab from offline_wheels/ (no internet)..."
    python3 -m pip install --no-index --find-links="$WHEELS_DIR" --target="$SCRIPT_DIR/.pydeps" --upgrade -r "$SCRIPT_DIR/requirements.txt"
    PYTHON_BIN="$(command -v python3)"
else
    echo "ERROR: Neither python3-venv nor python3-pip is installed." >&2
    echo "Copy python3-venv (or python3-pip) .deb package from an online PC / Parrot OS ISO," >&2
    echo "or extract wheels directly into .pydeps/ (pure zip extract) as documented in README." >&2
    exit 1
fi

chmod +x "$SCRIPT_DIR/run.sh" "$SCRIPT_DIR/main.py"

echo "[4/5] Creating Desktop and Application Menu shortcuts..."
RUN_SCRIPT="$SCRIPT_DIR/run.sh"
DESKTOP_CONTENT="[Desktop Entry]
Type=Application
Name=Daily Finance Collection
Comment=Offline daily and weekly finance collection ledger
Exec=\"$RUN_SCRIPT\"
Path=\"$SCRIPT_DIR\"
Icon=office-chart-line
Terminal=false
Categories=Office;Finance;
"

APP_MENU_DIR="${HOME}/.local/share/applications"
mkdir -p "$APP_MENU_DIR"
APP_DESKTOP_FILE="$APP_MENU_DIR/daily-finance-collection.desktop"
printf "%s" "$DESKTOP_CONTENT" > "$APP_DESKTOP_FILE"
chmod +x "$APP_DESKTOP_FILE"

if command -v xdg-user-dir >/dev/null 2>&1; then
    DESKTOP_DIR="$(xdg-user-dir DESKTOP)"
else
    DESKTOP_DIR="${HOME}/Desktop"
fi
mkdir -p "$DESKTOP_DIR"
DESKTOP_FILE="$DESKTOP_DIR/DailyFinanceCollection.desktop"
printf "%s" "$DESKTOP_CONTENT" > "$DESKTOP_FILE"
chmod +x "$DESKTOP_FILE"

if command -v gio >/dev/null 2>&1; then
    gio set "$DESKTOP_FILE" metadata::trusted true 2>/dev/null || true
fi

echo "[5/5] Running automated unit tests (offline)..."
if [ -d "$SCRIPT_DIR/.pydeps" ]; then
    PYTHONPATH="$SCRIPT_DIR/.pydeps${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON_BIN" -m unittest discover -s "$SCRIPT_DIR/tests" -p "test_*.py" -v
else
    "$PYTHON_BIN" -m unittest discover -s "$SCRIPT_DIR/tests" -p "test_*.py" -v
fi

echo ""
echo "Offline installation complete!"
echo "Launch from your Desktop shortcut, Application Menu, or run:"
echo "  \"$RUN_SCRIPT\""
echo "All customer and loan data is safely stored in: \$HOME/FinanceCollection/"
