"""Новости из открытых лент: заголовки, источник и ссылка. Ключи и аккаунты не нужны.

Чужой текст здесь только показывают: ни команды, ни модели его не выполняют."""
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from html import escape, unescape
from urllib.parse import urlencode

import facts
import outside
from outside import Failed

GOOGLE = "https://news.google.com/rss"
HOME = {  # свои издания страны: (название, лента)
    "UZ": (("Газета.uz", "https://www.gazeta.uz/ru/rss/"), ("Kun.uz", "https://kun.uz/news/rss?lang=ru")),
}
HOME_BUSINESS = {"UZ": (("Spot", "https://www.spot.uz/ru/rss/"),)}
COUNTRIES = {"UZ": "Узбекистан", "RU": "Россия", "KZ": "Казахстан", "KG": "Кыргызстан", "TJ": "Таджикистан", "BY": "Беларусь", "AZ": "Азербайджан",
             "AM": "Армения", "GE": "Грузия", "TM": "Туркменистан", "MD": "Молдова"}
TOPICS = {  # как называем: (как могут сказать, раздел Google Новостей)
    "спорт": (r"спорт\w*", "SPORTS"), "экономика": (r"эконом\w*|бизнес\w*|финанс\w*", "BUSINESS"),
    "технологии": (r"технолог\w*|технич\w*|гаджет\w*|айти|it|ит", "TECHNOLOGY"), "наука": (r"наук\w*|научн\w*", "SCIENCE"),
    "здоровье": (r"здоровь\w*|медицин\w*", "HEALTH"), "культура": (r"культур\w*|развлечени\w*|шоу ?бизнес\w*|кино", "ENTERTAINMENT"),
    "мир": (r"мир|мира|мире|мировы\w*|зарубежн\w*|международн\w*|за рубежом", "WORLD")}
_cache = {}


class Rich(str):
    """Ответ с тремя видами: обычный текст, .html для Telegram и .spoken для голоса."""

    def __new__(cls, text: str, html: str = "", spoken: str = ""):
        made = super().__new__(cls, text)
        made.html, made.spoken = html or escape(text, quote=False), spoken or text
        return made


def join(parts: list) -> Rich:
    parts = [p if isinstance(p, Rich) else Rich(p) for p in parts if p]
    return Rich("\n\n".join(parts), "\n\n".join(p.html for p in parts), " ".join(p.spoken for p in parts))


def topic(said: str) -> str:
    """«спорта» → «спорт». Незнакомое слово остаётся как есть: по нему ищем."""
    said = " ".join(said.split())
    stem = COUNTRIES.get(_country(), "").lower()[:-1]
    if stem and re.fullmatch(rf"(?:в |во )?{stem}\w{{0,3}}|местн\w+|(?:моей |нашей )?стран\w+", said.lower()):
        return ""  # новости своей страны и есть главные
    return next((name for name, (words, _) in TOPICS.items() if re.fullmatch(words, said.lower())), said)


def plain(text: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", unescape(text or ""))).split())


def parse(raw: bytes) -> tuple[str, list[dict]]:
    """RSS или Atom → (название, записи). Записи: title, url, source."""
    if b"<!ENTITY" in raw[:4000] or b"<!DOCTYPE" in raw[:4000]:
        raise Failed("Это не лента новостей.")
    try:
        root = ET.fromstring(raw.strip())
    except ET.ParseError:
        raise Failed("Лента новостей повреждена.") from None

    def tag(node):
        return node.tag.rsplit("}", 1)[-1].lower() if isinstance(node.tag, str) else ""

    def child(node, name):
        return next((c for c in node if tag(c) == name), None)

    if tag(root) not in ("rss", "feed", "rdf"):
        raise Failed("Это не лента новостей.")
    channel = child(root, "channel")
    head = channel if channel is not None else root
    name = child(head, "title")
    items = []
    for node in root.iter():
        if tag(node) not in ("item", "entry"):
            continue
        title, link, source = child(node, "title"), child(node, "link"), child(node, "source")
        text = plain(title.text) if title is not None else ""
        url = ((link.text or "").strip() or link.get("href", "")) if link is not None else ""
        origin = plain(source.text) if source is not None else ""
        if origin:
            text, origin = text.removesuffix(" - " + origin), re.sub(r"^https?://(?:www\.)?|/$", "", origin)
        if text and re.match(r"https?://", url):
            items.append({"title": text[:220], "url": url, "source": origin})
    return plain(name.text) if name is not None else "", items


def feed(url: str, text: str, source: str = "") -> list[dict]:
    """Записи ленты. text — что увидит хозяин в журнале."""
    at, items = _cache.get(url, (-1e9, []))
    if time.monotonic() - at < 300:
        return items
    status, _, raw = outside.request(url, kind="Новости", text=text, timeout=12, limit=4_000_000, follow=True, headers={"Accept": "application/rss+xml, */*"})
    if status != 200:
        raise Failed("Лента новостей не ответила.")
    items = [{**i, "source": i["source"] or source} for i in parse(raw)[1]]
    _cache[url] = time.monotonic(), items
    for old in [u for u, (t, _) in _cache.items() if time.monotonic() - t > 3600]:
        del _cache[old]
    return items


def _google(path: str, text: str, **query) -> list[dict]:
    country = "UA" if _country() == "UA" else "RU"  # только у этих стран есть русский выпуск
    return feed(f"{GOOGLE}{path}?" + urlencode({**query, "hl": "ru", "gl": country, "ceid": country + ":ru"}), text)


def _country() -> str:
    return (facts.settings()["city"] or {}).get("country", "")


def _mixed(sources, text) -> list[dict]:
    """По очереди из каждого издания. Одно не ответило — хватит остальных."""
    lists, problem = [], None
    with ThreadPoolExecutor(4) as pool:  # все издания сразу
        for job in [pool.submit(feed, url, text, name) for name, url in sources]:
            try:
                lists.append(job.result())
            except Failed as exc:
                problem = exc
    if not lists and problem:
        raise problem
    return [part[i] for i in range(max(map(len, lists), default=0)) for part in lists if i < len(part)]


def latest(about: str = "", count: int = 6, seen=()) -> list[dict]:
    """Свежие заголовки. about — раздел, страна или любые слова; пусто — главное. seen — что уже присылали."""
    if not facts.settings()["online"]:
        raise Failed("Справка из интернета выключена. Включить её можно на странице подключений.")
    about, home = topic(about), _country()
    if not about and home not in ("", "RU", "UA"):
        found = _mixed(HOME[home], "Главное") if home in HOME else _google("/search", "Главное", q=COUNTRIES.get(home, "") + " when:1d")
    elif not about:
        found = _google("", "Главное")
    elif about == "экономика" and home in HOME_BUSINESS:
        found = _mixed(HOME_BUSINESS[home], about)
    elif about in TOPICS:
        found = _google("/headlines/section/topic/" + TOPICS[about][1], about)
    else:
        found = _google("/search", about, q=about + " when:7d")
    result, words = [], []
    for item in found:
        mine = {w[:5] for w in re.findall(r"\w{4,}", item["title"].lower())}
        if key(item) in seen or any(len(mine & other) > .6 * min(len(mine), len(other)) for other in words if mine and other):
            continue  # то же событие другими словами
        words.append(mine)
        result.append(item)
        if len(result) == count:
            break
    return result


def key(item: dict) -> str:
    """Короткая метка заголовка: по ней помним, что уже присылали."""
    import hashlib

    return hashlib.sha1(item["title"].lower().encode()).hexdigest()[:10]


def heading(about: str) -> str:
    about = topic(about)
    return "Главные новости" if not about else "Новости мира" if about == "мир" else f"Новости: {about}" if about in TOPICS else f"Новости по запросу «{about}»"


def text(items: list[dict], about: str = "") -> Rich:
    head = heading(about)
    if not items:
        return Rich(f"{head}. Свежих заголовков нет.")

    def end(title):
        return title if title[-1] in ".!?…" else title + "."

    lines = [f"• {i['title']}" + (f" ({i['source']})" if i["source"] else "") for i in items]
    links = [f"• <a href=\"{escape(i['url'])}\">{escape(i['title'], quote=False)}</a>"
             + (f" <i>{escape(i['source'], quote=False)}</i>" if i["source"] else "") for i in items]
    return Rich("\n".join([head + ":", *lines]), "\n".join([f"<b>{escape(head, quote=False)}</b>", *links]),
                " ".join([head + ".", *(end(i["title"]) for i in items[:3])]))
