"""Локальный API для окна приложения. Слушает только 127.0.0.1 и требует секретный токен из файла,
чтобы веб-страницы в браузере не могли отдавать Джарвису команды."""
import json
import logging
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config
import events
import halt
import hub
import hub_page
import mic
import personal_bot

log = logging.getLogger("jarvis.api")
PORT = 18765
TOKEN_FILE = config.BASE_DIR / ".api_token"


class Api:
    def __init__(self, brain, tts, listener=None):
        self.brain = brain
        self.tts = tts
        self.listener = listener
        self.token = secrets.token_urlsafe(24)
        self.want, self.seen = "", 0.0  # какой раздел настроек открыть и когда окно спрашивало в последний раз
        hub_page.WINDOW = self.show_settings
        self.bot = personal_bot.Bot(lambda channel, text, stop: personal_bot.command(self.brain, channel, text, stop))
        hub_page.BOT = self.bot
        hub_page.RUN = self.run_scene

    def run_scene(self, scene):
        import scenes
        with halt.command():
            try:
                return scenes.run(scene, lambda step: self.brain.step("app", step))
            except halt.Stopped:
                return halt.DONE

    def tell(self, text):
        """Сказать вслух и показать в окне то, о чём не спрашивали: сценарий по времени, скорая встреча."""
        events.add("jarvis", text, "voice")
        self.tts.speak(text)

    def show_settings(self, tab: str) -> bool:
        """Открыть раздел настроек в окне. Открытое окно узнает об этом само, закрытое запустим."""
        import tray

        if time.monotonic() - self.seen > 3:
            tray.open_app(tab=tab)
        else:
            self.want = tab
        return True

    def start(self) -> ThreadingHTTPServer:
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # не засоряем лог
                pass

            def _ok(self, data: dict, code: int = 200):
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _auth(self) -> bool:
                token = self.headers.get("X-Jarvis-Token", "")
                if (self.headers.get("Host") != f"127.0.0.1:{PORT}"
                        or self.headers.get("Origin") is not None
                        or not token.isascii() or not secrets.compare_digest(token, api.token)):
                    self._ok({"error": "forbidden"}, 403)
                    return False
                return True

            def _body(self) -> dict:
                if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1:
                    raise ValueError()
                n = int(self.headers["Content-Length"])
                if not 0 <= n <= 65536 or self.headers.get_content_type() != "application/json":
                    raise ValueError()
                data = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(data, dict) or not isinstance(data.get("text", ""), str):
                    raise ValueError()
                return data

            def _state(self):
                import tray

                return "speaking" if api.tts.speaking and tray.current != "listening" else tray.current

            def do_GET(self):  # noqa: N802
                if not self._auth():
                    return
                if self.path.startswith("/level"):
                    state = self._state()
                    level = 0.0
                    if state == "speaking":
                        level = api.tts.level()
                    elif state == "listening" and api.listener is not None:
                        level = api.listener.level
                    self._ok({"state": state, "level": round(level, 3)})
                    return
                if self.path.startswith("/state"):
                    import tray
                    api.seen = time.monotonic()
                    want, api.want = api.want, ""
                    last = int(self.path.split("since=")[-1]) if "since=" in self.path else 0
                    self._ok({"state": self._state(), "events": events.since(last), "open": want, "microphone": api.listener is not None, "mic_off": mic.is_off(),
                              "input": api.listener.health() if api.listener is not None else None,
                              "orb": tray.orb_status(),
                              "pilot": api.brain.pilot.state(),
                              "voice": api.tts.voice_id, "voices": api.tts.available_voices()})
                else:
                    self._ok({"error": "not found"}, 404)

            def do_POST(self):  # noqa: N802
                if not self._auth():
                    return
                try:
                    data = self._body()
                except (ValueError, RecursionError, OSError):
                    return self._ok({"error": "invalid request"}, 400)
                if self.path in ("/bot/status", "/bot/connect", "/bot/disconnect"):
                    return self._ok(api.bot.manage(self.path.split("/")[-1], data.get("text", "")))
                if self.path == "/hub":
                    return self._ok({"text": hub_page.first_time() if data.get("first") is True else hub_page.show(str(data.get("tab", "")))})
                if self.path == "/ask":
                    text = (data.get("text") or "").strip()
                    if not text:
                        return self._ok({"reply": ""})
                    events.add("user", text, "app")
                    reply = api.brain.ask("app", text)
                    events.add("jarvis", reply, "app")
                    if data.get("speak"):
                        threading.Thread(target=api.tts.speak, args=(reply,), daemon=True).start()
                    self._ok({"reply": reply})
                elif self.path == "/stop":
                    halt.stop()
                    if api.brain.pilot.running.is_set():
                        api.brain.pilot.stop()
                    api.tts.hush()
                    self._ok({"ok": True})
                elif self.path == "/hub/api":
                    given = data.get("data")
                    self._ok(hub_page.call(str(data.get("name", "")), given if isinstance(given, dict) else {}))
                elif self.path == "/pilot/stop":
                    api.brain.pilot.stop()
                    self._ok({"ok": True})
                elif self.path == "/listen":
                    if api.listener:
                        if mic.is_off():  # нажали «говорить» — значит, микрофон нужен
                            mic.switch(True)
                        api.listener.force_listen()
                    self._ok({"ok": bool(api.listener)})
                elif self.path == "/mic":
                    mic.switch(data.get("on") is True)
                    self._ok({"ok": True, "mic_off": mic.is_off()})
                elif self.path == "/speaker":
                    step = data.get("step")
                    if type(step) is not int or step not in (-1, 0, 1, 2):
                        return self._ok({"error": "Некорректный шаг записи."}, 400)
                    if not api.listener or (step >= 0 and self._state() != "idle"):
                        return self._ok({"error": "Дождитесь готовности микрофона."})
                    self._ok(api.listener.enrollment.request(step, api.listener.record_sample))
                elif self.path == "/voice":
                    ok = api.tts.set_voice(data.get("voice", ""), save=True)
                    self._ok({"ok": ok, "voice": api.tts.voice_id})
                elif self.path == "/voice/test":
                    voice = data.get("voice") or api.tts.voice_id
                    threading.Thread(target=api.tts.preview, args=(voice,), daemon=True).start()
                    self._ok({"ok": True})
                else:
                    self._ok({"error": "not found"}, 404)

        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
        # Не затирать рабочий ключ, если порт занят другим экземпляром.
        try:
            TOKEN_FILE.write_text(self.token, encoding="utf-8")
        except OSError:
            server.server_close()
            raise
        threading.Thread(target=server.serve_forever, name="api", daemon=True).start()
        threading.Thread(target=self.bot.restore, name="bot-start", daemon=True).start()
        hub.start(self.run_scene, self.tell, self.bot.push)
        log.info("API приложения запущен на 127.0.0.1:%s", PORT)
        return server
