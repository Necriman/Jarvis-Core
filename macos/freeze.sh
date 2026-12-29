#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
dist="${BUILD_DIR:-$PWD/dist}"
mkdir -p "$dist/spec"
export PYINSTALLER_CONFIG_DIR="$dist/cache"
"${PYTHON:-python3}" -m PyInstaller --clean -y --noconfirm --onedir --name JarvisCore \
    --distpath "$dist" --workpath "$dist/freeze" --specpath "$dist/spec" \
    --collect-all _soundfile_data --copy-metadata soundfile \
    --exclude-module PIL --exclude-module numpy --exclude-module sounddevice \
    --exclude-module pilot_windows --exclude-module tkinter --exclude-module tray \
    --exclude-module speech --exclude-module dictation --exclude-module yt_dlp \
    --exclude-module pyautogui --exclude-module scipy --exclude-module torch \
    --exclude-module mss --exclude-module samsung_tv --exclude-module vosk \
    --log-level WARN mac_engine.py
