"""Точные ответы: счёт, даты, погода, курсы и Википедия. Службы и Qwen поддельные."""
import json
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import brain
import facts
import local_actions
import offline
import outside
import quick
import tools

NOW = datetime(2026, 12, 29, 17, 0)
CITY = {"name": "Ташкент", "lat": 41.26, "lon": 69.22, "country": "UZ"}
TOLSTOY = "«Война́ и мир» — роман-эпопея Льва Николаевича Толстого. Книга описывает 1805—1812 годы."
FORECAST = {"current": {"temperature_2m": 0.7, "weather_code": 0, "wind_speed_10m": 6.2},
            "daily": {"temperature_2m_max": [5.3, 6, 11], "temperature_2m_min": [-4.8, -3.7, 1.1], "weather_code": [2, 61, 3],
                      "precipitation_probability_max": [0, 70, 8], "sunrise": ["2026-12-29T07:48"] * 3, "sunset": ["2026-12-29T17:01"] * 3}}


class Base(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.asked, self.pages, self.status = [], [], 200

        def request(url, *, kind, text, **_):
            self.asked.append(url)
            if "geocoding" in url:
                data = {"results": [{"name": n, "latitude": 1, "longitude": 2, "country_code": c, "population": p}
                                    for n, c, p in (("Казань", "RU", 1200000), ("Казан", "TR", 40000), ("Ташкент", "UZ", 2000000))]}
            elif "open-meteo" in url:
                data = FORECAST
            elif "er-api" in url:
                data = {"rates": {"USD": 1, "UZS": 12000, "RUB": 90, "EUR": .9}}
            else:
                data = {"query": {"pages": {str(i): {"index": i, "title": t, "extract": x} for i, (t, x) in enumerate(self.pages)}}}
            return self.status, {"retry-after": "30"}, json.dumps(data).encode()
        for target, name, value in ((facts, "SETTINGS", Path(root.name) / "facts.json"), (facts, "_cities", {}), (facts, "_pages", {}),
                                    (facts, "_rates", (0.0, {})), (facts, "_wiki_rest", 0.0), (outside, "request", request),
                                    (tools, "warm_start_apps", lambda: None)):
            self.enterContext(patch.object(target, name, value))
        self.facts = facts.Facts()

    def qwen(self, article, quote="", answer="", found=True):
        def step(prompt, message, schema):
            return {"article": article} if "article" in schema["properties"] else {"quote": quote, "answer": answer, "found": found}
        return patch.object(offline, "pilot_step", side_effect=step)


class CountTests(Base):
    def test_arithmetic(self):
        for said, want in (("сколько будет 17 умножить на 23", "391"), ("посчитай 15 процентов от 240", "36"), ("корень из 144", "12"),
                           ("сколько будет 2 в степени 10", "1024"), ("двадцать пять умножить на четыре", "100"), ("12,5 * 3", "37,5"),
                           ("раздели 144 на 12", "12"), ("сколько будет два плюс два умножить на два", "6"), ("what is 5 times 6", "30")):
            self.assertEqual(facts.count(said), f"Получится {want}.", said)
        self.assertIn("нельзя", facts.count("сто разделить на ноль"))
        for other in ("12-05-2026", "позвони 8-900-123", "открой вкладку 5", "таймер на 5 минут", "громкость 30", "9**9**9**9", "глава 5"):
            self.assertIsNone(facts.count(other), other)

    def test_units_and_dates(self):
        self.assertEqual(facts.units("сколько минут в сутках"), "1440 минут.")
        self.assertEqual(facts.units("10 миль в километрах"), "Примерно 16,09 километра.")
        self.assertEqual(facts.units("100 градусов по фаренгейту в цельсиях"), "37,8 градуса.")
        self.assertIsNone(facts.units("сколько людей в ташкенте"))
        self.assertEqual(facts.dates("какой сейчас год", NOW), "Сейчас 2026 год.")
        self.assertEqual(facts.dates("сколько дней до нового года", NOW), "До нового года осталось 3 дня.")
        self.assertEqual(facts.dates("сколько осталось до 8 марта", NOW), "До 8 марта осталось 69 дней.")

    def test_voice_reads_a_big_number_whole(self):
        self.assertEqual(facts.number(1204551), "1\u00a0204\u00a0551")
        self.assertIn("(?<=\\d)\\u00a0", (Path(facts.__file__).parent / "speech.py").read_text(encoding="utf-8"))


class WeatherTests(Base):
    def test_asks_the_city_once_and_remembers(self):
        self.assertEqual(self.facts.handle("app", "какая погода", NOW), "В каком вы городе?")
        self.assertEqual(self.facts.handle("app", "Ташкент", NOW), "Ташкент: сейчас 1 градус, ясно, ветер 6 метров в секунду. За день от минус 5 до 5.")
        self.assertIn("завтра от минус 4 до 6 градусов, небольшой дождь. Вероятность осадков 70 процентов", self.facts.handle("app", "а завтра дождь будет? погода", NOW))
        self.assertIn("закат в 17:01", self.facts.handle("voice", "во сколько сегодня закат", NOW))

    def test_city_case_and_unknown_city(self):
        self.assertTrue(self.facts.handle("app", "погода в казани", NOW).startswith("Казань:"))
        self.assertIn("Не нашёл город", self.facts.handle("app", "погода в абракадабринске", NOW))

    def test_other_requests_are_left_alone(self):
        for said in ("включи видео про погоду", "открой погоду", "почему зимой холодно на улице", "напомни взять зонт", "сколько рублей у меня в кошельке"):
            self.assertIsNone(self.facts.handle("app", said, NOW), said)
        self.assertEqual(self.asked, [])

    def test_money(self):
        facts.save(city=CITY)
        self.assertEqual(self.facts.handle("app", "курс доллара", NOW), "Примерный курс: доллар 12\u00a0000 сумов.")
        self.assertEqual(self.facts.handle("app", "100 долларов в рублях", NOW), "100 долларов — примерно 9000 рублей.")

    def test_can_be_switched_off(self):
        facts.save(online=False, city=CITY)
        self.assertIsNone(self.facts.handle("app", "какая погода", NOW))
        self.assertIsNone(self.facts.look_up("app", "кто написал войну и мир", NOW))
        self.assertEqual(self.facts.handle("app", "сколько будет 2 плюс 2", NOW), "Получится 4.")
        self.assertEqual(self.asked, [])


class WikiTests(Base):
    def test_answers_with_the_words_of_the_article(self):
        self.pages = [("Война и мир", TOLSTOY)]
        with self.qwen("Война и мир", "«Война и мир» — роман-эпопея Льва Николаевича Толстого", "Лев Толстой"):
            self.assertEqual(self.facts.look_up("app", "кто написал войну и мир", NOW), "«Война и мир» — роман-эпопея Льва Николаевича Толстого.")

    def test_invention_is_refused(self):
        self.pages = [("Война и мир", TOLSTOY)]
        for quote, answer, found in (("«Война и мир» — роман-эпопея Льва Николаевича Толстого", "Александр Пушкин", True), ("Роман написал Пушкин в 1812 году", "Пушкин", True),
                                     ("«Война и мир» — роман-эпопея Льва Николаевича Толстого", "Лев Толстой", False)):
            with self.qwen("Война и мир", quote, answer, found):
                self.assertIsNone(self.facts.look_up("app", "кто написал войну и мир", NOW), answer)
        self.pages = [("Леже, Фернан", "Фернан Леже — французский художник. В 1930 году создал «Мону Лизу с ключами».")]
        with self.qwen("Франция", "Фернан Леже — французский художник", "Фернан Леже"):
            self.assertIsNone(self.facts.look_up("app", "кто построил эйфелеву башню", NOW))

    def test_when_needs_a_date(self):
        self.pages = [("Распад СССР", "Распад СССР стал результатом многих причин. Переход шёл в 1989—1990 годах.")]
        with self.qwen("Распад СССР", "Распад СССР стал результатом многих причин", "Распад произошёл в 1990 году"):
            self.assertIsNone(self.facts.look_up("app", "когда распался ссср", NOW))

    def test_code_reads_capital_and_age(self):
        self.pages = [("Австралия", "Австралия — государство. Столица — Канберра. Крупнейший город — Сидней.")]
        with self.qwen("Австралия"):
            self.assertIn("Канберра", self.facts.look_up("app", "столица австралии", NOW))
        facts._pages.clear()
        self.pages = [("Маск, Илон", "Илон Рив Маск (англ. Elon Musk; род. 28 июня 1971, Претория) — предприниматель.")]
        with self.qwen("Илон Маск"):
            self.assertIn("55 лет", self.facts.look_up("app", "сколько лет илону маску", NOW))
            self.assertIn("28 июня 1971 года, Претория", self.facts.look_up("app", "а когда он родился", NOW))

    def test_respects_the_limit(self):
        self.status = 429
        with self.qwen("Война и мир"):
            self.assertIsNone(self.facts.look_up("app", "кто написал войну и мир", NOW))
            count = len(self.asked)
            self.assertIsNone(self.facts.look_up("app", "кто написал мастера и маргариту", NOW))
        self.assertEqual(len(self.asked), count)
        self.assertTrue(facts.resting())

    def test_personal_questions_stay_here(self):
        for said in ("кто мой начальник", "когда моя встреча", "где я родился", "что такое ты", "какой телефон лучше купить", "а когда он родился"):
            self.assertFalse(self.facts.factual("app", said), said)


class TalkTests(Base):
    def setUp(self):
        super().setUp()
        self.brain = brain.Brain()

    def test_offers_a_search_instead_of_guessing(self):
        with self.qwen("Нет"), patch.object(offline, "answer") as guess, patch.object(tools, "execute") as run:
            self.assertEqual(self.brain.ask("app", "кто изобрёл квазимодулятор"), "Точного ответа у меня нет. Поискать в интернете?")
            guess.assert_not_called()
            self.assertEqual(self.brain.ask("app", "Да, поищи"), "Открываю результаты поиска.")
            self.assertIn("google.com/search?q=", run.call_args[0][1]["url"])

    def test_health_and_recipes_are_not_invented(self):
        with patch.object(offline, "answer") as guess:
            self.assertIn("к врачу", self.brain.ask("app", "болит голова какую таблетку выпить"))
            self.assertIn("проверенного автора", self.brain.ask("app", "как сварить яйца всмятку"))
            guess.assert_not_called()

    def test_writing_is_a_talk_not_a_command(self):
        for said in ("напиши поздравление маме", "сочини стих про осень", "придумай название для кофейни", "составь план тренировок"):
            self.assertFalse(offline.needs_tools(said), said)
        for said in ("напиши в ворде поздравление", "напиши в блокнот список"):
            self.assertTrue(offline.needs_tools(said), said)

    def test_translation_opens_a_translator_for_rare_languages(self):
        with patch.object(tools, "execute") as run:
            self.assertEqual(self.brain.ask("app", "переведи на узбекский спасибо большое"), "Открываю перевод.")
            self.assertIn("tl=uz", run.call_args[0][1]["url"])
            run.reset_mock()
            self.assertIsNone(facts.translation("переведи на английский спасибо"))
            run.assert_not_called()

    def test_new_phrases(self):
        done = []
        with patch.object(tools, "execute", side_effect=lambda n, a, _: done.append((n, *map(str, a.values()))) or "ok"), \
                patch.object(tools, "navigate", side_effect=lambda k: done.append(("key", k)) or "Готово."), \
                patch.object(tools, "laptop_brightness", side_effect=lambda *a, **k: done.append(("light",)) or "Готово."), patch.object(tools, "find_app", return_value=True):
            for said, want in (("убавь звук до двадцати пяти", ("set_volume", "25")), ("поставь песню believer", ("youtube_play", "песню believer")),
                               ("хочу послушать джаз", ("youtube_play", "джаз")), ("мне нужен калькулятор", ("open_app", "калькулятор")),
                               ("слишком громко", ("media_key", "volume_down", "5")), ("слишком ярко", ("light",)), ("перемотай назад на 10 секунд", ("key", "left"))):
                done.clear()
                self.assertTrue(quick.try_handle(said), said)
                self.assertEqual(done[0], want, said)

    def test_missing_smart_home_is_explained(self):
        with patch.object(offline, "pilot_step") as step:
            self.assertIn("Умный дом можно подключить", local_actions.perform("включи свет на кухне"))
            step.assert_not_called()


if __name__ == "__main__":
    unittest.main()
