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
for model in vosk-model-small-en-us-0.15 vosk-model-small-ru-0.22 vosk-model-small-uz-0.22; do
    ditto "$deps/$model" "$resources/$model"
done
# Тот же рисунок, что у значка Windows, с полями по сетке Apple. Каждый размер рисуется отдельно.
icons="$dist/Jarvis.iconset"
mkdir -p "$icons"
"${PYTHON:-python3}" - "$icons" <<'PY'
import sys
sys.path.insert(0, "desktop")
from PIL import Image
from make_icon import draw
for size in (16, 32, 128, 256, 512):
    for scale in (1, 2):
        side = size * scale
        picture = draw(round(side * .82))
        icon = Image.new("RGBA", (side, side))
        icon.paste(picture, ((side - picture.width) // 2,) * 2)
        icon.save(f"{sys.argv[1]}/icon_{size}x{size}{'@2x' if scale == 2 else ''}.png")
PY
iconutil -c icns "$icons" -o "$resources/Jarvis.icns"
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
