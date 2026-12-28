"""Проверка голосовой активации и мини-сферы без микрофона и управления окнами."""
import collections
import json
import os
import queue
import tempfile
import threading
import time
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

import config
import listener
import speaker
import tray_orb


def tone(level):
    """0,1 с тона 1 кГц с заданной громкостью: громкость считается в полосе речи, постоянный сигнал в неё не входит."""
    return np.round(level * 2**.5 * np.sin(2*np.pi*1000*np.arange(1600)/16000)).astype("int16").tobytes()


class WakeTests(unittest.TestCase):
    def setUp(self):
        with patch("logging.basicConfig"), patch("logging.handlers.RotatingFileHandler"):
            import main
        self.receive = main._listen_for_command
        self.tray = Mock()
        self.stt = Mock()
        self.stt.transcribe_with_name.return_value = ""
        self.mic = Mock(last_interrupted=False, last_forced=False)
        self.mic.wait_for_wake.return_value = b"name"
        self.mic.record_after_wake.return_value = b"request"

    def call(self):
        return self.receive(self.stt, self.mic, self.tray)

    def test_name_alone_can_listen_but_next_command_is_verified(self):
        self.stt.transcribe_command.side_effect = ["Джар вис!", "Сколько времени?"]
        with patch.object(speaker, "accepts", side_effect=[False, True]) as accepted:
            self.assertEqual(self.call(), "Сколько времени?")
        # команду проверяем вместе с именем: два коротких куска по отдельности узнаются хуже
        self.assertEqual([c.args[0] for c in accepted.call_args_list], [b"name", b"namerequest"])
        self.mic.record_after_wake.assert_called_once_with(acknowledge=False)
        self.assertFalse(self.stt.transcribe_command.call_args_list[0].kwargs["save_debug"])
        self.assertEqual(self.mic.result, "accepted")

    def test_personal_wake_waits_for_real_command(self):
        self.stt.transcribe_command.return_value = "Jarvis!"
        self.mic.record_after_wake.return_value = None
        with patch.object(speaker, "accepts", return_value=True):
            self.assertIsNone(self.call())
        self.mic.record_after_wake.assert_called_once_with(acknowledge=True)
        self.assertEqual(self.mic.result, "no_command")

    def test_unverified_cannot_control(self):
        for transcript in [["Джарвис, запусти пилота"], ["Джарвис", "Запусти пилота"]]:
            self.stt.transcribe_command.side_effect = transcript
            with patch.object(speaker, "accepts", return_value=False):
                self.assertIsNone(self.call())
                self.assertEqual(self.mic.result, "speaker_rejected")
        self.assertEqual(self.tray.notice.call_count, 2)

    def test_owner_command_together(self):
        self.stt.transcribe_command.return_value = "Джарвис, который час?"
        with patch.object(speaker, "accepts", return_value=True):
            self.assertEqual(self.call(), "который час?")
        self.mic.record_after_wake.assert_not_called()

    def test_resist_false_trigger(self):
        self.stt.transcribe_command.return_value = "Сервис."
        with patch.object(speaker, "accepts", return_value=False):
            self.assertIsNone(self.call())
        self.mic.record_after_wake.assert_not_called()

    def test_clear_name_needs_less_voice_match(self):
        # 24.12 в 13:51 Джарвис четыре раза отверг «Джарвис, сверни все окна» со сходством 0,29–0,37
        with patch.object(speaker, "accepts", return_value=False), patch.object(speaker, "plausible", return_value=True):
            self.stt.transcribe_command.return_value = "Джарвис, сверни все окна"
            self.assertEqual(self.call(), "сверни все окна")
            for text in ("Джарвис, выключи этот компьютер, подтверждаю", "Джарвис, удали файл", "Джарвис, отправь письмо",
                         "вот на Джарвис на телефоне"):
                self.stt.transcribe_command.return_value = text
                self.assertIsNone(self.call(), text)
            self.stt.transcribe_command.return_value = None
            self.stt.transcribe_command.side_effect = ["Джарвис", "сверни все окна"]
            self.assertEqual(self.call(), "сверни все окна")

    def test_name_inside_someone_elses_speech(self):
        import wake

        for text, want in (("Джарвис, открой ютуб", "открой ютуб"), ("Эй, Джарвис, который час?", "который час?"),
                           ("хвост чужой речи. Джарвис, открой ютуб", "открой ютуб"), ("Jarvis.", ""),
                           ("Закрой телеграм. Джарвис!", "Закрой телеграм"), ("Открой ютуб, Джарвис", "Открой ютуб"),
                           ("Jarvis, open YouTube", "open YouTube"), ("Джарвис, telegramni och", "telegramni och"),
                           ("Говорят, вообще не похоже слово на Джарвис, и он всё равно понимает и вызывается.", None),
                           ("вот на Джарвис на телефоне", None), ("the profile of the Jarvis similar with the Windows one", None),
                           ("Русский Джарвис", None), ("Парвиз, открой дверь", None), ("опять же без лишних вещей", None)):
            self.assertEqual(wake.find_command(text), want, text)

    def test_second_try_trusts_only_name_or_clear_command(self):
        for heard, again, voice, want in (
                ("I'm trying this. Open YouTube.", "Jarvis, open YouTube", True, "open YouTube"),
                ("I'm trying this. Open YouTube.", "Jarvis, open YouTube", False, None),
                ("Русский интервью.", "Русский Джарвис", True, None),
                ("Интервью двух актёров", "Джарвис двух актёров", True, None),
                ("Ярис.", "Джарвис", True, "сверни все окна")):  # одно имя: дальше ждём команду
            self.stt.transcribe_command.side_effect = [heard, "сверни все окна"]
            self.stt.transcribe_with_name.return_value = again
            with patch.object(speaker, "accepts", return_value=voice), patch.object(speaker, "plausible", return_value=False):
                self.assertEqual(self.call(), want, heard)

    def test_language_of_phrase(self):
        import languages
        import speech

        info = Mock(language="tr", all_language_probs=[("tr", .8), ("az", .1), ("ru", .01)])
        model = Mock()
        model.transcribe.side_effect = lambda audio, language, **_: ([Mock(text=f" {language} ")], info)
        with patch.object(languages, "UZ_MODEL", Path(__file__).parent):
            self.assertEqual(speech.SpeechToText._decode_command(model, np.zeros(16000, "f"), None), ("ru", "uz"))
            for probs, want in (({"ru": .97}, "ru"), ({"en": .96, "ru": .01}, "en"), ({"bg": .93, "ru": .03}, "ru"),
                                ({"hi": .67, "en": .03}, "ru"), ({"fa": .7, "tr": .1}, "uz"), ({"ru": .38, "en": .6}, "ru")):
                self.assertEqual(languages.pick(probs), want, probs)
        with patch.object(languages, "UZ_MODEL", Path("нет такой папки")):
            self.assertEqual(languages.pick({"tr": .95}), "ru")

    def test_simple_foreign_commands(self):
        import languages

        for text, want in (("Open YouTube.", "открой youtube"), ("set a timer for twenty five minutes", "таймер на 25 минут"),
                           ("Turn the volume down.", "тише"), ("Could you please close Telegram?", "закрой телеграм"),
                           ("stop listening", "выключи микрофон"), ("telegramni och", "открой телеграм"),
                           ("besh daqiqaga taymer qoy", "таймер на 5 минут"), ("ovozini balandlatib", "громче"),
                           ("soat necha bo'ldi", "который час"), ("mikrofonni o'chir", "выключи микрофон")):
            self.assertEqual(languages.to_russian(text), want, text)
        for text in ("What is the capital of Uzbekistan?", "bugun ob havo qanday", "открой ютуб"):
            self.assertEqual(languages.to_russian(text), text)

    def test_microphone_switch(self):
        import mic as switch

        mic = listener.Listener.__new__(listener.Listener)
        mic._ring, mic._q, mic._stream = collections.deque([b"old"]), queue.Queue(), Mock()
        stream = mic._stream
        mic._open_input = Mock(side_effect=lambda: mic._q.put(b"pcm"))
        self.addCleanup(setattr, switch, "_off", False)
        with patch("speech._save_settings") as saved, patch.object(switch, "on_change", None):
            switch.attach(mic)
            self.assertIn("выключен", switch.switch(False))
            saved.assert_called_with({"mic_off": True})
            got = []
            reader = threading.Thread(target=lambda: got.append(mic._next()), daemon=True)
            reader.start()
            time.sleep(.25)
            stream.close.assert_called_once()  # вход Windows закрыт, а не просто пропускается
            self.assertEqual((got, len(mic._ring)), ([], 0))
            switch.switch(True)
            reader.join(3)
            self.assertEqual(got, [b"pcm"])
            self.assertIn("5 минут", switch.switch(False, 300))
            switch.switch(True)

    def test_fast_followup_is_not_interrupted(self):
        mic = listener.Listener.__new__(listener.Listener)
        mic._record = Mock(return_value=b"already speaking")
        mic.on_name_only = Mock()
        self.assertEqual(mic.record_after_wake(acknowledge=True), b"already speaking")
        mic.on_name_only.assert_not_called()
        mic.flush = Mock()
        mic._record.side_effect = [None, b"after prompt"]
        self.assertEqual(mic.record_after_wake(acknowledge=True), b"after prompt")
        mic.on_name_only.assert_called_once()
        mic.flush.assert_called_once()

    def test_mic_reconnect(self):
        mic = listener.Listener.__new__(listener.Listener)
        mic._q = Mock()
        mic._q.get.side_effect = [queue.Empty(), b"pcm"]
        mic._open_input, mic._restarts = Mock(), 0
        self.assertEqual(mic._next(), b"pcm")
        self.assertEqual(mic._restarts, 1)
        mic._open_input.assert_called_once()

    def test_mic_unplugged_then_back(self):
        mic = listener.Listener.__new__(listener.Listener)
        mic._q, mic._stream, mic._restarts, mic.on_outage = Mock(), None, 0, Mock()
        mic._q.get.side_effect = [queue.Empty()] * 3 + [b"pcm"]
        mic._open_input = Mock(side_effect=[listener.sd.PortAudioError("нет устройства"), ValueError("нет имени"), None])
        with patch.object(listener.sd, "_terminate") as stop, patch.object(listener.sd, "_initialize") as again, \
                patch.object(listener.time, "sleep"), self.assertLogs("jarvis.listener") as logs:
            self.assertEqual(mic._next(), b"pcm")
        self.assertEqual((stop.call_count, again.call_count), (2, 2))  # список устройств обновлён перед повтором
        self.assertEqual([c.args for c in mic.on_outage.call_args_list], [(True,), (False,)])
        self.assertEqual(len(logs.output), 3)  # о пропаже, почему не открылся и о возвращении — без повторов

    def test_cancelling_restart_needs_no_sure_voice(self):
        with patch.object(speaker, "accepts", return_value=False), patch.object(speaker, "plausible", return_value=True):
            self.stt.transcribe_command.return_value = "Джарвис, отмени перезагрузку"
            self.assertEqual(self.call(), "отмени перезагрузку")
            self.stt.transcribe_command.return_value = "Джарвис, отмени таймер и удали файл"
            self.assertIsNone(self.call())

    def test_end_of_utterance_detector(self):
        mic = listener.Listener.__new__(listener.Listener)
        mic._wake_words = ["джарвис"]
        mic._sample_request = mic.is_muted = mic.interrupt = None
        mic._force = threading.Event()
        mic._ring = collections.deque(maxlen=20)
        mic._ambient = collections.deque(maxlen=40)
        mic._gain, mic._noise, mic.threshold, mic._wake_count = 1., 20, 48, 0
        mic._rec = Mock()
        mic.on_wake = Mock()
        mic._rec.AcceptWaveform.return_value = False
        mic._rec.PartialResult.return_value = "{}"
        mic._rec.FinalResult.return_value = "{}"
        mic._short = Mock()
        mic._short.FinalResult.return_value = json.dumps({"text":"джарвис"})
        mic._next = Mock(side_effect=[tone(n) for n in [19,100,99,90] + [20]*4 + [20]*9])
        self.assertTrue(mic.wait_for_wake())
        mic.on_wake.assert_called_once()
        self.assertEqual(mic._wake_count,1)

    def _mic(self, chunks):
        mic = listener.Listener.__new__(listener.Listener)
        mic._ring, mic._rec = collections.deque(maxlen=20), Mock()
        mic._noise, mic.threshold = 8, 21
        mic._next = Mock(side_effect=chunks)
        return mic

    def test_hum_does_not_hide_pause(self):
        # Гул 120 Гц громче порога в 10 раз. Раньше пауза терялась и две команды склеивались в одну.
        hum = 300*np.sin(2*np.pi*120*np.arange(1600)/16000)
        def noisy(level):
            return (np.frombuffer(tone(level), "int16") + hum).astype("int16").tobytes()
        chunks = [noisy(400)]*5 + [noisy(3)]*4 + [noisy(400)]*5
        self.assertEqual(len(self._mic(chunks)._record(True, .4, 15)), 9*3200)

    def test_low_hum_is_not_speech(self):
        hum = (900*np.sin(2*np.pi*90*np.arange(1600)/16000)).astype("int16").tobytes()
        self.assertLess(listener.Listener._speech_level(hum), 5)
        self.assertAlmostEqual(listener.Listener._speech_level(tone(200)), 200, delta=3)

    def test_newest_debug_clips_survive_midnight(self):
        with tempfile.TemporaryDirectory() as root, patch.object(config, "BASE_DIR", Path(root)), \
                patch.object(config, "DEBUG_AUDIO", True):
            folder = Path(root) / "debug_audio"
            folder.mkdir()
            for i in range(10):
                old = folder / f"23590{i}_rejected.wav"
                old.write_bytes(b"old")
                os.utime(old, (1000+i, 1000+i))
            with patch.object(speaker.time, "strftime", return_value="000615"):
                speaker._keep_rejected(b"\0\0"*100)
            self.assertTrue((folder / "000615_rejected.wav").exists())
            self.assertFalse((folder / "235900_rejected.wav").exists())

    def test_orb_follows_service_without_desktop_ui(self):
        state = Mock(return_value="idle")
        tts = Mock(speaking=False)
        orb = tray_orb.Orb(Mock(), tts, state, True)
        self.assertEqual(orb.mode(time.monotonic())[0],"")
        state.return_value = "listening"
        self.assertEqual(orb.mode(time.monotonic())[0],"listening")
        tts.speaking = True
        self.assertEqual(orb.mode(time.monotonic())[0],"speaking")
        orb.warn("Не узнал голос")
        self.assertEqual(orb.mode(time.monotonic())[0],"notice")
        orb.enabled = False
        self.assertEqual(orb.mode(time.monotonic())[0],"")

    @unittest.skipUnless(sys.platform == "win32", "Windows desktop integration")
    def test_transparent_layer_and_motion_setting(self):
        for dpi in (1, 1.25, 2):
            a = tray_orb.render("listening",.2,.9,dpi,motion=False)
            b = tray_orb.render("listening",1.1,.2,dpi,motion=False)
            self.assertEqual(a.getpixel((0,0))[3],0)
            self.assertEqual(a.tobytes(),b.tobytes())
            self.assertEqual(len(a.convert("RGBa").tobytes("raw","BGRa")),4*a.width*a.height)
        self.assertNotEqual(tray_orb.render("speaking",.3,0).tobytes(),tray_orb.render("speaking",.3,.9).tobytes())
