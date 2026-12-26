"""Перебивание: «Джарвис» во время ответа останавливает речь и становится началом новой команды."""
import json
import threading
import unittest
from unittest import mock

import listener as listener_module
from speech import TextToSpeech


class FakeRec:
    """Распознаватель, который «слышит» заданный текст на нужном куске."""

    def __init__(self, script):
        self.script = list(script)
        self.resets = 0

    def AcceptWaveform(self, _chunk):  # noqa: N802
        return False

    def PartialResult(self):  # noqa: N802
        return json.dumps({"partial": self.script.pop(0) if self.script else ""})

    def Reset(self):  # noqa: N802
        self.resets += 1


def make_listener(script, allowed=True):
    lst = listener_module.Listener.__new__(listener_module.Listener)
    lst._wake_words = ["джарвис"]
    lst._barge_rec = FakeRec(script)
    lst._barge_ring = listener_module.collections.deque(maxlen=20)
    lst._barge_head = None
    lst._pushback = listener_module.collections.deque()
    lst._readers = 0
    lst._readers_lock = threading.Lock()
    lst.barge_allowed = (lambda: allowed)
    lst.on_barge = mock.Mock()
    lst._wake_audio = lambda chunk: chunk
    return lst


class BargeTests(unittest.TestCase):
    def test_stranger_or_music_cannot_interrupt(self):
        lst = make_listener(["джарвис"])
        with mock.patch.object(listener_module.speaker, "accepts", return_value=False):
            self.assertFalse(lst._barge_feed(b"\0\0"))
        lst.on_barge.assert_not_called()

    def test_burst_of_triggers_counts_once(self):
        lst = make_listener(["джарвис", "джарвис"])
        with mock.patch.object(listener_module.speaker, "accepts", return_value=True):
            self.assertTrue(lst._barge_feed(b"\0\0"))
            lst._barge_head = None
            self.assertFalse(lst._barge_feed(b"\0\0"))
        lst.on_barge.assert_called_once()

    @mock.patch.object(listener_module.speaker, "accepts", return_value=True)
    def test_wake_word_stops_speech_and_keeps_audio(self, _accepts):
        lst = make_listener(["", "что", "джарвис"])
        results = [lst._barge_feed(bytes([i]) * 4) for i in range(3)]
        self.assertEqual(results, [False, False, True])
        lst.on_barge.assert_called_once()
        self.assertTrue(lst.barge_pending())
        self.assertEqual(lst._barge_head, bytes([0]) * 4 + bytes([1]) * 4 + bytes([2]) * 4)

    def test_own_name_in_reply_is_ignored(self):
        lst = make_listener(["джарвис"], allowed=False)
        self.assertFalse(lst._barge_feed(b"\0\0"))
        lst.on_barge.assert_not_called()
        self.assertFalse(lst.barge_pending())

    def test_flush_keeps_queue_after_barge(self):
        lst = make_listener([])
        lst._q = listener_module.queue.Queue()
        lst._q.put(b"rest of command")
        lst._barge_head = b"head"
        lst.flush()
        self.assertEqual(lst._q.qsize(), 1)

    def test_tts_silent_until_resume(self):
        tts = TextToSpeech.__new__(TextToSpeech)
        tts.barged = threading.Event()
        tts._pygame = None
        with mock.patch.dict("sys.modules", {"sounddevice": mock.Mock()}):
            tts.stop_for_barge()
        self.assertTrue(tts.barged.is_set())
        tts.speak("Следующая фраза ответа")  # должна молча пропуститься, не дойдя до синтеза
        tts.resume()
        self.assertFalse(tts.barged.is_set())


if __name__ == "__main__":
    unittest.main()
