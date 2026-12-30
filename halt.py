"""«Джарвис, стоп» посреди работы: начатая команда прерывается сразу, а не после очередного шага.

Команда выполняется внутри command(). Всё, что в ней ждёт (пауза, ответ модели, загрузка страницы), ждёт через
sleep() и wait(): по stop() они сразу бросают Stopped, и следующий шаг уже не начинается. Вне команды (таймеры,
утренняя сводка) эти же функции — обычные пауза и вызов."""
import contextlib
import contextvars
import re
import subprocess
import sys
import threading
import time

DONE = "Остановил."
WORDS = ("стоп", "стой", "остановись", "остановить", "хватит", "отмена", "отбой", "прекрати", "перестань", "замолчи")
PHRASE = re.compile(rf"(?:{'|'.join(WORDS)}|останови(?: (?:всё|все|это|работу|команду))?|stop)(?: (?:всё|все|это|делать))?", re.I)

_scope = contextvars.ContextVar("jarvis_command", default=None)
_active: set = set()
_guard = threading.Lock()


class Stopped(BaseException):
    """Не Exception: обработчики «инструмент упал, продолжаю» не должны проглотить остановку."""


@contextlib.contextmanager
def command():
    """Границы одной команды. Шаги сценария — часть той же команды, для них отдаёт False."""
    if _scope.get() is not None:
        yield False
        return
    mark = threading.Event()
    token = _scope.set(mark)
    with _guard:
        _active.add(mark)
    try:
        yield True
    finally:
        with _guard:
            _active.discard(mark)
        _scope.reset(token)


def busy() -> bool:
    return bool(_active)


def stop() -> bool:
    """Прервать всё, что сейчас выполняется. False — выполнять было нечего."""
    with _guard:
        for mark in _active:
            mark.set()
        return bool(_active)


def asked(text: str) -> bool:
    """Вся фраза — просьба остановиться."""
    return bool(PHRASE.fullmatch(re.sub(r"[\s,.!?…]+", " ", text or "").strip()))


def check() -> None:
    mark = _scope.get()
    if mark is not None and mark.is_set():
        raise Stopped


def sleep(seconds: float) -> None:
    mark = _scope.get()
    if mark is None:
        time.sleep(seconds)
    elif mark.wait(max(0, seconds)):
        raise Stopped


def wait(function, *args, **kwargs):
    """Вызвать то, что прервать нельзя (запрос по сети). При остановке ответа не ждём, он пропадёт.
    Только для чтения: действие, начатое здесь, могло бы завершиться уже после «стоп»."""
    mark = _scope.get()
    if mark is None or sys.platform == "darwin":  # на Mac ответы программы идут по порядку, брошенный сбил бы его
        check()
        return function(*args, **kwargs)
    check()
    finished = threading.Event()
    box = {}

    def work():
        try:
            box["value"] = function(*args, **kwargs)
        except BaseException as exc:  # noqa: BLE001
            box["error"] = exc
        finally:
            finished.set()

    threading.Thread(target=contextvars.copy_context().run, args=(work,), name="wait", daemon=True).start()
    while not finished.wait(.05):
        check()
    check()
    if "error" in box:
        raise box["error"]
    return box["value"]


def run(args, *, timeout: float, **options) -> subprocess.CompletedProcess:
    """subprocess.run, который по «стоп» завершает программу вместе с тем, что она запустила."""
    check()
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options)
    until = time.monotonic() + timeout
    try:
        while True:
            try:
                out, err = process.communicate(timeout=.1)
                return subprocess.CompletedProcess(args, process.returncode, out, err)
            except subprocess.TimeoutExpired:
                check()
                if time.monotonic() > until:
                    raise subprocess.TimeoutExpired(args, timeout) from None
    except BaseException:
        _kill(process)
        raise


def _kill(process) -> None:
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=5,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    with contextlib.suppress(OSError):
        process.kill()
