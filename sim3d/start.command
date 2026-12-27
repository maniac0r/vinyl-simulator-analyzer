#!/bin/bash
# Turntable 3D simulation (macOS: double-click)
cd "$(dirname "$0")" || exit 1
PY="../.venv/bin/python"          # the calibrator virtual environment, if it is one folder up
[ -x "$PY" ] || PY="python3"
exec "$PY" server.py "$@"
