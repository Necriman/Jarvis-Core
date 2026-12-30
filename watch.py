"""Дежурный: что присылать по расписанию и за чем следить. Новости, курс, погода, сводка, пороги курса, новое на сайте,
повторяющиеся напоминания и дни рождения.

Сам ничего не включает: каждая строка в watch.json появилась по просьбе хозяина и видна по команде «мои подписки».
Чужой текст (заголовки, страницы) только пересылается хозяину, выполнить его нечему."""
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta
from html import escape
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

import common
import config
import facts
import news
import outside
import quick
import when
from news import Rich
from outside import Failed

log = logging.getLogger("jarvis.watch")
FILE = config.BASE_DIR / "watch.json"
LIMIT = 40
DAYS = ("понедельник", "вторник", "сред", "четверг", "пятниц", "суббот", "воскресень")
DAY_NAMES = ("понедельникам", "вторникам", "средам", "четвергам", "пятницам", "субботам", "воскресеньям")
MONTHS = facts._MONTH_STEMS
_lock = threading.RLock()
_push = _tell = _plans = _thread = None
_later = {}  # id -> до какого времени не повторять неудавшееся

# ---------- список ----------


def load() -> list[dict]:
    with _lock:
        return common.load_json(FILE, [])


def add(**item) -> dict:
    with _lock:
        items = load()
        if len(items) >= LIMIT:
            raise Failed(f"Подписок уже {LIMIT}. Уберите лишние: скажите «мои подписки».")
        item["id"] = max((i["id"] for i in items), default=0) + 1
        common.save_json(FILE, [*items, item])
    return item


def change(number: int, **fields) -> None:
    with _lock:
        common.save_json(FILE, [{**i, **fields} if i["id"] == number else i for i in load()])


def remove(numbers) -> None:
    with _lock:
        common.save_json(FILE, [i for i in load() if i["id"] not in numbers])


def describe(item: dict) -> str:
    kind = item["kind"]
    if kind == "send":
        return f"{', '.join(map(_what_name, item['what']))} {_when_name(item)}" + (" вслух" if item.get("to") == "voice" else "")
    if kind == "remind":
        return f"напоминание «{item['text']}» {_when_name(item)}"
    if kind == "rate":
        return f"{facts._FORMS[item['code']][0]} {'выше' if item['up'] else 'ниже'} {facts._money(item['limit'], item['to_code'])}"
    if kind == "birthday":
        return f"день рождения {item['who']} {item['day']} {common.MONTHS[item['month'] - 1]}"
    return f"страница {item['name']}" + (f", жду «{item['word']}»" if item.get("word") else "")


def _what_name(what: str) -> str:
    kind, _, about = what.partition(":")
    names = {"rates": "курс валют", "weather": "погода", "brief": "сводка дня", "rain": "предупреждение о дожде"}
    if kind == "rates" and about:
        return "курс: " + ", ".join(facts._FORMS[c][0] for c in about.split(","))
    head = news.heading(about)
    return names.get(kind) or head[0].lower() + head[1:]


def _when_name(item: dict) -> str:
    if item.get("every"):
        return f"{'каждый час' if item['every'] == 3600 else 'каждые ' + common.span(item['every'])} с 8 до 23"
    days = item.get("days") or []
    which = {(): "каждый день", (0, 1, 2, 3, 4): "по будням", (5, 6): "по выходным"}.get(tuple(days)) or "по " + ", ".join(DAY_NAMES[d] for d in days)
    return f"{which} в {item['at'].lstrip('0') if not item['at'].startswith('00') else item['at'][1:]}"


def listing() -> str:
    items = load()
    if not items:
        return "Подписок пока нет. Скажите, например, «присылай новости каждый день в 9» или «сообщи, когда доллар станет ниже 12000»."
    return "\n".join(f"{n}. {describe(i)[0].upper()}{describe(i)[1:]}" for n, i in enumerate(items, 1))


def simple(kind: str, at: str, on: bool, about: str = "") -> None:
    """Переключатель на странице настройки: одна ежедневная рассылка каждого вида. Сложные подписки он не трогает."""
    if kind not in ("brief", "news", "rates", "rain") or on and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", at):
        raise Failed("Укажите время.")
    what = f"news:{news.topic(about[:60])}" if kind == "news" else kind
    with _lock:
        old = [i for i in load() if plain_daily(i) == kind]
        remove({i["id"] for i in old})
        if on:
            now = datetime.now()
            add(kind="send", what=[what], to="telegram", days=[], at=at, last=f"{now:%Y-%m-%d}" if f"{now:%H:%M}" >= at else "")


def plain_daily(item: dict) -> str:
    """Вид простой ежедневной рассылки или пусто."""
    simple_one = item["kind"] == "send" and len(item["what"]) == 1 and not item.get("days") and item.get("at") and item.get("to") != "voice"
    return item["what"][0].partition(":")[0] if simple_one else ""


# ---------- что прислать ----------

def compose(what: list[str], seen=(), now: datetime | None = None) -> tuple[Rich | None, list[str]]:
    """(сообщение, метки заголовков). Часть не получилась — остальное всё равно придёт; не получилось ничего — Failed."""
    now, parts, keys, problem = now or datetime.now(), [], [], None
    if "brief" in what:
        parts.append(Rich(f"{common.day_name(now.date()).capitalize()}."))
    for one in what:
        for step in ("weather", "rates", "plans", "news:") if one == "brief" else (one,):
            kind, _, about = step.partition(":")
            try:
                if kind == "news":
                    items = news.latest(about, 5 if one == "brief" else 8, seen)
                    keys += [news.key(i) for i in items]
                    parts.append(news.text(items, about))
                elif kind == "rates":
                    parts.append(Rich(facts.rates(about.split(",") if about else ("USD", "EUR", "RUB") if one == "brief" else ())))
                elif kind == "weather":
                    if (said := facts.weather("погода", now)) and not said.endswith("?"):
                        parts.append(Rich(said))
                elif kind == "plans":
                    lines = [x for x in (_plans() if _plans else "").split("\n")[1:] if "пока пусто" not in x]  # первая строка — дата, она уже есть
                    if lines := _birthday_lines(now.date()) + lines:
                        parts.append(Rich("\n".join(["Планы:", *lines])))
                elif kind == "rain":
                    said = facts.weather("будет ли сегодня дождь", now) or ""
                    chance = re.search(r"осадков (\d+)", said)
                    if chance and int(chance[1]) >= 50:
                        parts.append(Rich(f"☔ Сегодня вероятны осадки: {chance[1]}%. Возьмите зонт.", spoken=f"Сегодня вероятны осадки, {chance[1]} процентов. Возьмите зонт."))
            except Failed as exc:
                problem = exc
    parts = [p for p in parts if p]
    if not parts and problem:
        raise problem
    return news.join(parts) if parts else None, keys


def _birthday_lines(day: date) -> list[str]:
    return [f"🎂 Сегодня день рождения {i['who']}." for i in load() if i["kind"] == "birthday" and _falls(i, day)]


def _falls(item: dict, day: date) -> bool:
    if (item["month"], item["day"]) == (2, 29) and (day + timedelta(days=1)).month == 3 and day.month == 2:
        return True  # в обычный год поздравляем 28 февраля
    return (day.month, day.day) == (item["month"], item["day"])


def deliver(message: Rich, to: str = "telegram") -> None:
    """В Telegram, а без бота — вслух и в окно. Ошибка связи поднимается наверх: попробуем позже."""
    if to != "voice" and _push and _push(message):
        return
    if _tell:
        _tell(message.spoken)


def connected() -> bool:
    return bool(_push and _push(None))


# ---------- сайты ----------

class _Page(HTMLParser):
    """Видимый текст строками, название и адрес ленты новостей страницы."""

    def __init__(self):
        super().__init__()
        self.lines, self.title, self.rss, self._skip, self._in_title = [], "", "", 0, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript", "svg", "template"):
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "link" and not self.rss and "alternate" in (a.get("rel") or "") and re.search(r"rss|atom", a.get("type") or ""):
            self.rss = a.get("href") or ""

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg", "template"):
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        text = " ".join(data.split())
        if self._in_title:
            self.title = self.title or text
        elif text and not self._skip:
            self.lines.append(text[:300])


def _read(url: str) -> tuple[str, bytes]:
    host = urlsplit(url).hostname or "сайт"
    status, headers, raw = outside.request(url, kind="Слежу за страницей", text=host, timeout=15, limit=6_000_000, follow=True,
                                           headers={"Accept": "text/html, application/rss+xml, */*"})
    if status != 200:
        raise Failed(f"{host} не открылся (код {status}).")
    charset = re.search(r"charset=([\w-]+)", headers.get("content-type", "") + raw[:2000].decode("ascii", "ignore"), re.I)
    try:
        return raw.decode(charset[1] if charset else "utf-8", "replace"), raw
    except LookupError:
        return raw.decode("utf-8", "replace"), raw


def _entries(raw: bytes) -> tuple[str, list[dict]] | None:
    if not re.search(rb"<(?:rss|feed|rdf:RDF)[\s>]", raw[:3000]):
        return None
    return news.parse(raw)


_PRICE = re.compile(r"\d[\d  .,]*(?:сум\w*|so['ʻ‘]?m|uzs|руб\w*|₽|\$|€|₸|usd|eur|тенге)|(?:\$|€)\s?\d", re.I)


def _mark(line: str) -> str:
    """Метка строки. Счётчики и часы меняются постоянно, поэтому цифры важны только в ценах."""
    return line.lower() if _PRICE.search(line) else re.sub(r"\d+", "#", line.lower())


def _short(text: str) -> str:
    import hashlib

    return hashlib.sha1(text.encode()).hexdigest()[:8]


def look(item: dict) -> tuple[Rich | None, dict]:
    """Проверить страницу: (что нового, поля для записи). Первый раз только запоминает."""
    text, raw = _read(item.get("feed") or item["url"])
    first, seen = "seen" not in item, set(item.get("seen", []))
    name = escape(item["name"], quote=False)
    if (found := _entries(raw)) and not item.get("word"):
        items = found[1][:100]
        fresh = [i for i in items if news.key(i) not in seen][:5]
        fields = {"seen": [news.key(i) for i in items]}
        if first or not fresh:
            return None, fields
        return Rich("\n".join([f"Новое: {item['name']}", *(f"• {i['title']}" for i in fresh)]),
                    "\n".join([f"<b>Новое: {name}</b>", *(f"• <a href=\"{escape(i['url'])}\">{escape(i['title'], quote=False)}</a>" for i in fresh)]),
                    f"Новое: {item['name']}. {fresh[0]['title']}."), fields
    page = _Page()
    page.feed(text)
    link = f"<a href=\"{escape(item['url'])}\">{name}</a>"
    if word := item.get("word"):
        there = word.lower() in " ".join(page.lines).lower()
        if there and not first:
            return Rich(f"На странице {item['name']} появилось «{word}». {item['url']}", f"На странице {link} появилось «{escape(word, quote=False)}».",
                        f"На странице {item['name']} появилось «{word}»."), {"done": True}
        return None, {"seen": [], "there": there}
    marks = list(dict.fromkeys(_short(_mark(line)) for line in page.lines))[:4000]
    fresh = [line for line in dict.fromkeys(page.lines) if len(line) > 3 and re.search(r"[^\W\d_]{2}|" + _PRICE.pattern, line) and _short(_mark(line)) not in seen][:5]
    if first or not fresh:
        return None, {"seen": marks}
    shown = [line[:160] for line in fresh]
    return Rich("\n".join([f"Страница изменилась: {item['name']}", *(f"• {s}" for s in shown), item["url"]]),
                "\n".join([f"Страница изменилась: {link}", *(f"• {escape(s, quote=False)}" for s in shown)]),
                f"Страница {item['name']} изменилась."), {"seen": marks}


def _start_site(url: str, word: str) -> str:
    url = outside.check(quote(url if "://" in url else "https://" + url, safe=":/?#[]@!$&'()*+,;=%~"))
    url = re.sub(r"^(https://t\.me)/(?!s/)(\w{4,})/?$", r"\1/s/\2", url)  # открытый канал Telegram: лента видна только так
    text, raw = _read(url)
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    if found := _entries(raw):
        name, feed = found[0], ""
    else:
        page = _Page()
        page.feed(text)
        name, feed = page.title, "" if word else page.rss
    item = {"kind": "site", "url": url, "name": (name or host).removesuffix(" - YouTube")[:80], "word": word}
    if feed:
        try:
            feed = outside.check(urljoin(url, feed))
            if _entries(_read(feed)[1]):
                item["feed"] = feed
        except Failed:
            pass  # лента не открылась: следим за самой страницей
    _, fields = look(item)
    if word and fields.get("there"):
        return f"«{word}» на странице уже есть."
    fields.pop("there", None)
    if any(i["kind"] == "site" and i["url"] == url and i.get("word", "") == word for i in load()):
        return "За этой страницей я уже слежу."
    add(**item, **fields, next=time.time() + 3600)
    what = f"когда появится «{word}»" if word else "когда выйдет новое" if item.get("feed") or found else "когда страница изменится"
    return f"Слежу: {item['name']}. Проверяю раз в час и сообщу, {what}." + _hint()


# ---------- время в просьбе ----------

_TIME = re.compile(rf"\b(?:{when._CLOCK}|в \d{{1,2}}:\d\d)(?: (?:утра|дня|вечера|ночи))?\b")
_WEEK = "|".join(stem + r"\w*" for stem in DAYS)
_INTERVAL = re.compile(r"\b(?:кажды[ейх]|каждую|каждое|раз в)(?: (\d+))? (полчаса|минут\w*|час\w*)\b")
_REGULAR = re.compile(rf"\b(?:(?:кажд\w+|по)(?: (?:{_WEEK})(?:(?: и| ,)? (?:{_WEEK}))*)|каждый день|каждое утро|каждый вечер|ежедневно|каждый будний день|по утрам|по вечерам|"
                      r"(?:по|в) будн\w+(?: дн\w+)?|по рабочим дням|(?:по|в) выходны\w+|каждую неделю|раз в день)\b")


def schedule(line: str) -> tuple[dict, str] | None:
    """«новости каждый день в 9» → ({"days": [], "at": "09:00"}, «новости»). at пусто — время не назвали. None — не расписание."""
    if m := _INTERVAL.search(line):
        size = 1800 if m[2] == "полчаса" else int(m[1] or 1) * (3600 if m[2].startswith("час") else 60)
        return {"every": size}, " ".join((line[:m.start()] + line[m.end():]).split())
    if not (m := _REGULAR.search(line)):
        return None
    said, days = m[0], []
    if "будн" in said or "рабочим" in said:
        days = [0, 1, 2, 3, 4]
    elif "выходн" in said:
        days = [5, 6]
    else:
        days = [i for i, stem in enumerate(DAYS) if re.search(rf"\b{stem}", said)]
    rest = line[:m.start()] + " " + line[m.end():]
    at = "08:00" if "утр" in said else "19:00" if "вечер" in said else ""
    if t := _TIME.search(" ".join(rest.split())):
        rest = " ".join(rest.split())
        at, rest = _clock(t[0], "вечер" in said) or at, rest[:t.start()] + " " + rest[t.end():]
    elif t := re.search(r"\b(утром|вечером|днем)\b", rest):
        at, rest = {"утром": "08:00", "вечером": "19:00", "днем": "13:00"}[t[0]], rest.replace(t[0], " ")
    return {"days": days, "at": at}, " ".join(rest.split())


def _clock(said: str, evening=False) -> str:
    """«в 9» → 09:00, «в 7 вечера» → 19:00, просто «в 5» — скорее 17:00: в пять утра рассылку не ждут."""
    if not (found := when.clock(said)):
        return ""
    minutes, exact = found
    if not exact and minutes < 720 and (evening or minutes < 360):
        minutes += 720
    return f"{minutes // 60:02}:{minutes % 60:02}"


def _original(raw: str, rest: str) -> str:
    """Вернуть большие буквы и дефисы: rest — оставшиеся слова просьбы, raw — как её сказали."""
    kept, left = [], rest.split()
    for word in re.findall(r"\S+", raw):
        bare = re.sub(r"[^\w:+%-]", "", word.lower().replace("ё", "е"))
        if left and bare == left[0]:
            kept.append(word)
            left.pop(0)
    return (rest if left else " ".join(kept)).strip(" ,.;:!?—-")


# ---------- разговор ----------

_SEND = re.compile(r"\b(?:присыла(?:й|йте|ть)|пришли|шли|отправля(?:й|йте|ть)|отправь|скидыва(?:й|ть)|скинь|кидай|кинь|подпиши|подписаться|рассылай|"
                   r"говори|рассказывай|читай|сообщай|озвучивай|оповещай|хочу получать|получать)\b")
_ALOUD = re.compile(r"\b(?:говори|рассказывай|читай|озвучивай|вслух|голосом)\b")
_NOW = re.compile(r"\b(?:пришли|отправь|скинь|кинь|вышли)\b")
_TELEGRAM = re.compile(r"\b(?:в|на) (?:мо\w+ )?(?:телеграм\w*|телег\w+|тг|бот\w*|telegram)\b")
_STOP = re.compile(r"(?:больше )?не (?:надо )?(?:больше )?(?:присыла\w+|шли|отправля\w+|скидыва\w+|напомина\w+|говори|рассказывай|следи\w*|предупрежда\w+|сообща\w+)(?: больше)?(.*)|"
                   r"(?:отпиши\w*|отписаться)(?: меня)?(?: от)?(.*)|(?:перестань|прекрати|хватит) (?:мне )?(?:присылать|отправлять|следить|напоминать|сообщать|слать|предупреждать)(.*)|"
                   r"(?:отмени|удали|убери|отключи|останови) (?:подписк\w+|рассылк\w+|слежку|слежение)(.*)")
_LIST = re.compile(r"(?:(?:покажи|какие|все|список|мои|есть|у|меня|что за) )*(?:подпис(?:ки|ок)|рассыл(?:ки|ок))(?: у меня)?(?: есть)?|(?:что|какие новости) ты мне присылаешь|"
                   r"за чем ты следишь")
_REMINDERS = re.compile(r"(?:(?:покажи|какие|мои|все|список|есть|у меня) )*напоминани[яй](?: у меня)?(?: есть)?")
_FORGET = re.compile(r"(?:отмени|удали|убери|отключи) напоминани\w+ (?:о |об |про )?(.+)")
_WATCH = re.compile(r"\b(?:следи|последи|следить|проследи|понаблюдай|подпиши\w*|сообщи|скажи|напиши|дай знать|присылай)\b", re.I)
_URL = re.compile(r"https?://\S+|\b(?:[a-z\d-]+\.)+[a-z]{2,}(?:/\S*)?", re.I)
_ALERT = re.compile(r"\b(?:сообщи|скажи|напиши|предупреди|дай знать|пришли|уведоми|маякни|напомни)\b.*?\b(?:когда|если|как только)\b(.*)")
_UP = re.compile(r"\b(?:выше|больше|дороже|подн\w+|выраст\w+|превыс\w+|дойд\w+|достигн\w+)\b")
_DOWN = re.compile(r"\b(?:ниже|меньше|дешевле|опуст\w+|упад\w+|сниз\w+)\b")
_RAIN = re.compile(r"(?:предупреждай|предупреди|сообщай|говори|присылай|напоминай)(?: меня)?,? (?:(?:о|про) (?:дожд\w+|осадк\w+|зонт\w*)|(?:если|когда) (?:будет |пойдет |ожидается )?(?:дождь|осадки|снег)|взять зонт)"
                   r"(?: если будет дождь)?")
_NEWS = re.compile(r"\b(?:новост\w*|заголовк\w*)\b")
_HAPPENS = re.compile(r"что (?:там |сейчас |сегодня )*(?:(?:нового|происходит|творится)(?: сегодня| сейчас)? (?:в|на) ([\w -]+?)|(?:в|на) ([\w -]+?) (?:происходит|творится|нового))(?: сегодня| сейчас)?")
_TODAY = re.compile(r"что (?:там )?(?:(?:интересного|важного|нового|главного) )?(?:(?:сегодня|за день|вчера) )?(?:произошло|случилось|было)(?: (?:интересного|важного|нового))?(?: в мире)?(?: (?:сегодня|за день|вчера|за сегодня))?")
_WRITE = re.compile(r"что (?:там |сейчас |сегодня )*(?:пишут|говорят|слышно|нового слышно|нового)(?: сейчас| сегодня)? (?:про|о|об|по) ([\w -]+?)(?: сегодня| сейчас)?|"
                    r"(?:последни\w+|главны\w+|свежи\w+|важны\w+) события(?: (?:в|на) ([\w -]+?))?(?: сегодня| дня| за день)?")
_ELSEWHERE = re.compile(r"\b(?:мо\w+|жизни|голове|экране|компьютере|почте|календаре|папке|телеграм\w*|чате|этом|том|фильм\w*|книг\w*|игр\w*|сериал\w*|тебе|меня|тебя|мне|нас|\d+)\b")
_NOT_NEWS = re.compile(r"\b(?:открой|закрой|найди|погугли|загугли|включи|выключи|напиши|напомни|запиши|добавь|удали|почему|зачем|сайт|канал\w*|ютуб\w*|youtube|видео|приложени\w*|придумай|"
                       r"составь|создай|сочини|как|смотрел\w*|хорош\w+|плох\w+|у меня)\b")
_SERVICE = re.compile(r"\b(?:какие|каки[ме]|какая|что|расскажи|покажи|прочитай|прочти|зачитай|скажи|дай|узнай|последни\w+|свежи\w+|сегодняшни\w+|сегодня|сейчас|там|есть|самы\w+|главн\w+|"
                      r"основн\w+|важн\w+|пожалуйста|мне|на|за|день|про|по|о|об|обо|из|в|во|ли|с|и|от|тем[уые]|мои|мой|можешь|хочу|получать|подпиши|меня|а|ну|давай|утро|утром|вечер\w*)\b")
_BIRTH = re.compile(r"\bдн(?:я|и|ей)? рождени\w+|\bдень рождени\w+")
_NTH = ("перв", "втор", "трет", "четверт", "пят", "шест", "седьм", "восьм", "девят", "десят", "одиннадцат", "двенадцат", "тринадцат", "четырнадцат", "пятнадцат",
        "шестнадцат", "семнадцат", "восемнадцат", "девятнадцат", "двадцат", *[f"двадцать {n}" for n in ("перв", "втор", "трет", "четверт", "пят", "шест", "седьм", "восьм", "девят")],
        "тридцат", "тридцать перв")


def subjects(line: str, raw: str = "") -> list[str]:
    """Что прислать: «новости спорта и курс» → ["news:спорт", "rates"]. raw — просьба как есть: в ней большие буквы."""
    found = []
    if re.search(r"\b(?:сводк\w*|дайджест\w*|брифинг\w*)\b", line) and not _NEWS.search(line):
        found.append("brief")
    if m := _NEWS.search(line):
        rest = re.sub(r"\b(?:и )?(?:курс\w*|погод\w*|прогноз\w*)(?: (?:валют\w*|доллар\w*|евро|рубл\w*))*\b", " ", line[:m.start()] + " " + line[m.end():])
        about = " ".join(_SERVICE.sub(" ", _TELEGRAM.sub(" ", _SEND.sub(" ", rest))).split())
        found.append("news:" + news.topic(_original(raw, about) if raw else about))
    if re.search(r"\bкурс\w*\b", line):
        codes = list(dict.fromkeys(c for w in line.split() if (c := facts._coin(w))))
        found.append("rates" + (":" + ",".join(codes) if codes else ""))
    if re.search(r"\b(?:погод\w*|прогноз\w*)\b", line):
        found.append("weather")
    return found


def _hint() -> str:
    return "" if connected() else " Telegram-бот не подключён, поэтому скажу вслух и покажу в окне."


class Watch:
    """Просьбы хозяина. handle возвращает None, если фраза не сюда."""

    def __init__(self):
        self.waiting = {}  # канал -> (до какого времени, запись без времени)

    def cancel(self, channel):
        self.waiting.pop(channel, None)

    def handle(self, channel: str, text: str, now: datetime | None = None) -> str | None:
        try:
            reply = self._handle(channel, text.strip(), now or datetime.now())
        except Failed as exc:
            return f"Не получилось. {exc}"
        if isinstance(reply, Rich) and not channel.startswith(("telegram", "app")):
            return reply.spoken
        return reply

    def _handle(self, channel, raw, now):
        raw = re.sub(r"^(?:джарвис|жарвис|jarvis)[,!\s]+", "", raw, flags=re.I)
        if len(raw) > 400:
            return None
        line = when.digits(raw.replace("—", " "))
        until, item = self.waiting.pop(channel, (0, None))
        if until > time.monotonic():
            if re.fullmatch(r"(?:нет|не надо|отмена|стоп|отбой|ничего)", line):
                return "Хорошо, не буду."
            found = _TIME.search(line) or _TIME.search("в " + line)
            if found and len(line.split()) <= 6:
                return self._schedule(channel, item, {"days": item.pop("days", []), "at": _clock(found[0])}, now)
        bare = re.sub(r"\b(?:пожалуйста|мне)\b", " ", line)
        bare = " ".join(bare.split())
        if _LIST.fullmatch(bare):
            return listing()
        if _REMINDERS.fullmatch(bare) and (own := [i for i in load() if i["kind"] == "remind"]):
            import timers

            return "\n".join([*(["Один раз:", timers.listing()] if timers.load() else []), "Повторяются:", *(f"• {i['text']} {_when_name(i)}" for i in own)])
        if (m := _FORGET.fullmatch(bare)) and (own := [i for i in load() if i["kind"] == "remind" and _same(m[1], i["text"])]):
            remove({i["id"] for i in own})
            return "Больше не беспокою: " + "; ".join(map(describe, own)) + "."
        if m := _STOP.fullmatch(bare):
            return self._stop(bare, next((g for g in m.groups() if g is not None), "").strip())
        if (url := _URL.search(raw)) and _WATCH.search(raw) and not re.search(r"\bкурс", line):
            word = re.search(r"(?:появится|будет|напишут)\s+(?:слово\s+|текст\s+)?[«\"“]?([^«»\"”]{2,60})[»\"”]?\s*$", raw[url.end():], re.I)
            return _start_site(url[0].rstrip(".,;»\")"), word[1].strip(" .") if word else "")
        if (reply := self._alert(raw, line)) is not None:
            return reply
        if (reply := self._birthday(raw, line, now)) is not None:
            return reply
        regular = schedule(line)
        plain = re.sub(r"\b(?:кажд\w+|утро|день|по утрам|ежедневно|пожалуйста|мне)\b", " ", _TIME.sub(" ", line))
        if _RAIN.fullmatch(" ".join(plain.split())):
            return self._schedule(channel, {"kind": "send", "what": ["rain"], "to": "telegram"}, {"days": [], "at": (regular and regular[0].get("at")) or "08:00"}, now)
        if regular and re.search(r"\b(?:напомина\w+|напомни\w*)\b", line):
            return self._remind(channel, raw, regular, now)
        what = subjects(line, raw)
        if _SEND.search(line) and what and (regular or re.search(r"\b(?:присыла\w+|шли|отправля\w+|скидыва\w+|подпиши|подписаться|рассылай|получать|сообщай)\b", line)):
            if _URL.search(raw) or _NOT_NEWS.search(line):
                return None
            what = subjects(regular[1], raw) if regular else what
            to = "voice" if _ALOUD.search(line) and not _TELEGRAM.search(line) else "telegram"
            return self._schedule(channel, {"kind": "send", "what": what, "to": to}, regular[0] if regular else {"days": [], "at": ""}, now)
        return self._at_once(channel, bare, what)

    def _at_once(self, channel, line, what):
        """«Какие новости», «пришли курс в Телеграм», «сводка»."""
        line = re.sub(r"^(?:(?:а|ну|расскажи|скажи) )+", "", re.sub(r"\b(?:че|чо|шо)\b", "что", line))
        place = None
        if m := _HAPPENS.fullmatch(line):
            place = (m[1] or m[2]).strip()
            known = news.topic(place) in ("", *news.TOPICS) or any(place.startswith(c.lower()[:-1]) for c in news.COUNTRIES.values())
            if not known and not re.search(r"\b(?:нового|сегодня|сейчас)\b", line):
                return None  # «что происходит в клетке при делении»
        elif m := _WRITE.fullmatch(line):
            place = (m[1] or m[2] or "").strip()
        elif _TODAY.fullmatch(line) and re.search(r"сегодня|вчера|за день|в мире", line):
            place = ""
        if place is not None:
            if _ELSEWHERE.search(place) or len(place.split()) > 5:
                return None
            what = ["news:" + news.topic(place)]
        elif not what or _NOT_NEWS.search(line):
            return None
        elif what[0].startswith("news:"):
            before = " ".join(_SERVICE.sub(" ", _NOW.sub(" ", _TELEGRAM.sub(" ", _SEND.sub(" ", line[:_NEWS.search(line).start()])))).split())
            if len(line.split()) > 12 or what[0].count(" ") > 3 or before and not re.fullmatch(r"\w+(?:ые|ие|ий)", before):
                return None  # «расскажи, как из новостей узнать…» — уже разговор
        elif not _NOW.search(line) and not re.fullmatch(r"(?:(?:дай|покажи|расскажи|прочитай|скажи|какая|что|сегодняшняя|утренняя|моя|сегодня|на) )*(?:сводк\w+|дайджест\w*|брифинг)(?: (?:на )?(?:дня|сегодня|день))?", line):
            return None  # курс и погоду без «пришли» отвечает справка
        message, _ = compose(what)
        if message is None:
            return "Пока ничего нового."
        if channel.startswith("telegram") or not (_NOW.search(line) or _TELEGRAM.search(line)):
            return message
        if not connected():
            return Rich(message + "\n\nTelegram-бот не подключён.", spoken=message.spoken + " Телеграм-бот не подключён, поэтому читаю здесь.")
        _push(message)
        return "Отправил в Telegram."

    def _schedule(self, channel, item, at, now):
        if at.get("every") or at["at"]:
            new = {**item, **at}
            if any(all(old.get(k) == v for k, v in new.items()) for old in load()):
                return "Такая подписка уже есть."
        if at.get("every"):
            if item["kind"] == "send" and at["every"] < 3600:
                return "Чаще раза в час присылать не буду: новости и курсы так быстро не меняются."
            if at["every"] < 300:
                return "Чаще раза в пять минут напоминать не буду."
            made = add(**item, **at, next=time.time() + at["every"])
        else:
            if not at["at"]:
                self.waiting[channel] = time.monotonic() + 90, {**item, "days": at["days"]}
                return "Во сколько?"
            passed = f"{now:%H:%M}" >= at["at"]
            made = add(**item, **at, last=f"{now:%Y-%m-%d}" if passed else "")
        note = ""
        if any(w in ("weather", "brief", "rain") for w in made.get("what", ())) and not facts.settings()["city"]:
            note = " Для погоды назовите свой город: «мой город Ташкент»."
        verb = "Напоминаю" if made["kind"] == "remind" else "Говорю вслух" if made.get("to") == "voice" else "Присылаю"
        said = f"«{made['text']}» {_when_name(made)}" if made["kind"] == "remind" else describe(made).removesuffix(" вслух")
        return f"Готово. {verb}: {said}." + note + ("" if made.get("to") == "voice" or made["kind"] == "remind" else _hint())

    def _remind(self, channel, raw, regular, now):
        rest = re.sub(r"\b(?:напомина\w+|напомни\w*)\b(?: мне)?", " ", regular[1], count=1)
        rest = re.sub(r"^(?:мне |о том что |что |чтобы я |про то что )+", "", " ".join(rest.split()))
        what = _original(raw, rest)
        if not what:
            return "О чём напоминать? Скажите одной фразой, например «напоминай каждый день в 10 пить воду»."
        return self._schedule(channel, {"kind": "remind", "text": what[:200]}, regular[0], now)

    def _alert(self, raw, line):
        if not (m := _ALERT.search(line)):
            return None
        said = facts.large(raw[raw.lower().find("когда"):] if "когда" in raw.lower() else raw)
        words = said.split()
        coins = list(dict.fromkeys(c for w in words if (c := facts._coin(w))))
        up, down = _UP.search(said), _DOWN.search(said)
        number = re.search(r"\b\d+\b", said)
        if not coins or not (up or down) or not number:
            return None
        exact = re.search(r"\b\d+[.,]\d{1,4}\b(?! ?(?:тыс|млн|мил|млрд))", raw)  # «евро ниже 1,05»
        limit = float((exact or number)[0].replace(",", "."))
        code = coins[0]
        home = "USD" if code in ("BTC", "ETH") else facts.home_money()
        to = next((c for c in coins[1:]), home)
        if code == to:
            return None
        now_rate = facts.rate(code, to)
        rising = bool(up) and not (down and down.start() < up.start())
        if now_rate > limit if rising else now_rate < limit:
            return f"Это уже так: сейчас {facts._FORMS[code][0]} {facts._money(now_rate, to)}."
        add(kind="rate", code=code, to_code=to, up=rising, limit=limit, next=time.time() + 600)
        return (f"Сообщу один раз, когда {facts._FORMS[code][0]} станет {'выше' if rising else 'ниже'} {facts._money(limit, to)}. "
                f"Сейчас {facts._money(now_rate, to)}." + _hint())

    def _birthday(self, raw, line, now):
        if not (m := _BIRTH.search(line)):
            return None
        for i, stem in reversed(list(enumerate(_NTH, 1))):  # «пятого мая» → «5 мая»
            line = re.sub(rf"\b{stem}(?:ого|его|ое|ье|ьего)\b", str(i), line)
        line = re.sub(r"\b([23]0) ([1-9])\b", lambda n: str(int(n[1]) + int(n[2])), line)
        m = _BIRTH.search(line)
        kept = [i for i in load() if i["kind"] == "birthday"]
        on = re.search(rf"\b(\d{{1,2}}) ((?:{'|'.join(s for s in MONTHS)})\w*)\b", line)
        rest = line[:m.start()] + " " + line[m.end():]
        if on:
            rest = rest.replace(on[0], " ")
        who = " ".join(re.sub(r"\b(?:запомни|запиши|добавь|забудь|удали|когда|какого числа|скоро|у|что|мне|скажи|напомни|покажи|о|про|какие|все|список|мои|моей|моего|ближайшие)\b", " ", rest).split())
        if re.match(r"(?:забудь|удали)\b", line):
            gone = [i for i in kept if who and _same(who, i["who"])]
            remove({i["id"] for i in gone})
            return "Удалил: " + ", ".join(describe(i) for i in gone) + "." if gone else "Такого дня рождения у меня нет."
        if on:
            month, day = facts._month(on[2]), int(on[1])
            try:
                date(2024, month, day)
            except ValueError:
                return "Такой даты не бывает."
            if not who or re.search(r"\b(?:\d{4}|родил\w+|кто|сколько|почему)\b", who):
                return None
            who = _original(raw, who)
            remove({i["id"] for i in kept if _same(who, i["who"])})
            add(kind="birthday", who=who[:60], day=day, month=month)
            return f"Запомнил: день рождения {who} {day} {common.MONTHS[month - 1]}. Напомню накануне вечером и утром в сам день."
        if not re.match(r"(?:когда|какие|покажи|список|дни|мои|ближайшие|какого|скажи)\b", line) or len(line.split()) > 9:
            return None
        found = [i for i in kept if not who or _same(who, i["who"])]
        if not found:
            return None if who else "Дней рождения пока не записано. Скажите «запомни день рождения мамы 5 мая»."
        today = now.date()
        found.sort(key=lambda i: ((i["month"], i["day"]) < (today.month, today.day), i["month"], i["day"]))
        return "\n".join(f"{describe(i)[0].upper()}{describe(i)[1:]}, {_left(i, today)}." for i in found[:10])

    def _stop(self, line, which):
        items = load()
        if not items:
            return "Подписок нет."
        which = re.sub(r"\b(?:номер|на|о|об|про|за|от|мне|сайтом|страницей|страницу|подписк\w+|пожалуйста)\b", " ", which)
        which = " ".join(which.split())
        if re.search(r"\b(?:все|всего|всех|ничего)\b", which):
            chosen = [i for i in items if i["kind"] != "birthday"]
        elif m := re.fullmatch(r"(\d+)", which):
            chosen = items[int(m[1]) - 1:int(m[1])] if int(m[1]) else []
        else:
            kinds = {"напомин": "remind", "след": "site"}
            kind = next((k for stem, k in kinds.items() if stem in line), "")
            pool = [i for i in items if i["kind"] != "birthday" and (not kind or i["kind"] == kind)]
            wanted = subjects(which)
            if wanted:
                heads = {w.partition(":")[0] for w in wanted}
                about = {w for w in wanted if w.startswith("news:") and w != "news:"}

                def asked(w):
                    return w in about if about and w.startswith("news:") else w.partition(":")[0] in heads

                chosen = []
                for i in pool:
                    if gone := [w for w in i.get("what", ()) if asked(w)]:
                        rest = [w for w in i["what"] if w not in gone]
                        if rest:  # «новости и курс»: просили убрать только новости
                            change(i["id"], what=rest)
                        else:
                            remove({i["id"]})
                        chosen.append({**i, "what": gone})
                if chosen:
                    return "Больше не присылаю: " + "; ".join(describe(i) for i in chosen) + "."
            elif re.search(r"дожд|зонт|осадк", which):
                chosen = [i for i in pool if "rain" in i.get("what", ())]
            else:
                chosen = [i for i in pool if which and _same(which, describe(i))] or (pool if len(pool) == 1 else [])
        if not chosen:
            return listing() + "\nСкажите «удали подписку» и её номер или «отпишись от всего»."
        remove({i["id"] for i in chosen})
        return "Больше не беспокою: " + "; ".join(describe(i) for i in chosen) + "."


def _same(said: str, name: str) -> bool:
    stems = [w[:max(3, len(w) - 2)] for w in re.findall(r"\w{3,}", said.lower().replace("ё", "е"))]
    return bool(stems) and all(re.search(rf"\b{re.escape(s)}", name.lower().replace("ё", "е")) for s in stems)


def _left(item: dict, today: date) -> str:
    for ahead in range(367):
        if _falls(item, today + timedelta(days=ahead)):
            return "сегодня" if not ahead else "завтра" if ahead == 1 else f"через {common.plural(ahead, 'день', 'дня', 'дней')}"
    return "скоро"


# ---------- работа по времени ----------

LATE = {"send": 6 * 3600, "remind": 1800}  # ноутбук спал: новости ещё пригодятся, а «выпить таблетку» уже поздно


def due(item: dict, now: datetime) -> bool:
    if item.get("every"):
        return item["next"] <= now.timestamp() and 8 <= now.hour < 23
    if item["kind"] in ("rate", "site"):
        return item["next"] <= now.timestamp()
    if item["kind"] == "birthday":
        return bool(_birthday_stamp(item, now)) and item.get("last") != _birthday_stamp(item, now)
    if item.get("days") and now.weekday() not in item["days"] or item.get("last") == f"{now:%Y-%m-%d}":
        return False
    hour, minute = map(int, item["at"].split(":"))
    return 0 <= (now - now.replace(hour=hour, minute=minute, second=0, microsecond=0)).total_seconds() < LATE[item["kind"]]


def _birthday_stamp(item: dict, now: datetime) -> str:
    if _falls(item, now.date()) and now.hour >= 9:
        return f"{now:%Y-%m-%d} день"
    return f"{now:%Y-%m-%d} канун" if _falls(item, now.date() + timedelta(days=1)) and now.hour >= 18 else ""


def fire(item: dict, now: datetime) -> None:
    """Выполнить и записать, что сделано. Failed — попробуем позже, отметки не будет."""
    number, kind = item["id"], item["kind"]
    done = {"next": now.timestamp() + item["every"]} if item.get("every") else {"last": f"{now:%Y-%m-%d}"}
    if kind == "send":
        message, keys = compose(item["what"], set(item.get("seen", ())), now)
        if message:
            deliver(message, item.get("to", "telegram"))
        change(number, **done, seen=(item.get("seen", []) + keys)[-200:])
    elif kind == "remind":
        change(number, **done)  # сначала отметка: повторное напоминание хуже пропущенного сообщения
        said = f"Напоминаю: {item['text']}"
        if _tell:
            _tell(said + ".")
        if _push:
            _push(Rich("⏰ " + said))
    elif kind == "birthday":
        today = _falls(item, now.date())
        said = f"{'Сегодня' if today else 'Завтра'} день рождения {item['who']}."
        change(number, last=_birthday_stamp(item, now))
        deliver(Rich("🎂 " + said, spoken=said))
    elif kind == "rate":
        value = facts.rate(item["code"], item["to_code"])
        if value > item["limit"] if item["up"] else value < item["limit"]:
            deliver(Rich(f"💱 {facts._FORMS[item['code']][0].capitalize()} {'выше' if item['up'] else 'ниже'} {facts._money(item['limit'], item['to_code'])}: "
                         f"сейчас {facts._money(value, item['to_code'])}."))
            remove({number})
        else:
            change(number, next=now.timestamp() + (600 if item["code"] in ("BTC", "ETH") else 1800))
    elif kind == "site":
        message, fields = look(item)
        if message:
            deliver(message)
        if fields.pop("done", False):
            remove({number})
        else:
            fields.pop("there", None)
            change(number, **fields, next=now.timestamp() + 3600)


def tick(kinds, now: datetime | None = None) -> None:
    for item in load():
        moment = now or datetime.now()
        if item["kind"] not in kinds or _later.get(item["id"], 0) > time.monotonic():
            continue
        try:
            if due(item, moment):
                log.info("Дежурный: %s", item["kind"])
                fire(item, moment)
        except Exception as exc:  # noqa: BLE001
            _later[item["id"]] = time.monotonic() + (1800 if item["kind"] == "site" else 300)
            log.warning("Дежурный: %s не вышло (%s: %s)", item["kind"], type(exc).__name__, exc if isinstance(exc, Failed) else "")


def start(push, tell, plans=None) -> None:
    """push(сообщение) → доставлено ли в Telegram, push(None) → подключён ли бот; tell(текст) — сказать вслух; plans() — планы на сегодня."""
    global _push, _tell, _plans, _thread
    _push, _tell, _plans = push, tell, plans
    if _thread:
        return

    def loop(kinds, pause):
        time.sleep(20)  # дать запуститься голосу и боту
        while True:
            try:
                tick(kinds)
            except Exception:  # noqa: BLE001
                log.exception("Сбой дежурного")
            time.sleep(pause)

    # Напоминания не ждут медленного сайта, поэтому потоков два
    _thread = [threading.Thread(target=loop, args=a, name="watch", daemon=True) for a in ((("remind", "birthday"), 15), (("send", "rate", "site"), 20))]
    for thread in _thread:
        thread.start()
