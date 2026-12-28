#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export JARVIS_SAMPLES="${JARVIS_SAMPLES:-$PWD/dist/samples}"
export JARVIS_MODELS="${JARVIS_MODELS:-$PWD/macos/Dependencies}"
export DYLD_LIBRARY_PATH="$PWD/macos/Dependencies"
mkdir -p "$JARVIS_SAMPLES"
say -v Samantha -o "$JARVIS_SAMPLES/sample-en.aiff" 'Jarvis, what time is it?'
say -v Milena -o "$JARVIS_SAMPLES/sample-ru.aiff" 'Джарвис, который час?'
for lang in en ru; do
    afconvert -f WAVE -d LEI16@48000 -c 1 "$JARVIS_SAMPLES/sample-$lang.aiff" "$JARVIS_SAMPLES/sample-$lang.wav"
    "${PYTHON:-python3}" -c 'import sys,wave; f=wave.open(sys.argv[1],"rb");open(sys.argv[2],"wb").write(f.readframes(f.getnframes()))' "$JARVIS_SAMPLES/sample-$lang.wav" "$JARVIS_SAMPLES/sample-$lang.pcm"
done
swift test --package-path macos -c release
