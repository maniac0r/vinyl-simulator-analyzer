# Shared functions for install.sh and run.sh (it is loaded with “.”, not run on its own). Requires the variable APP_DIR (the application folder).

# Prints the path to Python 3.10+ (the variable PYTHON fixes it explicitly); otherwise returns 1.
find_python() {
    local c
    if [ -n "${PYTHON:-}" ]; then
        if "$PYTHON" "$APP_DIR/tools/check_deps.py" --pyver >/dev/null 2>&1; then
            echo "$PYTHON"
            return 0
        fi
        echo "ERROR: PYTHON=$PYTHON is not Python 3.10 or newer." >&2
        return 1
    fi
    for c in python3 python3.13 python3.12 python3.11 python3.10 python; do
        if command -v "$c" >/dev/null 2>&1 && "$c" "$APP_DIR/tools/check_deps.py" --pyver >/dev/null 2>&1; then
            command -v "$c"
            return 0
        fi
    done
    return 1
}

no_python_msg() {
    cat >&2 <<'MSG'
ERROR: Python 3.10 or newer was not found.
  macOS:           install Python from https://www.python.org/downloads/ (it includes Tk for the graphical interface)
  Debian/Ubuntu:   sudo apt install python3 python3-venv python3-pip python3-tk
  Fedora:          sudo dnf install python3 python3-tkinter
Then run the script again. A specific interpreter can be given with the variable:  PYTHON=/path/to/python3 ./install.sh
MSG
}
