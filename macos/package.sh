#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
dist="${BUILD_DIR:-$PWD/dist}"
contents="$dist/Jarvis.app/Contents"
resources="$contents/Resources"
deps="$PWD/macos/Dependencies"
mkdir -p "$contents/MacOS" "$contents/Frameworks" "$resources/Licenses"
cp macos/Info.plist "$contents"
cp macos/.build/release/Jarvis "$contents/MacOS/"
cp "$deps/libvosk.dylib" "$contents/Frameworks/"
ditto "$dist/JarvisCore" "$resources/JarvisCore"
for model in vosk-model-small-en-us-0.15 vosk-model-small-ru-0.22; do
    ditto "$deps/$model" "$resources/$model"
done
# Convert the original project's icon into a Mac icon set.
icons="$dist/Jarvis.iconset"
mkdir -p "$icons"
for size in 16 32 128 256 512; do
    sips -s format png -z "$size" "$size" jarvis.ico --out "$icons/icon_${size}x${size}.png" >/dev/null
    sips -s format png -z "$((size*2))" "$((size*2))" jarvis.ico --out "$icons/icon_${size}x${size}@2x.png" >/dev/null
done
if [[ ! -f "$resources/Jarvis.icns" || jarvis.ico -nt "$resources/Jarvis.icns" ]]; then
    iconutil -c icns "$icons" -o "$resources/Jarvis.icns"
fi
licenses="$resources/Licenses"
stdlib="$("${PYTHON:-python3}" -c 'import sysconfig; print(sysconfig.get_paths()["stdlib"])')"
cp "$stdlib/LICENSE.txt" "$licenses/Python"
site="$("${PYTHON:-python3}" -c 'import sysconfig;print(sysconfig.get_paths()["purelib"])')"
cp "$site"/python_dotenv-*.dist-info/licenses/LICENSE "$licenses/python-dotenv"
cp "$site"/pyinstaller-*.dist-info/licenses/COPYING.txt "$licenses/PyInstaller"
cp macos/NOTICE.md "$licenses/"
cp "$deps/Apache-2.0" "$licenses/"
codesign --force --sign - "$contents/Frameworks/libvosk.dylib"
codesign --force --sign - "$dist/Jarvis.app"
codesign --verify --deep --strict --verbose=2 "$dist/Jarvis.app"
