"""Свой ИИ, коннекторы, сценарии и страница подключений. Все сервисы поддельные и живут на этом же компьютере."""
import http.client
import json
import tempfile
import threading
import time
import unittest
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import bot_vault
import brain
import connectors
import facts
import hub_page
import ical
import local_actions
import offline
import outside
import own_ai
import personal_bot
import quick
import scenes
import tools

KEY = "sk-secret-0123456789"


class Fake(ThreadingHTTPServer):
    """Сервис, который отвечает заготовленным и помнит, что ему прислали."""

    def __init__(self):
        fake = self
        self.seen, self.replies = [], {}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _answer(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                body = json.loads(raw) if raw else None
                fake.seen.append((self.path, dict(self.headers), body))
                reply = fake.replies[self.path]
                status, kind, data = reply(body, self.headers) if callable(reply) else reply
                data = data.encode() if isinstance(data, str) else json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", kind)
                if self.path == "/mcp":
                    self.send_header("Mcp-Session-Id", "s1")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _answer

        super().__init__(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server_address[1]}"
        threading.Thread(target=self.serve_forever, args=(.02,), daemon=True).start()


class Base(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.safe = {}

        def vault(action, record=None, name="telegram"):
            if action == "load":
                return json.loads(self.safe[name]) if name in self.safe else None
            self.safe.pop(name, None)
            if action == "save":
                self.safe[name] = json.dumps(record)
        for target, name, value in ((bot_vault, "vault", vault), (outside, "JOURNAL", self.root / "journal.json"),
                                    (own_ai, "USAGE", self.root / "usage.json"), (own_ai, "_settings", None), (own_ai, "problem", ""),
                                    (own_ai, "_history", {}), (connectors, "_items", None), (connectors, "_cache", {}),
                                    (scenes, "FILE", self.root / "scenes.json"), (tools, "warm_start_apps", lambda: None)):
            self.enterContext(patch.object(target, name, value))
        self.enterContext(patch.object(facts, "SETTINGS", self.root / "facts.json"))
        facts.save(online=False)  # справку проверяет test_facts.py
        self.fake = Fake()
        self.addCleanup(self.fake.server_close)
        self.addCleanup(self.fake.shutdown)

    def ai(self, answer="Париж", mode="help", limit=100):
        def chat(body, headers):
            text = answer(body) if callable(answer) else answer
            return 200, "application/json", {"choices": [{"message": {"content": text}}]}
        self.fake.replies["/v1/chat/completions"] = chat
        own_ai.connect("custom", KEY, self.fake.url + "/v1", "test-model", mode, limit)
        self.fake.seen.clear()

    def journal(self):
        return outside.JOURNAL.read_text(encoding="utf-8") if outside.JOURNAL.exists() else ""


class OutsideTests(Base):
    def test_only_encrypted_or_home_addresses(self):
        for bad in ("http://example.com/x", "ftp://a.b", "https://user:pw@a.b", "javascript:1", "https://", "https://a b", "file:///c:/x"):
            with patch.object(outside, "_local", return_value=False), self.assertRaises(outside.Failed, msg=bad):
                outside.check(bad)
        self.assertEqual(outside.check("webcal://a.b/c.ics"), "https://a.b/c.ics")
        self.assertEqual(outside.check("http://127.0.0.1:1234/v1"), "http://127.0.0.1:1234/v1")

    def test_key_does_not_follow_a_redirect(self):
        self.fake.replies["/a"] = (302, "text/plain", "")
        status, _, _ = outside.request(self.fake.url + "/a", kind="x", text="y", headers={"Authorization": "Bearer " + KEY})
        self.assertEqual((status, len(self.fake.seen)), (302, 1))

    def test_summary(self):
        self.assertIn("ничего не отправлял", outside.summary())
        outside.record("api.example.com", "Свой ИИ", "почему небо синее")
        self.assertIn("api.example.com — 1 раз", outside.summary())
        for _ in range(4):
            outside.record("cal.example.com", "Календарь", "Чтение календаря")
        self.assertEqual([(i["to"], i["n"]) for i in outside.journal()], [("cal.example.com", 4), ("api.example.com", 1)])
        self.assertIn("cal.example.com — 4 раза", outside.summary())


class OwnAiTests(Base):
    def test_connect_ask_and_keep_the_key_private(self):
        self.fake.replies["/v1/models"] = (200, "application/json", {"data": [{"id": "test-model"}, {"id": "text-embedding-3"}]})
        self.assertEqual(own_ai.models("custom", KEY, self.fake.url + "/v1"), ["test-model"])
        self.ai()
        self.assertEqual(own_ai.ask("app", "столица Франции"), "Париж")
        path, headers, body = self.fake.seen[-1]
        self.assertEqual(headers["Authorization"], "Bearer " + KEY)
        self.assertEqual(body["messages"][-1]["content"], "столица Франции")
        own_ai.ask("app", "а Италии")
        self.assertEqual([m["role"] for m in self.fake.seen[-1][2]["messages"]], ["system", "user", "assistant", "user"])
        self.assertIn("столица Франции", self.journal())
        self.assertNotIn(KEY, self.journal() + json.dumps(own_ai.state()))
        own_ai.forget()
        self.assertFalse(own_ai.ready() or self.safe)

    def test_claude_has_its_own_format(self):
        self.fake.replies["/v1/messages"] = (200, "application/json", {"content": [{"type": "text", "text": "Готов"}]})
        with patch.dict(own_ai.PROVIDERS, {"anthropic": ("Claude", self.fake.url + "/v1", "")}):
            own_ai.connect("anthropic", KEY, "", "claude-haiku-5-5", "help", 10)
            self.assertEqual(own_ai.ask("app", "привет"), "Готов")
        _, headers, body = self.fake.seen[-1]
        self.assertEqual(headers["x-api-key"], KEY)
        self.assertNotIn("Authorization", headers)
        self.assertIn("Джарвис", body["system"])

    def test_saved_key_never_goes_to_another_address(self):
        self.ai()
        with patch.object(outside, "request") as request, self.assertRaises(outside.Failed):
            own_ai.models("custom", "", "https://evil.example/v1")
        request.assert_not_called()

    def test_wrong_key_is_not_saved_and_is_explained(self):
        self.fake.replies["/v1/chat/completions"] = (401, "application/json", {"error": KEY})
        with self.assertRaisesRegex(outside.Failed, "Ключ не подошёл"):
            own_ai.connect("custom", KEY, self.fake.url + "/v1", "m", "help", 10)
        self.assertFalse(own_ai.ready())

    def test_gemini_reports_a_wrong_key_with_another_code(self):
        self.fake.replies["/v1/models"] = (400, "application/json", {})
        with self.assertRaisesRegex(outside.Failed, "Ключ не подошёл"):
            own_ai.models("custom", KEY, self.fake.url + "/v1")

    def test_daily_limit(self):
        self.ai(limit=2)
        self.assertTrue(own_ai.ask("app", "раз") and own_ai.ask("app", "два"))
        self.assertIsNone(own_ai.ask("app", "три"))
        self.assertIn("лимит", own_ai.problem)
        self.assertEqual(len(self.fake.seen), 2)

    def test_action_comes_only_from_the_closed_list(self):
        self.ai('Вот: {"action":"open_site","value":"habr.com"}')
        with patch.object(offline, "pilot_step", return_value={"action": "none", "value": ""}), patch.object(tools, "execute") as run:
            self.assertEqual(local_actions.perform("зайди на сайт habr.com"), "Открываю.")
            run.assert_called_once_with("open_url", {"url": "habr.com"}, "")
            run.reset_mock()
            self.ai('{"action":"run_powershell","value":"del *"}')
            self.assertIsNone(local_actions.perform("наведи порядок"))
            self.assertIsNone(local_actions.perform("удали все файлы"))
            run.assert_not_called()


class BrainTests(Base):
    def setUp(self):
        super().setUp()
        self.brain = brain.Brain()

    def test_helps_only_when_qwen_gives_up(self):
        self.ai("Париж")
        with patch.object(offline, "answer", return_value="Это Париж, столица Франции."):
            self.assertIn("столица", self.brain.ask("app", "какой город столица Франции"))
        self.assertEqual(self.fake.seen, [])
        for weak in ("Я не уверен в этом.", "Я не могу это сделать.", None):
            with patch.object(offline, "answer", return_value=weak):
                self.assertEqual(self.brain.ask("app", "какой город столица Франции"), "Париж", weak)

    def test_without_a_key_nothing_leaves(self):
        with patch.object(offline, "answer", return_value="Я не уверен."), patch.object(outside, "request") as request:
            self.assertEqual(self.brain.ask("app", "какой город столица Франции"), "Я не уверен.")
        request.assert_not_called()

    def test_screen_never_goes_to_own_ai(self):
        self.ai(mode="always")
        with patch.object(self.brain.local, "respond", return_value="Окно браузера"):
            self.assertEqual(self.brain.ask("app", "Что у меня на экране?"), "Окно браузера")
        self.assertEqual(self.fake.seen, [])

    def test_always_mode_and_explicit_question(self):
        self.assertIn("не подключён", self.brain.ask("app", "спроси мой ии: почему небо синее"))
        self.ai("Из-за рассеяния", mode="always")
        with patch.object(self.brain.local, "respond") as local:
            self.assertEqual(self.brain.ask("app", "почему небо синее"), "Из-за рассеяния")
            self.assertEqual(self.brain.ask("app", "спроси мой ии: почему небо синее"), "Из-за рассеяния")
            local.assert_not_called()

    def test_scene_by_voice(self):
        self.assertIn("Перечислите", self.brain.ask("voice", "создай сценарий начинаем работу"))
        self.assertIn("Запомнил", self.brain.ask("voice", "сверни все окна, сделай громкость 30 и потом скажи хорошего дня"))
        self.assertEqual(scenes.load()[0]["steps"], ["сверни все окна", "сделай громкость 30", "скажи хорошего дня"])
        done = []
        with patch.object(quick, "try_handle", side_effect=lambda t: done.append(t) or "Готово, сэр."):
            self.assertEqual(self.brain.ask("voice", "Начинаем работу!"), "хорошего дня")
        self.assertEqual(done, ["сверни все окна", "сделай громкость 30"])
        self.assertIn("начинаем работу", self.brain.ask("voice", "мои сценарии"))
        self.assertIn("Удалил", self.brain.ask("voice", "удали сценарий начинаем работу"))

    def test_scene_tells_what_failed(self):
        scenes.save({"name": "вечер", "steps": ["тише", "сделай невозможное"]})
        with patch.object(self.brain, "step", side_effect=["Тише.", "Эту команду я пока не выполняю."]):
            self.assertIn("Сделал 1 из 2. Не вышло: «сделай невозможное»", self.brain.ask("app", "вечер"))

    def test_telegram_uses_the_same_things(self):
        self.ai("Ответ")
        scenes.save({"name": "вечер", "steps": ["сверни все окна"]})
        stop = threading.Event()
        with patch.object(quick, "try_handle", return_value="Готово.") as fast:
            self.assertIn("вечер", personal_bot.command(self.brain, "telegram:1", "Вечер", stop))
            fast.assert_called_once_with("сверни все окна")
        self.assertIn("на компьютере", personal_bot.command(self.brain, "telegram:1", "открой подключения", stop))
        with patch.object(self.brain.local, "respond", return_value=None):
            self.assertEqual(personal_bot.command(self.brain, "telegram:1", "почему небо синее", stop), "Ответ")


class SceneTests(Base):
    def test_dangerous_steps_are_refused(self):
        for step in ("удали все файлы", "выключи компьютер", "отправь письмо", "включи пилот", "подтверждаю выключение", "купи билет"):
            with self.assertRaises(scenes.Bad, msg=step):
                scenes.save({"name": "вечер", "steps": ["тише", step]})
        for name in ("да", "стоп", "х", "", "a" * 99):
            with self.assertRaises(scenes.Bad, msg=name):
                scenes.save({"name": name, "steps": ["тише"]})
        self.assertEqual(scenes.load(), [])

    def test_share_and_read_back(self):
        scene = scenes.save({"name": "Вечер", "steps": ["сделай экран темнее", "скажи пора отдыхать"], "at": "22:30", "days": [4, 0]})
        text = "Смотри!\n" + scenes.to_text(scene)
        self.assertIn("Когда: 22:30 (пн, пт)", text)
        self.assertEqual(scenes.from_text(text), scene)
        with self.assertRaises(scenes.Bad):
            scenes.from_text("Сценарий Jarvis «Подарок»\n1. удали папку загрузки")
        with self.assertRaises(scenes.Bad):
            scenes.from_text("просто сообщение")

    def test_schedule_runs_once_and_not_after_sleep(self):
        scenes.save({"name": "утро", "steps": ["тише"], "at": "09:00", "days": [0]})  # понедельник
        done, monday = {}, datetime(2026, 12, 28, 9, 0, 10)
        self.assertEqual(len(scenes.due(monday, done)), 1)
        self.assertEqual(scenes.due(monday.replace(second=40), done), [])
        self.assertEqual(scenes.due(monday.replace(hour=11), {}), [])
        self.assertEqual(scenes.due(monday.replace(day=29), {}), [])


class ConnectorTests(Base):
    def setUp(self):
        super().setUp()
        self.talk = connectors.Connectors()

    def test_calendar(self):
        self.fake.replies["/c.ics"] = (200, "text/calendar", "BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:1\nDTSTART:20261228T150000\nRRULE:FREQ=WEEKLY\n"
                                       "SUMMARY:Созвон\nLOCATION:Офис\nEND:VEVENT\nEND:VCALENDAR")
        self.assertIn("Событий в календаре: 1", connectors.add("calendar", "Работа", self.fake.url + "/c.ics", remind=True))
        events, warning = connectors.day_events(date(2027, 1, 4))
        self.assertEqual([connectors.say_event(e) for e in events], ["15:00 — Созвон, Офис"])
        self.assertEqual(warning, "")
        done = set()
        self.assertEqual(connectors.upcoming(datetime(2027, 1, 4, 14, 51), done), ["Через 9 мин: Созвон."])
        self.assertEqual(connectors.upcoming(datetime(2027, 1, 4, 14, 52), done), [])
        self.assertIn("15:00", connectors._next_event(datetime(2027, 1, 4, 9)))
        self.assertNotIn("/c.ics", json.dumps(connectors.state()))  # закрытая ссылка — тот же ключ

    def test_calendar_rules(self):
        c = ical.Calendar("BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:1\nDTSTART:20260130T100000\nRRULE:FREQ=MONTHLY;BYDAY=-1FR;UNTIL=20260731T100000\n"
                          "EXDATE:20260424T100000\nSUMMARY:Итоги\nEND:VEVENT\nBEGIN:VEVENT\nUID:1\nRECURRENCE-ID:20260529T100000\n"
                          "DTSTART:20260528T120000\nSUMMARY:Итоги раньше\nEND:VEVENT\nEND:VCALENDAR")
        for day, want in ((date(2026, 6, 26), ["Итоги"]), (date(2026, 6, 19), []), (date(2026, 4, 24), []), (date(2026, 5, 29), []),
                          (date(2026, 5, 28), ["Итоги раньше"]), (date(2026, 7, 31), ["Итоги"]), (date(2026, 8, 28), [])):
            self.assertEqual([e["title"] for e in c.on(day)], want, day)

    def test_smart_home(self):
        states = [{"entity_id": i, "state": s, "attributes": a} for i, s, a in (
            ("light.kitchen", "off", {"friendly_name": "Лампа Кухня"}), ("light.hall", "off", {"friendly_name": "Лампа Коридор"}),
            ("lock.door", "locked", {"friendly_name": "Замок Кухня"}), ("media_player.k", "off", {"friendly_name": "Музыка кухня"}),
            ("sensor.t", "21.5", {"friendly_name": "Спальня температура", "unit_of_measurement": "°C"}))]
        self.fake.replies["/api/states"] = (200, "application/json", states)
        self.fake.replies["/api/services/homeassistant/turn_on"] = (200, "application/json", [])
        connectors.add("home", "Дом", self.fake.url, KEY)
        self.assertEqual(self.talk.handle("voice", "Включи свет на кухне"), "Включил: Лампа Кухня.")
        self.assertEqual(self.fake.seen[-1][2], {"entity_id": "light.kitchen"})
        self.assertEqual(self.fake.seen[-1][1]["Authorization"], "Bearer " + KEY)
        self.assertIn("Какой именно", self.talk.handle("voice", "включи свет"))
        self.assertEqual(self.talk.handle("voice", "какая температура в спальне"), "Спальня температура: 21.5 °C.")
        for other in ("включи музыку", "выключи замок на кухне", "включи ютуб", "какая погода", "тише"):
            self.assertIsNone(self.talk.handle("voice", other), other)

    def test_dead_smart_home_does_not_slow_every_phrase(self):
        self.fake.replies["/api/states"] = (200, "application/json", [])
        connectors.add("home", "Дом", self.fake.url, KEY)
        connectors._cache.clear()
        with patch.object(outside, "request", side_effect=outside.Failed("нет")) as request:
            for _ in range(3):
                self.assertIsNone(self.talk.handle("voice", "включи музыку"))
        self.assertEqual(request.call_count, 1)

    def test_webhook(self):
        self.fake.replies["/hook"] = lambda body, headers: (200, "application/json", {"reply": "Записал " + body["text"]})
        with self.assertRaises(outside.Failed):
            connectors.add("webhook", "Расходы", self.fake.url + "/hook", phrase="открой")
        connectors.add("webhook", "Расходы", self.fake.url + "/hook", phrase="Запиши расход")
        self.assertEqual(self.talk.handle("app", "Запиши расход: Кофе 25000"), "Записал Кофе 25000")
        self.assertEqual(self.talk.handle("app", "пожалуйста, запиши расход Такси, 30 000"), "Записал Такси, 30 000")
        self.assertIsNone(self.talk.handle("app", "запиши расходы на бумаге"))

    def mcp(self, tools_list, stream=False):
        calls = []

        def answer(body, headers):
            if "id" not in body:
                return 202, "text/plain", ""
            result = {"initialize": {"protocolVersion": "2025-06-18"}, "tools/list": {"tools": tools_list},
                      "tools/call": {"content": [{"type": "text", "text": "Готово: 3 записи"}]}}[body["method"]]
            if body["method"] == "tools/call":
                calls.append(body["params"])
            message = {"jsonrpc": "2.0", "id": body["id"], "result": result}
            return (200, "text/event-stream", ": ping\n\ndata: " + json.dumps(message) + "\n\n") if stream else (200, "application/json", message)
        self.fake.replies["/mcp"] = answer
        return calls

    def test_mcp_reads_at_once_but_asks_before_changing(self):
        fields = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}
        for stream in (False, True):
            connectors._store([])
            calls = self.mcp([{"name": "search", "inputSchema": fields, "annotations": {"readOnlyHint": True}},
                              {"name": "create", "inputSchema": fields}], stream)
            connectors.add("mcp", "Заметки", self.fake.url + "/mcp", KEY)
            with patch.object(offline, "pilot_step", return_value={"tool": "search", "arguments": {"text": "план"}}):
                self.assertEqual(self.talk.handle("app", "через Заметки найди план"), "Готово: 3 записи")
            with patch.object(offline, "pilot_step", return_value={"tool": "create", "arguments": {"text": "молоко"}}):
                self.assertIn("text: молоко). Выполнить?", self.talk.handle("app", "через заметки, запиши молоко"))
                self.assertEqual(len(calls), 1)
                self.assertIsNone(self.talk.handle("voice", "да"))  # подтвердить можно только там, где просили
                self.assertEqual(self.talk.handle("app", "Да"), "Готово: 3 записи")
                self.assertEqual(calls[-1], {"name": "create", "arguments": {"text": "молоко"}})
                self.talk.handle("app", "через заметки запиши хлеб")
                self.assertIn("не выполняю", self.talk.handle("app", "нет"))
            with patch.object(offline, "pilot_step", return_value={"tool": "none", "arguments": {}}):
                self.assertIn("Не нашёл", self.talk.handle("app", "через заметки спой"))
            self.assertEqual(len(calls), 2)

    def test_broken_service_is_explained(self):
        self.fake.replies["/mcp"] = (401, "application/json", {})
        with self.assertRaisesRegex(outside.Failed, "вход"):
            connectors.add("mcp", "Заметки", self.fake.url + "/mcp")
        self.assertEqual(connectors.state(), [])


class PageTests(Base):
    def setUp(self):
        super().setUp()
        self.address, _, self.code = hub_page.address().partition("/#")
        self.host = self.address.removeprefix("http://")

    def post(self, name, body, session="", **headers):
        conn = http.client.HTTPConnection(self.host, timeout=5)
        self.addCleanup(conn.close)
        base = {"Content-Type": "application/json", "Origin": self.address, "X-Jarvis": session, **headers}
        conn.request("POST", "/api/" + name, json.dumps(body), {k: v for k, v in base.items() if v is not None})
        r = conn.getresponse()
        return r.status, json.loads(r.read())

    def test_code_works_once_and_strangers_get_nothing(self):
        self.assertEqual(self.post("state", {})[0], 403)
        self.assertEqual(self.post("login", {"code": "guess"})[0], 403)
        status, got = self.post("login", {"code": self.code})
        self.assertEqual(status, 200)
        self.assertEqual(self.post("login", {"code": self.code})[0], 403)
        session = got["session"]
        self.assertEqual(self.post("state", {}, session)[0], 200)
        for headers in ({"Origin": "https://evil.example"}, {"Origin": None}, {"Host": "evil.example"}, {"Content-Type": "text/plain"}):
            self.assertEqual(self.post("state", {}, session, **headers)[0], 400, headers)

    def test_page_does_not_show_secrets(self):
        self.ai()
        self.fake.replies["/hook"] = (200, "text/plain", "")
        connectors.add("webhook", "Расходы", self.fake.url + "/hook", KEY, phrase="запиши расход")
        session = self.post("login", {"code": self.code})[1]["session"]
        data = json.dumps(self.post("state", {}, session)[1], ensure_ascii=False)
        self.assertNotIn(KEY, data)
        self.assertNotIn("/hook", data)
        self.assertIn("Расходы", data)

    def test_errors_do_not_leak(self):
        session = self.post("login", {"code": self.code})[1]["session"]
        with patch.dict(hub_page.ACTIONS, {"state": lambda d: 1 / 0}), patch.object(hub_page, "log"):
            self.assertEqual(self.post("state", {}, session)[1], {"error": "Не получилось. Попробуйте ещё раз."})
        self.assertIn("error", self.post("scene_save", {"name": "вечер", "steps": "удали файлы"}, session)[1])

    def test_page_has_strict_policy(self):
        conn = http.client.HTTPConnection(self.host, timeout=5)
        self.addCleanup(conn.close)
        conn.request("GET", "/")
        r = conn.getresponse()
        policy, page = r.headers["Content-Security-Policy"], r.read().decode()
        self.assertIn("default-src 'none'", policy)
        self.assertNotIn("NONCE", page)
        self.assertIn(policy.split("'nonce-")[1].split("'")[0], page)


def _answer(name, data):
    try:
        return hub_page.ACTIONS[name](data)
    except outside.Failed as exc:
        return {"error": str(exc)}


class SetupTests(unittest.TestCase):
    def test_page_state_has_every_section(self):
        import hotkeys

        with tempfile.TemporaryDirectory() as folder, patch.object(hotkeys, "FILE", Path(folder) / "hotkeys.json"):
            state = hub_page.ACTIONS["state"]({})
            self.assertEqual(state["keys"]["dictation"]["label"], "Ctrl + Alt + D")
            self.assertIn("error", _answer("key_add", {"keys": "ctrl+c", "do": "пауза"}))
            self.assertIn("Готово", _answer("key_add", {"keys": "ctrl+alt+m", "do": "пауза"})["text"])
        for part in ("ai", "connectors", "scenes", "subs", "journal", "bot"):
            self.assertIn(part, state)

    def test_opens_once_and_only_for_a_newcomer(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(hub_page, "MARK", Path(folder) / "setup.json"), patch.object(hub_page, "show", return_value="Открыл") as show, \
                patch.object(facts, "settings", return_value={"online": True, "city": None}):
            hub_page.first_time()
            hub_page.first_time()
            show.assert_called_once()
        ready = type("Bot", (), {"manage": lambda self, *a: {"text": "@my_bot · принимает"}})()
        with tempfile.TemporaryDirectory() as folder, patch.object(hub_page, "MARK", Path(folder) / "setup.json"), patch.object(hub_page, "show") as show, \
                patch.object(facts, "settings", return_value={"online": True, "city": {"name": "Ташкент"}}), patch.object(hub_page, "BOT", ready):
            hub_page.first_time()
            show.assert_not_called()

    def test_phrases(self):
        import hub

        for text in ("настрой джарвиса", "Джарвис, как тебя настроить?", "помоги настроить", "начать настройку", "настроить", "как все настроить"):
            self.assertTrue(hub.SETUP.fullmatch(quick.clean(text)), text)
        for text in ("настрой яркость", "настрой громкость на 30", "как настроить роутер", "настройки", "открой настройки"):
            self.assertFalse(hub.SETUP.fullmatch(quick.clean(text)), text)


if __name__ == "__main__":
    unittest.main()
