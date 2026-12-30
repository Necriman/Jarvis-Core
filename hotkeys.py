"""Горячие клавиши: диктовка по удержанию и свои сочетания для любых команд.

Сочетания регистрирует сама Windows (RegisterHotKey): Jarvis узнаёт только о них и не видит, что ещё печатает человек."""
import ctypes
import logging
import queue
import re
import secrets
import sys
import threading
import time

import common
import config
from outside import Failed

log = logging.getLogger("jarvis.hotkeys")
FILE = config.BASE_DIR / "hotkeys.json"
AVAILABLE = sys.platform == "win32"
DEFAULT = {"dictation": "ctrl+alt+d", "items": []}
LIMIT = 20
MODS = {"ctrl": (2, (0x11,)), "alt": (1, (0x12,)), "shift": (4, (0x10,)), "win": (8, (0x5B, 0x5C))}
KEYS = {**{chr(c).lower(): c for c in range(0x41, 0x5B)}, **{str(d): 0x30 + d for d in range(10)},
        **{f"f{n}": 0x6F + n for n in range(1, 25)}, **{f"num{d}": 0x60 + d for d in range(10)},
        "space": 0x20, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "pause": 0x13, "scrolllock": 0x91,
        "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC,
        ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF}
NAMES = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win", "space": "Пробел", "insert": "Insert", "home": "Home", "end": "End",
         "pageup": "Page Up", "pagedown": "Page Down", "pause": "Pause", "scrolllock": "Scroll Lock", "left": "←", "up": "↑", "right": "→", "down": "↓"}
ALONE = {"pause", "scrolllock", "insert"} | {f"f{n}" for n in range(1, 25)}  # можно без Ctrl и Alt
TAKEN = {"alt+f4", "alt+space", "ctrl+alt+shift+win", "f1", "f5", "f11", "f12"}   # ими постоянно пользуются сами программы
_lock = threading.RLock()
_service = None


def parse(text: str) -> str:
    """«Alt+Ctrl+D» -> «ctrl+alt+d». Непонятное или опасное для обычной работы сочетание — Failed."""
    parts = [p.strip() for p in re.split(r"(?<=.)\+", str(text).lower()) if p.strip()]
    mods = [m for m in MODS if m in parts]
    keys = [p for p in parts if p not in MODS]
    if len(keys) != 1 or keys[0] not in KEYS or len(parts) != len(set(parts)):
        raise Failed("Нужно сочетание из Ctrl, Alt, Shift или Win и ещё одной клавиши.")
    combo = "+".join([*mods, keys[0]])
    if keys[0] not in ALONE and not {"alt", "win"} & set(mods) and not {"ctrl", "shift"} <= set(mods):
        raise Failed("Добавьте Alt или две клавиши сразу, например Ctrl + Alt. Иначе сочетание помешает обычной печати.")
    if combo in TAKEN:
        raise Failed("Это сочетание нужно самим программам. Возьмите другое.")
    return combo


def label(combo: str) -> str:
    return " + ".join(NAMES.get(p, p.upper()) for p in combo.split("+")) if combo else ""


def load() -> dict:
    data = common.load_json(FILE, {})
    if not isinstance(data, dict):
        data = {}
    items = data.get("items") if isinstance(data.get("items"), list) else []
    return {"dictation": str(data.get("dictation", DEFAULT["dictation"])),
            "items": [i for i in items if isinstance(i, dict) and i.get("id") and i.get("keys") and i.get("do")][:LIMIT]}


def state() -> dict:
    busy = _service.busy if _service else set()
    data = load()
    return {"available": AVAILABLE, "dictation": {"keys": data["dictation"], "label": label(data["dictation"]), "busy": "dictation" in busy},
            "items": [{**i, "label": label(i["keys"]), "busy": i["id"] in busy} for i in data["items"]]}


def _store(data: dict, what: str) -> None:
    """Сохранить и сразу проверить: занятое другой программой сочетание не оставляем."""
    old = load()
    common.save_json(FILE, data)
    if _service and _service.reload() and what in _service.busy:
        common.save_json(FILE, old)
        _service.reload()
        raise Failed("Это сочетание уже занято другой программой. Возьмите другое.")


def _free(data: dict, combo: str, own: str) -> None:
    if combo == data["dictation"] and own != "dictation" or any(i["keys"] == combo and i["id"] != own for i in data["items"]):
        raise Failed("Это сочетание уже используется в Jarvis.")


def set_dictation(keys: str) -> str:
    with _lock:
        data, combo = load(), parse(keys) if keys else ""
        if combo:
            _free(data, combo, "dictation")
        _store({**data, "dictation": combo}, "dictation")
    return f"Диктовка: держите {label(combo)} и говорите." if combo else "Диктовка по клавишам выключена."


def add(keys: str, do: str) -> str:
    do = " ".join(str(do).split())[:300]
    if not do:
        raise Failed("Напишите, что сделать.")
    with _lock:
        data, combo = load(), parse(keys)
        _free(data, combo, "")
        if len(data["items"]) >= LIMIT:
            raise Failed(f"Уже {LIMIT} сочетаний. Сначала уберите лишнее.")
        item = {"id": secrets.token_hex(4), "keys": combo, "do": do}
        _store({**data, "items": [*data["items"], item]}, item["id"])
    return f"Готово. {label(combo)}: {do}."


def remove(key: str) -> str:
    with _lock:
        data = load()
        _store({**data, "items": [i for i in data["items"] if i["id"] != key]}, "")
    return "Убрал."


def held(combo: str) -> bool:
    """Все клавиши сочетания ещё нажаты. Спрашиваем только про них."""
    down = ctypes.windll.user32.GetAsyncKeyState
    parts = combo.split("+")
    return all(any(down(vk) & 0x8000 for vk in (MODS[p][1] if p in MODS else (KEYS[p],))) for p in parts)


def released(combo: str) -> bool:
    down = ctypes.windll.user32.GetAsyncKeyState
    return not any(down(vk) & 0x8000 for p in combo.split("+") for vk in (MODS[p][1] if p in MODS else (KEYS[p],)))


def quiet_alt() -> None:
    """Отпущенный после сочетания Alt или Win открыл бы меню. Пустая клавиша между ними это предотвращает."""
    user32 = ctypes.windll.user32
    user32.keybd_event(0xE8, 0, 0, 0)
    user32.keybd_event(0xE8, 0, 2, 0)


class Service:
    """Поток, которому Windows сообщает о нажатии. Действия выполняются в других потоках."""

    def __init__(self, dictate, run):
        self.dictate, self.run_phrase = dictate, run
        self.busy = set()
        self._thread_id = 0
        self._ready = threading.Event()
        self._jobs = queue.SimpleQueue()
        self._dictating = threading.Lock()

    def start(self):
        threading.Thread(target=self._loop, name="hotkeys", daemon=True).start()
        threading.Thread(target=self._work, name="hotkeys-run", daemon=True).start()
        self._ready.wait(3)
        return self

    def reload(self) -> bool:
        self._ready.clear()
        return bool(ctypes.windll.user32.PostThreadMessageW(self._thread_id, 0x8001, 0, 0)) and self._ready.wait(3)

    def _register(self, user32, active) -> dict:
        for number in active:
            user32.UnregisterHotKey(None, number)
        data, active, busy = load(), {}, set()
        wanted = [("dictation", data["dictation"], None)] if data["dictation"] else []
        for number, (key, keys, do) in enumerate([*wanted, *((i["id"], i["keys"], i["do"]) for i in data["items"])], 1):
            try:
                *mods, last = parse(keys).split("+")
            except Failed:
                busy.add(key)
                continue
            flags = 0x4000 | sum(MODS[m][0] for m in mods)  # 0x4000: не повторять, пока клавишу держат
            if user32.RegisterHotKey(None, number, flags, KEYS[last]):
                active[number] = (parse(keys), do)
            else:
                busy.add(key)
                log.warning("Сочетание %s занято другой программой", label(keys))
        self.busy = busy
        return active

    def _loop(self):
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        message = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0x400, 0x400, 0)  # создаёт очередь сообщений
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        active = self._register(user32, {})
        self._ready.set()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x8001:
                active = self._register(user32, active)
                self._ready.set()
            elif message.message == 0x0312 and message.wParam in active:
                combo, do = active[message.wParam]
                if {"alt", "win"} & set(combo.split("+")):
                    quiet_alt()
                if do is None:
                    threading.Thread(target=self._dictate, args=(combo,), name="hold-dictation", daemon=True).start()
                elif self._jobs.empty():
                    self._jobs.put((combo, do))

    def _dictate(self, combo):
        if not self._dictating.acquire(blocking=False):
            return
        try:
            self.dictate(lambda: held(combo), lambda: released(combo))
        except Exception:  # noqa: BLE001
            log.exception("Диктовка по клавишам: сбой")
        finally:
            self._dictating.release()

    def _work(self):
        while True:
            combo, do = self._jobs.get()
            until = time.monotonic() + 2
            while not released(combo) and time.monotonic() < until:  # иначе Ctrl смешается с клавишами самой команды
                time.sleep(.02)
            log.info("Сочетание %s", label(combo))
            try:
                self.run_phrase(do)
            except Exception:  # noqa: BLE001
                log.exception("Сочетание %s: сбой", label(combo))


def start(dictate, run) -> None:
    """dictate(держат ли, отпустили ли) и run(фраза)."""
    global _service
    if AVAILABLE and _service is None:
        _service = Service(dictate, run).start()
