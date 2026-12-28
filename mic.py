"""Выключатель микрофона. Выключен — вход Windows закрыт по-настоящему: звук не читается и имя не ищется."""
import logging
import threading

import common

log = logging.getLogger("jarvis.mic")
listener = None
on_change = None  # функция: перерисовать значок
_off = False
_timer = None


def is_off() -> bool:
    return _off


def restore(saved) -> None:
    """После перезапуска выключенный микрофон остаётся выключенным."""
    global _off
    _off = bool(saved)


def attach(new_listener) -> None:
    global listener
    listener = new_listener
    listener.off = is_off


def switch(on: bool, seconds: float = 0) -> str:
    """seconds — включить обратно самому через это время."""
    global _off, _timer
    from speech import _save_settings

    if _timer is not None:
        _timer.cancel()
        _timer = None
    _off = not on
    _save_settings({"mic_off": _off})
    log.info("Микрофон %s", "включён" if on else "выключен")
    if on_change:
        on_change()
    if on:
        return "Микрофон включён"
    if seconds:
        _timer = threading.Timer(seconds, switch, args=(True,))
        _timer.daemon = True
        _timer.start()
        return f"Микрофон выключен на {common.span(seconds)}"
    return "Микрофон выключен. Включить можно в моём окне или на значке у часов"
