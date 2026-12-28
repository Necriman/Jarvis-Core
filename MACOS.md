# Jarvis Core for Mac

Open **Jarvis.app** in Finder. You can move it to Applications. This build is for Apple silicon and targets macOS 14 or newer. Tested on macOS 27.4. It is signed locally for personal use and has not been notarized by Apple. Python, Vosk, and both recognition models are inside the app.

## First commands

Type a command and press Return, or click the microphone (⇧⌘M) and speak. Pick **EN** or **RU** first for voice. The first microphone request needs your approval. With **Listen for “Jarvis”** on, say “Jarvis, what time is it?” or “Джарвис, который час?”. The switch starts off. Anyone nearby can give commands while it is on. No audio recordings are saved. Use Escape to stop listening. Voice commands get spoken replies. The speaker button also enables speech for typed commands.

| English | Русский |
| --- | --- |
| Open Calculator | Открой калькулятор |
| Battery status | Заряд батареи |
| Set a timer for five minutes | Таймер на пять минут |
| Remind me in an hour to stretch | Напомни через час размяться |
| Add task buy milk | Добавь задачу купить молоко |
| My tasks | Мои задачи |
| Complete task 1 | Заверши задачу один |
| Read my screen | Прочитай экран |

The checklist button shows tasks and timers. Keep the app running for alerts. Closing the window quits the app. Missed alerts appear on the next start. Tasks and timers live in `~/Library/Application Support/Jarvis Core/`. Conversation history stays in memory. Use ⌘K to clear it. No login item or background service is installed.

## Local AI and Mac features

Basic commands and recognition work offline. General questions try local Ollama on port 11434, then the on-device Apple model on supported Macs with Apple Intelligence available. Apple language support varies. Apple fallback handles one question at a time. For optional Qwen chat and image descriptions, run Ollama with a local `qwen3.5:2b` model. The model is not bundled. You may set `JARVIS_OLLAMA_MODEL` in a local `.env` in the data folder. Remote Ollama models are rejected.

Reading the main display uses Apple Vision. Screen commands require Screen Recording access. Jarvis excludes its own windows. “Take a screenshot” saves a PNG in Pictures. Opening sites and searches uses your browser. Mac actions include opening, switching, hiding, and requesting a normal quit of named apps, plus audio output controls on supported devices.

The Windows Pilot, speaker enrollment, external dictation, system shutdown, brightness, browser keystrokes, TV control, custom shortcuts and Windows tray overlay are outside this port. The Mac UI uses native speech output and Vosk recognition. The bundled helper communicates over private pipes.

## Rebuild from this checkout

Use a Mac with Xcode 26 or later, Swift 6.2 or later and uv. From the repository root run `bash macos/build.sh`. It verifies the speech downloads, creates a dedicated Python environment, builds the Swift executable, packages the helper, signs locally and runs `macos/smoke.py` against `dist/Jarvis.app`. No Windows installer is needed.

For the optional speech test run `bash macos/test-voice.sh` with the Samantha and Milena voices installed. Set `JARVIS_CHAT_TEST=1` to exercise Apple’s local model. To rerun the original Python tests in the build environment install the test extras with `uv pip install --python dist/venv/bin/python numpy pillow sounddevice num2words vosk==0.3.44`, then run `dist/venv/bin/python -m unittest discover -s tests`. Windows-only integrations are skipped on macOS.

Based on Necriman/Jarvis-Core commit `020b324`. To roll back, quit Jarvis and replace the app with the prior build. Keep the data folder for future use.
