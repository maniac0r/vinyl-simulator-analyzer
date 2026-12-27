#!/usr/bin/env bash
# Vinyl Setup Analyzer - launcher (macOS, Linux). Without parameters it opens the graphical interface, parameters are passed on to the program:
#   ./run.sh                                      the application window
#   ./run.sh list                                 the list of LPs and tracks
#   ./run.sh side --lp ap --sides AB both.wav     analysis of a whole side without graphics (more commands: ./run.sh --help)
# If libraries are missing, ./install.sh runs first by itself. The .venv in the application folder is used if it exists; otherwise the system Python.
# A specific interpreter:  PYTHON=/usr/bin/python3.12 ./run.sh
set -u
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tools/common.sh
. "$APP_DIR/tools/common.sh"
VENV="$APP_DIR/.venv"

if [ -x "$VENV/bin/python" ]; then
    PY="$VENV/bin/python"
else
    PY=$(find_python) || { no_python_msg; exit 1; }
fi

if ! out=$("$PY" "$APP_DIR/tools/check_deps.py" 2>&1); then
    echo "$out"
    echo "Missing or outdated libraries - starting the installation (./install.sh)…"
    "$APP_DIR/install.sh" || exit 1
    if [ -x "$VENV/bin/python" ]; then PY="$VENV/bin/python"; fi
fi

# No cd into the application folder: relative paths to WAV files in the parameters are valid from where you run the script.
PYTHONPATH="$APP_DIR${PYTHONPATH:+:$PYTHONPATH}" exec "$PY" -m vsa "$@"
