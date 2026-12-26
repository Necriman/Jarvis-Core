"""Таймеры, напоминания и будильник. Хранятся в timers.json и переживают перезапуск Джарвиса.

Один поток сверяется с часами не реже раза в 20 секунд: отдельные ожидания на каждый таймер после сна ноутбука
опаздывали бы на всё время сна."""
import logging
import re
import threading
import time
from datetime import datetime

import common
import config
import when

log = logging.getLogger("jarvis.timers")
FILE = config.BASE_DIR / "timers.json"
PLAIN = "время вышло"  # текст таймера без подписи
ALARM = "пора вставать"
_lock = threading.RLock()
_changed = threading.Event()
_ringing: list[dict] = []  # уже звучат: из файла уберём, когда договорим
_speak = _telegram = _thread = None


# ---------- список ----------

def load() -> list[dict]:
    """Ещё не сработавшие, ближайшие первыми: {"text": о чём, "due": когда}."""
    with _lock:
        return sorted((t for t in common.load_json(FILE, []) if t not in _ringing), key=lambda t: t["due"])


def add(due: float, text: str = "") -> dict:
    item = {"text": text.strip() or PLAIN, "due": due}
    with _lock:
        common.save_json(FILE, [*common.load_json(FILE, []), item])
    _changed.set()
    return item


def _remove(items: list[dict]) -> None:
    with _lock:
        common.save_json(FILE, [t for t in common.load_json(FILE, []) if t not in items])
    _changed.set()


def _is_timer(item: dict) -> bool:
    return item["text"] == PLAIN or item["text"].startswith("таймер ")


def moment(due: float) -> str:
    """«в 19:30», «завтра в 9:00», «26 декабря в 9:00»."""
    at = datetime.fromtimestamp(due)
    days = (at.date() - datetime.now().date()).days
    day = {0: "", 1: "завтра ", 2: "послезавтра ", -1: "вчера "}.get(days, f"{at.day} {common.MONTHS[at.month - 1]} ")
    return f"{day}в {at.hour}:{at:%M}"


def describe(item: dict) -> str:
    if _is_timer(item):
        name = "таймер" if item["text"] == PLAIN else item["text"]
        return f"{name}, осталось {common.span(item['due'] - time.time())}"
    return f"{moment(item['due'])} — {item['text']}"


def listing() -> str:
    lines = [describe(t) for t in load()]
    if len(lines) < 2:
        return lines[0][0].upper() + lines[0][1:] + "." if lines else "Активных таймеров нет."
    return "\n".join(f"{n}. {line}" for n, line in enumerate(lines, 1))


def cancel(which: str = "") -> str:
    """which — «все», номер из списка или слово из текста. Пусто — единственный; если их несколько, спросим какой."""
    which = when.digits(which)
    with _lock:
        items = load()
        if not items:
            return "Активных таймеров нет."
        chosen = []
        if re.search(r"\bвсе\b", which):
            chosen = items
        elif m := re.search(r"\d+", which) or re.search(r"\b(перв|втор|трет|последн)", which):
            n = {"перв": 1, "втор": 2, "трет": 3, "последн": len(items)}.get(m[0]) or int(m[0])
            chosen = items[n - 1:n] if n else []
        elif stems := [w[:max(3, len(w) - 2)] for w in which.split() if len(w) > 3]:  # «про маму» → «мам»
            chosen = [t for t in items if re.search(rf"\b(?:{'|'.join(stems)})", t["text"].lower())]
        elif len(items) == 1:
            chosen = items
        if not chosen:
            return listing() + "\nСкажите «отмени таймер номер один» или «отмени все таймеры»."
        _remove(chosen)
    return "Отменил: " + "; ".join("таймер" if t["text"] == PLAIN else t["text"] for t in chosen) + "."


def from_model(minutes: float, at: str, text: str) -> str:
    """Инструмент set_timer: через minutes минут или в момент at."""
    due = datetime.fromisoformat(at).timestamp() if at.strip() else time.time() + float(minutes) * 60
    if due <= time.time():
        return "Это время уже прошло, напоминание не поставлено. Нужно время в будущем."
    return "Поставлено: " + describe(add(due, text))


# ---------- срабатывание ----------

def message(item: dict, now: float) -> str:
    """Что сказать. Опоздание больше полутора минут — ноутбук спал или был выключен, об этом честно предупредим."""
    text = item["text"]
    if now - item["due"] > 90:
        return f"пропущено {moment(item['due'])}: {'таймер' if text == PLAIN else text}"
    if text in (PLAIN, ALARM):
        return text
    return f"{text}: время вышло" if _is_timer(item) else f"напоминаю: {text}"


def _ring(item: dict) -> None:
    try:
        text = message(item, time.time())
        log.info("Таймер: %s", text)
        if _telegram:
            _telegram("⏰ " + text[0].upper() + text[1:], False)
        if _speak:
            _speak(f"{config.USER_TITLE.capitalize()}, {text}.")
            if text == ALARM:  # с первого раза можно и не проснуться
                _repeat(f"{config.USER_TITLE.capitalize()}, {ALARM}. Сейчас {datetime.now():%H:%M}.")
        _remove([item])
        with _lock:
            _ringing.remove(item)
    except Exception:  # noqa: BLE001
        log.exception("Таймер не договорил")


def _repeat(text: str, times: int = 4, pause: float = 20) -> None:
    """Повторять, пока никто не тронул клавиатуру или мышь."""
    import presence

    for _ in range(times):
        time.sleep(pause)
        if presence.idle_seconds() < pause:
            return
        _speak(text)


def _check() -> float | None:
    """Запустить всё, чему пора. Сколько секунд потом ждать; None — пока ничего не добавят."""
    items = load()
    for item in items:
        if item["due"] > time.time():
            return min(20.0, item["due"] - time.time() + 0.01)
        with _lock:
            _ringing.append(item)
        threading.Thread(target=_ring, args=(item,), name="timer", daemon=True).start()
    return None


def _loop() -> None:
    while True:
        _changed.clear()
        try:
            pause = _check()
        except Exception:  # noqa: BLE001
            log.exception("Сбой таймеров")
            pause = 20
        _changed.wait(pause)


def start(speak, telegram) -> None:
    global _speak, _telegram, _thread
    _speak, _telegram = speak, telegram
    if _thread is None:
        _thread = threading.Thread(target=_loop, name="timers", daemon=True)
        _thread.start()
