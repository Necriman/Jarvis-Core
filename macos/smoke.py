"""Exercise the bundled runtime in a clean environment, without using personal data."""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time

exe = Path(sys.argv[1]).resolve() / "Contents/Resources/JarvisCore/JarvisCore"


def receive():
    assert select.select([child.stdout], [], [], 8)[0], "timeout"
    return json.loads(child.stdout.readline())


def ask(text):
    child.stdin.write((json.dumps({"text": text}) + "\n").encode())
    child.stdin.flush()
    return receive()


with tempfile.TemporaryDirectory() as directory:
    env = {"PATH": "/usr/bin:/bin", "HOME": directory, "JARVIS_DATA_DIR": directory, "LANG": "en_US.UTF-8"}
    for start in range(2):
        with subprocess.Popen([exe], env=env, cwd=directory, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, bufsize=0) as child:
            try:
                initial = receive()
                assert initial["kind"] == "ready"
                if not start:
                    assert not initial["tasks"]
                    assert "Сейчас" in ask("Джарвис, который час?")["text"]
                    assert "It’s" in ask("Jarvis what time is it")["text"]
                    assert ask("Add task Apples")["tasks"] == ["Apples"]
                    assert ask("Добавь задачу Молоко")["tasks"] == ["Apples", "Молоко"]
                    assert len(ask("Таймер на пять минут")["timers"]) == 1
                    assert "недоступен" in ask("Включи пилот")["text"]
                    assert "Apple" in ask("выключи компьютер, подтверждаю")["text"]
                else:
                    assert initial["tasks"] == ["Apples", "Молоко"]
                    assert len(initial["timers"]) == 1
                    assert not ask("Cancel all timers")["timers"]
                    assert ask("Complete task one")["tasks"] == ["Молоко"]
                    assert not ask("Заверши задачу один")["tasks"]
                    assert ask("Set a one second timer")["timers"]
                    assert receive()["kind"] == "alarm"
                    time.sleep(.1)
                    assert not ask("Timers")["timers"]
                    assert ask("Remind me in ten minutes to stretch")["timers"][0]["text"] == "stretch"
                    assert ask("Open Calculator")["value"].endswith("Calculator.app")
                    child.stdin.write(b'{"kind":"result","value":"Opened"}\n')
                    assert receive()["text"] == "Opened"
                    assert ask("Why is the sky blue?")["action"] == "chat"
                    child.stdin.write(b'{"kind":"result","value":"Scattering"}\n')
                    assert receive()["text"] == "Scattering"
                child.stdin.close()
                assert child.wait(timeout=5) == 0
            finally:
                if child.poll() is None:
                    child.terminate()
print("Packaged smoke test passed")
