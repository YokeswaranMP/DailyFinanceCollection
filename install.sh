#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "============================================================"
echo "  Daily Finance Collection — Linux Mint Installer"
echo "============================================================"

echo "[1/5] Installing system dependencies (python3, venv, pip, tk)..."
if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update -y
    sudo apt-get install -y python3 python3-venv python3-pip python3-tk
else
    echo "Warning: apt-get not found; ensure python3, venv, pip, and tkinter are installed."
fi

echo "[2/5] Creating Python virtual environment..."
if [ ! -d "$SCRIPT_DIR/.venv" ]; then
    python3 -m venv "$SCRIPT_DIR/.venv"
fi

echo "[3/5] Installing Python packages from requirements.txt..."
"$SCRIPT_DIR/.venv/bin/pip" install --upgrade pip
"$SCRIPT_DIR/.venv/bin/pip" install -r "$SCRIPT_DIR/requirements.txt"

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

echo "[5/5] Running automated unit tests..."
"$SCRIPT_DIR/.venv/bin/python" -m unittest discover -s "$SCRIPT_DIR/tests" -p "test_*.py" -v

echo ""
echo "Installation complete!"
echo "You can launch the app from your Desktop shortcut, Application Menu, or by running:"
echo "  \"$RUN_SCRIPT\""
echo "All customer and loan data is safely stored outside this folder in: \$HOME/FinanceCollection/"
