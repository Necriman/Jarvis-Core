"""Команды без языковой модели: как говорят и что из этого выходит. Настоящих действий здесь нет."""
import tempfile
import time
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import daily
import power
import quick
import speech
import timers
import tools
import when

NOW = datetime(2026, 12, 24, 15, 0)  # четверг


class PhraseTests(unittest.TestCase):
    """Фраза → какой инструмент вызван. None — простой команды тут нет, решает языковая модель."""

    def setUp(self):
        self.done = []

        def record(name):
            return lambda *args, **kwargs: self.done.append((name, *args, *kwargs.values())) or "ok"
        self.enterContext(patch.object(tools, "execute", lambda name, args, _: record(name)(*args.values())))
        for name in ("navigate", "laptop_brightness", "change_volume", "mute", "save_screenshot", "youtube_newest"):
            self.enterContext(patch.object(tools, name, record(name)))
        self.enterContext(patch.object(timers, "add", lambda due, text="": record("timer")(
            round(due - time.time()), text) and {"text": text}))
        self.enterContext(patch.object(tools, "find_app", lambda name: name if name in ("калькулятор", "телеграм") else None))
        self.enterContext(patch.object(tools, "_find_windows", lambda name: [name] if name == "телеграм" else []))

    def check(self, phrases):
        for phrase, want in phrases.items():
            with self.subTest(phrase=phrase):
                self.done.clear()
                reply = quick.try_handle(phrase)
                self.assertEqual(self.done or None, want)
                self.assertEqual(reply is None, want is None)

    def test_simple(self):
        pause = [("media_key", "play_pause", 1)]
        self.check({
            "Джарвис, поставь видео на паузу.": pause, "Останови музыку": pause, "Пауза": pause,
            "громкость на максимум": [("set_volume", 100)], "Сделай звук тридцать процентов": [("set_volume", 30)],
            "прибавь громкость на 10": [("change_volume", 10)], "Включи звук": [("mute", False)],
            "выключи звук": [("mute", True)], "ярче": [("laptop_brightness", 10, True)],
            "третья вкладка": [("navigate", "ctrl+3")], "Сверни все окна": [("system_action", "minimize_all")],
            "сделай скриншот": [("save_screenshot",)], "Закрой телеграм": [("close_app", "телеграм")],
            "открой сайт habr.com": [("open_url", "habr.com")], "Открою ютуб": [("open_url", "youtube.com")],
            "включи последнее видео мистера Биста": [("youtube_newest", "мистера биста")],
            "включи видео про космос": [("youtube_play", "космос")],
            "выключи звук на телевизоре": [("tv_control", "keys", "MUTE")],
            "Таймер на пять минут для пиццы": [("timer", 300, "таймер для пиццы")]})

    def test_several_at_once(self):
        self.check({"открой калькулятор и сделай громкость 30": [("open_app", "калькулятор"), ("set_volume", 30)],
                    "Открой калькулятор и телеграм": [("open_app", "калькулятор"), ("open_app", "телеграм")]})

    def test_ordinary_speech_goes_to_model(self):
        self.check(dict.fromkeys((
            "сделаю завтра отчёт", "открою магазин в январе", "открой хабр точка ру", "закрой окно в комнате",
            "почему звук тише, чем вчера", "Отправь скриншот Анне", "найди файл отчёт"), None))


class TimeTests(unittest.TestCase):
    def test_reminders(self):
        for text, day, hour, minute, what in (
                ("напомни через 1 час 20 минут выключить духовку", 24, 16, 20, "выключить духовку"),
                ("Напомни мне завтра в 10 позвонить Анне Петровой.", 25, 10, 0, "позвонить Анне Петровой"),
                ("напомни в 8 часов выпить таблетку", 24, 20, 0, "выпить таблетку"),  # 8 утра уже прошло
                ("напомни в четверг в 9 утра вынести мусор", 31, 9, 0, "вынести мусор"),
                ("напомни полить цветы завтра вечером", 25, 19, 0, "полить цветы")):
            with self.subTest(text=text):
                self.assertEqual(when.reminder(text, NOW), (datetime(2026, 12, day, hour, minute), what))
        for text in ("напомни купить хлеб", "какая погода через час", "Напомни, что в 18:30 созвон"):
            self.assertIsNone(when.reminder(text, NOW), text)

    def test_alarm(self):
        for text, day, hour, minute in (("разбуди меня в 7", 25, 7, 0), ("разбуди в полседьмого", 25, 6, 30),
                                        ("поставь будильник на семь тридцать", 25, 7, 30), ("разбуди в 7 вечера", 24, 19, 0)):
            self.assertEqual(when.alarm(text, NOW), datetime(2026, 12, day, hour, minute), text)
        self.assertIsNone(when.alarm("будильник на 35", NOW))

    def test_numbers_aloud(self):
        for text, want in (("Сегодня четверг, 24 декабря.", "Сегодня четверг, двадцать четвёртое декабря."),
                           ("Разбужу 26 декабря в 7:05", "Разбужу двадцать шестого декабря в семь ноль пять"),
                           ("Сейчас 9:00", "Сейчас девять ноль ноль"),
                           ("ночью до -1 градуса", "ночью до минус одного градуса"),
                           ("Таймер на 21 минуту", "Таймер на двадцать одну минуту"),
                           ("в 2026 году", "в две тысячи двадцать шестом году")):
            self.assertEqual(speech.normalize_for_silero(text), want)

    def test_subtitles_are_not_speech(self):
        for text in ("ДИНАМИЧНАЯ МУЗЫКА", "Субтитры сделал DimaTorzok", "Продолжение следует..."):
            self.assertTrue(speech.is_hallucination(text), text)
        for text in ("Включи музыку", "Музыка", "Открой YouTube", "СТОП", "Что за субтитры?"):
            self.assertFalse(speech.is_hallucination(text), text)


class TimerTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.enterContext(patch.object(timers, "FILE", Path(root.name) / "timers.json"))
        self.enterContext(patch.object(timers, "_ringing", []))

    def test_cancel_by_number_word_or_all(self):
        for minutes, text in ((5, ""), (10, "таймер для пиццы"), (90, "позвонить маме")):
            timers.add(time.time() + minutes * 60, text)
        self.assertIn("1. таймер, осталось", timers.listing())
        self.assertIn("отмени таймер номер один", timers.cancel(""))  # какой из трёх — неясно, ничего не трогаем
        self.assertEqual(len(timers.load()), 3)
        self.assertEqual(timers.cancel("про маму"), "Отменил: позвонить маме.")
        self.assertEqual(timers.cancel("номер один"), "Отменил: таймер.")
        self.assertEqual(timers.cancel(""), "Отменил: таймер для пиццы.")
        self.assertEqual(timers.cancel("все"), "Активных таймеров нет.")

    def test_rings_once_and_is_forgotten(self):
        say, write = Mock(), Mock()
        with patch.object(timers, "_speak", say), patch.object(timers, "_telegram", write):
            timers.add(time.time() - 1, "выключить духовку")
            timers._check()
            timers._check()
            deadline = time.monotonic() + 3
            while timers.load() or timers._ringing:
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.01)
        say.assert_called_once()
        self.assertIn("напоминаю: выключить духовку", say.call_args.args[0])
        write.assert_called_once_with("⏰ Напоминаю: выключить духовку", False)

    def test_missed_while_asleep(self):
        item = timers.add(time.time() - 3600, "позвонить маме")
        self.assertTrue(timers.message(item, time.time()).startswith("пропущено"))


class PowerTests(unittest.TestCase):
    def setUp(self):
        self.run = self.enterContext(patch.object(power.subprocess, "run", return_value=Mock(returncode=1)))
        self.addCleanup(power.forget)

    def wait(self):
        for thread in power.threading.enumerate():
            if thread.name == "shutdown":
                thread.join(3)

    def test_warns_once_per_level(self):
        watch = power.Watch()
        said = [bool(watch.check(mains, charge)) for mains, charge in (
            (False, 40), (False, 15), (False, 14), (False, 7), (False, 5), (True, 6), (False, 15), (False, -1))]
        self.assertEqual(said, [False, True, False, True, False, False, True, False])

    @unittest.skipUnless(sys.platform == "win32", "Windows desktop integration")
    def test_shutdown_can_be_stopped(self):
        power.shut_down(delay=.3)
        self.assertTrue(power.forget())
        self.wait()
        self.run.assert_not_called()
        power.shut_down(restart=True, delay=.1)
        self.wait()
        self.assertEqual(self.run.call_args.args[0], ["shutdown", "/r", "/t", "0"])  # без /f: программы успеют спросить

    def test_no_shutdown_after_sleeping_past_the_moment(self):
        power._countdown(power.threading.Event(), False, time.time() - 3600)
        self.run.assert_not_called()

    def test_only_owner_and_only_confirmed(self):
        d = daily.Daily()
        with patch.object(power, "shut_down", return_value="ok") as off:
            self.assertIn("личном чате", d.handle("alice", "Выключи компьютер, подтверждаю"))
            self.assertTrue(d.handle("voice", "Выключи компьютер").endswith("?"))
            d.handle("voice", "да")
            d.handle("voice", "подтверждаю выключение")
            off.assert_not_called()
            d.handle("voice", "Перезагрузи ноутбук через час")
            self.assertEqual(d.handle("voice", "Подтверждаю перезагрузку."), "ok")
            restart, delay = off.call_args.args
            self.assertTrue(restart)
            self.assertAlmostEqual(delay, 3600, delta=2)


if __name__ == "__main__":
    unittest.main()
