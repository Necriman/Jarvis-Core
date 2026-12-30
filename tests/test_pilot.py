"""Проверка Пилота без сети, системного ввода, микрофона и реальных снимков."""
import json
import threading
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

import brain
import config
import offline
import pilot
import quick
import tools
from pilot import Halt, Item, Pilot, Step, Task, View

OPEN = View(1, 1, "explorer", "Проводник", (Item("Button", "Сортировка", (0, 0, 100, 40)),))
EDIT = Item("Document", "Редактор", (0, 20, 400, 120), "edit", True)
NOTE = View(2, 2, "notepad", "Без имени — Блокнот", (EDIT,))
SEND = Item("Button", "Отправить", (20, 40, 140, 80), "send")
CHAT = View(3, 3, "telegram", "Тестовый чат", (SEND,))
FINISHED = replace(CHAT, items=())
CALC = View(4, 4, "calculatorapp", "Калькулятор", (Item("Text", "Ноль", (10, 20, 100, 80), "CalculatorResults"),))


class Desktop:
    def __init__(self, *views):
        self.views = list(views)
        self.actions = []
        self.moved = False
        self.looks = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def interrupted(self):
        return self.moved

    def view(self, visual=False):
        self.looks.append(visual)
        return self.views[0]

    def act(self, view, step, guard):
        guard()
        self.actions.append(step)
        if len(self.views) > 1:
            self.views.pop(0)


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(config, "SPEAKER_PROFILE", Path(__file__)))
        self.enterContext(patch.object(config, "OLLAMA_MODEL", "qwen3.5:2b"))
        self.api = self.enterContext(patch.object(offline, "_api", side_effect=AssertionError("unexpected network")))
        self.service = self.enterContext(patch.object(offline, "_service", return_value={
            "models": [{"name":"qwen3.5:2b"}]}))
        self.pc = Desktop(CHAT, FINISHED)
        self.plan = Mock(return_value=Step("click", "1"))
        self.p = Pilot(desktop=lambda: self.pc, planner=self.plan)
        self.enterContext(patch.object(self.p.abort, "wait", return_value=False))

    def say(self, text):
        return self.p.handle("voice", text)

    def ask_send(self):
        reply = self.say("Пилот, нажми кнопку Отправить.")
        self.assertIn("подтверждаю действие", reply)
        self.assertEqual(self.pc.actions, [])
        self.assertTrue(self.p.pending)

    def test_mode_owner_required_and_expires(self):
        with patch.object(config, "SPEAKER_PROFILE", Path(__file__).with_suffix(".missing")):
            self.assertIn("Мой голос", self.say("Включи режим пилота"))
        self.assertFalse(self.p.active())
        self.assertIn("включён", self.say("Включи режим пилота."))
        self.assertTrue(self.p.routing("voice", "Открой блокнот"))
        self.p.until = -1
        self.assertFalse(self.p.routing("voice", "Открой блокнот"))
        self.assertIn("выключен", self.say("выйди из режима пилота"))
        self.plan.assert_not_called()

    def test_confirmation_only_once_after_same_voice_channel(self):
        self.ask_send()
        self.p.handle("telegram:42", "Подтверждаю действие")
        self.p.handle("app", "Подтверждаю действие")
        self.assertFalse(self.pc.actions)
        self.assertIn("Нажал", self.say("Подтверждаю действие."))
        self.assertEqual(self.pc.actions, [Step("click", "1")])
        self.assertIn("Нет актуального", self.say("Подтверждаю действие."))
        self.plan.assert_called_once()

    def test_cancel_yes_timeout(self):
        for answer in ("да", "отмена", "нет", "пожалуй"):
            self.ask_send()
            self.say(answer)
            self.assertIsNone(self.p.pending)
            self.assertFalse(self.pc.actions)
        self.ask_send()
        self.p.pending.expires = -1
        self.assertIn("Нет актуального", self.say("Подтверждаю действие"))
        self.assertFalse(self.pc.actions)

    def test_no_retarget_after_confirmation(self):
        for changed in (replace(CHAT, hwnd=88), replace(CHAT, title="Чужой чат"),
                        replace(CHAT, items=(SEND, Item("Text", "Другая сумма", (0,0,10,15)))),
                        replace(CHAT, items=(replace(SEND, box=(0,0,10,15)),)),
                        replace(CHAT, items=(replace(SEND, label="Удалить"),))):
            self.pc = Desktop(CHAT)
            self.ask_send()
            self.pc.views = [changed]
            self.assertIn("отменено", self.say("Подтверждаю действие"))
            self.assertFalse(self.pc.actions)

    def test_abort_while_model_running(self):
        def stop(*_):
            self.p.stop()
            return Step("press","ctrl+t")
        self.p.planner = stop
        self.say("Включи режим пилота")
        self.assertIn("Остановил", self.say("Давай новую вкладку"))
        self.assertFalse(self.pc.actions)
        self.assertFalse(self.p.active())

    def test_mouse_takeover(self):
        self.pc.moved = True
        self.assertIn("Остановил", self.say("Пилот, открой сайт"))
        self.plan.assert_not_called()
        self.assertFalse(self.pc.actions)

    def test_multistep_reads_each_screen_and_checks_real_text(self):
        self.pc = Desktop(OPEN, NOTE, replace(NOTE, edit_text="Привет мир"))
        self.plan.side_effect = [Step("open", "блокнот"), Step("type", "Привет мир")]
        reply = self.say("Пилот, открой блокнот и напиши Привет мир")
        self.assertEqual(reply, "Текст введён.")
        self.assertFalse(self.p.active())
        self.assertEqual(self.pc.actions, [Step("open","блокнот"), Step("type","Привет мир")])
        self.assertEqual(len(self.pc.looks),3)
        self.assertEqual(self.plan.call_args_list[1].args[0], NOTE)

    def test_cannot_type_in_unexpected_window(self):
        self.pc = Desktop(OPEN, replace(NOTE, process="other", title="Другое окно"))
        self.plan.side_effect = [Step("open","блокнот"), Step("type","Секрет")]
        self.assertIn("на переднем плане",self.say("Пилот, открой блокнот и напиши Секрет"))
        self.assertEqual(self.pc.actions,[Step("open","блокнот")])

    def test_password_shell_file_and_unsafe_keys_blocked(self):
        for view, step in [(replace(NOTE, protected=True), Step("type","пример")),
                           (replace(NOTE, process="cmd"), Step("type","пример")),
                           (replace(NOTE, title="PowerShell"), Step("press","enter")),
                           (CHAT, Step("type","пример")), (OPEN, Step("press","win+r")),
                           (OPEN, Step("open","file:///something")), (OPEN, Step("open","cmd.exe")),
                           (OPEN, Step("open","javascript:alert")), (OPEN, Step("search","чужие данные")),
                           (NOTE, Step("type","строка\nотправить")), (NOTE, Step("calculate","12+30"))]:
            with self.subTest(step=step), self.assertRaises(Halt):
                pilot.check(view, step, "введи пример")
        self.assertIn("без секретных", self.say("Пилот, введи пароль"))
        self.plan.assert_not_called()

    def test_no_duplicate_or_false_success(self):
        self.pc = Desktop(NOTE)
        self.plan.return_value = Step("type", "Привет")
        self.assertIn("проверить не удалось", self.say("Пилот, введи Привет"))
        self.assertEqual(len(self.pc.actions), 1)
        self.plan.return_value = Step("done","Готово")
        self.assertIn("не выполнял", self.say("Пилот, сделай что-нибудь"))

    @unittest.skipUnless(sys.platform == "win32", "Windows desktop integration")
    def test_overlay_blocks_physical_click(self):
        import pilot_windows as native
        pc = native.Windows()
        pc.pointer = (0, 0)
        pc.foreground = lambda: CHAT.hwnd
        pc.ui = Mock()
        hit = Mock(CurrentIsPassword=False, CurrentBoundingRectangle=native.w.RECT(*SEND.box),
                   CurrentName="Всплывающее меню", CurrentControlType=50000)
        pc.ui.ElementFromPoint.return_value = hit
        pc.roles = {50000: "Button"}
        pc.ui.ControlViewWalker.GetParentElement.return_value = None
        with patch.object(native, "user") as user, patch.object(native, "_send") as send, \
             patch.object(tools, "point_cursor") as point, patch.object(native, "_mods_down", return_value=False):
            user.GetAncestor.return_value = CHAT.hwnd
            with self.assertRaises(Halt):
                pc._mouse(CHAT, Step("click","1"), SEND, lambda: None)
            send.assert_not_called()
            point.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Windows desktop integration")
    def test_unicode_without_clipboard_or_enter(self):
        import pilot_windows as native
        message = "Проверяю текст для Джарвиса 42 🕐"
        chunks = []
        check = Mock()
        with patch.object(native, "_send", side_effect=chunks.extend):
            native._unicode(message, check)
        self.assertEqual(check.call_count, 2)
        self.assertTrue(all(p.data.key.flags == 4 and p.data.key.vk == 0 for p in chunks[::2]))
        self.assertTrue(all(p.data.key.flags == 6 for p in chunks[1::2]))
        raw = b"".join(p.data.key.scan.to_bytes(2, "little") for p in chunks[::2])
        self.assertEqual(raw.decode("utf-16-le"), message)

    def test_retry_limit_and_visual_request(self):
        self.plan.side_effect = [Step("look"), Step("wait"), Step("wait"), Step("wait")]
        self.assertIn("прогресса",self.say("Пилот, разберись с окном"))
        self.assertEqual(self.pc.looks,[False, True, True, True])
        self.assertEqual(len(self.pc.actions),0)

    def test_calculator_requires_real_display(self):
        self.pc = Desktop(OPEN, CALC, replace(CALC, items=(replace(CALC.items[0], label="Показано 42"),)))
        self.plan.side_effect = [Step("open","калькулятор"), Step("calculate","12+30")]
        self.assertEqual(self.say("Пилот, открой калькулятор и посчитай двенадцать плюс тридцать"),"Показано 42")
        with self.assertRaises(Halt):
            pilot.check(CALC, Step("calculate","7*9"),"посчитай 12 плюс 30")

    def test_structured_local_only(self):
        self.api.side_effect = None
        self.api.return_value = {"message":{"content":json.dumps({"action":"click","value":"1"})}}
        self.assertEqual(pilot.decide(CHAT, Task("Нажми кнопку Отправить")), Step("click","1"))
        payload = self.api.call_args.args[1]
        self.assertEqual(payload["model"],"qwen3.5:2b")
        self.assertFalse(payload["think"])
        self.assertFalse(payload["format"]["additionalProperties"])
        self.assertNotIn("tools", payload)

    def test_brain_intercepts_pilot_before_all_providers(self):
        with patch.object(tools,"warm_start_apps"):
            b = brain.Brain()
        b.pilot = self.p
        self.p.planner = pilot.decide
        self.service.return_value = {"models":[{"name":"qwen3.5:2b","remote_host":"remote"}]}
        with patch.object(quick, "try_handle") as fast:
            reply = b.ask("voice","Пилот, открой блокнот")
            self.assertIn("остановился", reply)
            self.assertIn("голосом", b.ask("telegram:24","Включи пилот"))
            b.pilot.running.set()
            self.assertIn("управляет", b.ask("app","открой блокнот"))
            self.assertIn("выключен", b.ask("app","Стоп"))
            fast.assert_not_called()
        self.api.assert_not_called()

    def test_voice_stop_during_work(self):
        import halt
        import listener
        import queue
        m = listener.Listener.__new__(listener.Listener)
        m._q, m._wake_words = queue.Queue(), ["джарвис"]
        for _ in range(3):
            m._q.put(b"audio")
        m._wake_audio = lambda audio: audio
        self.p.running.set()
        rec = Mock()
        rec.AcceptWaveform.return_value = False
        rec.PartialResult.return_value = json.dumps({"partial":"стоп"})  # пилот водит мышью: имя не нужно
        m._stop_rec, m._barge_reset, finished = rec, Mock(), threading.Event()
        m.on_stop = lambda: (self.p.stop(), finished.set())
        with halt.command():
            m.watch_stop(finished, True)
        self.assertTrue(self.p.abort.is_set())


if __name__ == "__main__":
    unittest.main()
