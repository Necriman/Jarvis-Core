#!/bin/bash
# Открыть собранные окна и снять их: по снимкам видно, совпадает ли вид с Windows. Для сборочного сервера.
set -uo pipefail
cd "$(dirname "$0")/.."
dist="${BUILD_DIR:-$PWD/dist}"
mkdir -p "$dist/screenshots"
defaults write local.jarviscore.mac micOn -bool NO
open -n "$dist/Jarvis.app"; sleep 12
screencapture -x "$dist/screenshots/app.png"
pgrep -x Jarvis >/dev/null || { echo "Jarvis не запустился"; exit 1; }
pkill -x Jarvis; sleep 2
open -n "$dist/dmg/Jarvis Setup.app"; sleep 6
screencapture -x "$dist/screenshots/setup.png"
pgrep -x JarvisSetup >/dev/null || { echo "Установщик не запустился"; exit 1; }
pkill -x JarvisSetup
exit 0
