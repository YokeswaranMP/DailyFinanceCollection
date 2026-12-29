#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ -x "$SCRIPT_DIR/.venv/bin/python" ]; then
    exec "$SCRIPT_DIR/.venv/bin/python" "$SCRIPT_DIR/main.py" "$@"
elif command -v python3 >/dev/null 2>&1; then
    if [ -d "$SCRIPT_DIR/.pydeps" ]; then
        export PYTHONPATH="$SCRIPT_DIR/.pydeps${PYTHONPATH:+:$PYTHONPATH}"
    fi
    exec python3 "$SCRIPT_DIR/main.py" "$@"
else
    echo "Error: Python 3 is not installed. Please run install_offline.sh (or install.sh) first." >&2
    exit 1
fi
