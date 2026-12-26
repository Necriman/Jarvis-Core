"""Значок Джарвиса в трее (возле часов): по цвету видно, что он сейчас делает."""
import logging
import os
import subprocess
import sys
import threading

import config

log = logging.getLogger("jarvis.tray")

STATES = {
    "idle": ((70, 110, 160), "Джарвис: жду слово «Джарвис»"),
    "listening": ((40, 200, 90), "Джарвис: слушаю"),
    "thinking": ((240, 160, 30), "Джарвис: выполняю"),
    "speaking": ((90, 140, 255), "Джарвис: говорю"),
    "error": ((220, 50, 50), "Джарвис: ошибка — смотрите jarvis.log"),
}

_icon = None
_images = {}
current = "idle"
_orb = None
_show_orb = True


def attach_orb(mic, tts):
    global _orb
    try:
        from tray_orb import Orb
        _orb = Orb(mic, tts, lambda: current, _show_orb)
        threading.Thread(target=_orb.run, name="tray-orb", daemon=True).start()
    except Exception:
        log.exception("Не удалось запустить мини-сферу")


def notice(text):
    if _orb:
        _orb.warn(text)


def orb_status():
    return {"enabled": _show_orb, "ready": bool(_orb and _orb.ready)}


def _toggle_orb(icon, item):
    global _show_orb
    from speech import _save_settings
    _show_orb = not _show_orb
    if _orb:
        _orb.enabled = _show_orb
        _orb.changed.set()
    _save_settings({"tray_orb":_show_orb})


def _make_image(color):
    from PIL import Image, ImageDraw, ImageFont

    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, size - 2, size - 2), fill=color + (255,), outline=(255, 255, 255, 255), width=3)
    try:
        font = ImageFont.truetype("segoeuib.ttf", 40)
    except OSError:
        font = ImageFont.load_default()
    d.text((size / 2, size / 2 + 1), "J", fill=(255, 255, 255, 255), font=font, anchor="mm")
    return img


def set_state(state: str) -> None:
    global current
    current = state
    if _orb:
        _orb.changed.set()
    if _icon is None:
        return
    try:
        _icon.icon = _images[state]
        _icon.title = STATES[state][1]
    except Exception as e:  # noqa: BLE001
        log.debug("Не удалось обновить значок: %s", e)


def open_app(icon=None, item=None):  # noqa: ARG001
    from pathlib import Path

    pyw = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(pyw), str(config.BASE_DIR / "app.pyw")], cwd=str(config.BASE_DIR),
                     creationflags=subprocess.CREATE_NO_WINDOW)


def save_icon_file() -> None:
    """jarvis.ico — значок для окна приложения и ярлыка на рабочем столе."""
    path = config.BASE_DIR / "jarvis.ico"
    if not path.exists():
        _make_image(STATES["idle"][0]).save(path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])


def _open_log(icon, item):  # noqa: ARG001
    os.startfile(str(config.LOG_FILE))


def _stop_pilot(icon, item):
    from desktop_session import _call

    try:
        _call("/pilot/stop", {}, timeout=2)
    except OSError:
        log.warning("Служба недоступна для остановки Пилота")


def _restart(icon, item):  # noqa: ARG001
    main_py = str(config.BASE_DIR / "main.py")
    subprocess.Popen(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
         f"Start-Sleep 2; Start-Process -FilePath '{sys.executable}' -ArgumentList '\"{main_py}\"' "
         f"-WorkingDirectory '{config.BASE_DIR}'"],
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    _quit(icon, item)


def _quit(icon, item):  # noqa: ARG001
    import offline

    offline.stop()  # os._exit пропускает atexit
    icon.stop()
    os._exit(0)


def start() -> None:
    global _icon, _show_orb
    try:
        import pystray
        from speech import _load_settings
        _show_orb = _load_settings().get("tray_orb", True) is not False

        for name, (color, _) in STATES.items():
            _images[name] = _make_image(color)
        save_icon_file()
        menu = pystray.Menu(
            pystray.MenuItem("Открыть Джарвиса", open_app, default=True),  # двойной/обычный щелчок по значку
            pystray.MenuItem(lambda item: STATES[current][1], None, enabled=False),
            pystray.MenuItem("Мини-сфера при разговоре", _toggle_orb, checked=lambda item: _show_orb),
            pystray.MenuItem("Остановить Пилот", _stop_pilot),
            pystray.MenuItem("Открыть лог", _open_log),
            pystray.MenuItem("Перезапустить", _restart),
            pystray.MenuItem("Выключить Джарвиса", _quit),
        )
        class Icon(pystray.Icon):
            def _on_notify(self, wparam, lparam):
                if lparam == 0x0205:  # правая кнопка: pystray сам меню не обновляет, и в нём висело бы старое состояние
                    self.update_menu()
                return super()._on_notify(wparam, lparam)

        _icon = Icon("jarvis", _images[current], STATES[current][1], menu)
        _icon.run_detached()
        log.info("Значок в трее запущен")
    except Exception as e:  # noqa: BLE001
        log.warning("Значок в трее не запустился: %s", e)
        _icon = None
