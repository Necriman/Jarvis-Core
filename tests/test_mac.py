"""Версия для Mac: какой из трёх моделей речи верить. Тексты записаны с настоящих моделей."""
import unittest
from unittest.mock import patch

import mac_engine
import mac_tools


class ChooseTests(unittest.TestCase):
    def test_model_with_a_clear_command_wins(self):
        for heard, want in (
                ({"ru": "джарвис открой телеграм", "en": "jarvis at crow telegram", "uz": "jar ves otkroy"}, (True, "открой телеграм")),
                ({"ru": "джарвис опен ютуб", "en": "jarvis open youtube", "uz": "jar ves"}, (True, "open youtube")),
                ({"ru": "джарвис телеграмм не очь", "en": "jarvis telegram neat", "uz": "jar ves telegramni och"}, (True, "telegramni och")),
                ({"ru": "жар без", "en": "john", "uz": "jar biz ovozini balandlatib"}, (True, "ovozini balandlatib")),
                ({"ru": "джарвис почему небо голубое", "en": "jarvis patch", "uz": "jar ves"}, (True, "почему небо голубое")),
                ({"ru": "джарвис", "en": "jarvis", "uz": "jar ves"}, (True, ""))):
            self.assertEqual(mac_engine.choose(heard), want, heard)

    def test_strangers_are_ignored(self):
        for heard in ({"ru": "говорят не похоже слово на джарвис и он всё равно понимает", "en": "the", "uz": "beshtadan"},
                      {"ru": "так вот что было дальше", "en": "talk with", "uz": "jar endi"}, {"ru": "", "en": "", "uz": ""}):
            self.assertFalse(mac_engine.choose(heard)[0], heard)

    def test_host_gets_only_known_keys(self):
        sent = []
        with patch.object(mac_tools, "host", lambda action, value="": sent.append((action, value)) or "Готово."):
            mac_tools.navigate("ctrl+t")
            mac_tools.laptop_brightness(10, relative=True)
            mac_tools.execute("media_key", {"key": "next"})
            self.assertEqual(sent, [("shortcut", "cmd t"), ("key", "brightness_up 2"), ("key", "next 1")])
            self.assertEqual(mac_tools.navigate("ctrl+alt+delete"), mac_tools.UNSUPPORTED)
            self.assertEqual(len(sent), 3)


if __name__ == "__main__":
    unittest.main()
