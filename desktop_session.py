"""Connect the desktop interface to the existing local Jarvis service."""

import ast
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime
from http.client import HTTPException
from pathlib import Path


BASE = Path(__file__).resolve().parent
TOKEN_FILE = BASE / ".api_token"
API = "http://127.0.0.1:18765"


class _LocalOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _LocalOnly())
SERVICE_STATES = {"idle", "off", "listening", "thinking", "speaking", "error"}
START_TIMEOUT = 120
REQUEST_TIMEOUT = 120


def _call(path, data=None, timeout=REQUEST_TIMEOUT, token=None):
    if token is None:
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    request = urllib.request.Request(
        API + path,
        data=json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None,
        headers={"X-Jarvis-Token": token, "Content-Type": "application/json"},
    )
    with OPENER.open(request, timeout=timeout) as response:
        return json.load(response)


class _DictationLog:
    """Read new dictation entries from Jarvis's existing UTF-8 log."""

    _LINE = re.compile(
        r"^\d{4}-\d{2}-\d{2} (\d{2}:\d{2}):\d{2},\d{3} jarvis\.dictation INFO: (.*)$"
    )

    def __init__(self, path):
        self.path = path
        self.identity = None
        self.offset = 0
        self.partial = b""
        try:
            info = path.stat()
        except OSError:
            return
        self.identity = (info.st_dev, info.st_ino)
        self.offset = info.st_size

    def read(self):
        try:
            with self.path.open("rb") as stream:
                info = os.fstat(stream.fileno())
                identity = (info.st_dev, info.st_ino)
                if self.identity != identity or info.st_size < self.offset:
                    self.identity = identity
                    self.offset = 0
                    self.partial = b""
                stream.seek(self.offset)
                chunk = stream.read(65536)
                self.offset = stream.tell()
        except OSError:
            return []

        if not chunk:
            return []
        lines = (self.partial + chunk).split(b"\n")
        self.partial = lines.pop()[-8192:]
        changes = []
        for raw in lines:
            match = self._LINE.fullmatch(raw.decode("utf-8", errors="replace").rstrip("\r"))
            if not match:
                continue
            timestamp, message = match.groups()
            if message.startswith("Диктовка началась ("):
                changes.append(("start", timestamp, ""))
            elif message.startswith("Диктовка закончилась"):
                spoken = "Диктовка окончена." if message == "Диктовка закончилась" else ""
                changes.append(("end", timestamp, spoken))
            elif message.startswith("Диктовка: '") or message.startswith('Диктовка: "'):
                try:
                    phrase = ast.literal_eval(message.removeprefix("Диктовка: "))
                except (SyntaxError, ValueError):
                    continue
                if isinstance(phrase, str) and phrase:
                    changes.append(("phrase", timestamp, phrase))
        return changes


class DesktopSession:
    """Desktop integration for a Tk window implementing the on_* callbacks."""

    def start_session(self, autostart=False):
        self._session_closed = False
        self._session_queue = queue.SimpleQueue()
        self._session_token = None
        self._session_cursor = 0
        self._session_local_id = 0
        self._session_echoes = deque(maxlen=200)
        self._session_requests = 0
        self._session_voices = None
        self._session_microphone = False
        self._session_dictation = False
        self._session_log = _DictationLog(BASE / "jarvis.log")
        self._session_online = False
        self._session_ever_online = False
        self._session_failures = 0
        self._session_state = None
        self._session_mic_off = False
        self._session_service_state = "offline"
        self._session_autostart = autostart
        self._session_process = None
        self._session_started = None
        self._session_poll_after = None
        self._session_poll_again = False
        self._session_hidden = False
        self._session_polls = queue.SimpleQueue()
        threading.Thread(target=self._session_poll_loop, name="desktop-state", daemon=True).start()
        self._session_drain_after = self.after(40, self._session_drain)
        self._session_publish_status()
        self._session_poll()
        threading.Thread(target=self._session_level_loop, name="level", daemon=True).start()

    def _session_level_loop(self):
        """Громкость микрофона / голоса Jarvis ~15 раз в секунду — для живой анимации ядра."""
        while not self._session_closed:
            active = self._session_online and not self._session_hidden and (
                self._session_service_state in ("listening", "speaking") or self._session_dictation
            )
            if not active:
                time.sleep(0.2)
                continue
            try:
                level = float(_call("/level", timeout=0.5, token=self._session_token).get("level", 0.0))
            except (OSError, ValueError, HTTPException, AttributeError):
                level = 0.0
            if hasattr(self, "on_level"):
                self._session_queue_result(self.on_level, level)
            time.sleep(0.066)

    def close_session(self):
        self._session_closed = True
        self._session_polls.put(None)
        for schedule in (self._session_poll_after, self._session_drain_after):
            if schedule is not None:
                self.after_cancel(schedule)

    def send_command(self, text, speak):
        text = text.strip()
        if not text:
            return False
        if not self._session_ready():
            return False

        self._session_echoes.append(
            (self._session_cursor, text, time.monotonic() + REQUEST_TIMEOUT + 10)
        )
        self._session_requests += 1
        self._session_local_event("user", text, "app")
        self._session_publish_status()
        self._session_request("/ask", {"text": text, "speak": bool(speak)}, self._session_command_done)
        return True

    def listen_command(self):
        if self._session_ready():
            self._session_request("/listen", {}, self._session_listen_done, timeout=5)

    def switch_microphone(self, on):
        if self._session_ready():
            self._session_request("/mic", {"on": bool(on)}, self._session_mic_done, timeout=5)

    def _session_mic_done(self, result):
        if not result or not result.get("ok"):
            self.on_notice("Не удалось переключить микрофон.")

    def preview_voice(self, voice_id):
        if voice_id and self._session_ready():
            self._session_request("/voice/test", {"voice": voice_id}, self._session_preview_done, timeout=5)

    def apply_voice(self, voice_id):
        if voice_id and self._session_ready():
            self._session_request("/voice", {"voice": voice_id}, self._session_voice_done, timeout=5)

    def start_service(self):
        if self._session_online or self._session_started is not None:
            return

        if self._session_process is None or self._session_process.poll() is not None:
            pythonw = BASE / ".venv" / "Scripts" / "pythonw.exe"
            if not pythonw.is_file():
                pythonw = Path(sys.executable).with_name("pythonw.exe")
            try:
                self._session_process = subprocess.Popen(
                    [str(pythonw), str(BASE / "main.py")],
                    cwd=BASE,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError:
                self.on_notice("Не удалось запустить сервис Jarvis. Проверьте папку .venv.")
                self._session_autostart = False
                self._session_publish_status()
                return

        self._session_started = time.monotonic()
        self._session_publish_status()

    def _session_ready(self):
        if self._session_online:
            return True
        self.on_notice("Подключение к Jarvis ещё не установлено.")
        return False

    def _session_drain(self):
        self._session_drain_after = None
        while not self._session_closed:
            try:
                action, args = self._session_queue.get_nowait()
            except queue.Empty:
                break
            action(*args)
        if not self._session_closed:
            self._session_drain_after = self.after(40, self._session_drain)

    def _session_queue_result(self, action, *args):
        if not self._session_closed:
            self._session_queue.put((action, args))

    def _session_request(self, path, payload, callback, timeout=REQUEST_TIMEOUT):
        token = self._session_token

        def work():
            try:
                result = _call(path, payload, timeout=timeout, token=token)
            except (OSError, ValueError, HTTPException):
                result = None
            self._session_queue_result(self._session_deliver_response, token, callback, result)

        threading.Thread(target=work, daemon=True).start()

    def _session_deliver_response(self, token, callback, result):
        if token == self._session_token:
            callback(result)

    def _session_command_done(self, result):
        self._session_requests -= 1
        self._session_publish_status()
        if result is None:
            self.on_notice("Команда не получила ответа от Jarvis.")
        elif self._session_poll_after is None:
            # Текущий запрос мог уйти до появления ответа. Следующий запустится сразу после него.
            self._session_poll_again = True
        else:
            self.after_cancel(self._session_poll_after)
            self._session_poll()

    def _session_listen_done(self, result):
        if not result or not result.get("ok"):
            self.on_notice("Микрофон недоступен. Текстовые команды остаются доступны.")

    def _session_voice_done(self, result):
        if result and result.get("ok"):
            self.on_notice("Основной голос обновлён.")
        else:
            self.on_notice("Не удалось сохранить голос.")

    def _session_preview_done(self, result):
        if not result or not result.get("ok"):
            self.on_notice("Не удалось запустить прослушивание.")

    def _session_poll(self):
        self._session_poll_after = None
        self._session_polls.put((self._session_cursor, self._session_token))

    def _session_poll_loop(self):
        # Один последовательный опрос. Только UI планирует следующий после обработки событий.
        while (request := self._session_polls.get()) is not None:
            cursor, known_token = request
            token, state = None, None
            try:
                token = TOKEN_FILE.read_text(encoding="utf-8").strip()
                since = cursor if token == known_token else 0
                state = _call(f"/state?since={since}", timeout=1.5, token=token)
            except (OSError, ValueError, HTTPException):
                pass
            changes = self._session_log.read()
            self._session_queue_result(self._session_apply_state, token, state, changes)

    def _session_apply_state(self, token, state, changes):
        if state is None:
            self._session_failures += 1
            if self._session_failures >= 2:
                self._session_online = False
                self._session_set_microphone(False)
            if self._session_autostart:
                self._session_autostart = False
                self.start_service()
            if self._session_started is not None:
                elapsed = time.monotonic() - self._session_started
                exited = self._session_process.poll() is not None
                if elapsed >= START_TIMEOUT or (exited and elapsed >= 5):
                    self._session_started = None
                    if exited:
                        self.on_notice("Сервис Jarvis завершился до подключения. Подробности в jarvis.log.")
                    else:
                        self.on_notice("Сервис Jarvis ещё загружается. Подробности в jarvis.log.")
        else:
            first_connection = not self._session_ever_online
            self._session_online = self._session_ever_online = True
            self._session_failures = 0
            self._session_autostart = False
            self._session_started = None
            self._session_service_state = state["state"]
            pilot_state = state.get("pilot", "")
            if pilot_state != getattr(self, "_pilot_status", ""):
                self._pilot_status = pilot_state
                if hasattr(self, "_render_status"):
                    self._render_status()
            self._session_set_microphone(bool(state.get("microphone", True)))
            if state.get("open"):
                self.on_open(state["open"])
            if state.get("mic_off", False) != self._session_mic_off:
                self._session_mic_off = not self._session_mic_off
                self.on_mic_off(self._session_mic_off)
            if token != self._session_token:
                if self._session_token is not None:
                    self._session_set_dictation(False)
                self._session_token = token
                self._session_cursor = 0
                self._session_echoes.clear()
                if self._session_requests:
                    self._session_requests = 0
                    self.on_notice("Соединение с предыдущим сеансом Jarvis закрыто.")
            for event in state["events"]:
                self._session_cursor = max(self._session_cursor, event["id"])
                if not self._session_is_echo(event):
                    self.on_event({**event, "history": first_connection})
            voices = (state["voices"], state["voice"])
            if self._session_voices != voices:
                self._session_voices = voices
                self.on_voices(*voices)

        for action, timestamp, phrase in changes:
            self._session_set_dictation(action != "end")
            if phrase:
                who = "jarvis" if action == "end" else "user"
                self._session_local_event(who, phrase, "dictation", timestamp)

        self._session_publish_status()
        if not self._session_closed:
            self._session_hidden = self.state() in ("iconic", "withdrawn")
            delay = 800 if self._session_hidden else 240 if self._session_online else 550
            self._session_poll_after = self.after(0 if self._session_poll_again else delay, self._session_poll)
            self._session_poll_again = False

    def _session_is_echo(self, event):
        now = time.monotonic()
        while self._session_echoes and self._session_echoes[0][2] <= now:
            self._session_echoes.popleft()
        if event["who"] != "user" or event["channel"] != "app":
            return False
        for echo in self._session_echoes:
            cursor, text, _ = echo
            if event["id"] > cursor and event["text"] == text:
                self._session_echoes.remove(echo)
                return True
        return False

    def _session_local_event(self, who, text, channel, timestamp=None):
        self._session_local_id -= 1
        self.on_event({
            "id": self._session_local_id,
            "who": who,
            "text": text,
            "channel": channel,
            "time": timestamp or datetime.now().strftime("%H:%M"),
        })

    def _session_set_dictation(self, active):
        if self._session_dictation != active:
            self._session_dictation = active
            self.on_dictation(active)

    def _session_set_microphone(self, available):
        if self._session_microphone != available:
            self._session_microphone = available
            self.on_microphone(available)

    def _session_publish_status(self):
        if self._session_online:
            mode = self._session_service_state
            if mode not in SERVICE_STATES:
                mode = "idle"
            if self._session_requests and mode in {"idle", "off", "error"}:
                mode = "thinking"
        elif self._session_autostart or self._session_started is not None:
            mode = "starting"
        else:
            mode = "offline"
        if mode != self._session_state:
            self._session_state = mode
            self.on_status(mode)
