"""Общая лента разговора (голос, Telegram, приложение) — её показывает окно приложения."""
import threading
import time
from collections import deque

_lock = threading.Lock()
_items: deque = deque(maxlen=200)
_counter = 0


def add(who: str, text: str, channel: str) -> None:
    """who: 'user' или 'jarvis'; channel: 'voice', 'telegram', 'app'."""
    global _counter
    with _lock:
        _counter += 1
        _items.append({"id": _counter, "who": who, "text": text, "channel": channel,
                       "time": time.strftime("%H:%M")})


def since(last_id: int) -> list[dict]:
    with _lock:
        return [i for i in _items if i["id"] > last_id]
