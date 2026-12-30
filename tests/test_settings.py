"""Настройки прямо в окне: разделы открываются, кнопки шлют службе верные действия, служба отвечает словами."""
import json
import threading
import time
import tkinter as tk
import unittest
import urllib.request
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import customtkinter as ctk

import api
import desktop_settings
import hotkeys
import hub_page
import outside
import own_ai


def state(**changes):
    services = {k: {"name": v[0], "keys": v[2]} for k, v in own_ai.PROVIDERS.items()}
    return {"bot": "Бот не подключён.", "link": "", "daily": {"news": {"at": "09:00", "about": "спорт"}}, "facts": {"online": True, "city": "Ташкент"},
            "ai": {"ready": False, "provider": "", "model": "", "mode": next(iter(own_ai.MODES)), "base": "", "limit": 100, "used": 0, "problem": "",
                   "providers": services, "modes": own_ai.MODES},
            "keys": {"available": True, "dictation": {"keys": "ctrl+alt+d", "label": "Ctrl + Alt + D", "busy": False},
                     "items": [{"id": "k1", "keys": "f9", "label": "F9", "do": "пауза", "busy": False}]},
            "connectors": [{"id": "c1", "name": "Дом", "kind_name": "Умный дом", "host": "ha.local", "info": ""}],
            "scenes": [{"name": "работа", "steps": ["открой хром", "скажи привет"], "at": "09:00", "days": [0, 1], "share": "код"}],
            "subs": [{"id": "s1", "kind": "send", "text": "новости в 9"}], "journal": [{"to": "cbu.uz", "n": 1, "kind": "Справка", "text": "курс", "t": 1}], **changes}


class App(ctk.CTk):
    """Вместо окна Jarvis: записывает, что просили у службы."""

    def __init__(self):
        super().__init__()
        self.calls, self.answers, self.now = [], {}, state()
        self.preferences = MagicMock()
        self.speak_var, self.island_var, self.overlay_var, self.motion_var = (tk.BooleanVar(self, value=False) for _ in range(4))
        for name in ("_voice_selection_changed", "_cycle_voice", "_apply_selected", "_preview_selected", "_speaker_dialog", "_save_preference",
                     "_toggle_overlay", "_toggle_motion", "show_voices"):
            setattr(self, name, MagicMock())

    def _session_request(self, path, body, callback, timeout=0):
        if body["name"] != "state":
            self.calls.append((body["name"], body["data"]))
        callback(self.now if body["name"] == "state" else self.answers.get(body["name"], {"text": "Готово."}))


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = App()
        cls.app.geometry("900x700+0+0")
        cls.view = desktop_settings.SettingsView(cls.app, cls.app)
        cls.view.pack(fill="both", expand=True)
        cls.app.update()

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()

    def setUp(self):
        self.app.calls.clear()
        self.app.answers.clear()
        self.app.now = state()

    def open(self, tab):
        self.view.open(tab)
        self.app.update()
        return self.view.pages[tab].frame

    def all(self, root, kind):
        found = [root] if isinstance(root, kind) else []
        for child in root.winfo_children():
            found += self.all(child, kind)
        return found

    def press(self, root, text):
        next(b for b in self.all(root, ctk.CTkButton) if b.cget("text") == text and b.winfo_manager()).invoke()
        self.app.update()

    def write(self, root, number, text):
        field = [e for e in self.all(root, ctk.CTkEntry)][number]
        field.delete(0, "end")
        field.insert(0, text)

    def test_every_section_opens_with_and_without_data(self):
        for data in (state(), state(daily={}, subs=[], scenes=[], connectors=[], journal=[], facts={"online": False, "city": ""},
                                    bot="Найден @x_bot", link="https://t.me/x_bot?start=1", phone={"name": "", "remote": ""}, restart=True)):
            self.app.now = data
            for tab, _name, _glyph in desktop_settings.SECTIONS:
                with self.subTest(tab):
                    self.assertTrue(self.open(tab).winfo_children())
        self.view.open("чужое")
        self.assertEqual(self.view.tab, "start")

    def test_city_and_daily(self):
        page = self.open("start")
        self.write(page, 0, "Самарканд")
        self.press(page, "Сохранить")
        self.assertEqual(self.app.calls[-1], ("facts", {"online": True, "city": "Самарканд"}))
        switches = self.all(page, ctk.CTkSwitch)
        switches[0].toggle()
        self.assertEqual(self.app.calls[-1], ("daily", {"kind": "brief", "on": True, "at": "08:00", "about": ""}))
        switches[1].toggle()
        self.assertEqual(self.app.calls[-1], ("daily", {"kind": "news", "on": False, "at": "09:00", "about": "спорт"}))

    def test_token_is_sent_once_and_wiped(self):
        page = self.open("bot")
        self.write(page, 0, "123:ключ")
        self.press(page, "Подключить")
        self.assertEqual(self.app.calls, [("bot", {"action": "connect", "token": "123:ключ"})])
        self.assertEqual(self.all(page, ctk.CTkEntry)[0].get(), "")

    def test_subscription_keeps_text_until_added(self):
        page = self.open("sub")
        self.app.answers["sub_add"] = {"text": "Не понял время.", "added": False}
        self.write(page, 0, "присылай новости")
        self.press(page, "Добавить")
        self.assertEqual(self.all(page, ctk.CTkEntry)[0].get(), "присылай новости")
        self.app.answers["sub_add"] = {"text": "Добавил.", "added": True}
        self.press(page, "Добавить")
        self.assertEqual(self.all(page, ctk.CTkEntry)[0].get(), "")
        self.press(page, "Убрать")
        self.assertEqual(self.app.calls[-1], ("sub_remove", {"id": "s1"}))

    def test_own_ai(self):
        page = self.open("ai")
        self.write(page, 1, "sk-1")
        self.press(page, "Подключить")
        self.assertEqual(self.app.calls, [])  # сначала нужна модель
        self.app.answers["ai_models"] = {"models": ["m1", "m2"]}
        self.press(page, "Показать модели")
        self.press(page, "Подключить")
        first = next(iter(own_ai.PROVIDERS))
        self.assertEqual(self.app.calls[0], ("ai_models", {"provider": first, "key": "sk-1", "base": ""}))
        self.assertEqual(self.app.calls[1], ("ai_connect", {"provider": first, "key": "sk-1", "base": "", "model": "m1", "mode": next(iter(own_ai.MODES)),
                                                            "limit": 100}))
        self.assertEqual(self.all(page, ctk.CTkEntry)[1].get(), "")

    def test_error_is_shown_and_button_returns(self):
        page = self.open("web")
        self.app.answers["facts"] = {"error": "Не нашёл такой город."}
        self.press(page, "Сохранить")
        self.assertEqual(self.view.note.cget("text"), "Не нашёл такой город.")
        self.assertTrue(any(b.cget("text") == "Сохранить" and b.cget("state") == "normal" for b in self.all(page, ctk.CTkButton)))

    def test_scene_edit_and_delete_needs_two_presses(self):
        page = self.open("sc")
        self.press(page, "Изменить")
        self.press(page, "Сохранить")
        self.assertEqual(self.app.calls, [("scene_save", {"name": "работа", "steps": "открой хром\nскажи привет", "at": "09:00", "days": [0, 1], "old": "работа"})])
        self.press(page, "Удалить")
        self.assertEqual(len(self.app.calls), 1)
        self.press(page, "Точно?")
        self.assertEqual(self.app.calls[-1], ("scene_delete", {"name": "работа"}))

    def test_connector_kinds(self):
        page = self.open("con")
        self.press(page, "Умный дом")
        self.press(page, "Подключить")
        name, data = self.app.calls[-1]
        self.assertEqual((name, data["kind"], data["name"]), ("connector_add", "home", "Дом"))

    def test_typing_survives_unchanged_state(self):
        page = self.open("sub")
        self.write(page, 0, "черновик")
        self.view.refresh()
        self.app.update()
        self.assertEqual(self.all(page, ctk.CTkEntry)[0].get(), "черновик")

    def test_combo_is_recorded(self):
        page, done = self.view.pages.get("keys") or (self.open("keys"), self.view.pages["keys"])[1], []
        box = self.view.combo(page, page.frame, done.append)
        box.pack()
        self.open("keys")
        box.focus_force()
        self.app.update()
        box.invoke()
        with patch.object(hotkeys.ctypes.windll.user32, "GetAsyncKeyState", lambda code: 0x8000 if code in hotkeys.MODS["ctrl"][1] else 0):
            box.event_generate("<KeyPress>", keysym="F9")
            self.app.update()
        self.assertEqual(done, ["ctrl+f9"])
        self.assertEqual(box.cget("text"), "Ctrl + F9")
        box.destroy()

    def test_clock(self):
        for text, want in (("8", "08:00"), ("8.30", "08:30"), ("0830", "08:30"), (" 21:05 ", "21:05"), ("25", ""), ("8:70", ""), ("утром", "")):
            self.assertEqual(desktop_settings.clock(text), want, text)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.brain, cls.tts = MagicMock(), MagicMock()
        cls.brain.pilot.running = threading.Event()
        with patch.object(api, "PORT", 0), patch.object(api, "TOKEN_FILE", MagicMock()):
            cls.api = api.Api(cls.brain, cls.tts, MagicMock())
            cls.server = cls.api.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        hub_page.WINDOW = None
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, path, body=None):
        with patch.object(api, "PORT", self.port):
            request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", None if body is None else json.dumps(body).encode(),
                                             {"X-Jarvis-Token": self.api.token, "Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=5) as reply:
                return json.loads(reply.read())

    def test_settings_action(self):
        with patch.dict(hub_page.ACTIONS, {"facts": lambda data: {"text": data["city"]}}):
            self.assertEqual(self.call("/hub/api", {"name": "facts", "data": {"city": "Бухара"}}), {"text": "Бухара"})
        self.assertIn("error", self.call("/hub/api", {"name": "нет такого"}))

    def test_errors_do_not_leak(self):
        def fail(kind):
            def action(_data):
                raise kind("ключ sk-secret")
            return action
        with patch.dict(hub_page.ACTIONS, {"facts": fail(ValueError)}), self.assertLogs("jarvis", "WARNING") as log:
            self.assertNotIn("secret", str(hub_page.call("facts", {})) + str(log.output))
        with patch.dict(hub_page.ACTIONS, {"facts": fail(outside.Failed)}):
            self.assertIn("error", hub_page.call("facts", {}))

    def test_stop(self):
        with patch.object(api.halt, "stop") as stop:
            self.assertEqual(self.call("/stop", {}), {"ok": True})
        stop.assert_called_once()
        self.tts.hush.assert_called()

    def test_settings_open_in_running_window(self):
        with patch.dict("sys.modules", tray=MagicMock()) as mods:
            import tray
            self.api.seen = 0.0
            self.assertIn("Открыл", hub_page.show("keys"))
            tray.open_app.assert_called_once_with(tab="keys")
            self.api.seen = time.monotonic()
            hub_page.show("bot")
            tray.open_app.assert_called_once()
        self.assertEqual(self.api.want, "bot")
        self.assertIsNotNone(mods)


if __name__ == "__main__":
    unittest.main()
