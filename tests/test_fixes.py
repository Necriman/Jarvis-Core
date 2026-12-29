"""То, из-за чего Джарвис делал через раз: раскладка, фразы про Claude, занятость, голос издалека."""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import brain
import common
import config
import desktop_link
import speaker
import tools


@unittest.skipUnless(sys.platform == "win32", "Windows")
class KeyboardTests(unittest.TestCase):
    def test_letters_do_not_depend_on_the_layout(self):
        from pyautogui import _pyautogui_win as win

        with patch.dict(win.keyboardMapping, {c: -1 for c in "vcxaw"}):  # так выглядит русская раскладка
            common.fix_keyboard()
            self.assertEqual([win.keyboardMapping[c] for c in "vcxaw"], [0x56, 0x43, 0x58, 0x41, 0x57])


class ClaudeTests(unittest.TestCase):
    def setUp(self):
        with patch.object(tools, "warm_start_apps"):
            self.brain = brain.Brain()

    def test_phrases(self):
        for text in ("напиши в клауде сделай план", "Открой Клауд и напиши: сделай план", "в клауде напиши сделай план",
                     "напиши мне в клауде сделай план", "открой клауд, напиши туда: сделай план", "напиши сделай план в клауде",
                     "напиши в клауд код сделай план", "ты можешь написать в клауде сделай план"):
            self.assertEqual(desktop_link.parse(text), ("сделай план", False), text)
        for text in ("отправь в клауд сделай план", "напиши в клауде сделай план и отправь", "попроси клода сделай план"):
            self.assertEqual(desktop_link.parse(text), ("сделай план", True), text)
        self.assertEqual(desktop_link.parse("напиши в клауде код для сайта"), ("код для сайта", False))
        for text in ("открой клауд", "закрой клауд", "что такое клауд", "напиши маме привет", "напиши стих про облако"):
            self.assertIsNone(desktop_link.parse(text), text)

    def test_draft_then_send(self):
        with patch.object(desktop_link, "_windows", side_effect=["Написал в Claude. Отправить?", "Отправил в Claude."]) as write:
            self.assertIn("Отправить?", self.brain.ask("app", "напиши в клауде план"))
            self.assertTrue(self.brain.links.waiting_draft("app"))
            self.assertFalse(self.brain.links.waiting_draft("voice"))  # подтвердить можно только там, где просили
            self.assertIn("Отправил", self.brain.ask("app", "Да, отправь."))
            self.assertEqual(write.call_args.args, ("план", True, True))
            self.assertFalse(self.brain.links.waiting_draft("app"))

    def test_other_command_forgets_the_draft(self):
        with patch.object(desktop_link, "_windows", return_value="Написал в Claude. Отправить?") as write:
            self.brain.ask("voice", "напиши в клауде план")
            self.assertIn("Сейчас", self.brain.ask("voice", "который час"))
            self.assertIsNone(self.brain.links.route("voice", "отправь", self.brain))
            self.brain.ask("voice", "напиши в клауде план")
            self.assertIn("остался", self.brain.ask("voice", "не надо"))
            self.assertEqual(write.call_count, 2)


class BusyTests(unittest.TestCase):
    def setUp(self):
        with patch.object(tools, "warm_start_apps"):
            self.brain = brain.Brain()

    def test_command_waits_instead_of_refusing(self):
        self.brain._lock.acquire()
        threading.Timer(.5, self.brain._lock.release).start()
        with patch("quick.try_handle", return_value="Готово"):
            self.assertEqual(self.brain.ask("voice", "сверни все окна"), "Готово")


class VoiceProfileTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.enterContext(patch.object(config, "SPEAKER_PROFILE", Path(root.name) / "speaker_profile.npy"))
        self.enterContext(patch.object(config, "DEBUG_AUDIO", False))
        rng = np.random.default_rng(4)
        unit = lambda v: v / np.linalg.norm(v)  # noqa: E731
        self.owner, drift, self.other = np.linalg.qr(rng.normal(size=(256, 3)))[0].T  # совсем непохожие друг на друга
        np.save(config.SPEAKER_PROFILE, self.owner)
        self.far = unit(.36 * self.owner + .93 * drift)       # тот же голос издалека: до уточнения не узнан
        self.mid = unit(.62 * self.owner + .78 * drift)       # узнан с запасом — по нему и учимся

    def say(self, vector, seconds=2):
        with patch.object(speaker, "embedding", return_value=vector):
            return speaker.accepts(b"\0" * int(32000 * seconds))

    def test_learns_owner_but_not_others(self):
        self.assertFalse(self.say(self.far))
        for _ in range(6):
            self.assertTrue(self.say(self.mid))
        self.assertTrue(self.say(self.far))
        self.assertFalse(self.say(self.other))
        saved = len(speaker._learned())
        self.say(self.far)       # узнан только благодаря уточнению — сам профиль не двигает
        self.say(self.mid, 1)    # слишком коротко
        self.assertEqual(len(speaker._learned()), saved)

    def test_broken_file_does_not_lock_the_owner_out(self):
        speaker._learned_file().write_bytes(b"broken")
        self.assertTrue(self.say(self.owner))


if __name__ == "__main__":
    unittest.main()
