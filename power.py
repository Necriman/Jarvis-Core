"""Питание ноутбука: заряд, предупреждение о разряде, выключение с запасом времени на отмену."""
import ctypes
import logging
import subprocess
import sys
import threading
import time

import common
import config
import timers

log = logging.getLogger("jarvis.power")
WARN_AT = (7, 15)  # проценты, на которых предупреждаем; по одному разу до следующей зарядки
_speak = None
_stop: threading.Event | None = None  # взвести — отменить начатое выключение


# ---------- заряд ----------

def _read():
    data = (ctypes.c_ubyte * 12)()  # SYSTEM_POWER_STATUS
    return data if ctypes.windll.kernel32.GetSystemPowerStatus(data) else None


def status() -> tuple[bool, int]:
    """Питание от сети и заряд батареи в процентах (-1 — батареи нет или заряд неизвестен)."""
    data = _read()
    if data is None:
        return False, -1
    return data[0] == 1, data[2] if data[2] <= 100 else -1


def battery_text() -> str:
    if sys.platform == "darwin":
        import mac_tools
        return mac_tools.battery()
    data = _read()
    mains, charge = status()
    if data is None or charge < 0:
        return "Батареи не вижу."
    if mains:
        return f"Заряд {charge}%, питание от сети."
    left = int.from_bytes(bytes(data[4:8]), "little")  # секунды; пока Windows не посчитала — 0xFFFFFFFF
    return f"Заряд {charge}%, питание от батареи." + (f" Хватит примерно на {common.span(left // 60 * 60)}." if 60 <= left < 86400 else "")


class Watch:
    """Предупредить на 15% и ещё раз на 7%. Подключили зарядку — счёт начинается заново."""

    def __init__(self, levels=WARN_AT):
        self.levels = sorted(levels)
        self.said = None

    def check(self, mains: bool, charge: int) -> str | None:
        if mains or charge < 0:
            self.said = None
            return None
        level = next((x for x in self.levels if charge <= x), None)
        if level is None or self.said is not None and level >= self.said:
            return None
        self.said = level
        soon = ", ноутбук скоро выключится" if level == self.levels[0] else ""
        return f"Заряд {charge}%{soon}. Подключите зарядку."


def start(speak, telegram) -> None:
    global _speak
    _speak = speak

    def loop():
        import presence

        watch = Watch()
        while True:
            try:
                if text := watch.check(*status()):
                    log.info("Предупреждаю: %s", text)
                    if telegram:
                        telegram("🔋 " + text, False)
                    if presence.idle_seconds() < 900:  # вслух — только если за ноутбуком кто-то есть
                        speak(text)
            except Exception:  # noqa: BLE001
                log.exception("Не проверил заряд")
            time.sleep(60)

    threading.Thread(target=loop, name="battery", daemon=True).start()


# ---------- выключение ----------

def shut_down(restart: bool = False, delay: float = 20) -> str:
    """Своя отсрочка, а не «shutdown /t 20»: с ней Windows закрыла бы программы силой, вместе с несохранённым."""
    global _stop
    if sys.platform != "win32":
        return "Выключение доступно только в Windows."
    forget()
    _stop = threading.Event()
    threading.Thread(target=_countdown, args=(_stop, restart, time.time() + delay), name="shutdown", daemon=True).start()
    log.info("%s через %.0f с", "Перезагрузка" if restart else "Выключение", delay)
    moment = f"через {common.span(delay)}" if delay < 3600 else timers.moment(time.time() + delay)
    return (f"{'Перезагружу' if restart else 'Выключу'} ноутбук {moment}. "
            f"Чтобы остановить, скажите «отмени {'перезагрузку' if restart else 'выключение'}».")


def _countdown(stop: threading.Event, restart: bool, at: float) -> None:
    warned = at - time.time() < 120
    while (left := at - time.time()) > 0:
        if left <= 60 and not warned:
            warned = True
            if _speak:
                _speak(f"{config.USER_TITLE.capitalize()}, через минуту {'перезагружу' if restart else 'выключу'} ноутбук.")
        if stop.wait(min(5, max(0.1, at - time.time()))):
            return
    if left < -300:
        log.info("Ноутбук спал, когда пора было выключаться: выключение отменено")
        return
    subprocess.run(["shutdown", "/r" if restart else "/s", "/t", "0"], creationflags=subprocess.CREATE_NO_WINDOW)


def forget() -> bool:
    """Отменить своё отложенное выключение. True — было что отменять."""
    global _stop
    stop, _stop = _stop, None
    if stop is None:
        return False
    stop.set()
    log.info("Выключение отменено")
    return True


def cancel() -> str:
    """Отменить и своё выключение, и начатое командой Windows."""
    if forget() or subprocess.run(["shutdown", "/a"], capture_output=True,
                                  creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0:
        return "Отменил, ноутбук остаётся включённым."
    return "Выключение не запланировано."
