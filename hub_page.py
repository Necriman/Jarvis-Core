"""Страница подключений в браузере: одна и та же для Windows и Mac.

Слушает только 127.0.0.1 на случайном порту. Вход по одноразовому коду из самой программы, дальше — ключ, который знает
только эта вкладка. Чужой сайт и другая программа без него ничего не прочитают. Введённые ключи обратно не показываются."""
import json
import logging
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import common
import config
import connectors
import facts
import hotkeys
import outside
import own_ai
import scenes
import watch
from hub_html import HTML

log = logging.getLogger("jarvis.hub")
CODE_TTL = 120
MARK = config.BASE_DIR / "setup.json"  # настройку сами показываем один раз
_server = None
_lock = threading.Lock()
_codes = {}      # одноразовый код -> до какого времени
_sessions = set()
BOT = None       # личный бот: подставляет api.py или mac_engine.py
RUN = None       # выполнить сценарий: подставляют они же
WINDOW = None    # открыть раздел настроек прямо в окне Jarvis (Windows): подставляет api.py
MORE = None      # что ещё показать: в личной версии — какой ИИ отвечает и приложение на телефоне


def _bot(data):
    if BOT is None:
        return {"text": "Служба ещё запускается."}
    action = data.get("action")
    return BOT.manage(action if action in ("status", "connect", "disconnect") else "", str(data.get("token", "")))


def _simple(d):
    watch.simple(str(d.get("kind")), str(d.get("at", "")), d.get("on") is True, str(d.get("about", "")))
    return {"text": "Сохранено." if d.get("on") is True else "Выключено."}


def _example(_d):
    """Пример сводки: в Telegram, если он подключён, и в любом случае на странице."""
    message, _ = watch.compose(["brief"])
    sent = message is not None and BOT is not None and BOT.push(message) is True
    return {"text": "Отправил в Telegram." if sent else "", "example": str(message or "Пока ничего нет.")}


def _state(_data):
    bot = _bot({"action": "status"})
    more = {"ai": own_ai.state(), "connectors": connectors.state(), "kinds": connectors.KINDS,
            "scenes": [{**s, "share": scenes.to_text(s)} for s in scenes.load()], "keys": hotkeys.state(), **(MORE() if MORE else {})}
    return {**more, "bot": bot["text"], "link": bot.get("link", ""), "daily": {watch.plain_daily(i): {"at": i["at"], "about": i["what"][0].partition(":")[2]} for i in watch.load() if watch.plain_daily(i)},
            "facts": {"online": facts.settings()["online"], "city": (facts.settings()["city"] or {}).get("name", "")},
            "subs": [{"id": i["id"], "kind": i["kind"], "text": watch.describe(i)} for i in watch.load()], "journal": outside.journal()[:120]}


def _connect_ai(d):
    return {"text": own_ai.connect(str(d.get("provider")), str(d.get("key", "")), str(d.get("base", "")), str(d.get("model", "")),
                                   str(d.get("mode")), d.get("limit"))}


def _add(d):
    return {"text": connectors.add(str(d.get("kind")), str(d.get("name", "")), str(d.get("url", "")), str(d.get("key", "")),
                                   str(d.get("phrase", "")), d.get("remind") is True)}


_page = watch.Watch()


def _subscribe(d):
    """Та же фраза, что и голосом. Разбирается тем же кодом, поэтому страница умеет ровно столько же."""
    before = {i["id"] for i in watch.load()}
    reply = _page.handle("app-page", str(d.get("text", ""))[:400]) or "Не понял. Возьмите один из примеров и поменяйте в нём слова."
    return {"text": str(reply), "added": bool({i["id"] for i in watch.load()} - before)}


def _save_scene(d):
    scene = scenes.save({"name": d.get("name", ""), "steps": scenes.split(str(d.get("steps", ""))), "at": d.get("at"), "days": d.get("days")},
                        str(d.get("old", "")))
    return {"text": f"Сохранено. Скажите «{scene['name']}»."}


def _run_scene(d):
    scene = scenes.find(str(d.get("name", "")))
    if not scene or RUN is None:
        return {"error": "Сценарий не найден." if RUN else "Служба ещё запускается."}
    return {"text": RUN(scene)}


def _facts(d):
    name, city = str(d.get("city", "")).strip()[:60], None
    if name and d.get("online") is True:
        old = facts.settings()["city"]
        city = old if old and old["name"].casefold() == name.casefold() else facts.find_city(name, exact=True)
        if not city:
            return {"error": f"Не нашёл город «{name}»."}
    facts.save(online=d.get("online") is True, city=city or (facts.settings()["city"] if name else None))
    return {"text": "Сохранено." if d.get("online") is True else "Готово: погоду, курсы и факты в интернете больше не ищу."}


ACTIONS = {
    "facts": _facts,
    "state": _state, "bot": _bot,
    "daily": _simple, "example": _example, "sub_add": _subscribe, "sub_remove": lambda d: (watch.remove({d.get("id")}), {"text": "Убрал."})[1],
    "journal_clear": lambda d: (outside.clear(), {"text": "Журнал очищен."})[1],
    "ai_models": lambda d: {"models": own_ai.models(str(d.get("provider")), str(d.get("key", "")), str(d.get("base", "")))},
    "ai_connect": _connect_ai, "ai_forget": lambda d: {"text": own_ai.forget()},
    "connector_add": _add, "connector_remove": lambda d: {"text": connectors.remove(str(d.get("id")))},
    "scene_save": _save_scene, "scene_run": _run_scene,
    "scene_delete": lambda d: {"text": "Сценарий удалён." if scenes.delete(str(d.get("name", ""))) else "Сценарий не найден."},
    "scene_read": lambda d: {"scene": scenes.from_text(str(d.get("text", "")))},
    "key_dictation": lambda d: {"text": hotkeys.set_dictation(str(d.get("keys", "")))},
    "key_add": lambda d: {"text": hotkeys.add(str(d.get("keys", "")), str(d.get("do", "")))},
    "key_remove": lambda d: {"text": hotkeys.remove(str(d.get("id")))},
}


def call(name: str, data: dict) -> dict:
    """Выполнить действие. Ошибка возвращается словами: её покажут окно или страница."""
    if name not in ACTIONS:
        return {"error": "Неизвестное действие."}
    try:
        return ACTIONS[name](data)
    except (outside.Failed, scenes.Bad) as exc:
        return {"error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - текст исключения может содержать ключ, поэтому только его вид
        log.warning("Настройки: %s (%s)", name, type(exc).__name__)
        return {"error": "Не получилось. Попробуйте ещё раз."}


class Handler(BaseHTTPRequestHandler):
    timeout = 60
    server_version, sys_version = "Jarvis", ""

    def log_message(self, *args):
        pass

    def _send(self, code, body: bytes, kind="application/json; charset=utf-8", **headers):
        self.send_response(code)
        for name, value in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
                            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                            "Cross-Origin-Resource-Policy": "same-origin", **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code=200):
        self._send(code, json.dumps(data, ensure_ascii=False).encode())

    def _home(self) -> str:
        return f"127.0.0.1:{self.server.server_address[1]}"

    def do_GET(self):  # noqa: N802
        if self.headers.get("Host") != self._home() or self.path != "/":
            return self._json({"error": "not found"}, 404)
        nonce = secrets.token_urlsafe(16)
        policy = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; img-src data:; "
                  "form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
        self._send(200, HTML.replace("NONCE", nonce).encode(), "text/html; charset=utf-8", Content_Security_Policy=policy)

    def do_POST(self):  # noqa: N802
        try:
            size = int(self.headers.get("Content-Length", ""))
            if (self.headers.get("Host") != self._home() or self.headers.get("Origin") != "http://" + self._home()
                    or self.headers.get_content_type() != "application/json" or not 0 < size <= 65536):
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self._json({"error": "Неверный запрос."}, 400)
        name = self.path.removeprefix("/api/")
        if name == "login":
            return self._login(str(data.get("code", "")))
        given = self.headers.get("X-Jarvis", "")
        if not given.isascii() or not any(secrets.compare_digest(given, s) for s in list(_sessions)):
            return self._json({"error": "Откройте страницу заново: в Jarvis «Настройки», кнопка «Настроить»."}, 403)
        if name not in ACTIONS:
            return self._json({"error": "Неизвестное действие."}, 404)
        self._json(call(name, data))

    def _login(self, code):
        with _lock:
            good = _codes.pop(code, 0) > time.monotonic()
            if good:
                session = secrets.token_urlsafe(32)
                _sessions.add(session)
        self._json({"session": session} if good else {"error": "Ссылка уже использована. Откройте страницу из Jarvis ещё раз."}, 200 if good else 403)


def address(tab: str = "") -> str:
    """Адрес с одноразовым кодом и разделом, который открыть. Код стоит после # и на сервер в строке запроса не уходит."""
    global _server
    with _lock:
        if _server is None:
            _server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            _server.daemon_threads = True
            threading.Thread(target=_server.serve_forever, name="hub-page", daemon=True).start()
        now = time.monotonic()
        for old in [c for c, until in _codes.items() if until < now]:
            del _codes[old]
        code = secrets.token_urlsafe(24)
        _codes[code] = now + CODE_TTL
        return f"http://127.0.0.1:{_server.server_address[1]}/#{code}{"." + tab if tab else ""}"


def first_time() -> str:
    """Новому человеку настройка открывается сама, один раз. Кто уже всё настроил, её не увидит."""
    if common.load_json(MARK, {}):
        return ""
    common.save_json(MARK, {"shown": int(time.time())})
    if facts.settings()["city"] and _bot({"action": "status"})["text"].startswith("@"):
        return ""
    return show()


def show(tab: str = "") -> str:
    """В окне Jarvis, а где его нет (Mac), в браузере."""
    if WINDOW is not None and WINDOW(tab or "start"):
        return "Открыл настройки."
    url = address(tab if tab in ("start", "keys", "tel") else "")
    if sys.platform == "darwin":
        subprocess.run(["/usr/bin/open", url], check=False, timeout=10)
    else:
        import webbrowser

        webbrowser.open(url)
    return "Открыл настройки в браузере."
