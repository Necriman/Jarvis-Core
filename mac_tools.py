"""macOS actions for the shared command parser. No shell, eval or network listener."""
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode, urlsplit

KNOWN_FOLDERS = {
    "рабочий стол": "Desktop", "загрузки": "Downloads", "документы": "Documents",
    "изображения": "Pictures", "картинки": "Pictures", "музыка": "Music", "видео": "Movies",
    **{s.lower(): s for s in ("Desktop", "Downloads", "Documents", "Pictures", "Music", "Movies")},
}
ALIASES = {
    "калькулятор": "Calculator", "калькуляторе": "Calculator", "calc": "Calculator",
    "календарь": "Calendar", "часы": "Clock", "заметки": "Notes", "блокнот": "TextEdit",
    "текстовый редактор": "TextEdit", "проводник": "Finder", "файндер": "Finder",
    "фото": "Photos", "карты": "Maps", "музыка": "Music", "музыку": "Music",
    "почта": "Mail", "почту": "Mail", "сообщения": "Messages", "напоминания": "Reminders",
    "браузер": "Safari", "сафари": "Safari", "сапари": "Safari", "browser": "Safari",
    "системные настройки": "System Settings", "настройки": "System Settings",
    "settings": "System Settings", "мониторинг системы": "Activity Monitor",
    "chrome": "Google Chrome", "хром": "Google Chrome", "гугл хром": "Google Chrome",
    "телеграм": "Telegram", "телеграмм": "Telegram", "спотифай": "Spotify",
    "дискорд": "Discord", "ватсап": "WhatsApp", "вотсап": "WhatsApp",
    "ворд": "Microsoft Word", "word": "Microsoft Word", "эксель": "Microsoft Excel",
    "vs code": "Visual Studio Code", "вс код": "Visual Studio Code", "text edit": "TextEdit",
}
APP_DIRS = (Path("/System/Applications"), Path("/System/Applications/Utilities"),
            Path("/Applications"), Path("/Applications/Utilities"), Path.home() / "Applications")
UNSUPPORTED = "Не удалось выполнить эту команду. Она недоступна в версии для Mac."


def host(action, value=""):
    """Installed by the app's stdio bridge. Never route typed commands directly to the host."""
    raise RuntimeError("Start Jarvis.app to use Mac desktop actions")


def warm_start_apps():
    # Finder's app folders are small. Resolve on demand to see newly installed apps.
    pass


def find_app(name):
    key = ALIASES.get(name.casefold(), name).casefold()
    if key == "finder":
        return Path("/System/Library/CoreServices/Finder.app")
    for folder in APP_DIRS:
        for path in folder.glob("*.app"):
            if path.stem.casefold() == key and path.is_dir():
                return path
    return None


def _find_windows(name):
    app = find_app(name)
    return [app] if app and host("running", str(app)) == "yes" else []


def _list_windows():
    return host("apps")


def battery(english=False):
    raw = subprocess.run(["/usr/bin/pmset", "-g", "batt"], capture_output=True, text=True, timeout=4).stdout
    if not (match := re.search(r"(\d{1,3})%", raw)):
        return "No battery detected." if english else "Батареи не вижу."
    ac = "AC Power" in raw
    if english:
        return f"Battery at {match[1]}%. " + ("Plugged in." if ac else "On battery power.")
    return f"Заряд {match[1]}%, питание от " + ("сети." if ac else "батареи.")


def read_screen():
    return host("read")


def capture_screen(question):
    data = host("image")
    if data.startswith("Не удалось"):
        raise PermissionError(data)
    return data, ""


def save_screenshot():
    return host("screenshot")


def show_jarvis():
    return host("show")


def volume_text():
    level = host("volume")
    return f"Громкость {level}%." if level.isdigit() else level


def change_volume(by):
    return host("changeVolume", str(int(by)))


def mute(enabled):
    return host("mute", "yes" if enabled else "no")


def laptop_brightness(percent, relative=False):
    """Клавиши яркости. Точный уровень встроенного экрана система программам не открывает."""
    if not relative:
        return "На Mac яркость меняется ступенями: скажите «ярче» или «темнее»."
    return host("key", ("brightness_up " if percent > 0 else "brightness_down ") + str(max(1, round(abs(percent) / 6))))


SHORTCUTS = {f"ctrl+{n}": f"cmd {n}" for n in range(1, 10)} | {
    "ctrl+t": "cmd t", "ctrl+w": "cmd w", "ctrl+shift+t": "cmd+shift t", "ctrl+tab": "ctrl tab", "ctrl+shift+tab": "ctrl+shift tab",
    "alt+left": "cmd [", "alt+right": "cmd ]", "f5": "cmd r", "pagedown": "none pagedown", "pageup": "none pageup",
    "ctrl+home": "cmd up", "ctrl+end": "cmd down", "ctrl+=": "cmd =", "ctrl+-": "cmd -", "ctrl+0": "cmd 0"}


def navigate(combo):
    """Вкладки и страницы браузера: сочетания Windows → сочетания Mac."""
    keys = SHORTCUTS.get(combo.replace(" ", "").lower())
    return host("shortcut", keys) if keys else UNSUPPORTED


def youtube_newest(channel):
    return UNSUPPORTED


def open_url(url):
    full = url if "://" in url else "https://" + url
    target = urlsplit(full)
    if target.scheme not in ("http", "https") or not target.hostname or target.username or target.password:
        return "Не удалось открыть адрес."
    return host("url", full)


def execute(name, args, last_user_text=""):
    if name == "open_url":
        return open_url(args["url"])
    if name == "open_path":
        return host("open", str(Path.home() / KNOWN_FOLDERS[args["path"]]))
    if name in ("open_app", "focus_window", "close_app", "new_note", "window_action"):
        app = find_app("TextEdit" if name == "new_note" else args.get("name", ""))
        if not app:
            return UNSUPPORTED
        if name == "window_action" and args.get("action") != "minimize":
            return UNSUPPORTED
        action = {"window_action": "hide", "close_app": "quit"}.get(name, "open")
        return host(action, str(app))
    if name == "youtube_play":
        url = "youtube.com/results?" + urlencode({"search_query": args["query"]})
        result = open_url(url)
        return result if result.startswith("Не удалось") else "Открыл результаты поиска на YouTube."
    if name == "set_volume":
        return host("setVolume", str(int(args["percent"])))
    if name == "media_key":
        key = args["key"]
        if key in ("volume_up", "volume_down"):
            return change_volume(10 if key == "volume_up" else -10)
        if key in ("play_pause", "next", "previous"):
            return host("key", key + " 1")
    if name == "system_action" and args.get("action") in ("minimize_all", "lock"):
        return host(args["action"])
    return UNSUPPORTED
