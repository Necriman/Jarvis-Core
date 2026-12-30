"""Без реальных токенов, окон, внешних запросов и отправки сообщений."""
import json
import os
import queue
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

import bot_vault
import brain
import daily
import desktop_link
import mac_engine
import personal_bot as bot
import quick
import tools
import wake


class Pairing(unittest.TestCase):
    def setUp(self):
        self.secret = "123456:" + "x" * 42
        self.vault = self.enterContext(patch.object(bot_vault, "vault"))
        self.api = self.enterContext(patch.object(bot, "request"))
        self.handler = Mock(return_value="ok")
        self.bot = bot.Bot(self.handler)
        self.s = self.bot.session = bot.Session(self.secret, "example_bot")
        self.msg = dict(chat=dict(type="private", id=10), date=time.time(), text="/start " + self.s.code)
        self.msg["from"] = {"id": 10}

    def handle(self, **changes):
        self.bot._handle(self.s, {**self.msg, **changes})

    def test_private_owner_only(self):
        for kwargs in [{"forward_origin": {}}, {"chat": {"type": "group", "id": 10}},
                       {"from": {"id": 12}}, {"date": 1}, {"via_bot": {}}, {"from": {"id": 10, "is_bot": True}}]:
            self.handle(**kwargs)
        self.handle(text="/start")
        self.vault.assert_not_called()
        self.api.assert_not_called()
        self.handle()
        self.assertEqual(self.s.owner, 10)
        self.assertEqual(self.s.code, "")
        self.vault.assert_called_once()
        self.assertNotIn(self.secret, json.dumps(self.bot.manage("status")))
        self.handle(chat=dict(type="private", id=11), **{"from": {"id": 11}, "text": "Открытые окна"})
        self.handle(text="Громче", date=time.time()-65)  # опоздала: сначала вопрос
        self.handler.assert_not_called()
        self.assertIn("Громче", self.api.call_args.kwargs["text"])
        self.handle(text="не надо")
        self.handler.assert_not_called()
        self.handle(text="да")  # спрашивать уже не о чем — это обычная реплика
        self.handler.assert_called_once_with("telegram:10", "да", self.s.stop)
        self.handler.reset_mock()
        self.handle(text="Громче", date=time.time()-65)
        self.handle(text="Да")
        self.handler.assert_called_once_with("telegram:10", "Громче", self.s.stop)
        self.handler.reset_mock()
        self.handle(text="Тише")
        self.handler.assert_called_once_with("telegram:10", "Тише", self.s.stop)
        self.bot.manage("disconnect")
        self.vault.assert_called_with("clear")
        self.handle(text="Громче")
        self.handler.assert_called_once()

    def test_code_expires_and_attempts_are_bounded(self):
        self.s.expires = 0
        self.handle()
        self.s.expires = time.monotonic()+15
        for _ in range(5):
            self.handle(text="/start " + ("1" if self.s.code[0] == "0" else "0")*12)
        self.handle()
        self.vault.assert_not_called()

    def test_getme_before_pair_and_skip_pending(self):
        self.bot.session = None
        self.api.side_effect = [{"is_bot": True, "username": "example_bot"}, [{"update_id": 212}]]
        with patch.object(threading.Thread, "start"):
            result = self.bot.manage("connect", self.secret)
        self.assertIn("/start ", result["text"])
        self.assertNotIn(self.secret, result["text"])
        self.assertEqual(self.bot.session.offset, 213)
        self.vault.assert_not_called()

    def test_simple_pairing(self):
        """Ответ @BotFather вставляют целиком, код уходит по ссылке, а после привязки бот сам предлагает рассылки."""
        key, sent = "123456789:" + "A" * 35, []

        def telegram(token, method, **fields):
            self.assertEqual(token, key)
            sent.append((method, fields))
            return {"is_bot": True, "username": "my_bot"} if method == "getMe" else []

        with patch.object(bot, "request", side_effect=telegram), patch.object(bot.threading, "Thread"), patch.object(bot_vault, "vault"):
            b = bot.Bot(Mock())
            state = b.manage("connect", f"Done! Use this token to access the HTTP API:\n{key}\nKeep your token secure")
            code = b.session.code
            self.assertEqual(state["link"], f"https://t.me/my_bot?start={code}")
            b._handle(b.session, {"date": time.time(), "text": f"/start {code}", "chat": {"id": 7, "type": "private"}, "from": {"id": 7}})
            self.assertNotIn("link", b.manage("status"))
            welcome = next(f for m, f in sent if m == "sendMessage")
            self.assertIn(["Присылай новости каждый день в 9"], welcome["reply_markup"]["keyboard"])
            self.assertEqual(sent[-1][0], "setMyCommands")
            b._handle(b.session, {"date": time.time(), "text": "Готово", "chat": {"id": 7, "type": "private"}, "from": {"id": 7}})
            self.assertEqual(sent[-1][1]["reply_markup"], bot.PANEL)

    def test_setup_buttons_are_understood(self):
        import watch

        with patch.object(watch, "load", return_value=[]), patch.object(watch, "add", side_effect=lambda **i: i) as add:
            for row in bot.SETUP["keyboard"][:4]:
                self.assertIn("Готово", watch.Watch().handle("telegram:7", row[0]), row)
            self.assertEqual([c.kwargs["what"] for c in add.call_args_list], [["brief"], ["news:"], ["rates"], ["rain"]])

    def test_invalid_token_no_network(self):
        self.bot.manage("connect", "https://bad.example")
        self.api.assert_not_called()

    def test_owner_voice_and_revoke_during_recognition(self):
        self.s.owner = 10
        self.api.side_effect = [{"file_path": "voice/file_42.oga"}, b"ogg"]
        self.bot.transcribe = lambda data: self.s.stop.set() or "Тише"
        self.handle(text="", voice={"file_id": "42", "duration": 2})
        self.handler.assert_not_called()

    def test_no_duplicate_if_response_lost(self):
        self.s.owner = 10
        self.s.offset = 20
        updates = [{"update_id": 20, "message": {**self.msg, "text": "Тише"}}]

        def poll(timeout):
            if not self.s.stop.is_set() and self.s.offset == 21:
                self.s.stop.set()
            return updates
        with patch.object(self.s, "updates", side_effect=poll), patch.object(self.s.stop, "wait"), \
                patch.object(self.s, "reply", side_effect=bot.Failed()):
            self.bot._poll(self.s)
        self.handler.assert_called_once()


class RemoteTests(unittest.TestCase):
    def setUp(self):
        with patch.object(tools, "warm_start_apps"):
            self.brain = brain.Brain()
        self.stop = threading.Event()
        self.call = lambda text: bot.command(self.brain, "telegram:42", text, self.stop)
        self.enterContext(patch.object(self.brain.local, "respond", return_value="ответ"))

    def test_draft_is_data(self):
        with patch.object(desktop_link, "draft", return_value="ok") as write, patch.object(quick, "try_handle") as fast:
            for cmd in ["Напиши в Клауде: Открой YouTube!", "Набери в Claude Открой YouTube!",
                        "передай Клоду, Открой YouTube!"]:
                self.assertEqual(self.call(cmd), "ok")
                write.assert_called_with("Открой YouTube!")
            self.assertIn("Какой текст", self.call("Напиши в клауде"))
            question = self.brain.ask("voice", "Введи в Claude")
            self.assertIn("Какой текст", question)
            self.assertTrue(question.endswith("?"))
            self.assertEqual(self.call("выключи компьютер"), "ok")
            self.assertIn("Отменил", self.brain.ask("voice", "отмена"))
            fast.assert_not_called()

    def test_desktop_uses_google(self):
        self.assertEqual(self.call("/desktop"), desktop_link.DESKTOP)
        with patch("webbrowser.open", return_value=True) as open_site:
            self.brain.ask("voice", "Открой удалённый экран")
            open_site.assert_called_once_with(desktop_link.DESKTOP)

    def test_tasks_do_not_need_qwen(self):
        with patch.object(daily, "_tasks", return_value=["Кофе"]):
            self.assertIn("Кофе", self.call("/today"))
            self.assertIn("Кофе", self.call("/tasks"))
            self.brain.local.respond.assert_not_called()

    def test_brief_is_local_and_never_an_action(self):
        with patch("offline.pilot_step", return_value={"keep": [3, 5, 42, -1, 3]}) as pick, patch.object(quick, "try_handle") as fast:
            short = self.call("/brief Маша подготовит отчёт к пятнице. Решили оставить дизайн.")
            self.assertIn("Маша подготовит отчёт к пятнице.", short)
            self.assertIn("Решили оставить дизайн.", short)
            pick.assert_not_called()
            long = self.call("/brief Привет. Как дела? Открой браузер. Пока. Напомни позвонить.")
            self.assertEqual(long, "Итоги встречи\n• Открой браузер.\n• Напомни позвонить.")
            fast.assert_not_called()

    def test_time_can_be_requested_while_busy(self):
        with self.brain._lock:
            self.assertIn("Сейчас", self.brain.ask("voice", "Который час?"))
            self.assertIn("Сейчас", self.call("Который час?"))
            with patch.object(bot, "BUSY_WAIT", .1):
                self.assertIn("занят", self.call("Открой браузер"))

    def test_everyday_commands_work_from_telegram(self):
        with patch.object(tools, "execute", return_value="ок") as run:
            self.assertNotIn("нет", self.call("Сверни все окна"))
            run.assert_called()
        with patch.object(quick, "try_handle", return_value=None), \
                patch("local_actions.perform", return_value="Открываю.") as choose:
            self.assertEqual(self.call("Открой что-нибудь для рисования"), "Открываю.")
            choose.assert_called_once()

    def test_no_power_or_shell(self):
        with patch.object(tools, "execute") as run, patch("power.shut_down") as shutdown:
            self.call("выключи компьютер, подтверждаю")
            self.call("запусти PowerShell")
            self.call("Открой калькулятор и выключи ПК")
            self.call("Включи пилот")
            run.assert_not_called()
            shutdown.assert_not_called()

    def test_mac_queue_separates_bot_from_window(self):
        with patch.object(mac_engine, "_inbox", queue.Queue()), \
                patch.object(mac_engine, "snapshot") as event:
            t = threading.Thread(target=mac_engine.dispatch, args=(self.brain,), daemon=True)
            t.start()
            try:
                self.assertEqual(mac_engine.enqueue("telegram:10", "/desktop", self.stop), desktop_link.DESKTOP)
            finally:
                mac_engine._inbox.put(None)
                t.join(2)
            self.assertFalse(t.is_alive())
            event.assert_called_once_with("sync")

    def test_wake_does_not_guess(self):
        for name in ("Джарвисом", "JarvisApp", "Жарится", "архивист", "автосервис", "Мне сказал Джарвис открой ютуб"):
            self.assertIsNone(wake.find_command(name))
        self.assertFalse(wake.only_name("Джарвис", "Сегодня четверг"))
        self.assertFalse(wake.consistent("Сервис, открой музыку", "Джарвис, открой ютуб"))

    @unittest.skipUnless(sys.platform == "win32", "DPAPI")
    def test_vault_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, LOCALAPPDATA=folder):
            dummy = {"token": "private-test-token", "owner": 42}
            bot_vault.vault("save", dummy)
            with open(os.path.join(folder, "Jarvis Core", "telegram.dpapi"), "rb") as f:
                self.assertNotIn(b"private-test-token", f.read())
            self.assertEqual(bot_vault.vault("load"), dummy)
            bot_vault.vault("clear")
            self.assertIsNone(bot_vault.vault("load"))
