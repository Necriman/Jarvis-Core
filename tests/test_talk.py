"""Разговор без имени: когда Джарвис слушает дальше, когда спрашивает «что-нибудь ещё?» и когда замолкает."""
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import config
import listener as listener_module
import quick
import talk

with patch("logging.basicConfig"), patch("logging.handlers.RotatingFileHandler"):
    import main


class Stop(Exception):
    pass


class TalkTests(unittest.TestCase):
    def talk(self, first, *next_phrases, replies=None, sure=True, took=0.0, profile=True):
        """Первая фраза сказана с именем, остальные без него. Вернуть (что дошло до мозга, что сказал Джарвис)."""
        asked, said, heard = [], [], list(next_phrases)
        clock = [100.0]
        ears = Mock(followup_sure=sure)
        ears.barge_pending.return_value = False
        ears.record_followup.side_effect = lambda **_: b"x" if heard else None
        stt = Mock()
        stt.transcribe_command.side_effect = lambda _audio: heard.pop(0)
        tts = Mock()
        tts.speak.side_effect = said.append

        def ask(_brain, _tts, command, _listener):
            asked.append(command)
            clock[0] += took
            greeting = quick.GREETINGS.get(quick.clean(command))
            return greeting or (replies or {}).get(command, "Открываю."), False

        brain = SimpleNamespace(links=Mock(), cancel=Mock(), pilot=SimpleNamespace(active=lambda: False))
        first_command = iter([first])

        def wait(*_):
            try:
                return next(first_command)
            except StopIteration:
                raise Stop from None

        with patch.object(main, "_listen_for_command", wait), patch.object(main, "ask_with_ack", ask), \
                patch.object(main.events, "add"), patch.object(main.mic, "is_off", return_value=False), \
                patch.object(main.time, "monotonic", lambda: clock[0]), patch.object(main.dictation, "REQUEST", threading.Event()), \
                patch.object(config, "SPEAKER_PROFILE", Mock(exists=lambda: profile)), patch("tray.set_state"):
            with self.assertRaises(Stop):
                main.voice_loop(brain, stt, tts, ears)
        brain.links.cancel.assert_called_with("voice")
        self.listened = ears.record_followup.call_count
        return asked, said

    def test_greeting_opens_a_talk(self):
        asked, said = self.talk("Привет", "Открой ютуб", "Нет, спасибо")
        self.assertEqual(asked, ["Привет", "Открой ютуб"])
        self.assertIn("Чем помочь?", said[0])
        self.assertTrue(said[1].endswith("Что-нибудь ещё?"), said)
        self.assertEqual(said[2], "Пожалуйста.")

    def test_single_command_does_not_open_a_talk(self):
        asked, said = self.talk("Открой ютуб", "посторонний разговор")
        self.assertEqual((asked, said, self.listened), (["Открой ютуб"], ["Открываю."], 0))

    def test_long_work_ends_with_an_offer_once(self):
        asked, said = self.talk("Найди отчёт", "Открой его", "Сделай громче", took=12)
        self.assertEqual(asked, ["Найди отчёт", "Открой его", "Сделай громче"])
        self.assertEqual(sum("Что-нибудь ещё?" in s for s in said), 1, said)

    def test_question_of_jarvis_is_answered_without_the_name(self):
        asked, _ = self.talk("Напомни", "Через час", replies={"Напомни": "Когда напомнить?"})
        self.assertEqual(asked, ["Напомни", "Через час"])

    def test_silence_and_goodbye_end_the_talk(self):
        self.assertEqual(self.talk("Привет")[0], ["Привет"])
        self.assertEqual(self.listened, 1)
        self.talk("Спасибо", "Открой ютуб")
        self.assertEqual(self.listened, 0)

    def test_unsure_voice_cannot_do_dangerous_things(self):
        self.assertEqual(self.talk("Привет", "Выключи компьютер", sure=False)[0], ["Привет"])
        self.assertEqual(self.talk("Привет", "Открой ютуб", sure=False)[0], ["Привет", "Открой ютуб"])

    def test_without_voice_profile_only_clear_requests(self):
        self.assertEqual(self.talk("Привет", "и вот он ему говорит", profile=False)[0], ["Привет"])
        self.assertEqual(self.talk("Привет", "Который час", profile=False)[0], ["Привет", "Который час"])

    def test_enough(self):
        for phrase in ("нет", "нет спасибо", "нет, спасибо", "ничего не надо", "всё", "спасибо, всё", "больше ничего", "не надо", "no thanks", "rahmat"):
            self.assertTrue(talk.enough(phrase), phrase)
        for phrase in ("нет, открой телеграм", "всё закрой", "пока играет музыка сделай тише", "ничего не слышно"):
            self.assertFalse(talk.enough(phrase), phrase)

    def test_followup_voice(self):
        ears = listener_module.Listener.__new__(listener_module.Listener)
        with patch.object(ears, "_record", return_value=b"x", create=True), patch.object(listener_module.speaker, "accepts", return_value=False), \
                patch.object(listener_module.speaker, "plausible", side_effect=[True, False]):
            self.assertEqual(ears.record_followup(), b"x")
            self.assertFalse(ears.followup_sure)
            self.assertIsNone(ears.record_followup())


if __name__ == "__main__":
    unittest.main()
