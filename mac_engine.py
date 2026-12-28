"""Jarvis Core helper for the macOS app. Newline-delimited JSON on private pipes."""
import json
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time
from datetime import datetime
from urllib.parse import urlencode

if __name__ == "__main__":
    os.environ.setdefault("JARVIS_DATA_DIR", str(Path.home() / "Library/Application Support/Jarvis Core"))

import brain
import config
import daily
import mac_tools as mac
import offline
import quick
import timers

EN_HELP = ("Try “Open Safari”, “Set a timer for five minutes”, “Add task buy milk”, "
           "“Remind me in an hour to stretch”, “Battery”, “Volume 30” or “Read my screen”.")
RU_HELP = ("Например, «Открой калькулятор», «Поставь таймер на пять минут», "
           "«Добавь задачу купить хлеб», «Мои задачи», «Прочитай экран», «Заряд батареи».")
UNITS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}
NUMBERS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                   "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(), range(21)))
NUMBERS.update({"a": 1, "an": 1, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60})
DURATION = r"(\w+) (seconds?|minutes?|hours?|days?)"


def number(text):
    return int(text) if text.isdecimal() and len(text) < 7 else NUMBERS.get(text.lower())


def duration(n, unit):
    return (number(n) or 0) * UNITS[unit.lower().rstrip("s")]


def timer_list():
    items = timers.load()
    return "\n".join(f"{i}. {datetime.fromtimestamp(t['due']):%a %H:%M:%S}  "
                     f"{'Timer' if t['text'] == timers.PLAIN else t['text']}"
                     for i, t in enumerate(items, 1)) or "No active timers."


class MacDaily(daily.Daily):
    def _power(self, channel, cmd, personal, confirmed):
        if any(p.fullmatch(cmd) for p in (daily.SLEEP, daily.TURN_OFF, daily.KEEP_ON)):
            return "Для выключения, перезагрузки или сна используйте меню Apple."


class MacBrain(brain.Brain):
    def __init__(self):
        super().__init__()
        self.daily = MacDaily()

    def ask_mac(self, text):
        text = re.sub(r"^(?:hey )?(?:jarvis|джарвис|джервис|жарвис|джарвиз)\b[,.!?: ]*", "", text.strip(), flags=re.I)
        cmd = text.strip(" .,!?:").casefold()
        if not cmd:
            return "Ready. / Слушаю."
        if cmd in ("repeat", "say that again", "повтори"):
            return self._last_reply.get("app", "No previous reply. / Пока нет ответа.")
        if self.pilot.routing("app", text) or "пилот" in cmd.split():
            return "Пилот для Windows недоступен на Mac."
        if daily.ABILITIES.fullmatch(quick.clean(text)):
            reply = RU_HELP
        elif re.match("[a-z]", cmd):
            reply = self.english(text.strip(" .!?"), cmd)
        else:
            reply = super().ask("app", text)
            if reply.startswith("Локальная модель не ответила"):
                reply = mac.host("chat", text) or reply
            if reply.startswith("Нет такой быстрой команды"):
                reply = "Не распознал команду. " + RU_HELP
        self._last_reply["app"] = reply
        return reply

    def english(self, text, cmd):
        if cmd in ("hi", "hello", "hey", "are you there"):
            return "Hello. What can I do for you?"
        if cmd in ("help", "commands", "what can you do"):
            return EN_HELP
        if cmd in ("time", "what time is it", "what's the time", "what is the time", "tell me the time"):
            return datetime.now().strftime("It’s %H:%M.")
        if cmd in ("date", "today", "what day is it", "what's the date", "what is today's date"):
            return datetime.now().strftime("%A, %B %d, %Y.")
        if cmd in ("battery", "battery level", "battery status", "how much battery do i have"):
            return mac.battery(True)
        if cmd in ("disk space", "free space", "storage", "mac status"):
            return f"{shutil.disk_usage(config.BASE_DIR).free // 2**30} GB free."
        if cmd in ("tasks", "my tasks", "show my tasks", "list tasks", "show tasks", "to do list"):
            return daily.tasks_text() if daily._tasks() else "No tasks yet."
        if m := re.fullmatch(r"(?:add|create|new)(?: a)? task(?: to)?[ :]+(.{1,350})", text, re.I):
            task = m[1].strip()
            answer = self.daily.handle("app", "добавь задачу " + task)
            if answer.startswith("Добавил"):
                return f"Added “{task}”."
            return "That task is already on your list." if answer.startswith("Такая") else answer
        if m := re.fullmatch(r"(?:complete|finish|remove|delete) task (?:number )?(\w+)", cmd):
            n = number(m[1])
            items = daily._tasks()
            if not n or n > len(items):
                return "No task with that number."
            answer = self.daily.handle("app", f"заверши задачу {n}")
            return f"Completed “{items[n-1]}”." if answer.startswith("Готово") else answer
        if m := (re.fullmatch(r"(?:set |start )?(?:a )?timer (?:for )?" + DURATION, cmd)
                 or re.fullmatch(r"(?:(?:set|start) )?(?:a )?" + DURATION + " timer", cmd)):
            seconds = duration(*m.groups())
            if not 0 < seconds <= 366 * 86400:
                return "Choose a timer between one second and 366 days."
            timers.add(time.time() + seconds)
            return f"Timer set for {m[1]} {m[2]}."
        if m := re.fullmatch("remind me in " + DURATION + r" (?:to )?(.{1,350})", text, re.I):
            seconds = duration(m[1], m[2])
            if not 0 < seconds <= 366 * 86400:
                return "Try “Remind me in 10 minutes to stretch”."
            timers.add(time.time() + seconds, m[3])
            return f"I’ll remind you in {m[1]} {m[2]} to {m[3]}."
        if cmd in ("timers", "my timers", "list timers", "show timers", "reminders", "my reminders"):
            return timer_list()
        if m := re.fullmatch(r"(?:stop|cancel|delete) (all )?(?:timers?|reminders?)(?: (?:number )?(\w+))?", cmd):
            n = number(m[2]) if m[2] else None
            if m[2] and not n:
                return "Choose a timer number."
            result = timers.cancel("все" if m[1] else str(n) if n else "")
            if result.startswith("Отменил"):
                return "Cancelled."
            return timer_list() + ("\nTry “Cancel timer 1”." if timers.load() else "")
        if cmd in ("read my screen", "read screen", "read the screen"):
            return mac.read_screen()
        if cmd in ("take a screenshot", "screenshot", "save screenshot"):
            return mac.save_screenshot()
        if cmd in ("list apps", "running apps", "show open apps"):
            return mac._list_windows()
        if cmd in ("volume", "what is the volume"):
            level = mac.host("volume")
            return f"Volume is {level}%." if level.isdigit() else level
        if cmd in ("mute", "unmute", "mute volume", "unmute volume"):
            return mac.mute(cmd.startswith("mute"))
        if cmd in ("volume up", "volume down", "louder", "quieter"):
            return mac.change_volume(10 if cmd in ("volume up", "louder") else -10)
        if m := re.fullmatch(r"(?:set )?(?:the )?volume (?:to )?(\w+)(?: ?%| percent)?", cmd):
            level = number(m[1])
            if level is None or level > 100:
                return "Choose a volume from 0 to 100."
            return mac.execute("set_volume", {"percent": level})
        if m := re.fullmatch(r"(?:google|search(?: google)? for) (.+)", cmd):
            return mac.open_url("google.com/search?" + urlencode({"q": m[1]}))
        if m := re.fullmatch(r"(open|launch|switch to|hide|quit|close) (.+)", cmd):
            verb, name = m.groups()
            if verb == "open":
                if name in mac.KNOWN_FOLDERS:
                    return mac.execute("open_path", {"path": name})
                if site := quick._site(name):
                    return mac.open_url(site)
            if app := mac.find_app(name):
                action = {"hide": "hide", "quit": "quit", "close": "quit"}.get(verb, "open")
                return mac.host(action, str(app))
            return f"Couldn’t find “{name}” in Applications."
        if cmd in ("what's on my screen", "what is on my screen", "describe my screen"):
            return offline.answer(text, screen=True) or "Screen descriptions need a local vision model in Ollama."
        return self.local.respond("app", text) or mac.host("chat", text) or (
            f"For general questions, start Ollama with {config.OLLAMA_MODEL} installed locally. "
            "Type “help” for built-in commands.")


_output = threading.Lock()


def send(kind, **payload):
    with _output:
        print(json.dumps(dict(kind=kind, **payload), ensure_ascii=False), flush=True)


def native_action(action, value=""):
    send("action", action=action, value=value)
    response = json.loads(input())
    if response.get("kind") != "result":
        raise ValueError("Expected action result")
    return response["value"]


def snapshot(kind, text=""):
    send(kind, text=text, tasks=daily._tasks(), timers=timers.load())


def main():
    mac.host = native_action
    assistant = MacBrain()
    snapshot("ready")
    timers.start(None, lambda text, _: snapshot("alarm", text))
    for line in sys.stdin:
        try:
            message = json.loads(line)
            if message.get("kind") == "reset":
                assistant.reset("app")
                snapshot("reset")
                continue
            text = message["text"].strip()
            if not 1 <= len(text) <= 2000:
                raise ValueError("Invalid input length")
            snapshot("reply", assistant.ask_mac(text))
        except (EOFError, BrokenPipeError):
            break
        except Exception:
            send("reply", text="Couldn’t finish this command. / Не удалось выполнить команду.")


if __name__ == "__main__":
    main()
