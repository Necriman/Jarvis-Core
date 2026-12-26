"""Живая диктовка: Джарвис печатает в активное окно прямо по ходу речи, фраза за фразой.

Пока человек говорит следующую фразу, предыдущая уже распознаётся и печатается (два потока),
поэтому текст появляется вместе с речью, а не в конце.

Голосовые команды внутри диктовки:
  «новая строка», «с новой строки», «абзац»  — перенос строки
  «отправь», «отправить», «enter»             — нажать Enter (отправить сообщение)
  «удали», «сотри», «удали последнее»         — стереть последнюю напечатанную фразу
  «диктовка окончена», «конец диктовки», «стоп» — выйти из диктовки
  «Джарвис, …» В НАЧАЛЕ фразы                  — выйти и выполнить команду («Джарвис, включи музыку»)
Слово «Джарвис» в середине текста («проверяем Джарвиса») диктовку НЕ прерывает.
"""
import logging
import queue
import re
import threading

import speech
import tools

log = logging.getLogger("jarvis.dictation")

REQUEST = threading.Event()  # инструмент start_dictation просит голосовой цикл начать диктовку
TYPE_DELAY = 0.008  # пауза между буквами при печати (40 букв ≈ 0,3 с — видно, как печатается)
SILENCE_END_SEC = 300  # 5 минут полной тишины — значит, про диктовку забыли; обычно её заканчивают командой

# фраза целиком — команда «закончить»
STOP = re.compile(r"^(стоп|хватит|стоп стоп|достаточно|диктовка окончена|диктовка закончена|конец диктовки|"
                  r"закончи диктовку|закончить диктовку|заканчиваем диктовку|закончим диктовку|стоп диктовка|"
                  r"останови диктовку|выйди из диктовки|выход из диктовки|хватит писать|перестань писать)$")
# «…и на этом всё. Диктовка окончена.» — команда «закончить» в конце фразы после текста
STOP_TAIL = re.compile(r"(диктовка окончена|диктовка закончена|конец диктовки|закончи диктовку|закончить диктовку|"
                       r"заканчиваем диктовку|стоп диктовка|хватит писать)$")
# короткие слова после «Джарвис», которые значат «стоп» (распознавание часто слышит «топ», «стой»)
STOP_WORD = re.compile(r"^(стоп|топ|стой|стоп стоп|хватит|всё|все|закончи|хорош|достаточно|конец|выход|выйди|отбой|"
                       r"стоп диктовка|диктовка окончена|конец диктовки)$")
# «Джарвис» только в НАЧАЛЕ фразы (можно после «так», «ну»): это обращение, а не слово в тексте
WAKE = re.compile(r"^\W*(?:(?:так|ну|а|и|эй|слушай)\W+)?((?:джарвис|жарвис|джервис|чарвис|джарвиз|jarvis)\w*)",
                  re.IGNORECASE)
UNDO_ALL = re.compile(r"^(теперь\s+)?(удали|сотри|очисти)\s+(это\s+)?(все|всё|весь текст|целиком)$")
NEWLINE = re.compile(r"^(новая строка|с новой строки|абзац|новый абзац|перенос строки)$")
SEND = re.compile(r"^(отправь|отправить|отправляй|энтер|enter|ввод|жми ввод|нажми ввод)$")
UNDO = re.compile(r"^(удали|сотри|удали последнее|сотри последнее|отмена|отмени)$")
TERMINALS = ("windowsterminal", "cmd", "powershell", "pwsh", "conhost", "openconsole", "wezterm", "alacritty")


def request() -> None:
    REQUEST.set()


def _command_form(text: str) -> str:
    return re.sub(r"[^\w\s]", "", text.lower().replace("ё", "е")).strip()


def send_unicode(text: str) -> None:
    """Напечатать текст «как с клавиатуры» (любой язык), без буфера обмена.
    Так текст появляется прямо в строке ввода, а не как «[Pasted text]»."""
    import ctypes
    from ctypes import wintypes

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    import time

    units = text.encode("utf-16-le")
    codes = [int.from_bytes(units[i:i + 2], "little") for i in range(0, len(units), 2)]
    # По одной букве с крошечной паузой: новый Блокнот Windows 11 (с форматированием) при вводе
    # всей фразы одной пачкой повторяет последнюю букву («Время 6.31» -> «1111111111»).
    for code in codes:
        pair = (INPUT * 2)()
        for i, flags in enumerate((0x0004, 0x0004 | 0x0002)):  # KEYEVENTF_UNICODE, + KEYEVENTF_KEYUP
            pair[i].type = 1
            pair[i].u.ki = KEYBDINPUT(0, code, flags, 0, None)
        ctypes.windll.user32.SendInput(2, pair, ctypes.sizeof(INPUT))
        time.sleep(TYPE_DELAY)


def run(listener, stt, tts, tray, title: str) -> str | None:
    """Вернуть команду, если её сказали посреди диктовки («Джарвис, включи музыку»), иначе None."""
    import pyautogui

    # окна (Блокнот) уже ждут своего открытия в new_note — здесь без пауз и сигналов
    in_terminal = (tools.active_window() or {}).get("ProcessName", "").lower() in TERMINALS
    listener.flush()
    tray.set_state("listening")
    log.info("Диктовка началась (терминал: %s)", in_terminal)

    segments: "queue.Queue[bytes | None]" = queue.Queue()
    stop = threading.Event()
    typed: list[str] = []
    handoff: list[str] = []  # команда для Джарвиса, сказанная посреди диктовки («Джарвис, включи музыку»)

    def type_text(text: str) -> None:
        chunk = text if not typed or typed[-1].endswith("\n") else " " + text
        send_unicode(chunk)
        typed.append(chunk)

    def erase(count: int) -> None:
        for _ in range(count):
            if not typed:
                return
            pyautogui.press("backspace", presses=len(typed.pop()), interval=0)

    def handle(text: str) -> bool:
        """Обработать одну фразу. True — диктовку пора заканчивать."""
        # 1) Обращение «Джарвис …» — выход из диктовки (и, возможно, команда)
        m = WAKE.search(text)
        if m:
            before = text[:m.start(1)].strip(" ,;—-")
            after = text[m.end(1):].strip(" ,.!?;—-")
            if before and not _command_form(before) in ("", "так", "ну", "и", "а"):
                type_text(before)
            cmd = _command_form(after)
            if cmd and not STOP_WORD.match(cmd) and len(cmd) > 3:
                handoff.append(after)  # «Джарвис, включи музыку» — выполнит основной цикл
            return True
        cmd = _command_form(text)
        # 2) Служебные команды без имени
        if STOP.match(cmd):
            return True
        if NEWLINE.match(cmd):
            pyautogui.hotkey("shift", "enter") if in_terminal else pyautogui.press("enter")
            typed.append("\n")
            return False
        if SEND.match(cmd):
            pyautogui.press("enter")
            typed.clear()
            return False
        if UNDO_ALL.match(cmd):
            erase(len(typed))
            return False
        if UNDO.match(cmd):
            erase(1)
            return False
        # 3) «… бла-бла. Диктовка окончена.» — команда в конце фразы после текста
        sentences = re.split(r"(?<=[.!?…])\s+", text)
        if len(sentences) > 1 and STOP.match(_command_form(sentences[-1])):
            type_text(" ".join(sentences[:-1]))
            return True
        m = STOP_TAIL.search(cmd)
        if m:
            words_before = len(cmd[:m.start()].split())
            kept = " ".join(text.split()[:words_before]).rstrip(" ,")
            if kept:
                type_text(kept)
            return True
        type_text(text)
        return False

    def worker() -> None:
        while True:
            audio = segments.get()
            if audio is None:
                return
            # уже напечатанный текст — контекст: следующий кусок распознаётся как продолжение предложения
            text = stt.transcribe_pcm(audio, dictation=True, context="".join(typed)).strip()
            if not text or speech.is_hallucination(text) or _command_form(text) == "музыка":
                continue
            log.info("Диктовка: %r", text)
            if handle(text):
                stop.set()
                return

    t = threading.Thread(target=worker, name="dictation", daemon=True)
    t.start()
    idle = 0.0
    while not stop.is_set():
        # пауза 0,9 с = конец фразы (короче — режет слова и распознавание путается);
        # длинную речь режем по 12 с, чтобы текст шёл без большой задержки.
        # Ждём речь короткими отрезками, чтобы сразу заметить команду «стоп».
        audio = listener.record_followup(wait_sec=1.5, silence_sec=0.9, max_sec=12)
        if audio is None:
            idle += 1.5
            if idle >= SILENCE_END_SEC:
                log.info("Диктовка: долгая тишина — выхожу")
                break
            continue
        idle = 0.0
        segments.put(audio)
    segments.put(None)
    t.join(timeout=15)
    listener.flush()
    log.info("Диктовка закончилась%s", f", команда: {handoff[0]!r}" if handoff else "")
    if handoff:
        return handoff[0]  # сразу выполняем команду, без лишних слов
    tray.set_state("speaking")
    tts.speak("Диктовка окончена.")
    return None
