"""Действия, которые Джарвис умеет выполнять на компьютере."""
import base64
import ctypes
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from ctypes import wintypes
from difflib import SequenceMatcher
from pathlib import Path

import common
import config
import halt
import timers

log = logging.getLogger("jarvis.tools")

NOTIFY_VOICE = None

_screen = {"scale": 1.0, "left": 0, "top": 0}

DEFAULTS = {
    "youtube_play": {"newest": False},
    "media_key": {"times": 1},
    "click": {"button": "left", "double": False},
    "type_text": {"press_enter": False},
    "set_timer": {"minutes": 0, "at": "", "text": ""},
    "cancel_timer": {"which": ""},
    "wait": {"seconds": 2},
    "new_note": {"title": ""},
    "clipboard": {"action": "read", "text": ""},
    "window_action": {"name": "", "action": "maximize"},
    "tv_control": {"value": ""},
}


def _tv_control(action: str, value: str) -> str:
    import samsung_tv as tv

    try:
        if action in ("on", "off"):
            return tv.power(action == "on")
        if action == "status":
            return tv.status()
        if action == "volume":
            return tv.set_volume(int(re.sub(r"\D", "", value) or 0))
        if action == "keys":
            return tv.press([k.strip() for k in value.split(",") if k.strip()])
        if action == "open_app":
            return tv.open_app(value or "youtube")
    except PermissionError:
        return "Телевизор не разрешил подключение: нужно нажать «Разрешить» на экране телевизора"
    except Exception as e:  # noqa: BLE001
        log.warning("Телевизор: %s", e)
        return f"Не получилось управлять телевизором: {e}"
    return "Неизвестное действие с телевизором"


def _open_url(url: str) -> str:
    if not re.match(r"^[a-z]+://", url):
        url = "https://" + url
    webbrowser.open(url)
    return f"Открыл {url}"


def _start_menu_shortcuts() -> list[Path]:
    roots = [
        Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        Path.home() / "Desktop",
    ]
    found = []
    for r in roots:
        if r.exists():
            found += [p for p in r.rglob("*") if p.suffix.lower() in (".lnk", ".url", ".appref-ms")]
    return found


ALIASES = {"блокнот": "notepad", "калькулятор": "calc", "проводник": "explorer", "диспетчер задач": "taskmgr",
           "панель управления": "control", "параметры": "ms-settings:", "настройки": "ms-settings:"}
REGISTERED_EXES = {"chrome": "chrome.exe", "edge": "msedge.exe", "firefox": "firefox.exe",
                   "word": "winword.exe", "excel": "excel.exe", "powerpoint": "powerpnt.exe"}


_apps_cache = {"time": 0.0, "apps": []}
_apps_lock = threading.Lock()
_apps_worker: threading.Thread | None = None
_SKIP_APPS = ("деинсталл", "uninstall", "удалить", "удаление")


def _refresh_start_apps() -> None:
    with _apps_lock:
        if _apps_cache["time"] and time.monotonic() - _apps_cache["time"] < 600:
            return
        try:
            listing = common.powershell("Get-StartApps | ForEach-Object { $_.Name + \"`t\" + $_.AppID }")
            entries = [line.split("\t", 1) for line in listing.splitlines() if "\t" in line]
            apps = [(n.strip(), a.strip()) for n, a in entries if not n.lower().startswith(_SKIP_APPS)]
            if apps:
                _apps_cache["apps"] = apps
        except Exception as e:  # noqa: BLE001
            log.warning("Get-StartApps не сработал: %s", e)
        _apps_cache["time"] = time.monotonic()


def warm_start_apps() -> None:
    global _apps_worker
    if _apps_worker is None or not _apps_worker.is_alive():
        _apps_worker = threading.Thread(target=_refresh_start_apps, daemon=True, name="start-apps")
        _apps_worker.start()


def _start_apps() -> list[tuple[str, str]]:
    """Программы из меню «Пуск», включая приложения Microsoft Store."""
    if not _apps_cache["time"]:
        _refresh_start_apps()
    elif time.monotonic() - _apps_cache["time"] >= 600:
        warm_start_apps()
    return _apps_cache["apps"]


def _match_score(key: str, name: str) -> float:
    name = name.lower()
    if key == name:
        return 2.0
    s = SequenceMatcher(None, key, name).ratio()
    if name.startswith(key) or key in name.split():
        s += 0.5
    return s


# Русское произношение -> как приложение называется в Windows
NAME_ALIASES = {
    "телег": "telegram", "хром": "chrome", "гугл хром": "chrome",
    "дискорд": "discord", "стим": "steam", "спотифай": "spotify", "ворд": "word", "эксель": "excel",
    "повер поинт": "powerpoint", "пауэр поинт": "powerpoint", "вс код": "visual studio code", "вскод": "visual studio code",
    "визуал студио": "visual studio", "зум": "zoom", "обс": "obs", "ватсап": "whatsapp", "вотсап": "whatsapp",
    "роблокс": "roblox", "эдж": "edge", "фаерфокс": "firefox", "опер": "opera", "яндекс браузер": "yandex",
}


def _app_key(name: str) -> str:
    key = name.lower().strip()
    for prefix, real in NAME_ALIASES.items():
        if key.startswith(prefix):
            return real
    return key


def _registered_app(key: str) -> str | None:
    if not (exe := REGISTERED_EXES.get(key)):
        return None
    import winreg

    sub_key = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            path = os.path.expandvars(winreg.QueryValue(root, sub_key).strip('"'))
        except OSError:
            continue
        if os.path.isfile(path):
            return path
    return None


_LETTERS = {**dict(zip("абвгдеёзийклмнопрстуфхыэ", "abvgdeeziiklmnoprstufhie")),
            "ж": "zh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ю": "iu", "я": "ia", "ь": "", "ъ": ""}
_SOUNDS = (("ck|q", "k"), ("ph", "f"), ("c(?=[eiy])", "s"), ("c(?!h)", "k"), ("w", "v"), ("x", "ks"), ("y", "i"),
           ("oo", "u"), ("ee|ea", "i"), (r"(.)\1", r"\1"), (r"(?<=\w\w)e\b", ""))


def _sound(text: str) -> str:
    """Как название звучит: «курсор» и Cursor — kursor, «кими код» и Kimi Code — kimi kod."""
    text = "".join(_LETTERS.get(ch, ch) for ch in text.lower())
    for letters, sound in _SOUNDS:
        text = re.sub(letters, sound, text)
    return text


def _alike(key: str, name: str) -> float:
    """Похоже ли название на сказанное: по буквам, а русское произношение английских слов — по звучанию."""
    score = _match_score(key, name)
    if score < 0.75 and len(key) > 3 and re.search("[а-я]", key):
        key, name = _sound(key), _sound(name)
        by_sound = max([_match_score(key, name), *(SequenceMatcher(None, key, word).ratio() for word in name.split())])
        if by_sound >= 0.85:  # ниже начинаются совпадения вроде «браузер» — Razer
            return by_sound
    return score


def _ranked_apps(key: str) -> list[tuple[float, str, str]]:
    """Программы меню «Пуск», самые похожие первыми."""
    return sorted(((_alike(key, name), name, app_id) for name, app_id in _start_apps()),
                  key=lambda app: (-app[0], len(app[1])))  # из одинаково похожих — с коротким названием


def find_app(name: str):
    """(название, чем запускать) уверенного совпадения или None."""
    key = _app_key(name)
    if path := ALIASES.get(key) or _registered_app(key):
        return name, path
    ranked = _ranked_apps(key)
    return ranked[0][1:] if ranked and ranked[0][0] >= 0.75 else None


def _open_app(name: str) -> str:
    key = _app_key(name)
    if path := ALIASES.get(key) or _registered_app(key):
        os.startfile(path)
        return f"Запустил {name}"

    ranked = _ranked_apps(key)
    if ranked and ranked[0][0] >= 0.6:
        _, app_name, app_id = ranked[0]
        if os.path.exists(app_id):  # обычная программа (путь к exe)
            os.startfile(app_id)
        else:  # приложение из меню «Пуск» / Microsoft Store
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"])
        return f"Запустил {app_name}"

    for p in _start_menu_shortcuts():  # запасной путь — ярлыки
        if _match_score(key, p.stem) >= 0.8:
            os.startfile(str(p))
            return f"Запустил {p.stem}"
    exe = shutil.which(key)
    if exe:
        subprocess.Popen([exe])
        return f"Запустил {exe}"
    similar = ", ".join(n for _, n, _a in ranked[:8])
    return f"Не нашёл программу '{name}'. Похожие установленные: {similar}. Выбери подходящую и вызови open_app снова."


def _word_new_document() -> str:
    """Новый пустой документ Word сразу, без стартового экрана (ключ /w) — и окно на передний план,
    чтобы диктовка и type_text попали в него."""
    exe = _registered_app("word")
    if not exe:
        return "Word не найден на компьютере"
    before = {w["Handle"] for w in _find_windows("word")}
    subprocess.Popen([exe, "/w"])
    for _ in range(60):  # до 15 с: Word на холодную запускается долго
        halt.sleep(0.25)
        # окно-заставка «Открытие - Word» — ещё не документ, ждём настоящее окно
        new = [w for w in _find_windows("word") if w["Handle"] not in before
               and w["MainWindowTitle"].endswith(" - Word")
               and not w["MainWindowTitle"].startswith(("Открытие", "Opening"))]
        if new:
            _focus_window(new[0]["MainWindowTitle"] or "word")
            return f"Открыл новый документ Word: {new[0]['MainWindowTitle']}"
    return "Запускаю Word с новым документом, он ещё загружается"


def _youtube_play(query: str) -> str:
    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "extract_flat": True, "skip_download": True, "noplaylist": True}) as ydl:
        info = halt.wait(ydl.extract_info, f"ytsearch1:{query}", download=False)
    entries = info.get("entries") or []
    if not entries:
        return "На YouTube ничего не нашлось"
    vid = entries[0]
    url = f"https://www.youtube.com/watch?v={vid['id']}"
    webbrowser.open(url)
    return f"Включил: {vid.get('title', url)}"


def youtube_newest(channel: str) -> str:
    """Самое новое видео канала: найти канал, взять верхнее видео с его страницы."""
    import yt_dlp

    def first(url):
        return next(iter(halt.wait(ydl.extract_info, url, download=False).get("entries") or []), None)

    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True,
                           "playlist_items": "1"}) as ydl:
        try:  # sp=EgIQAg — в поиске YouTube показать только каналы
            found = first("https://www.youtube.com/results?sp=EgIQAg%3D%3D&search_query=" + urllib.parse.quote(channel))
            video = found and first(found["url"].rstrip("/") + "/videos")
        except yt_dlp.utils.DownloadError as e:
            log.info("Новое видео канала не нашлось: %s", e)
            video = None
    if not video:
        return _youtube_play(f"{channel} новое видео")
    webbrowser.open(f"https://www.youtube.com/watch?v={video['id']}")
    return f"Включил новое видео канала {found.get('title', channel)}: {video.get('title', '')}"


def _yandex_music(query: str):
    q = query.strip().lower()
    if q in ("моя волна", "волна", "мою волну", "музыка", "музыку", "что-нибудь", ""):
        webbrowser.open("https://music.yandex.ru/")
        hint = "Открыта главная Яндекс Музыки. Нажми большую кнопку «Моя волна» (play) через click."
    else:
        webbrowser.open("https://music.yandex.ru/search?text=" + urllib.parse.quote(query))
        hint = ("Открыт поиск Яндекс Музыки. Нажми через click круглую белую кнопку ▶ на обложке первого результата "
                "(слева, на картинке исполнителя/трека). НЕ нажимай значок трейлера (кружок с волнами) — "
                "он включает только отрывки.")
    halt.sleep(6)  # страница грузится несколько секунд
    return [{"type": "text", "text": hint + " Если страница ещё грузится — вызови wait(3) и screenshot. "
                                           "После клика сделай screenshot и проверь плеер ВНИЗУ страницы: "
                                           "там должен быть нужный трек и жёлтая кнопка паузы ⏸ (если там ▶ — "
                                           "музыка не играет, нажми её)."}] + _screenshot()


def _wait(seconds: float) -> str:
    halt.sleep(max(0.5, min(float(seconds), 15)))
    return "Подождал"


MEDIA = {"play_pause": "playpause", "next": "nexttrack", "previous": "prevtrack",
         "volume_up": "volumeup", "volume_down": "volumedown", "mute": "volumemute"}


def _media_key(key: str, times: int) -> str:
    import pyautogui

    pyautogui.press(MEDIA[key], presses=max(1, min(times, 50)), _pause=False)
    return "Готово"


def _display(monitors, number):
    if number is not None:
        if number < 1 or number >= len(monitors):
            raise ValueError("Такого монитора нет.")
        return monitors[number]
    if len(monitors) > 2:
        user = ctypes.windll.user32
        user.GetForegroundWindow.restype = wintypes.HWND
        rect = wintypes.RECT()
        if user.GetWindowRect(wintypes.HWND(user.GetForegroundWindow()), ctypes.byref(rect)):
            def visible_area(m):
                w = min(rect.right, m["left"] + m["width"]) - max(rect.left, m["left"])
                h = min(rect.bottom, m["top"] + m["height"]) - max(rect.top, m["top"])
                return max(w, 0) * max(h, 0)
            return max(monitors[1:], key=visible_area)
    return monitors[1]


def grab_screen_png(max_width: int = 1280, *, monitor=1, region=None, for_click=False) -> bytes:
    png, transform = screen_frame(max_width, monitor=monitor, region=region)
    if for_click:
        _screen.update(transform)
    return png


def screen_frame(max_width, *, monitor=None, region=None):
    """Изображение и привязка пикселей к рабочему столу в момент захвата."""
    import mss
    from PIL import Image

    with mss.mss() as sct:
        mon = _display(sct.monitors, monitor)
        shot = sct.grab(mon)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    left, top = mon["left"], mon["top"]
    if region:
        x1,y1,x2,y2 = region
        box = round(x1*img.width), round(y1*img.height), round(x2*img.width), round(y2*img.height)
        left += box[0]
        top += box[1]
        img = img.crop(box)
    scale = img.width / max_width if img.width > max_width else 1.0
    if scale != 1.0:
        img = img.resize((max_width, int(img.height / scale)))
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=1)
    return buf.getvalue(), dict(scale=scale, left=left, top=top)


def point_cursor(x, y):
    """Показать надпись без клика, в том числе на мониторе левее основного."""
    return bool(ctypes.windll.user32.SetCursorPos(x, y))


def _screenshot():
    """Кадр для модели. JPEG вчетверо легче PNG, а уходит он с каждым следующим шагом команды."""
    from PIL import Image

    buf = io.BytesIO()
    Image.open(io.BytesIO(grab_screen_png(for_click=True))).convert("RGB").save(buf, format="JPEG", quality=80)
    data = base64.standard_b64encode(buf.getvalue()).decode()
    return [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}]


def save_screenshot() -> str:
    """Снимок экрана в полном размере — в ту же папку, куда их кладёт Windows по Win+PrtSc."""
    folder = Path.home() / "Pictures" / "Screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"Джарвис {time.strftime('%Y-%m-%d %H-%M-%S')}.png"
    path.write_bytes(screen_frame(100_000)[0])
    return f"Снимок сохранён: {path}"


LOCKED = "Компьютер заблокирован. Разблокируйте его и повторите."


def screen_locked() -> bool:
    """На экране блокировки Windows не принимает ни нажатий, ни снимков экрана."""
    desktop = _user32.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP
    if not desktop:
        return True
    _user32.CloseDesktop(desktop)
    return False


def _click(x: int, y: int, button: str, double: bool) -> str:
    import pyautogui

    rx = int(_screen["left"] + x * _screen["scale"])
    ry = int(_screen["top"] + y * _screen["scale"])
    pyautogui.click(rx, ry, clicks=2 if double else 1, button=button)
    halt.sleep(0.5)
    return f"Кликнул ({x}, {y})"


def _type_text(text: str, press_enter: bool) -> str:
    import pyautogui
    import pyperclip

    if screen_locked():
        return LOCKED
    pyperclip.copy(text)
    pyautogui.hotkey("ctrl", "v")
    if press_enter:
        halt.sleep(0.2)
        pyautogui.press("enter")
    return "Напечатал"


def _press_keys(combos: list[str]) -> str:
    import pyautogui

    for combo in combos:
        keys = [k.strip().lower() for k in combo.split("+") if k.strip()]
        keys = ["win" if k in ("windows", "win") else k for k in keys]
        pyautogui.hotkey(*keys)
        halt.sleep(0.15)
    return "Нажал"


def _set_volume(percent: int) -> str:
    percent = max(0, min(100, int(percent)))
    try:
        import volume

        volume.put(percent)
    except Exception as e:  # noqa: BLE001
        log.warning("Регулятор громкости недоступен (%s), ставлю клавишами", type(e).__name__)
        import pyautogui

        pyautogui.press("volumedown", presses=50, _pause=False)  # в ноль (одно нажатие = 2%)
        pyautogui.press("volumeup", presses=round(percent / 2), _pause=False)
    return f"Громкость {percent}%"


def change_volume(delta: int) -> str:
    """Громче или тише на столько-то процентов."""
    try:
        import volume

        return f"Громкость {volume.shift(delta)}%"
    except Exception as e:  # noqa: BLE001
        log.warning("Регулятор громкости недоступен (%s), меняю клавишами", type(e).__name__)
        _media_key("volume_up" if delta > 0 else "volume_down", round(abs(delta) / 2))
        return "Громче" if delta > 0 else "Тише"


def mute(on: bool) -> str:
    """Выключить или включить звук. Клавиша только переключает: «включи звук» при включённом звуке его выключила бы."""
    try:
        import volume

        volume.mute(on)
    except Exception as e:  # noqa: BLE001
        log.warning("Регулятор громкости недоступен (%s), нажимаю клавишу", type(e).__name__)
        _media_key("mute", 1)
    return "Звук выключен" if on else "Звук включён"


def volume_text() -> str:
    try:
        import volume

        return f"Громкость {volume.get()}%" + (", но звук выключен" if volume.muted() else "")
    except Exception as e:  # noqa: BLE001
        log.warning("Регулятор громкости недоступен (%s)", type(e).__name__)
        return "Не удалось узнать громкость"


def laptop_brightness(value: int, *, relative=False) -> str:
    """Только встроенная панель, без подстановки текста пользователя в PowerShell."""
    target = str(int(value))
    if relative:
        target = f"([int]$panel.CurrentBrightness + ({int(value)}))"
    script = (
        "$ErrorActionPreference='Stop'; "
        "$panel=Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | "
        "Where-Object Active | Select-Object -First 1; "
        "if (!$panel) {exit 1}; "
        "$driver=Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | "
        "Where-Object {$_.InstanceName -eq $panel.InstanceName} | Select-Object -First 1; "
        f"$n=[Math]::Min(100,[Math]::Max(1,{target})); "
        "$r=Invoke-CimMethod -InputObject $driver -MethodName WmiSetBrightness "
        "-Arguments @{Timeout=[uint32]0; Brightness=[byte]$n}; "
        "if ($r.ReturnValue -eq 0) {Write-Output $n}"
    )
    try:
        result = common.powershell(script, timeout=4)
    except (subprocess.TimeoutExpired, OSError):
        result = ""
    return f"Яркость {result} процентов." if result.isdecimal() else "Не удалось изменить яркость встроенного экрана."


def navigate(combo):
    import pyautogui

    pyautogui.hotkey(*combo.split("+"), _pause=False)
    return "Готово."


# ---------- окна ----------

if sys.platform == "win32":
    _user32, _kernel32, _dwm = (ctypes.WinDLL(name) for name in ("user32", "kernel32", "dwmapi"))
    BROWSERS = {"chrome", "msedge", "firefox", "opera", "browser", "brave", "vivaldi"}  # browser — это Яндекс Браузер
    _EACH_WINDOW = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    for _function, _result, *_arguments in (
        (_user32.EnumWindows, wintypes.BOOL, _EACH_WINDOW, wintypes.LPARAM),
        (_user32.IsWindowVisible, wintypes.BOOL, wintypes.HWND),
        (_user32.IsZoomed, wintypes.BOOL, wintypes.HWND),
        (_user32.GetWindow, wintypes.HWND, wintypes.HWND, wintypes.UINT),
        (_user32.GetWindowLongW, ctypes.c_long, wintypes.HWND, ctypes.c_int),
        (_user32.GetForegroundWindow, wintypes.HWND),
        (_user32.GetClassNameW, ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int),
        (_user32.GetWindowTextW, ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int),
        (_user32.GetWindowThreadProcessId, wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD)),
        (_user32.PostMessageW, wintypes.BOOL, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM),
        (_user32.ShowWindow, wintypes.BOOL, wintypes.HWND, ctypes.c_int),
        (_user32.SetForegroundWindow, wintypes.BOOL, wintypes.HWND),
        (_user32.OpenInputDesktop, wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD),
        (_user32.CloseDesktop, wintypes.BOOL, wintypes.HANDLE),
        (_user32.FindWindowW, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR),
        (_kernel32.OpenProcess, wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD),
        (_kernel32.QueryFullProcessImageNameW, wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
         ctypes.POINTER(wintypes.DWORD)),
        (_kernel32.CloseHandle, wintypes.BOOL, wintypes.HANDLE),
        (_dwm.DwmGetWindowAttribute, ctypes.c_long, wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD),
    ):
        _function.restype, _function.argtypes = _result, _arguments


def _window(hwnd) -> dict:
    title, pid, process = ctypes.create_unicode_buffer(512), wintypes.DWORD(), ""
    _user32.GetWindowTextW(hwnd, title, len(title))
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if handle := _kernel32.OpenProcess(0x1000, False, pid.value):  # PROCESS_QUERY_LIMITED_INFORMATION
        path, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if _kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            process = Path(path.value).stem
        _kernel32.CloseHandle(handle)
    return {"Id": pid.value, "ProcessName": process, "Handle": hwnd,
            "MainWindowTitle": title.value.replace("\u200e", "")}  # Telegram ставит в начало невидимый знак


def _is_app_window(hwnd) -> bool:
    """Окно, которое человек считает открытой программой, как в Alt+Tab. Не в счёт рабочий стол (на просьбу закрыться он
    предлагает выключить компьютер), всплывающие панели и приложения из Магазина, которые Windows держит невидимыми."""
    if not _user32.IsWindowVisible(hwnd) or _user32.GetWindow(hwnd, 4):  # GW_OWNER
        return False
    if _user32.GetWindowLongW(hwnd, -20) & 0x40080 == 0x80:  # WS_EX_TOOLWINDOW без WS_EX_APPWINDOW
        return False
    kind, cloaked = ctypes.create_unicode_buffer(80), wintypes.DWORD()
    _user32.GetClassNameW(hwnd, kind, len(kind))
    _dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED
    return kind.value not in ("Progman", "WorkerW", "Shell_TrayWnd") and not (
        cloaked.value and kind.value in ("ApplicationFrameWindow", "Windows.UI.Core.CoreWindow"))


def _windows() -> list[dict]:
    """Открытые программы, верхние первыми. Если у программы несколько окон — только верхнее."""
    found = {}

    @_EACH_WINDOW
    def collect(hwnd, _):
        if _is_app_window(hwnd):
            w = _window(hwnd)
            if w["Id"] and w["MainWindowTitle"]:
                found.setdefault(w["Id"], w)
        return True

    _user32.EnumWindows(collect, 0)
    return list(found.values())


def active_window() -> dict | None:
    """Окно, с которым человек работает сейчас. None — впереди рабочий стол или панель задач."""
    hwnd = _user32.GetForegroundWindow()
    return _window(hwnd) if hwnd and _is_app_window(hwnd) else None


def active_window_title() -> str:
    return (active_window() or {}).get("MainWindowTitle", "")


def _likeness(name: str, text: str) -> float:
    """Похожа ли программа или заголовок окна на сказанное: «калькулятор» — CalculatorApp, «телеграм» — Telegram."""
    text, best, key = text.lower(), 0.0, _app_key(name)
    for key in {"настройки": ("параметры",)}.get(key, (key, ALIASES.get(key, key))):
        best = max([best, 1.5 if key in text else 0, _alike(key, text), *(_alike(key, word) for word in re.findall(r"\w+", text))])
    return best


def _find_windows(name: str) -> list[dict]:
    """Окна по названию, лучшие первыми. Пустое название — окно, которое сейчас впереди."""
    if not name.strip():
        w = active_window()
        return [w] if w else []
    windows = _windows()
    # Сначала по самой программе, потом по заголовку: «закрой телеграм» — не про браузер, где открыт сайт Telegram.
    for field in ("ProcessName", "MainWindowTitle"):
        found = [(score, w) for w in windows if (score := _likeness(name, w[field])) >= 0.75]
        if found:
            return [w for _, w in sorted(found, key=lambda t: -t[0])]
    return []


def _no_window(name: str) -> str:
    if not name.strip():
        return "Сейчас впереди нет открытого окна."
    return f"Не нашёл открытого окна '{name}'. Открытые окна:\n{_list_windows()}"


def _list_windows() -> str:
    return "\n".join(f"{w['ProcessName']}: {w['MainWindowTitle']}" for w in _windows()) or "Открытых окон нет"


def _close_app(name: str) -> str:
    if not (wins := _find_windows(name)):
        return _no_window(name)
    top = wins[0]
    if name.strip() and top["ProcessName"].lower() in BROWSERS and _likeness(name, top["ProcessName"]) < 0.75:
        # «закрой ютуб» — это вкладка, а не весь браузер
        if not _to_front(top["Handle"]):
            return "Не удалось переключиться на окно браузера"
        navigate("ctrl+w")
        return f"Закрыл вкладку {top['MainWindowTitle']}"
    closed = [w["MainWindowTitle"] for w in wins[:3] if _user32.PostMessageW(w["Handle"], 0x0010, 0, 0)]  # WM_CLOSE
    return "Закрываю: " + ", ".join(closed) if closed else "Не удалось закрыть окно"


def _to_front(hwnd) -> bool:
    import pyautogui

    _user32.ShowWindow(hwnd, 3 if _user32.IsZoomed(hwnd) else 9)  # развёрнутое оставить развёрнутым, иначе SW_RESTORE
    if _user32.GetForegroundWindow() == hwnd or _user32.SetForegroundWindow(hwnd):
        if _user32.GetForegroundWindow() == hwnd:
            return True
    else:
        pyautogui.press("alt")
        _user32.SetForegroundWindow(hwnd)
    for _ in range(10):
        if _user32.GetForegroundWindow() == hwnd:
            return True
        halt.sleep(0.05)
    return False


def _focus_window(name: str) -> str:
    if not (wins := _find_windows(name)):
        return _no_window(name)
    if not _to_front(wins[0]["Handle"]):
        return "Не удалось перевести фокус на это окно."
    return f"Переключился на {wins[0]['MainWindowTitle']}"


def _window_action(name: str, action: str) -> str:
    if action == "close":
        return _close_app(name)
    if not (wins := _find_windows(name)):
        return _no_window(name)
    done, how = {"maximize": ("Развернул", 3), "minimize": ("Свернул", 6), "restore": ("Восстановил", 9)}[action]
    _user32.ShowWindow(wins[0]["Handle"], how)
    return f"{done} {wins[0]['MainWindowTitle']}"


KNOWN_FOLDERS = {"рабочий стол": "Desktop", "загрузки": "Downloads", "документы": "Documents",
                 "изображения": "Pictures", "картинки": "Pictures", "музыка": "Music", "видео": "Videos"}


def _open_path(path: str) -> str:
    key = path.lower().strip()
    p = Path.home() / KNOWN_FOLDERS[key] if key in KNOWN_FOLDERS else Path(os.path.expandvars(path)).expanduser()
    if not p.exists():
        return f"Путь не найден: {p}"
    os.startfile(str(p))
    return f"Открыл {p}"


# ---------- память, буфер обмена, файлы ----------

MEMORY_FILE = config.BASE_DIR / "memory.json"


def load_memory() -> list[str]:
    return common.load_json(MEMORY_FILE, [])


def _remember(fact: str) -> str:
    fact = fact.strip()
    facts = [f for f in load_memory() if f.lower() != fact.lower()]
    common.save_json(MEMORY_FILE, [*facts, fact][-200:], indent=1)
    return f"Запомнил: {fact}"


def _forget(fact: str) -> str:
    key = fact.lower().strip()
    facts = load_memory()
    kept = [f for f in facts if key not in f.lower() and SequenceMatcher(None, key, f.lower()).ratio() < 0.7]
    common.save_json(MEMORY_FILE, kept, indent=1)
    return f"Забыл записей: {len(facts) - len(kept)}"


def _clipboard(action: str, text: str) -> str:
    import pyperclip

    if action == "write":
        pyperclip.copy(text)
        return "Положил в буфер обмена"
    content = pyperclip.paste()
    return content[:8000] if content else "Буфер обмена пуст (или там не текст)"


def _find_files(name: str) -> str:
    key = name.lower().strip()
    roots = [Path.home() / d for d in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music")]
    found, deadline = [], time.time() + 8
    for root in roots:
        if not root.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith((".", "node_modules", "__pycache__", "venv"))]
            for n in dirnames + filenames:
                if key in n.lower():
                    found.append(os.path.join(dirpath, n))
            if len(found) >= 30 or time.time() > deadline:
                break
        if len(found) >= 30 or time.time() > deadline:
            break
    return "\n".join(found[:30]) or f"Ничего не нашёл по «{name}»"


def _new_note(title: str = "") -> str:
    folder = Path.home() / "Documents" / "Заметки Джарвиса"
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "", title).strip()
    path = folder / f"{safe or 'Заметка'} {time.strftime('%d.%m.%Y %H-%M-%S')}.txt"
    path.write_text("", encoding="utf-8")
    subprocess.Popen(["notepad.exe", str(path)])
    halt.sleep(1.5)  # ждём, пока Блокнот откроет файл и встанет на передний план
    return f"Создал и открыл {path.name} (папка {folder})"


def _system_action(action: str) -> str:
    if action == "lock":
        _user32.LockWorkStation()
        return "Экран заблокирован"
    if action == "sleep":
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        return "Перевожу в спящий режим"
    if action in ("minimize_all", "show_desktop"):
        # Win+D — переключатель: второй раз подряд он возвращает окна обратно. «Свернуть всё» панели задач
        # (команда 419) только сворачивает, сколько ни повторяй.
        tray = _user32.FindWindowW("Shell_TrayWnd", None)
        if not tray or not _user32.PostMessageW(tray, 0x0111, 419, 0):  # WM_COMMAND, MIN_ALL
            import pyautogui

            pyautogui.hotkey("win", "m")  # тоже только сворачивает
        return "Свернул все окна"
    return "Неизвестное действие"


def _asked_system_action(action: str) -> str:
    """То же по просьбе модели: усыпить ноутбук сама она не может."""
    if action == "sleep":
        return "Для сна нужна отдельная команда «Спящий режим» и подтверждение владельца."
    return _system_action(action)


def _teach_word(heard: str, right: str) -> str:
    import speech

    speech.add_vocabulary(heard, right)
    return f"Теперь «{heard}» будет исправляться на «{right}»"


def _start_dictation() -> str:
    import dictation

    dictation.request()
    return ("Диктовка включится сразу после твоего ответа. Ответь одной короткой фразой без вопроса, "
            "например «Пишите, сэр».")


def _speak_aloud(text: str) -> str:
    if not NOTIFY_VOICE:
        return "Голос сейчас недоступен"
    NOTIFY_VOICE(text)
    return "Сказал"


HANDLERS = {
    "open_url": lambda a: _open_url(a["url"]),
    "word_new_document": lambda a: _word_new_document(),
    "open_app": lambda a: _open_app(a["name"]),
    "youtube_play": lambda a: youtube_newest(a["query"]) if a["newest"] else _youtube_play(a["query"]),
    "yandex_music_search": lambda a: _yandex_music(a["query"]),
    "media_key": lambda a: _media_key(a["key"], a["times"]),
    "screenshot": lambda a: _screenshot(),
    "click": lambda a: _click(a["x"], a["y"], a["button"], a["double"]),
    "type_text": lambda a: _type_text(a["text"], a["press_enter"]),
    "press_keys": lambda a: _press_keys(a["combos"]),
    "wait": lambda a: _wait(a["seconds"]),
    "remember": lambda a: _remember(a["fact"]),
    "forget": lambda a: _forget(a["fact"]),
    "teach_word": lambda a: _teach_word(a["heard"], a["right"]),
    "clipboard": lambda a: _clipboard(a["action"], a["text"]),
    "find_files": lambda a: _find_files(a["name"]),
    "window_action": lambda a: _window_action(a["name"], a["action"]),
    "new_note": lambda a: _new_note(a["title"]),
    "start_dictation": lambda a: _start_dictation(),
    "set_volume": lambda a: _set_volume(a["percent"]),
    "set_brightness": lambda a: laptop_brightness(a["percent"]),
    "close_app": lambda a: _close_app(a["name"]),
    "focus_window": lambda a: _focus_window(a["name"]),
    "list_windows": lambda a: _list_windows(),
    "open_path": lambda a: _open_path(a["path"]),
    "set_timer": lambda a: timers.from_model(a["minutes"], a["at"], a["text"]),
    "cancel_timer": lambda a: timers.cancel(a["which"]),
    "system_action": lambda a: _asked_system_action(a["action"]),
    "tv_control": lambda a: _tv_control(a["action"], str(a["value"])),
    "speak_aloud": lambda a: _speak_aloud(a["text"]),
}


def execute(name: str, args: dict, last_user_text: str):
    """Выполнить инструмент. Возвращает строку или список блоков (для картинки)."""
    if name not in HANDLERS:
        raise ValueError(f"Неизвестный инструмент {name}")
    return HANDLERS[name]({**DEFAULTS.get(name, {}), **(args or {}), "last_user_text": last_user_text})

# Keep the same public actions for the shared parser. Mac commands go through a
# closed set of native actions, never the Windows handler table above.
if sys.platform == "darwin":
    from mac_tools import (
        KNOWN_FOLDERS, _find_windows, _list_windows, capture_screen, change_volume,
        execute, find_app, laptop_brightness, mute, navigate, read_screen,
        save_screenshot, show_jarvis, volume_text, warm_start_apps, youtube_newest,
    )
