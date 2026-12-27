#!/bin/bash
# A standalone application (macOS .app / Linux / Windows - run it on the given system). NOT TESTED yet.
set -e
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt pyinstaller
# icon: PyInstaller converts the PNG to .icns/.ico by itself (needs Pillow, which matplotlib brings in); the icon files belong to the application
SEP=$(python3 -c 'import os; print(os.pathsep)')
python3 -m PyInstaller --noconfirm --windowed --name "Vinyl Setup Analyzer" --icon vsa/assets/icon.png \
    --add-data "vsa/assets${SEP}vsa/assets" --collect-submodules vsa run_gui.py
echo "Done: dist/"
