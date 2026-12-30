"""Служба Jarvis для приложения на Mac. Строки JSON по закрытым каналам, без сети и портов."""
import json
import queue
from concurrent.futures import Future
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

if __name__ == "__main__":
    os.environ.setdefault("JARVIS_DATA_DIR", str(Path.home() / "Library/Application Support/Jarvis Core"))

import brain
import common
import daily
import hub
import hub_page
import languages
import local_actions
import mac_tools as mac
import mic
import quick
import personal_bot
import scenes
import talk
import timers
import wake

CAN_DO = ("Открываю программы, сайты и видео, управляю громкостью, яркостью, музыкой и окнами, ставлю таймеры и напоминания, "
          "веду список дел, проверяю заряд, делаю снимки и читаю текст с экрана, отвечаю на вопросы. "
          "Понимаю русский, английский и узбекский. Скажите «создай сценарий» или «открой подключения».")


class MacDaily(daily.Daily):
    def _power(self, channel, cmd, personal, confirmed):
        if any(p.fullmatch(cmd) for p in (daily.SLEEP, daily.TURN_OFF, daily.KEEP_ON)):
            return "Для выключения, перезагрузки или сна используйте меню Apple."


class Conversation:
    """Одна беседа голосом. Приложение открывает микрофон для продолжения, если в ответе listen = yes."""

    def __init__(self):
        self.talking = self.offered = self.own_question = False
        self.asked = False  # Джарвис сам спросил по делу, годится любой ответ

    def accepts(self, text):
        # Голос хозяина на Mac не проверяется: без имени берём только понятные просьбы, иначе ответил бы телевизор
        return bool(text) and (self.asked or talk.clear(text))

    def answer(self, brain, text):
        """(ответ, слушать ли дальше)"""
        if self.own_question and talk.enough(text):
            return talk.goodbye(text), False
        self.talking = self.talking or self.own_question
        started = time.monotonic()
        reply = brain.ask_mac(text, channel="voice")
        more, question = talk.after_reply(reply, text, self.talking, self.offered, time.monotonic() - started)
        if reply.startswith("Микрофон выключен"):
            more, question = False, ""
        self.offered = self.offered or bool(question)
        self.own_question = bool(question) or talk.greeting(text)
        self.asked = more and not self.own_question and reply.rstrip().endswith("?")
        return f"{reply} {question}".strip(), more


def switch_microphone(on, seconds=0):
    mac.host("microphone", "on" if on else f"off {int(seconds)}")
    if on:
        return "Микрофон включён"
    return f"Микрофон выключен на {common.span(seconds)}" if seconds else (
        "Микрофон выключен. Включить можно в моём окне или в строке меню")


def choose(heard, main="ru"):
    """Одну фразу слушают сразу три модели Vosk: ru, en и uz. Каждая что-нибудь напишет, даже на чужом языке,
    поэтому верим той, у которой вышла понятная команда. Вернуть (назвали ли имя, команда)."""
    texts = {code: " ".join(str(heard.get(code, "")).split()) for code in ("ru", "en", "uz")}
    found = {code: wake.find_command(texts[code]) for code in ("ru", "en")}
    stripped = languages.without_uzbek_name(texts["uz"])
    found["uz"] = stripped if stripped != texts["uz"] else None
    named = found["ru"] is not None or found["en"] is not None
    commands = {code: texts[code] if found[code] is None else found[code] for code in texts}
    if commands["uz"] and languages.is_command(commands["uz"]) and (named or found["uz"] is not None):
        return True, commands["uz"]
    if quick.COMMAND.match(quick.clean(commands["ru"])) and (found["ru"] is not None or not named):
        return named, commands["ru"]
    for code in ("en", "uz"):
        if commands[code] and languages.is_command(commands[code]):
            return named, commands[code]
    if named and found.get(main) is None:
        main = "ru" if found["ru"] is not None else "en"
    return named, commands[main]


class MacBrain(brain.Brain):
    def __init__(self):
        super().__init__()
        self.daily = MacDaily()

    def ask_mac(self, text, channel="app"):
        named = wake.find_command(text)
        text = (named if named is not None else text).strip()
        cmd = quick.clean(text)
        if not cmd:
            return "Слушаю."
        if self.pilot.routing("app", text) or "пилот" in cmd.split():
            return "Пилот есть только в версии для Windows."
        if daily.ABILITIES.fullmatch(cmd) or local_actions.ability(text):
            return CAN_DO
        reply = self.ask(channel, text)
        if reply.startswith(("Локальная модель не ответила", "Локальная модель недоступна")):
            reply = mac.host("chat", text) or "Для разговора нужна Qwen. Её ставит Jarvis Setup, готовые команды работают и без неё."
        return reply


_output = threading.Lock()
_inbox = queue.Queue()
_results = queue.Queue()


def enqueue(channel, text, stop):
    result = Future()
    _inbox.put((result, channel, text, stop))
    try:
        return result.result(timeout=5)
    except TimeoutError:
        if result.cancel():
            return "Jarvis занят другой командой. Повторите запрос."
        return result.result()



def in_turn(job):
    result = Future()
    _inbox.put((result, job, "", None))
    return result.result(timeout=900)


def send(kind, **payload):
    with _output:
        print(json.dumps(dict(kind=kind, **payload), ensure_ascii=False), flush=True)


def native_action(action, value=""):
    send("action", action=action, value=value)
    response = _results.get()
    if response is None:
        raise EOFError()
    if response.get("kind") != "result":
        raise ValueError("Expected action result")
    return response["value"]


def snapshot(kind, text="", **more):
    send(kind, text=text, **more, tasks=daily._tasks(), timers=timers.load())


# ---------- установка Qwen (вызывает Jarvis Setup) ----------

OLLAMA = ("https://github.com/ollama/ollama/releases/download/v0.40.24/ollama-darwin.tgz",
          "c80e7b0e96d5ba001f5c3a46c4d9eab36274c8a108c1523d093f68d0550a8eb1", 195073699)


def _checked(path):
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest() == OLLAMA[1]


def install_qwen():
    """Скачать Ollama с проверкой суммы и веса Qwen в папку данных. Прогресс — строками JSON."""
    import tarfile
    import time

    import config
    import offline

    folder, part = offline.BIN.parent, offline.BIN.parent.with_name("ollama-darwin.tgz.part")
    if not offline.BIN.is_file():
        folder.parent.mkdir(parents=True, exist_ok=True)
        if not (part.is_file() and _checked(part)):
            load = subprocess.Popen(["/usr/bin/curl", "--fail", "--location", "--silent", "--retry", "5", "--proto", "=https",
                                     "--proto-redir", "=https", "--continue-at", "-", "--output", str(part), OLLAMA[0]])
            while load.poll() is None:
                size = part.stat().st_size if part.is_file() else 0
                send("progress", value=str(min(.08, .08 * size / OLLAMA[2])), text="Загружаю Ollama")
                time.sleep(.5)
            if not part.is_file() or not _checked(part):
                if load.returncode == 0:
                    part.unlink(missing_ok=True)  # скачалось целиком, но не то
                raise RuntimeError("Ollama не скачалась. Проверьте интернет и запустите установку снова")
        fresh = folder.with_name("ollama.new")
        subprocess.run(["/bin/rm", "-rf", str(fresh)], check=True)
        with tarfile.open(part) as archive:
            archive.extractall(fresh, filter="data")
        fresh.rename(folder)
        part.unlink()
    if not offline.BIN.is_file():
        raise RuntimeError("В архиве Ollama нет программы")
    offline._service()
    send("progress", value="0.1", text="Загружаю Qwen")
    try:
        offline.pull(lambda done: send("progress", value=str(.1 + .9 * done), text="Загружаю Qwen"))
    finally:
        offline.stop()
    send("done", text=config.OLLAMA_MODEL)


def main():
    if sys.argv[1:] == ["--install-qwen"]:
        try:
            install_qwen()
        except Exception as exc:  # noqa: BLE001
            send("error", text=str(exc) if isinstance(exc, RuntimeError) else f"Qwen не установилась ({type(exc).__name__})")
            sys.exit(1)
        return
    import offline

    mac.host = native_action
    mic.switch = switch_microphone
    assistant = MacBrain()
    snapshot("ready")
    offline.warmup()
    timers.start(None, lambda text, _: snapshot("alarm", text))
    from mac_voice import recognize
    bot = personal_bot.Bot(enqueue, recognize)
    if os.getenv("JARVIS_SKIP_BOT_RESTORE") != "1":
        threading.Thread(target=bot.restore, daemon=True).start()
    worker = threading.Thread(target=dispatch, args=(assistant,), daemon=True)
    worker.start()

    def run_scene(scene):
        # Окном Mac управляет только основной поток службы, поэтому сценарий встаёт в общую очередь
        return in_turn(lambda: scenes.run(scene, lambda step: assistant.step("app", step)))

    hub_page.BOT, hub_page.RUN = bot, run_scene
    if os.getenv("JARVIS_SKIP_BOT_RESTORE") != "1":  # при сборке проверяющий скрипт браузер не открывает
        threading.Timer(4, hub_page.first_time).start()
    hub.start(run_scene, lambda text: snapshot("alarm", text), bot.push)
    for line in sys.stdin:
        try:
            message = json.loads(line)
            if message.get("kind") == "result":
                _results.put(message)
            elif message.get("kind") == "bot":
                threading.Thread(target=manage_bot, args=(bot, message), daemon=True).start()
            else:
                _inbox.put(message)
        except (ValueError, AttributeError):
            send("error", text="Ошибка связи со службой.")
    _results.put(None)
    _inbox.put(None)
    worker.join(timeout=1)
    offline.stop()


def manage_bot(bot, message):
    if message.get("action") == "hub":
        return send("bot", text=hub_page.show())
    result = bot.manage(message.get("action"), message.get("value", ""))
    send("bot", text=result["text"])


def dispatch(assistant):
    chat = Conversation()
    while (message := _inbox.get()) is not None:
        if isinstance(message, tuple):
            result, channel, text, stop = message
            if result.set_running_or_notify_cancel():
                try:
                    result.set_result(channel() if callable(channel) else personal_bot.command(assistant, channel, text, stop))
                except Exception as exc:
                    result.set_exception(exc)
                snapshot("sync")
            continue
        try:
            listen = False
            if message.get("kind") == "reset":
                assistant.reset("app")
                assistant.reset("voice")
                snapshot("reset")
                continue
            if message.get("kind") == "voice":
                named, text = choose(message, message.get("main", "ru"))
                expected = message.get("expected")
                if not named and (expected not in ("yes", "talk") or expected == "talk" and not chat.accepts(text)):
                    send("ignored")
                    continue
                if expected != "talk":
                    assistant.links.cancel("voice")
                    chat = Conversation()
                if not text:
                    send("named")  # сказали только имя, команда будет следующей фразой
                    continue
                send("heard", text=text)
                spoken = True
            else:
                spoken = False
                text = message["text"].strip()
            if not 1 <= len(text) <= 2000:
                raise ValueError("Invalid input length")
            if spoken:
                reply, listen = chat.answer(assistant, text)
            else:
                reply = assistant.ask_mac(text)
            snapshot("reply", reply, listen="yes" if listen else "no")
        except (EOFError, BrokenPipeError):
            break
        except Exception:
            send("reply", text="Не удалось выполнить команду.")


if __name__ == "__main__":
    main()
