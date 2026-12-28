#!/bin/bash
# Jarvis Setup.app с Jarvis.app внутри → dist/Jarvis-Setup.dmg и контрольная сумма.
set -euo pipefail
cd "$(dirname "$0")/.."
dist="${BUILD_DIR:-$PWD/dist}"
stage="$dist/dmg"
setup="$stage/Jarvis Setup.app"
rm -rf "$stage"
mkdir -p "$setup/Contents/MacOS" "$setup/Contents/Resources"
cp macos/Setup-Info.plist "$setup/Contents/Info.plist"
cp macos/.build/release/JarvisSetup "$setup/Contents/MacOS/"
cp "$dist/Jarvis.app/Contents/Resources/Jarvis.icns" "$setup/Contents/Resources/"
ditto "$dist/Jarvis.app" "$setup/Contents/Resources/Jarvis.app"
codesign --force --sign - "$setup"
codesign --verify --deep --strict "$setup"
rm -f "$dist/Jarvis-Setup.dmg"
hdiutil create -quiet -volname "Jarvis Core" -srcfolder "$stage" -format UDZO "$dist/Jarvis-Setup.dmg"
(cd "$dist" && shasum -a 256 Jarvis-Setup.dmg > SHA256SUMS-mac)
cat "$dist/SHA256SUMS-mac"
