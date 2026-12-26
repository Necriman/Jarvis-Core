"""Команды и локальная модель без запуска программ, камеры и сети."""
import unittest
from unittest.mock import patch

import brain
import offline
import screen_reader
import timers
import tools


class LocalBuildTests(unittest.TestCase):
    def setUp(self):
        with patch.object(tools, 'warm_start_apps'):
            self.agent = brain.Brain()
        self.call = self.enterContext(patch.object(offline, '_api', side_effect=AssertionError('network')))
        self.models = self.enterContext(patch.object(offline, '_service', return_value={
            'models': [{'name': 'qwen3.5:2b'}]}))
        self.enterContext(patch.object(offline.config, 'OLLAMA_MODEL', 'qwen3.5:2b'))

    def test_local_first(self):
        now = self.agent.ask("voice", "Который час?")
        self.assertIn("Сейчас", now)
        self.assertEqual(self.agent.ask("voice", "Повтори"), now)
        self.call.assert_not_called()

    def test_tomorrow_is_a_local_reminder(self):
        with patch.object(timers, 'add') as add:
            self.assertIn("Напомню", self.agent.ask("app", "Напомни завтра в 10 купить хлеб"))
            self.assertEqual(add.call_args.args[1], "купить хлеб")
        self.call.assert_not_called()

    def test_no_remote_model(self):
        self.models.return_value["models"][0]["remote_host"] = "remote"
        self.assertIsNone(offline.answer("Объясни радугу"))
        self.call.assert_not_called()

    def test_ocr_without_model(self):
        with patch.object(screen_reader, "read", return_value="Проверка") as reader:
            self.assertEqual(self.agent.ask("app", "Прочитай экран"), "Проверка")
            reader.assert_called_once()
        self.call.assert_not_called()

    def test_local_chat(self):
        self.call.side_effect = None
        self.call.return_value = {"message": {"content": "Свет рассеивается."}}
        self.assertEqual(self.agent.ask("app", "Почему небо синее?"), "Свет рассеивается.")
        self.assertEqual(self.call.call_args.args[0], "chat")
        self.assertNotIn("tools", self.call.call_args.args[1])

    def test_no_external_handlers(self):
        self.assertFalse(set(tools.HANDLERS) & {"telegram_send", "mail_search", "run_powershell", "send_files"})
