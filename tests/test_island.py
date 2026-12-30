"""Панель сверху и сводка на экране: что показываем, что говорим вслух, как решаем задания."""
import sys
import threading
import time
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

import board
import halt
import hub
import island
import screen_reader
from outside import Failed

DAY = {"now": datetime(2026, 12, 30, 8, 5), "weather": {"city": "Ташкент", "temp": -4, "feels": -9, "wind": 3, "code": 71, "sky": "снег", "night": False,
                                                       "low": -8, "high": -1, "rain": 70},
       "rates": [{"code": "USD", "name": "доллар", "price": 12254.3, "home": "UZS", "moved": 67.2}],
       "plans": ["10:00 созвон"], "news": [{"title": "Открыли метро.", "source": "Газета"}]}


class SolveTests(unittest.TestCase):
    def test_asks_to_solve(self):
        for text in ("Джарвис, реши примеры на экране", "решай примеры", "реши задание", "сделай домашку за меня", "помоги с домашкой", "ответь на вопросы",
                     "как поставить мат в один ход?", "какой ход лучше", "куда мне ходить", "реши эти уравнения"):
            self.assertEqual(screen_reader.intent(text), "solve", text)
        for text in ("реши задачу: у Маши пять яблок", "сделай тест скорости", "сделай громче", "сколько будет 2 + 2", "поставь задачу на завтра"):
            self.assertNotEqual(screen_reader.intent(text), "solve", text)
        self.assertEqual(screen_reader.intent("что у меня на экране"), "see")

    def test_program_counts_itself(self):
        for task, answer in (("1) 48 +67 =", "48 +67 = 115"), ("144 : 12 = ?", "144 : 12 = 12"), ("(12 + 8) х 5 =", "(12 + 8) х 5 = 100"), ("305 − 78 =", "305 − 78 = 227"),
                             ("15% от 240", "15% от 240 = 36"), ("7² − 9 =", "7² − 9 = 40"), ("2x + 6 = 20, x =", "2x + 6 = 20, x = 7"),
                             ("3х − 4 = х + 9", "3х − 4 = х + 9, x = 6,5"), ("3(x + 2) = 21", "3(x + 2) = 21, x = 5"), ("3x = 1", "3x = 1, x = 1/3")):
            self.assertEqual(screen_reader.exact(task), answer)
        for task in ("Столица Франции?", "Поезд прошёл 180 км за 3 часа", "x^2 = 9", "0x = 4", "5 : 0 =", "a + b = 7", "90 123-45-67", "305-78", "2 + 2 = 5"):
            self.assertIsNone(screen_reader.exact(task), task)

    def test_model_reads_program_counts(self):
        raw = '{"tasks": [{"number": 1, "task": "48 + 27 =", "answer": "74"}, {"number": 2, "task": "2x + 6 = 20", "answer": "8"}, {"number": 3, "task": "Столица Франции?", "answer": "в) Париж"}'
        self.assertEqual(screen_reader.solved(raw + "]}"), "1) 48 + 27 = 75\n2) 2x + 6 = 20, x = 7\n3) в) Париж")
        self.assertEqual(screen_reader.solved(raw + ', {"number": 4, "ta'), screen_reader.solved(raw + "]}"))
        self.assertEqual(screen_reader.aloud(screen_reader.solved(raw)), "Ответы: 1) 75; 2) 7; 3) в) Париж.")
        self.assertEqual(screen_reader.solved('{"tasks": [{"number": 1, "task": "мат в один ход", "answer": "Ладья d8"}]}'), "Ладья d8")
        self.assertEqual(screen_reader.solved("не json"), "")

    def test_short_answers_aloud(self):
        text = screen_reader.tidy("1. b) goes — третье лицо. 2. c) are — много. 3. 60 км/ч (расстояние делим на время)")
        self.assertEqual(text.count("\n"), 2)
        self.assertEqual(screen_reader.aloud(text), "Ответы: 1) b) goes; 2) c) are; 3) 60 км/ч.")
        self.assertEqual(screen_reader.aloud("Ладья на d8, мат.\nФерзь связан."), "Ладья на d8, мат.")
        self.assertEqual(screen_reader.aloud(""), "")


class BoardTests(unittest.TestCase):
    def setUp(self):
        board._kept.clear()

    def test_phrases(self):
        for text in ("сводка", "сводка на утро", "покажи сводку", "утренняя сводка", "покажи мне утреннюю сводку на экране", "дай сводку дня", "выведи панель"):
            self.assertTrue(board.SHOW.fullmatch(text), text)
        for text in ("присылай сводку каждое утро", "сводка встречи", "покажи сводку на телевизоре", "панель управления", "открой панель управления"):
            self.assertFalse(board.SHOW.fullmatch(text), text)
        for text in ("убери панель", "закрой сводку на утро", "убери шторку сверху", "закрой эту сводку", "скрой ответ с экрана"):
            self.assertTrue(board.HIDE.fullmatch(text), text)
        for text in ("закрой панель управления", "закрой все окна", "убери сводку из рассылки"):
            self.assertFalse(board.HIDE.fullmatch(text), text)

    def test_only_on_this_computer(self):
        h = hub.Hub()
        with patch.object(board, "show", return_value="Доброе утро.") as show, patch.object(island, "hide") as hide, patch.object(h.watch, "handle", return_value="текст"), \
                patch.object(sys, "platform", "win32"):
            self.assertEqual(h.own("voice", "Джарвис, покажи сводку"), "Доброе утро.")
            self.assertEqual(h.own("telegram:1", "сводка"), "текст")
            self.assertEqual(h.own("app", "убери панель"), "Убрал.")
        show.assert_called_once()
        hide.assert_called_once()

    def test_words(self):
        said = board.spoken(DAY).replace("\xa0", " ")
        for part in ("Доброе утро", "снег, за день до минус 1", "Доллар 12 254 сума, за день плюс 67", "10:00 созвон", "Открыли метро."):
            self.assertIn(part, said)
        with self.assertRaises(Failed):
            board.spoken({"now": DAY["now"], "weather": None, "rates": None, "plans": [], "news": None})

    def test_parts_arrive_one_by_one_and_failures_use_last(self):
        steps = []
        with patch.object(board, "_weather", lambda: time.sleep(.3) or DAY["weather"]), patch.object(board, "_rates", side_effect=Failed("нет")), \
                patch.object(board, "_plans", return_value=[]), patch.object(board.news, "latest", return_value=DAY["news"]):
            data = board.gather(lambda d: steps.append(set(d["wait"])))
            self.assertEqual(steps[0], {"weather", "rates", "plans", "news"})
            self.assertEqual((data["weather"], data["rates"], data["wait"]), (DAY["weather"], None, set()))
        for name in list(board._kept):
            board._kept[name] = (time.monotonic() - 1000, *board._kept[name][1:])
        with patch.object(board, "_weather", side_effect=Failed("нет")), patch.object(board, "_rates", side_effect=Failed("нет")), \
                patch.object(board, "_plans", return_value=[]), patch.object(board.news, "latest", side_effect=Failed("нет")):
            self.assertEqual(board.gather()["weather"], DAY["weather"])

    def test_stop_word_interrupts(self):
        gate = threading.Event()
        with patch.object(board, "_weather", gate.wait), patch.object(board, "_rates", gate.wait), patch.object(board, "_plans", return_value=[]), \
                patch.object(board.news, "latest", side_effect=lambda *a: gate.wait()), patch.object(island, "board"), patch.object(island, "hide") as hide:
            threading.Timer(.3, halt.stop).start()
            started = time.monotonic()
            with halt.command(), self.assertRaises(halt.Stopped):
                board.show()
            gate.set()
        self.assertLess(time.monotonic() - started, 2)
        hide.assert_called_with("board")


@unittest.skipUnless(sys.platform == "win32", "окно есть только в Windows")
class IslandTests(unittest.TestCase):
    def test_what_is_worth_showing(self):
        self.assertTrue(island.worth("сколько лет Земле?", "4,5 миллиарда."))
        self.assertTrue(island.worth("расскажи о Марсе", "Марс — четвёртая планета от Солнца, её называют красной."))
        for text in ("Открываю Ютуб.", "Готово.", "", "Громкость тридцать процентов."):
            self.assertFalse(island.worth("сделай", text), text)

    def test_wrap(self):
        font = island._font(16)
        lines = island.wrap("слово " * 60 + "ы" * 200, font, 200, 5)
        self.assertEqual(len(lines), 5)
        self.assertTrue(lines[-1].endswith("…"))
        self.assertTrue(all(font.getlength(x) <= 200 for x in lines))

    def test_every_view_is_drawn(self):
        for scale in (1., 1.5):
            paint = island.Painter(scale)
            views = [paint.ask("Вопрос"), paint.answer("Вопрос?", "Ответ\n" * 40), paint.board(DAY),
                     paint.board({"now": DAY["now"], "wait": {"weather", "rates", "news", "plans"}})]
            views += [paint.board({**DAY, name: None}) for name in ("weather", "rates", "plans", "news")]
            for view in views:
                self.assertLess(view.height, 700 * scale)
                frame = paint.frame(view.convert("RGBa"), view.width, view.height, 1)
                self.assertEqual(frame.size, (view.width + 2 * paint.p(island.EDGE), view.height + paint.p(island.EDGE)))

    def test_life(self):
        layer = MagicMock(scale=1.)
        layer.hovered.return_value = False
        with patch.object(island, "TopLayer", return_value=layer):
            panel = island.Island()
            panel.ask("быстрая команда")
            panel.hide("ask")
            time.sleep(.3)
            layer.show.assert_not_called()  # ответ пришёл раньше, чем вопрос успел показаться
            panel.answer("Вопрос?", "Ответ")
            time.sleep(.6)
            layer.show.assert_called()
            panel.hide("board")
            time.sleep(.2)
            self.assertIsNotNone(panel.view)
            panel.hide()
            time.sleep(.8)
            self.assertIsNone(panel.view)
            layer.close.assert_called()

    def test_closes_soon_after_speech(self):
        layer, talking = MagicMock(scale=1.), [True]
        layer.hovered.return_value = False
        long = "Марс — четвёртая планета от Солнца. " * 12
        with patch.object(island, "TopLayer", return_value=layer), patch.dict(island.AFTER, answer=.4), patch.object(island, "reading_time", return_value=1.):
            panel = island.Island(speaking=lambda: talking[0])
            panel.answer("Вопрос?", long[:36], more=True)
            panel.answer("Вопрос?", long, more=True)
            time.sleep(1.3)
            talking[0] = False
            time.sleep(.6)
            self.assertIsNotNone(panel.view)  # фразы ещё идут: между ними панель не мигает
            panel.answer("Вопрос?", long)     # договорил: время на чтение уже прошло
            time.sleep(1.1)
            self.assertIsNone(panel.view)

    def test_tray_menu_accepts_its_actions(self):
        import pystray
        import tray

        for name in ("open_app", "_setup", "_toggle_mic", "_toggle_orb", "_stop_pilot", "_open_log", "_restart", "_quit"):
            pystray.MenuItem(name, getattr(tray, name))  # лишний параметр — ValueError, и значка нет

    def test_reading_time(self):
        self.assertEqual(island.reading_time("Да."), 3)
        self.assertLess(island.reading_time("о" * 200), 11)
        self.assertGreater(island.reading_time("1) 48 + 27 = 75\n" * 5), 9)
        self.assertEqual(island.reading_time("о" * 5000), 20)

    def test_resting_mouse_does_not_hold(self):
        layer = island.TopLayer()
        try:
            with patch.object(layer, "_pointer", return_value=(500, 5)):
                layer.locate()
                layer._box = (100, 0, 900, 300)
                self.assertFalse(layer.hovered())
                layer._pointer.return_value = (510, 8)
                self.assertTrue(layer.hovered())
                layer._pointer.return_value = (500, 5)
                self.assertTrue(layer.hovered())
                layer._pointer.return_value = (500, 900)
                self.assertFalse(layer.hovered())
        finally:
            layer.close()


if __name__ == "__main__":
    unittest.main()
