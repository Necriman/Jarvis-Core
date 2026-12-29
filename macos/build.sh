#!/bin/bash
# Local ad-hoc build. Requires Xcode 26+ with Swift 6.2 or newer, and uv.
set -euo pipefail
cd "$(dirname "$0")/.."
export BUILD_DIR="${BUILD_DIR:-$PWD/dist}"
export UV_CACHE_DIR="$BUILD_DIR/uv-cache" UV_PYTHON_INSTALL_DIR="$BUILD_DIR/python"
export PYTHON="$BUILD_DIR/venv/bin/python"
deps="$PWD/macos/Dependencies"
mkdir -p "$deps" "$BUILD_DIR"
uv python install --no-bin 3.12.16
if [[ ! -x "$PYTHON" ]]; then
    uv venv --managed-python --python 3.12.16 "$BUILD_DIR/venv"
fi
uv pip install --python "$PYTHON" pyinstaller==6.22.3 python-dotenv==1.2.5 pillow soundfile==0.13.1
fetch() {
    local file="$deps/$1"
    if [[ ! -f "$file" ]]; then
        curl --fail --location --retry 3 --proto '=https' -o "$file.part" "$2"
        mv "$file.part" "$file"
    fi
    echo "$3  $file" | shasum -a 256 -c -
}
fetch vosk.whl https://files.pythonhosted.org/packages/44/19/5e8299237bc2005c3d155d3b48adba6fd6484465ad5c970302fc1d37947d/vosk-0.3.44-py3-none-macosx_10_6_universal2.whl 029d0b3d6a5cff874c575b8a5814a4cccfb37608cff52e846c02a8c67a882801
fetch Apache-2.0 https://www.apache.org/licenses/LICENSE-2.0.txt cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30
fetch en.zip https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip 30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498
fetch ru.zip https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip 961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4
fetch uz.zip https://alphacephei.com/vosk/models/vosk-model-small-uz-0.22.zip ffb77328df64f222a3fac6e368e0baff9dc1258f11b6b5ca5deaa82e5f688e6a
unzip -qo "$deps/uz.zip" -d "$deps"
unzip -qo "$deps/en.zip" -d "$deps"
unzip -qo "$deps/ru.zip" -d "$deps"
unzip -p "$deps/vosk.whl" vosk/libvosk.dyld > "$deps/libvosk.dylib"
install_name_tool -id '@rpath/libvosk.dylib' "$deps/libvosk.dylib"
codesign --force --sign - "$deps/libvosk.dylib"
swift build --package-path macos -c release
bash macos/freeze.sh
bash macos/package.sh
"$PYTHON" macos/smoke.py "$BUILD_DIR/Jarvis.app"
bash macos/dmg.sh
