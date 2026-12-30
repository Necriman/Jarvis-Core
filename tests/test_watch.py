"""Новости, курсы банка, подписки, расходы и порядок в загрузках. Интернета в проверках нет."""
import json
import os
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import facts
import news
import outside
import personal_bot
import quick
import spending
import tidy
import timers
import watch

NOW = datetime(2026, 12, 30, 12, 0)  # среда
RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>Лента</title>
<item><title>Первая &lt;b&gt;новость&lt;/b&gt; дня - Газета</title><link>https://a.uz/1?a=1&amp;b=2</link><source url="https://a.uz">Газета</source></item>
<item><title>Совсем другое событие</title><link>https://a.uz/2</link></item>
<item><title>Опасная ссылка</title><link>javascript:alert(1)</link></item></channel></rss>""".encode()
ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>Channel</title><entry><title>New video</title><link rel="alternate" href="https://v.com/1"/></entry></feed>"""
CBU = [{"Ccy": "USD", "Nominal": "1", "Rate": "12253.71", "Diff": "67.25", "Date": "29.12.2026"},
       {"Ccy": "EUR", "Nominal": "1", "Rate": "13085", "Diff": "-46", "Date": "29.12.2026"},
       {"Ccy": "RUB", "Nominal": "1", "Rate": "149.23", "Diff": "0", "Date": "29.12.2026"},
       {"Ccy": "CNY", "Nominal": "1", "Rate": "1833", "Diff": "1", "Date": "29.12.2026"}]


class Base(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        for target, name, value in ((facts, "SETTINGS", self.root / "facts.json"), (watch, "FILE", self.root / "watch.json"), (spending, "FILE", self.root / "spending.json"),
                                    (tidy, "DONE", self.root / "tidy.json"), (outside, "JOURNAL", self.root / "journal.json"), (facts, "_banks", {}), (news, "_cache", {}),
                                    (watch, "_later", {}), (watch, "_push", None), (watch, "_tell", None), (watch, "_plans", None)):
            self.enterContext(patch.object(target, name, value))
        facts.save(city={"name": "Ташкент", "lat": 41.3, "lon": 69.3, "country": "UZ"})
        self.replies = {"cbu.uz": json.dumps(CBU).encode()}
        self.asked = []

        def request(url, **options):
            self.asked.append(url)
            for part, body in self.replies.items():
                if part in url:
                    return (body, {}, b"") if isinstance(body, int) else (200, {}, body)
            raise outside.Failed("Нет связи.")

        self.enterContext(patch.object(outside, "request", side_effect=request))
        self.watch = watch.Watch()

    def say(self, text, channel="app", now=NOW):
        return self.watch.handle(channel, text, now)


class RateTests(Base):
    def test_official_rate_and_change(self):
        for text in ("курс доллара", "какой сегодня курс доллара", "сколько стоит доллар", "почем доллар"):
            self.assertEqual(facts.money(text).replace("\u00a0", " "), "Курс Центробанка на 29 декабря: доллар 12 254 сума, за день плюс 67.", text)
        every = facts.money("курс валют")
        for part in ("доллар", "евро", "минус 46", "рубль", "без изменений", "юань"):
            self.assertIn(part, every)

    def test_conversion_uses_the_same_rate(self):
        self.assertIn("1 225 371 сум по курсу Центробанка", facts.money("100 долларов в сумах").replace("\u00a0", " "))
        self.assertIn("408,04 доллара", facts.money("5 миллионов сумов в долларах"))
        self.assertIsNone(facts.money("сколько рублей в кошельке"))
        self.assertIsNone(facts.money("какой курс лучше пройти по программированию"))

    def test_bank_is_down(self):
        self.replies = {"open.er-api.com": json.dumps({"rates": {"USD": 1, "UZS": 12000, "EUR": .9, "RUB": 80, "CNY": 7}}).encode()}
        with patch.object(facts, "_rates", (0.0, {})):
            self.assertIn("12 000", facts.money("курс доллара").replace("\u00a0", " "))
            self.assertNotIn("Центробанка", facts.money("курс доллара"))

    def test_russia(self):
        facts.save(city={"name": "Москва", "lat": 1, "lon": 1, "country": "RU"})
        self.replies["cbr.ru"] = ('<?xml version="1.0" encoding="windows-1251"?><ValCurs Date="30.12.2026"><Valute><CharCode>USD</CharCode><Nominal>1</Nominal>'
                                  '<Value>82,08</Value></Valute></ValCurs>').encode("cp1251")
        self.assertEqual(facts.money("курс доллара"), "Курс Центробанка на 30 декабря: доллар 82,08 рубля.")

    def test_big_numbers(self):
        for said, number in {"полтора миллиона": "1500000", "пятьдесят тысяч": "50000", "12 тысяч 500": "12500", "12 500": "12500", "1,5 млн": "1500000", "50тыс": "50000",
                             "сто двадцать пять тысяч": "125000", "тысяча": "1000"}.items():
            self.assertEqual(facts.large(said), number, said)


class NewsTests(Base):
    def test_feeds(self):
        title, items = news.parse(RSS)
        self.assertEqual((title, [i["title"] for i in items]), ("Лента", ["Первая новость дня", "Совсем другое событие"]))  # javascript: не ссылка
        self.assertEqual(items[0]["source"], "Газета")
        self.assertEqual(news.parse(ATOM), ("Channel", [{"title": "New video", "url": "https://v.com/1", "source": ""}]))
        for bad in (b"<html></html>", b"<rss", b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>'):
            self.assertRaises(outside.Failed, news.parse, bad)

    def test_home_sources_and_topics(self):
        self.replies.update({"gazeta.uz": RSS, "kun.uz": 500, "google": RSS})
        self.assertIn("Первая новость дня", self.say("какие новости"))
        self.assertTrue(all("google" not in u for u in self.asked))
        for text, part in (("расскажи новости спорта", "SPORTS"), ("спортивные новости", "SPORTS"), ("что нового в мире", "WORLD"), ("новости про Теслу", "%D0%A2%D0%B5%D1%81%D0%BB%D1%83")):
            self.asked.clear()
            news._cache.clear()
            self.assertIn("•", self.say(text), text)
            self.assertIn(part, self.asked[0], text)

    def test_links_are_escaped_and_voice_is_short(self):
        self.replies["gazeta.uz"] = RSS
        shown = self.say("новости", "telegram:1")
        self.assertIn('<a href="https://a.uz/1?a=1&amp;b=2">Первая новость дня</a>', shown.html)
        spoken = self.say("новости", "voice")
        self.assertNotIn("http", spoken)
        self.assertNotIn("•", spoken)

    def test_events_are_news_and_not_a_guess(self):
        self.replies.update({"gazeta.uz": RSS, "google": RSS})
        for text in ("что интересного произошло сегодня", "че там в мире творится", "что пишут про выборы", "последние события в Ташкенте", "что случилось сегодня", "что происходит в Казахстане",
                     "что там нового в спорте", "главные события дня"):
            self.assertIn("•", self.say(text) or "", text)

    def test_not_about_news(self):
        for text in ("открой сайт новостей", "найди новости про Apple в гугле", "у меня хорошие новости", "расскажи как проверять новости на правду", "напиши новости для сайта", "что нового",
                     "что нового в жизни", "ты смотрел новости вчера", "запиши в заметки новости", "сделай сводку этой статьи", "курс доллара", "погода",
                     "что случилось в 1991 году", "что происходит в клетке при делении", "что нового в фильме дюна", "что говорят про меня", "что было вчера у нас"):
            self.assertIsNone(self.say(text), text)
        self.assertEqual(self.asked, [])

    def test_internet_is_switched_off(self):
        facts.save(online=False)
        self.assertIn("выключена", self.say("новости"))
        self.assertEqual(self.asked, [])


class SubscriptionTests(Base):
    def item(self):
        return watch.load()[-1]

    def test_schedules(self):
        for text, what, days, at in (
                ("присылай мне новости каждый день в 9", ["news:"], [], "09:00"),
                ("Присылай новости спорта и курс доллара каждое утро в телеграм", ["news:спорт", "rates:USD"], [], "08:00"),
                ("присылай курс валют по будням в 10:30", ["rates"], [0, 1, 2, 3, 4], "10:30"),
                ("присылай сводку каждое утро в семь тридцать", ["brief"], [], "07:30"),
                ("подпиши меня на новости экономики по понедельникам и средам в 9", ["news:экономика"], [0, 2], "09:00"),
                ("хочу получать новости про Теслу каждый вечер", ["news:Теслу"], [], "19:00"),
                ("присылай погоду каждый день в 7 вечера", ["weather"], [], "19:00"),
                ("предупреждай меня если будет дождь", ["rain"], [], "08:00")):
            self.assertIn("Готово", self.say(text), text)
            i = self.item()
            self.assertEqual((i["what"], i["days"], i["at"]), (what, days, at), text)
        self.assertEqual(self.say("присылай погоду каждый день в 7 вечера"), "Такая подписка уже есть.")

    def test_asks_for_the_time(self):
        self.assertEqual(self.say("присылай мне новости"), "Во сколько?")
        self.assertIn("20:00", self.say("в 8 вечера"))
        self.say("присылай курс")
        self.assertEqual(self.say("не надо"), "Хорошо, не буду.")
        self.assertEqual(len(watch.load()), 1)

    def test_digest(self):
        self.replies.update({"gazeta.uz": RSS, "open-meteo": json.dumps({"current": {"temperature_2m": 5, "weather_code": 0, "wind_speed_10m": 1}, "daily": {
            "temperature_2m_max": [9], "temperature_2m_min": [1], "weather_code": [61], "precipitation_probability_max": [80], "sunrise": ["x"], "sunset": ["x"]}}).encode()})
        self.say("запомни день рождения мамы 30 декабря")
        with patch.object(watch, "_plans", return_value="Сегодня среда.\n15:00 — созвон"):
            text = str(watch.compose(["brief"], now=NOW)[0])
        for part in ("Среда, 30 декабря", "от 1 до 9", "Центробанка", "день рождения мамы", "15:00 — созвон", "Первая новость"):
            self.assertIn(part, text)
        self.assertNotIn("Сегодня среда", text)
        self.assertIn("80%", watch.compose(["rain"], now=NOW)[0])
        self.replies["open-meteo"] = self.replies["open-meteo"].replace(b"[80]", b"[20]")
        self.assertIsNone(watch.compose(["rain"], now=NOW)[0])  # дождя не будет — молчим

    def test_too_often(self):
        self.assertIn("Чаще раза в час", self.say("присылай курс каждые 5 минут"))
        self.assertIn("пять минут", self.say("напоминай каждую минуту дышать"))
        self.assertEqual(watch.load(), [])

    def test_reminders(self):
        for text, said, fields in (("напоминай каждый день в 10 пить воду", "пить воду", {"at": "10:00"}), ("Напоминай по будням в 18:00 позвонить Маме", "позвонить Маме", {"at": "18:00"}),
                                   ("напоминай мне каждые 2 часа размяться", "размяться", {"every": 7200}), ("напомни каждый понедельник в 9 сдать отчёт", "сдать отчёт", {"days": [0]})):
            self.say(text)
            self.assertEqual({k: self.item()[k] for k in ("text", *fields)}, {"text": said, **fields}, text)
        with patch.object(timers, "load", return_value=[]):
            self.assertIn("размяться каждые 2 часа", self.say("мои напоминания"))
        self.assertIn("размяться", self.say("отмени напоминание размяться"))
        self.assertIsNone(self.say("отмени напоминание про молоко"))
        self.assertIsNone(self.say("напомни завтра в 9 позвонить"))  # один раз — это обычное напоминание

    def test_simple_switches(self):
        self.say("присылай новости спорта по будням в 7")  # сложную подписку переключатель не трогает
        watch.simple("news", "09:00", True, "мир")
        watch.simple("news", "19:30", True, "спорт")
        self.assertEqual([(i["what"], i["at"]) for i in watch.load() if not i["days"]], [(["news:спорт"], "19:30")])
        watch.simple("news", "", False)
        self.assertEqual(len(watch.load()), 1)
        for kind, at in (("weather; rm", "09:00"), ("brief", "25:00"), ("brief", "")):
            self.assertRaises(outside.Failed, watch.simple, kind, at, True)

    def test_stop(self):
        for text in ("присылай новости спорта и курс каждый день в 9", "присылай новости каждый день в 10", "напоминай каждый день в 10 пить воду", "запомни день рождения мамы 5 мая"):
            self.say(text)
        self.assertIn("спорт", self.say("отпишись от новостей спорта"))
        self.assertEqual(watch.load()[0]["what"], ["rates"])  # курс остался
        self.assertIn("пить воду", self.say("не напоминай пить воду"))
        self.assertIn("главные новости", self.say("удали подписку 2"))
        self.say("отпишись от всего")
        self.assertEqual([i["kind"] for i in watch.load()], ["birthday"])

    def test_due_once_a_day(self):
        self.replies["gazeta.uz"] = RSS
        push = Mock(return_value=True)
        with patch.object(watch, "_push", push):
            self.say("присылай новости каждый день в 9")
            watch.tick(["send"], NOW.replace(hour=13))
            push.reset_mock()  # сегодня девять уже прошло
            day = NOW + timedelta(days=1)
            for hour, times in ((8, 0), (9, 1), (10, 1), (14, 1)):
                watch.tick(["send"], day.replace(hour=hour))
                self.assertEqual(push.call_count, times, hour)
            self.assertIn("Первая", push.call_args[0][0])
            watch.tick(["send"], (day + timedelta(days=1)).replace(hour=9))
            self.assertIn("Свежих заголовков нет", push.call_args[0][0])  # вчерашнее не повторяем

    def test_late_computer(self):
        send, remind = {"kind": "send", "at": "09:00"}, {"kind": "remind", "at": "09:00"}
        self.assertTrue(watch.due(send, NOW.replace(hour=11)))
        self.assertFalse(watch.due(remind, NOW.replace(hour=11)))
        self.assertFalse(watch.due(send, NOW.replace(hour=16)))
        self.assertFalse(watch.due({"kind": "remind", "every": 3600, "next": 0}, NOW.replace(hour=3)))

    def test_no_connection_is_tried_again(self):
        self.say("присылай новости каждый день в 9")
        push, morning = Mock(return_value=True), (NOW + timedelta(days=1)).replace(hour=9)
        with patch.object(watch, "_push", push):
            watch.tick(["send"], morning)
            self.assertEqual((push.call_count, watch.load()[0]["last"]), (0, "2026-12-30"))
            self.replies["gazeta.uz"] = RSS
            watch.tick(["send"], morning)  # пять минут ещё не прошли
            push.assert_not_called()
            watch._later.clear()
            watch.tick(["send"], morning)
            push.assert_called_once()

    def test_without_a_bot_says_aloud(self):
        self.replies["gazeta.uz"] = RSS
        tell = Mock()
        with patch.object(watch, "_tell", tell), patch.object(watch, "_push", Mock(return_value=False)):
            self.assertIn("не подключён", self.say("присылай новости каждый день в 9"))
            watch.tick(["send"], (NOW + timedelta(days=1)).replace(hour=9))
        self.assertNotIn("http", tell.call_args[0][0])

    def test_rate_alert(self):
        for text in ("сообщи когда доллар станет выше 12500", "скажи, если доллар упадёт ниже 12 тысяч"):
            self.assertIn("Сообщу один раз", self.say(text), text)
        self.assertIn("уже так", self.say("сообщи когда евро станет дороже 12000"))
        push = Mock(return_value=True)
        with patch.object(watch, "_push", push), patch.object(facts, "rate", return_value=12600.0):
            watch.tick(["rate"], datetime.now() + timedelta(hours=1))
        self.assertIn("выше", push.call_args[0][0])
        self.assertEqual([i["up"] for i in watch.load()], [False])

    def test_birthdays(self):
        self.say("запомни день рождения мамы 5 мая")
        self.assertIn("Саши 23 февраля", self.say("у Саши день рождения двадцать третьего февраля"))
        self.assertIn("через 126 дней", self.say("когда день рождения мамы"))
        self.assertEqual(self.say("дни рождения").count("\n"), 1)
        self.assertIsNone(self.say("когда день рождения Пушкина"))
        tell = Mock()
        with patch.object(watch, "_tell", tell):
            for moment, said in ((datetime(2027, 5, 4, 12), 0), (datetime(2027, 5, 4, 18), 1), (datetime(2027, 5, 4, 20), 1), (datetime(2027, 5, 5, 9), 2), (datetime(2027, 5, 5, 20), 2)):
                watch.tick(["birthday"], moment)
                self.assertEqual(tell.call_count, said, moment)
        self.assertIn("Удалил", self.say("забудь день рождения Саши"))


class SiteTests(Base):
    def look(self):
        return watch.look(watch.load()[-1])

    def test_page(self):
        page = "<title>Магазин</title><script>var a=1</script><p>Чайник</p><p>Цена 100 000 сум</p><p>Просмотров 15</p>"
        self.replies["shop.uz"] = page.encode()
        self.assertIn("когда страница изменится", self.say("следи за https://shop.uz/item"))
        self.replies["shop.uz"] = page.replace("15", "99").encode()
        self.assertIsNone(self.look()[0])  # счётчик просмотров — не новость
        self.replies["shop.uz"] = page.replace("100 000", "90 000").encode()
        self.assertIn("90 000 сум", self.look()[0])

    def test_word(self):
        self.replies["shop.uz"] = b"<title>x</title><p>net</p>"
        self.say("сообщи когда на https://shop.uz/item появится «в наличии»")
        self.assertIsNone(self.look()[0])
        self.replies["shop.uz"] = "<p>Товар в наличии</p>".encode()
        push = Mock(return_value=True)
        with patch.object(watch, "_push", push):
            watch.tick(["site"], datetime.now() + timedelta(hours=2))
        self.assertIn("в наличии", push.call_args[0][0])
        self.assertEqual(watch.load(), [])

    def test_channel_feed(self):
        self.replies.update({"/feed.xml": ATOM, "v.com": b'<title>Kanal</title><link rel="alternate" type="application/rss+xml" href="/feed.xml">'})
        self.assertIn("выйдет новое", self.say("следи за https://v.com/@kanal"))
        self.assertIsNone(self.look()[0])
        self.replies["/feed.xml"] = ATOM.replace(b"<entry>", b"<entry><title>Fresh one</title><link href='https://v.com/2'/></entry><entry>", 1)
        self.assertIn("Fresh one", self.look()[0])
        self.assertNotIn("New video", self.look()[0])

    def test_unsafe_address(self):
        with patch.object(outside, "_local", return_value=False):
            self.assertIn("https", self.say("следи за http://shop.uz/a"))
        self.assertEqual(watch.load(), [])


class BotTests(Base):
    def test_push_only_to_the_owner(self):
        bot, sent = personal_bot.Bot(Mock()), []
        message = news.Rich("Текст", "<b>Текст</b>")
        with patch.object(personal_bot, "request", side_effect=lambda token, method, **f: sent.append(f)):
            self.assertFalse(bot.push(message))
            bot.session = personal_bot.Session("t", "name")
            self.assertFalse(bot.push(message))  # ещё не привязан
            bot.session = personal_bot.Session("t", "name", 7)
            self.assertTrue(bot.push(None))
            self.assertEqual(sent, [])
            self.assertTrue(bot.push(message))
        self.assertEqual((sent[0]["chat_id"], sent[0]["text"], sent[0]["parse_mode"]), (7, "<b>Текст</b>", "HTML"))


class SpendingTests(Base):
    def test_diary(self):
        for text, reply in (("потратил 50 тысяч на такси", "50 000 сумов, такси"), ("Потратила 120000 на продукты", "170 000"), ("я потратил 20 долларов на книгу", "и 20 долларов"),
                            ("вчера потратил 15000 на кофе", "вчера 15 000"), ("сколько я потратил сегодня", "170 000 сумов и 20 долларов"), ("сколько потратил на такси за неделю", "50 000 сумов"),
                            ("сколько я потратил за месяц", "185 000"), ("удали последний расход", "кофе"), ("сколько я потратил вчера", "не записано")):
            self.assertIn(reply, spending.handle(text, NOW).replace("\u00a0", " "), text)
        for text in ("потратил 2 часа на дорогу", "сколько времени", "потратил много сил"):
            self.assertIsNone(spending.handle(text, NOW), text)


class TidyTests(Base):
    def test_sort_and_return(self):
        where = self.root / "dl"
        (where / "Документы").mkdir(parents=True)
        (where / "Документы" / "a.pdf").write_text("старый")
        for name in ("a.pdf", "b.jpg", "c.crdownload", "d.exe", ".hidden.pdf"):
            (where / name).write_text(name)
            os.utime(where / name, (1, 1))
        (where / "new.pdf").write_text("x")
        t, before = tidy.Tidy(), sorted(p.name for p in where.iterdir())
        with patch.object(tidy, "folder", return_value=where):
            self.assertIn("Разложить?", t.handle("app", quick.clean("разбери загрузки")))
            self.assertEqual(sorted(p.name for p in where.iterdir()), before)  # до «да» ничего не трогаем
            self.assertIsNone(t.handle("voice", "да"))
            self.assertIn("3 файла", t.handle("app", "да"))
            self.assertEqual((where / "Документы" / "a.pdf").read_text(), "старый")
            self.assertTrue((where / "Документы" / "a (2).pdf").exists() and (where / "new.pdf").exists() and (where / "c.crdownload").exists())
            self.assertIn("Вернул 3", t.handle("app", quick.clean("верни файлы обратно")))
            self.assertEqual({p.name for p in where.iterdir() if p.is_file()}, {"a.pdf", "b.jpg", "c.crdownload", "d.exe", ".hidden.pdf", "new.pdf"})
            t.handle("app", "разбери загрузки")
            self.assertIn("не трогаю", t.handle("app", "нет"))


if __name__ == "__main__":
    unittest.main()
