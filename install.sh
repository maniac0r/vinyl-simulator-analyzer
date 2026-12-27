#!/usr/bin/env bash
# Vinyl Setup Analyzer - installation of the Python dependencies (macOS, Linux).
#
# Checks whether the libraries from requirements.txt (numpy, scipy, matplotlib, soundfile, pypdf, sounddevice) are installed in a sufficient version.
# If everything is there, it does nothing. If something is missing or old, it installs it into the virtual environment .venv in the application folder
# (the system Python is not changed; libraries already installed in the system are used, nothing is downloaded needlessly).
# Python 3.10+ itself (with Tk for the graphical interface) must be installed - the script says how.
#
# Usage:  ./install.sh                         (a specific interpreter:  PYTHON=/usr/bin/python3.12 ./install.sh)
set -u
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tools/common.sh
. "$APP_DIR/tools/common.sh"
VENV="$APP_DIR/.venv"

SYS_PY=""
if [ -x "$VENV/bin/python" ]; then
    APP_PY="$VENV/bin/python"
else
    SYS_PY=$(find_python) || { no_python_msg; exit 1; }
    APP_PY="$SYS_PY"
fi
echo "Python: $APP_PY ($("$APP_PY" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])'))"

if "$APP_PY" "$APP_DIR/tools/check_deps.py"; then
    echo "All required libraries are already installed - nothing to install."
else
    if [ ! -x "$VENV/bin/python" ]; then
        echo "Creating the virtual environment $VENV (the system Python is not changed)…"
        if ! "$SYS_PY" -m venv --system-site-packages "$VENV"; then
            rm -rf "$VENV"
            echo "ERROR: the virtual environment could not be created." >&2
            echo "  Debian/Ubuntu: sudo apt install python3-venv python3-pip" >&2
            exit 1
        fi
    fi
    echo "Installing the missing libraries (pip install -r requirements.txt)…"
    if ! "$VENV/bin/python" -m pip install --disable-pip-version-check -r "$APP_DIR/requirements.txt"; then
        echo "ERROR: the installation of the libraries failed (check the internet connection and the output above)." >&2
        exit 1
    fi
    APP_PY="$VENV/bin/python"
fi

echo "Verifying that the libraries can be loaded…"
if ! "$APP_PY" "$APP_DIR/tools/check_deps.py" --import; then
    exit 1
fi
echo "Done. To start the application:  ./run.sh"
