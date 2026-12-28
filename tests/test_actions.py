"""Действия, которые выбирает локальная Qwen: код не должен верить модели на слово."""
import unittest
from unittest.mock import patch

import local_actions
import offline
import tools


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.done = []
        for target, value in ((tools, {"execute": lambda name, args, _: self.done.append((name, args)) or "ok",
                                       "find_app": lambda name: name == "калькулятор"}),):
            for name, stub in value.items():
                p = patch.object(target, name, stub)
                p.start()
                self.addCleanup(p.stop)

    def ask(self, said, action, value=""):
        self.done.clear()
        with patch.object(offline, "pilot_step", return_value={"action": action, "value": value}) as model:
            reply = local_actions.perform(said)
        return reply, self.done[:], model.called

    def test_known_or_spoken_sites_only(self):
        for said, value, url in (("зайди на википедию", "wikipedia.org", "ru.wikipedia.org"), ("открой сайт kun.uz", "kun.uz", "kun.uz"),
                                 ("открой ютуб", "youtube", "youtube.com")):
            self.assertEqual(self.ask(said, "open_site", value)[1], [("open_url", {"url": url})], said)
        reply, done, _ = self.ask("зайди в мой банк", "open_site", "my-bank-login.com")  # адрес придумала модель
        self.assertTrue(done[0][1]["url"].startswith("google.com/search?"), done)

    def test_dangerous_requests_never_reach_the_model(self):
        for said in ("удали все файлы", "отправь маме сообщение", "выключи компьютер", "купи билет", "введи пароль",
                     "delete all files", "send a message to mom", "shut down the computer"):
            self.assertEqual(self.ask(said, "open_app", "калькулятор"), (None, [], False), said)

    def test_bad_choices_do_nothing(self):
        for said, action, value in (("сделай потише до двадцати", "timer_minutes", "20"), ("сделай потише", "volume", "5"),
                                    ("привет", "none", ""), ("привет", "format_disk", "c"), ("открой", "open_app", "")):
            self.assertEqual(self.ask(said, action, value)[:2], (None, []), said)
        with patch.object(offline, "pilot_step", side_effect=RuntimeError):
            self.assertIsNone(local_actions.perform("открой что-нибудь"))

    def test_good_choices(self):
        self.assertEqual(self.ask("хочу посчитать", "open_app", "калькулятор")[1], [("open_app", {"name": "калькулятор"})])
        self.assertEqual(self.ask("I want jazz", "youtube", "jazz")[:2], ("Включаю видео.", [("youtube_play", {"query": "jazz"})]))
        self.assertIn("%D0%BF", self.ask("bugun ob havo qanday", "google", "погода")[1][0][1]["url"])

    def test_same_answer_about_abilities(self):
        for said in ("Что ты умеешь?", "ты умеешь открывать сайты", "What can you do?"):
            self.assertEqual(local_actions.ability(said), local_actions.CAPABILITIES, said)
        self.assertIsNone(local_actions.ability("можешь открыть ютуб"))


if __name__ == "__main__":
    unittest.main()
