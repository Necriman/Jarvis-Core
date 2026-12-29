"""Проверка собранной службы в чистом окружении: без личных данных, сети и Qwen."""
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time

target = Path(sys.argv[1]).resolve()
command = [str(target / "Contents/Resources/JarvisCore/JarvisCore")] if target.suffix == ".app" else [sys.executable, *sys.argv[1:]]


def start(directory):
    env = {**({} if os.name != "nt" else os.environ), "PATH": os.environ["PATH"], "HOME": directory, "JARVIS_DATA_DIR": directory,
           "LANG": "en_US.UTF-8", "PYTHONIOENCODING": "utf-8", "JARVIS_OLLAMA_MODEL": "", "JARVIS_SKIP_BOT_RESTORE": "1"}
    child = subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(line) for line in child.stdout], daemon=True).start()
    return child, lambda: json.loads(lines.get(timeout=20))


def exchange(child, receive):
    def ask(text=None, answer=None, **fields):
        """answer — что вернуло бы приложение на просьбу выполнить действие."""
        child.stdin.write((json.dumps(fields or {"text": text}) + "\n").encode())
        child.stdin.flush()
        seen = []
        while True:
            event = receive()
            seen.append(event)
            if event["kind"] == "action":
                child.stdin.write((json.dumps({"kind": "result", "value": answer or ""}) + "\n").encode())
                child.stdin.flush()
            elif event["kind"] != "heard":
                return seen
    return ask


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
    child, receive = start(directory)
    ask = exchange(child, receive)
    try:
        first = receive()
        assert first["kind"] == "ready" and not first["tasks"], first
        assert ask(kind="bot", action="status")[-1]["kind"] == "bot"
        assert ask("Открой удалённый экран", "Открываю.")[0]["value"] == "https://remotedesktop.google.com/access"
        draft = ask("Напиши в Клауде: тест", "Черновик готов.")
        assert draft[0]["action"] == "claudeDraft" and draft[0]["value"] == "тест"
        assert "Сейчас" in ask("Джарвис, который час?")[-1]["text"]
        assert "Сейчас" in ask("Jarvis what time is it")[-1]["text"]
        assert "Сейчас" in ask("soat necha bo'ldi")[-1]["text"]
        assert ask("Добавь задачу Молоко")[-1]["tasks"] == ["Молоко"]
        assert ask("Add task apples")[-1]["tasks"] == ["Молоко", "apples"]
        assert len(ask("Таймер на пять минут")[-1]["timers"]) == 1
        assert "Windows" in ask("Включи пилот")[-1]["text"]
        assert "Apple" in ask("выключи компьютер, подтверждаю")[-1]["text"]
        assert "узбекский" in ask("Что ты умеешь?")[-1]["text"]
        opened = ask("Открой ютуб", "Открываю.")
        assert opened[0]["action"] == "url" and "youtube.com" in opened[0]["value"], opened
        assert ask("telegram.org", "")[-1]["kind"] == "reply"
        quiet = ask("Не слушай час", "OK")
        assert (quiet[0]["action"], quiet[0]["value"]) == ("microphone", "off 3600") and "час" in quiet[-1]["text"], quiet
        assert ask("сделай громкость 30", "Громкость 30%.")[0]["action"] == "setVolume"
        assert ask("поставь на паузу", "Готово.")[0]["value"] == "play_pause 1"
        voice = dict(kind="voice", main="ru", expected="no")
        assert ask(ru="говорят не похоже слово на джарвис и он понимает", en="", uz="", **voice)[-1]["kind"] == "ignored"
        assert ask(ru="джарвис", en="jarvis", uz="jar ves", **voice)[-1]["kind"] == "named"
        heard = ask(ru="джарвис который час", en="", uz="", **voice)
        assert heard[0]["text"] == "который час" and "Сейчас" in heard[-1]["text"], heard
        hello = ask(ru="джарвис привет", en="", uz="", **voice)[-1]
        assert "Чем помочь?" in hello["text"] and hello["listen"] == "yes", hello
        follow = dict(kind="voice", main="ru", expected="talk")
        assert ask(ru="и вот он ему говорит", en="", uz="", **follow)[-1]["kind"] == "ignored"
        more = ask(ru="который час", en="", uz="", **follow)[-1]
        assert more["text"].endswith("Что-нибудь ещё?") and more["listen"] == "yes", more
        bye = ask(ru="нет спасибо", en="", uz="", **follow)[-1]
        assert (bye["text"], bye["listen"]) == ("Пожалуйста.", "no"), bye
        ask(ru="джарвис привет", en="", uz="", **voice)
        off = ask(answer="OK", ru="выключи микрофон", en="", uz="", **follow)[-1]
        assert off["listen"] == "no" and "ещё" not in off["text"], off
        single = ask(ru="джарвис который час", en="", uz="", **voice)[-1]
        assert single["listen"] == "no" and "ещё" not in single["text"], single
        assert "Запомнил" in ask("Создай сценарий начинаем работу: сделай громкость 30, скажи хорошего дня")[-1]["text"]
        scene = ask("Начинаем работу", "Громкость 30%.")
        assert scene[0]["action"] == "setVolume" and "хорошего дня" in scene[-1]["text"], scene
        assert "начинаем работу" in ask("мои сценарии")[-1]["text"]
        assert "ничего не отправлял" in ask("что ты отправлял в интернет")[-1]["text"]
        assert "не подключён" in ask("спроси мой ии почему небо голубое")[-1]["text"]
        sky = ask("Почему небо голубое?", "Рассеяние света.")
        assert sky[0]["action"] == "chat" and sky[-1]["text"] == "Рассеяние света.", sky
        child.stdin.close()
        assert child.wait(timeout=10) == 0
        child, receive = start(directory)
        ask = exchange(child, receive)
        again = receive()
        assert again["tasks"] == ["Молоко", "apples"] and len(again["timers"]) == 1, again
        assert not ask("Отмени все таймеры")[-1]["timers"]
        assert ask("Complete task one")[-1]["tasks"] == ["apples"]
        ask("Таймер на 1 секунду")
        assert receive()["kind"] == "alarm"
        child.stdin.close()
        assert child.wait(timeout=10) == 0
    finally:
        if child.poll() is None:
            child.terminate()
            time.sleep(.3)
print("Packaged smoke test passed")
