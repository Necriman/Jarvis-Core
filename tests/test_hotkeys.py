"""Горячие клавиши и диктовка по удержанию. Настоящие клавиши и микрофон не нужны."""
import ctypes
import queue
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import dictation
import hotkeys
from outside import Failed


class KeysTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch.object(hotkeys, "FILE", Path(folder.name) / "hotkeys.json")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_parse(self):
        for text, combo in (("Alt+Ctrl+D", "ctrl+alt+d"), ("f9", "f9"), ("ctrl+shift+space", "ctrl+shift+space"), ("alt+=", "alt+="), ("win+num1", "win+num1")):
            self.assertEqual(hotkeys.parse(text), combo)
        for text in ("d", "ctrl+c", "shift+a", "ctrl+alt", "alt+f4", "alt+space", "", "ctrl+alt+d+e", "ctrl+alt+чай", "f5"):
            self.assertRaises(Failed, hotkeys.parse, text)
        self.assertEqual(hotkeys.label("ctrl+alt+space"), "Ctrl + Alt + Пробел")

    def test_save_and_conflicts(self):
        self.assertEqual(hotkeys.load()["dictation"], "ctrl+alt+d")
        hotkeys.add("ctrl+alt+m", "  сверни   все окна ")
        item = hotkeys.load()["items"][0]
        self.assertEqual((item["keys"], item["do"]), ("ctrl+alt+m", "сверни все окна"))
        self.assertRaises(Failed, hotkeys.add, "ctrl+alt+m", "пауза")
        self.assertRaises(Failed, hotkeys.add, "ctrl+alt+d", "пауза")
        self.assertRaises(Failed, hotkeys.add, "ctrl+alt+k", " ")
        self.assertRaises(Failed, hotkeys.set_dictation, "ctrl+alt+m")
        hotkeys.set_dictation("f9")
        hotkeys.remove(item["id"])
        self.assertEqual(hotkeys.load(), {"dictation": "f9", "items": []})
        hotkeys.set_dictation("")
        self.assertEqual(hotkeys.load()["dictation"], "")

    @unittest.skipUnless(sys.platform == "win32", "RegisterHotKey")
    def test_busy_combination_is_refused(self):
        hotkeys.set_dictation("ctrl+alt+shift+f22")
        service = hotkeys.Service(Mock(), Mock()).start()
        user32 = ctypes.windll.user32
        self.assertTrue(user32.RegisterHotKey(None, 77, 0x4007, hotkeys.KEYS["f23"]))
        try:
            with patch.object(hotkeys, "_service", service):
                self.assertRaisesRegex(Failed, "занято", hotkeys.add, "ctrl+alt+shift+f23", "пауза")
                self.assertEqual(hotkeys.load()["items"], [])
                hotkeys.add("ctrl+alt+shift+f24", "пауза")
                self.assertEqual(service.busy, set())
        finally:
            user32.UnregisterHotKey(None, 77)
            user32.PostThreadMessageW(service._thread_id, 0x0012, 0, 0)  # WM_QUIT


class HoldTests(unittest.TestCase):
    """held() истинно, пока не кончились куски звука: как будто клавиши отпустили в этот момент."""

    def hold(self, sounds, texts, window=(5, 5), seconds=None, speaking=False):
        chunks = queue.Queue()
        for loud in sounds:
            chunks.put(b"\1\0" * 1600 if loud else b"\0\0" * 1600)
        started = time.monotonic()

        @contextmanager
        def tap():
            yield chunks

        listener = SimpleNamespace(tap=tap, loudness=lambda chunk: (.8, True) if chunk[0] else (0., False))
        stt = SimpleNamespace(transcribe_pcm=Mock(side_effect=texts))
        self.panel, self.tts = Mock(text=""), Mock(speaking=speaking)
        held = lambda: not chunks.empty() or time.monotonic() - started < (.4 if seconds is None else seconds)  # noqa: E731
        with patch.object(dictation, "send_unicode") as typed, patch.object(ctypes.windll.user32, "GetForegroundWindow", side_effect=window), \
                patch("pyperclip.copy") as copied, patch.object(dictation, "HOLD_TAIL_SEC", .05):
            text = dictation.hold(held, lambda: True, listener, stt, self.tts, view=self.panel)
        self.typed, self.copied, self.stt = typed, copied, stt
        return text

    def test_text_is_typed_after_release(self):
        self.assertEqual(self.hold([0, 0] + [1] * 12, ["Привет, мир."]), "Привет, мир.")
        self.typed.assert_called_once_with("Привет, мир. ")
        self.panel.show.assert_called_once()
        self.panel.close.assert_called_once()

    def test_long_speech_is_recognised_in_parts(self):
        self.assertEqual(self.hold([1] * 15 + [0] * 7 + [1] * 10, ["Первая часть.", "Вторая."]), "Первая часть. Вторая.")
        self.assertEqual(self.stt.transcribe_pcm.call_args_list[1].kwargs["context"], "Первая часть.")

    def test_silence_and_short_press_type_nothing(self):
        self.assertEqual(self.hold([0] * 30, [], seconds=1.1), "")
        self.assertIn("Не расслышал", self.panel.notice.call_args.args[0])
        self.assertEqual(self.hold([], [], seconds=.05), "")
        self.assertIn("Держите", self.panel.notice.call_args.args[0])
        self.typed.assert_not_called()

    def test_other_window_is_not_touched(self):
        self.hold([1] * 10, ["Секрет"], window=(5, 9))
        self.typed.assert_not_called()
        self.copied.assert_called_once_with("Секрет")

    def test_failed_part_keeps_the_rest(self):
        self.assertEqual(self.hold([1] * 15 + [0] * 7 + [1] * 10, [RuntimeError, "Вторая."]), "Вторая.")

    def test_jarvis_is_silent_meanwhile(self):
        self.hold([1] * 10, ["Да"], speaking=True)
        self.tts.stop_for_barge.assert_called_once()
        self.tts.resume.assert_called_once()


class ListenerTests(unittest.TestCase):
    def test_dictated_words_are_not_a_command(self):
        from listener import Listener

        x = Listener.__new__(Listener)
        x._stream, x._recent, x._q, x._ring, x._rec = object(), [b"a"], queue.Queue(), [], Mock()
        with x.tap() as chunks:
            self.assertEqual(chunks.get_nowait(), b"a")  # начало слова не потеряно
            x._last_input = 0
            x._recent = Mock()
            x._callback(b"b", 1, None, None)
            self.assertEqual(chunks.get_nowait(), b"b")
            x.threshold, seen = 10, []

            def after():
                seen.append(1)
                if len(seen) == 5:
                    x._tap = None
                return b"\0\0" * 1600
            x._next = after
            x._noise, x._set_level = 1, Mock()
            x._speech_level = Mock(return_value=0.)
            self.assertIsNone(x._record(False, .4, 5, wait_sec=.3))
            self.assertEqual(x._speech_level.call_count, 3)  # пока держали клавиши, звук даже не оценивался
        self.assertIsNone(x._tap)


class ViewTests(unittest.TestCase):
    def test_frames(self):
        import dictation_view as view

        for scale in (1., 2.):
            painter = view.Painter(scale)
            for options in ({"width": 10}, {"width": 5000}, {"text": "слово " * 60}, {"text": "б" * 300}, {"mode": "thinking", "text": "да"},
                            {"mode": "notice", "text": "Не расслышал"}):
                frame = painter.draw(1., .7, **options)
                self.assertEqual((frame.mode, frame.size), ("RGBa", (round(view.WIDTH * scale), round(view.HEIGHT * scale))))
            self.assertLessEqual(painter.room("слово " * 60), view.WIDTH - 16)  # длинный текст плашку не раздувает
            self.assertEqual(painter.room(""), view.SMALL)
        font = view._font(14)
        self.assertEqual(view.tail("раз два", font, 400), ("раз два", False))
        line, cut = view.tail("начало " * 60 + "конец", font, 200)
        self.assertTrue(cut and line.endswith("конец") and font.getlength(line) <= 200)


if __name__ == "__main__":
    unittest.main()
