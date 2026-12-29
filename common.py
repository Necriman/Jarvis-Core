"""Общее для всех модулей: файлы JSON, PowerShell, адрес ноутбука в домашней сети, русские даты и числа."""
import json
import logging
import os
import socket
import subprocess
import threading
import time

import config

log = logging.getLogger("jarvis.common")
_files = threading.RLock()  # файлы маленькие, одного замка хватает: читатель не мешает заменить файл
SOUND = threading.Lock()  # держит тот, кто сейчас проигрывает звук через PortAudio

WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
          "октября", "ноября", "декабря"]


# ---------- файлы ----------

def _patiently(action):
    """Пока файл открыт в другом процессе, Windows не даёт его заменить: подождать и повторить."""
    for pause in (0.05, 0.1, 0.2, 0.4):
        try:
            return action()
        except PermissionError:
            time.sleep(pause)
    return action()


def load_json(path, default):
    """Данные из файла, а если его нет — default. Испорченный файл откладываем как *.broken:
    иначе следующая запись стёрла бы то, что ещё можно спасти."""
    with _files:
        try:
            data = json.loads(_patiently(lambda: path.read_text(encoding="utf-8")))
            if isinstance(data, type(default)):
                return data
            raise ValueError("не тот вид данных")
        except FileNotFoundError:
            return default
        except ValueError:
            broken = path.with_name(path.name + ".broken")
            _patiently(lambda: os.replace(path, broken))
            log.warning("Файл %s испорчен, отложил его как %s", path.name, broken.name)
            return default


def save_json(path, data, indent=None) -> None:
    """Записать целиком или никак: если питание пропадёт посередине, останется прежний файл."""
    with _files:
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=indent)
            f.flush()
            os.fsync(f.fileno())
        _patiently(lambda: os.replace(tmp, path))


# ---------- Windows ----------

def powershell(command: str, timeout: float = 20) -> str:
    """Вывод команды PowerShell без окна. Не уложилась в срок — subprocess.TimeoutExpired."""
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return r.stdout.strip()


def local_ip() -> str:
    """Адрес ноутбука в домашней сети, каким его видят телевизор и роутер. Пусто — сети нет. Пакет не отправляется."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect((config.SAMSUNG_TV_IP or "192.168.1.1", 9))
            ip = s.getsockname()[0]
        except OSError:
            return ""
    return ip if ip.startswith(("192.168.", "10.", "172.")) else ""


def fix_keyboard() -> None:
    """pyautogui узнаёт коды клавиш один раз, по раскладке на момент запуска. При русской раскладке латинских букв
    в ней нет, и Ctrl+V, Ctrl+C, Ctrl+W молча не нажимались. Код клавиши от раскладки не зависит — задаём сами."""
    from pyautogui import _pyautogui_win as win

    for char in "abcdefghijklmnopqrstuvwxyz0123456789":
        win.keyboardMapping[char] = ord(char.upper())
    win.keyboardMapping.update({"-": 0xBD, "=": 0xBB, "+": 0x1BB, ",": 0xBC, ".": 0xBE, "/": 0xBF, "`": 0xC0, ";": 0xBA,
                                "[": 0xDB, "]": 0xDD, "\\": 0xDC, "'": 0xDE})


# ---------- русские слова ----------

def plural(n: int, one: str, few: str, many: str) -> str:
    """5 → «5 минут», 21 → «21 минута»."""
    d, h = abs(n) % 10, abs(n) % 100
    return f"{n} {one if d == 1 and h != 11 else few if 2 <= d <= 4 and not 12 <= h <= 14 else many}"


def span(seconds: float) -> str:
    """4860 → «1 час 21 минуту»: сколько ждать или осталось."""
    seconds = max(0, round(seconds))
    days, rest = divmod(seconds, 86400)
    parts = [(days, "день", "дня", "дней"), (rest // 3600, "час", "часа", "часов"),
             (rest % 3600 // 60, "минуту", "минуты", "минут")]
    if seconds < 600:  # секунды важны только в конце
        parts.append((rest % 60, "секунду", "секунды", "секунд"))
    return " ".join(plural(n, *words) for n, *words in parts if n) or "меньше минуты"


def day_name(day) -> str:
    """«четверг, 24 декабря»."""
    return f"{WEEKDAYS[day.weekday()]}, {day.day} {MONTHS[day.month - 1]}"


def tls():
    """Проверка сертификатов. Собранная программа на Mac может не знать, где их список, тогда берём системный."""
    import ssl
    import sys

    context = ssl.create_default_context()
    if sys.platform == "darwin" and not context.cert_store_stats()["x509_ca"]:
        context.load_verify_locations("/etc/ssl/cert.pem")
    return context
