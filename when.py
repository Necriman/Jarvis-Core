"""Время в русской речи: «через полтора часа», «в семь вечера», «завтра в 9:30», «таймер на 5 минут для пиццы»."""
import re
from datetime import datetime, timedelta

NUMBER_WORDS = dict(zip(
    "ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать "
    "пятнадцать шестнадцать семнадцать восемнадцать девятнадцать двадцать тридцать сорок пятьдесят шестьдесят "
    "семьдесят восемьдесят девяносто сто".split(),
    (*range(20), *range(20, 101, 10)),
))
NUMBER_WORDS.update(нуль=0, одна=1, одну=1, две=2)

_UNIT = r"(час(?:а|ов|ик)?|мин(?:ут[ауы]?|уток|утк[иу])?|сек(?:унд[ауы]?)?|день|дн(?:я|ей)|сут(?:ки|ок)|недел[юиь])"
_ANY_UNIT = _UNIT.replace("(", "(?:", 1)
ORDER = ("перв", "втор", "трет", "четверт", "пят", "шест", "седьм", "восьм", "девят", "десят", "одиннадцат", "двенадцат")
NTH = "|".join(ORDER)
_LENGTH = (rf"(?:полчаса|полчасика|полминуты|полтора часа|полторы минуты|четверть часа|пару (?:минут|часов)|"
           rf"(?:\d+ (?:с половиной )?)?{_ANY_UNIT}(?: с половиной)?(?: (?:и )?\d+(?: {_ANY_UNIT})?)?)")
_MINUS = "четверти|пяти|десяти|пятнадцати|двадцати пяти|двадцати"
_PART = r"(?: (утра|дня|вечера|ночи))?"
_CLOCK = (rf"(?:(?:в|на|к) (?:\d{{1,2}}(?:(?::| часов | часа | час | )\d\d)?(?: (?:часов|часа|час|минут))?|час|полдень|полночь|"
          rf"пол(?:овин[уе])? ?(?:{NTH})\w*)|без (?:{_MINUS}|\d{{1,2}}(?: минут)?) (?:час|\d{{1,2}}))")
_WEEKDAY = {"понедельник": 0, "вторник": 1, "среду": 2, "четверг": 3, "пятницу": 4, "субботу": 5, "воскресенье": 6}
_DAY = rf"(?:сегодня|завтра|послезавтра|(?:в|во) (?:{'|'.join(_WEEKDAY)}))"
_SOFT = r"(?:утром|днем|днём|вечером|ночью)"
# «завтра в 9 утра», «в 9 утра завтра», «в понедельник вечером»: день, час и часть суток в любом порядке
_AT = rf"(?:{_DAY} )?(?:{_SOFT} )?{_CLOCK}{_PART.replace('(утра', '(?:утра')}(?: {_SOFT})?(?: {_DAY})?"
_WHEN = rf"(через {_LENGTH}|{_AT}|{_DAY} {_SOFT}|{_SOFT} {_DAY})"

_ASK = re.compile(r"(?:напомни(?:ть)?|(?:поставь|создай|сделай|добавь) напоминание)(?: мне)? (.+)", re.I | re.S)
_FIRST = re.compile(rf"{_WHEN} (.+)", re.I | re.S)
_LAST = re.compile(rf"(.+?) {_WHEN}", re.I | re.S)
_ABOUT = re.compile(r"(?:о том,? что|что|чтобы я|про то,? что)\s+", re.I)
_ALARM = re.compile(rf"(?:разбуди(?: меня)?|(?:поставь |заведи |включи )?будильник)(?: на)? (?:{_WHEN}|(\d{{1,2}}:\d\d))", re.I)
_TIMER = re.compile(rf"(?:(?:поставь|заведи|включи|установи|запусти|засеки) )?(?:таймер )?(?:на )?({_LENGTH})"
                    r"(?: ((?:для|на|про|чтобы) .+))?", re.I | re.S)


def _spell(raw: str) -> str:
    """«1,5 часа», «30мин», «7.30» — к одному виду."""
    raw = re.sub(r"(\d)[.,]5 ?час\w*", r"\1 час 30 минут", raw, flags=re.I)
    raw = re.sub(r"(\d)[.,]5 ?мин\w*", r"\1 минут 30 секунд", raw, flags=re.I)
    raw = re.sub(r"(\d)(?=(?:час|мин|сек))", r"\1 ", raw, flags=re.I)
    return re.sub(r"(?<=\d)[:.](?=\d\d\b)", ":", raw)


def _words(raw: str) -> list[tuple[str, int, int]]:
    """Слова фразы с местом в исходном тексте. Числа словами — цифрами: «сто двадцать пять» → 125, «семь ноль пять» → 7 05."""
    result, total, room, start, end = [], None, 0, 0, 0  # room: к набранному числу ещё можно прибавить меньшее этого

    def flush():
        if total is not None:
            result.append((str(total), start, end))

    for m in re.finditer(r"[\w:+%-]+", raw):
        word = m[0].lower().replace("ё", "е")
        n = NUMBER_WORDS.get(word)
        if n and total is not None and n < room:
            if total == 0:
                result.append((f"0{n}", start, m.end()))
                total, room = None, 0
                continue
            total, end = total + n, m.end()
            room = 10 if n >= 20 else 0
            continue
        flush()
        total = n
        if n is None:
            result.append((word, m.start(), m.end()))
        else:
            start, end = m.start(), m.end()
            room = 100 if n == 100 else 10 if n >= 20 or n == 0 else 0
    flush()
    return result


def digits(raw: str) -> str:
    return " ".join(word for word, _, _ in _words(_spell(raw)))


def duration(text: str) -> int:
    """Длительность в секундах: «10 минут», «полтора часа», «час двадцать», «два с половиной часа». 0 — не понял."""
    s = digits(text)
    for words, plain in (("полчаса", "30 минут"), ("полчасика", "30 минут"), ("полтора часа", "90 минут"),
                         ("полторы минуты", "90 секунд"), ("полминуты", "30 секунд"), ("четверть часа", "15 минут"),
                         ("пару минут", "2 минуты"), ("пару часов", "2 часа"), ("час с половиной", "90 минут")):
        s = re.sub(rf"\b{words}\b", plain, s)
    s = re.sub(r"(\d+) с половиной час\w*", r"\1 час 30 минут", s)
    s = re.sub(r"(\d+) с половиной мин\w*", r"\1 минут 30 секунд", s)
    s = re.sub(r"(час\w*) (?:и )?(\d{1,2})$", r"\1 \2 минут", s)
    size = {"ч": 3600, "м": 60, "с": 1, "д": 86400, "н": 7 * 86400}
    total = 0
    for m in re.finditer(rf"(?:\b(\d{{1,5}}) )?\b{_UNIT}\b", s):
        total += int(m[1] or 1) * (86400 if m[2].startswith("сут") else size[m[2][0]])
    return total


def clock(text: str) -> tuple[int, bool] | None:
    """Время суток: (минут от полуночи, сказано ли точно). «в 7» — не точно: может быть и утро, и вечер."""
    s = digits(text)
    exact = False
    if m := re.search(rf"\bпол(?:овин\w*)? ?({NTH})\w*\b", s):
        h, minute = ORDER.index(m[1]) or 12, 30
    elif m := re.search(rf"\bбез ({_MINUS}|\d{{1,2}})(?: минут)? (час|\d{{1,2}})\b", s):
        minus = {"четверти": 15, "пяти": 5, "десяти": 10, "пятнадцати": 15, "двадцати": 20, "двадцати пяти": 25}
        h, minute = (1 if m[2] == "час" else int(m[2])) - 1 or 12, 60 - (minus.get(m[1]) or int(m[1]))
    elif m := re.search(r"\b(?:на|в|к) (\d{1,2})(\d\d)\b", s):  # «на 730»
        h, minute = int(m[1]), int(m[2])
    elif m := re.search(r"\b(?:на|в|к) (\d{1,2})\b(?:(?::| часов | часа | час | )(\d{1,2})\b)?", s):
        h, minute, exact = int(m[1]), int(m[2] or 0), m[1].startswith("0")
    elif m := re.search(r"\b(\d{1,2}):(\d\d)\b", s):
        h, minute, exact = int(m[1]), int(m[2]), m[1].startswith("0")
    elif re.search(r"\bполдень\b", s):
        h, minute, exact = 12, 0, True
    elif re.search(r"\bполночь\b", s):
        h, minute, exact = 0, 0, True
    elif re.search(r"\b(?:на|в|к) час\b", s):
        h, minute = 1, 0
    else:
        return None
    if h > 24 or not 0 <= minute <= 59:
        return None
    if m := re.search(r"\b(утра|утром|вечера|вечером|дня|днем|ночи|ночью)\b", s):
        exact = True
        if m[1].startswith(("веч", "дн")) and h < 12:
            h += 12
        elif m[1].startswith("ноч"):
            h = 0 if h == 12 else h + 12 if 9 <= h < 12 else h
        elif m[1].startswith("утр") and h == 12:
            h = 0
    return h % 24 * 60 + minute, exact or h > 12 or h == 0


def moment(text: str, now: datetime, *, morning=False) -> datetime | None:
    """Когда именно. «в 7» без уточнения — ближайшие семь часов, утра или вечера; morning — всегда утро (будильник)."""
    s = digits(text)
    if s.startswith("через"):
        return now + timedelta(seconds=duration(s)) if duration(s) else None
    days = None
    if m := re.search(r"\b(сегодня|завтра|послезавтра)\b", s):
        days = ("сегодня", "завтра", "послезавтра").index(m[1])
    elif m := re.search(rf"\b(?:в|во) ({'|'.join(_WEEKDAY)})\b", s):
        days = (_WEEKDAY[m[1]] - now.weekday()) % 7
        s = s.replace(m[0], "")
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if at := clock(s):
        minutes, exact = at
        halves = [minutes]
        if not exact and not morning:
            halves = [minutes % 720, minutes % 720 + 720]
            if days:  # «завтра в 3» — днём, «завтра в 9» — утром
                halves = [minutes % 720 + (720 if minutes % 720 < 420 else 0)]
    elif m := re.search(rf"\b{_SOFT}\b", s):
        halves = [{"ут": 540, "дн": 840, "ве": 1140, "но": 1380}[m[0][:2]]]
    else:
        return None
    week = days is not None and "сегодня" not in s and days == 0  # «в четверг» в сам четверг
    for day in ([days or 0, (days or 0) + 7] if week else [days] if days is not None else [0, 1]):
        for minutes in halves:
            when = midnight + timedelta(days=day, minutes=minutes)
            if when > now:
                return when
    return None


def reminder(raw: str, now: datetime) -> tuple[datetime, str] | None:
    """«Напомни мне завтра в 9 позвонить маме» → (когда, «позвонить маме»). Текст — как сказан, с большими буквами."""
    raw = _spell(raw)
    words = _words(raw)
    line = " ".join(word for word, _, _ in words)
    if not (ask := _ASK.fullmatch(line)):
        return None
    if m := _FIRST.fullmatch(ask[1]):
        when, (start, end) = m[1], m.span(2)
    elif m := _LAST.fullmatch(ask[1]):
        when, (start, end) = m[2], m.span(1)
    else:
        return None
    at = moment(when, now)
    position, kept = ask.start(1), []
    left = 0
    for word, a, b in words:  # места слов в строке line → места в исходном тексте
        if position + start <= left and left + len(word) <= position + end:
            kept.append((a, b))
        left += len(word) + 1
    if not at or not kept:
        return None
    what = _ABOUT.sub("", raw[kept[0][0]:kept[-1][1]], count=1).strip(" ,.;:—-")
    return (at, what) if what else None


def alarm(raw: str, now: datetime) -> datetime | None:
    """«Разбуди меня в 7», «будильник на 7:30»."""
    m = _ALARM.fullmatch(digits(raw))
    if not m:
        return None
    return moment(m[1] or "на " + m[2], now, morning=True)


def timer(raw: str) -> tuple[int, str] | None:
    """«Таймер на 5 минут для пиццы» → (300, «для пиццы»). Без слова «таймер» или «засеки» — не таймер."""
    line = digits(raw)
    if not re.search(r"\b(?:таймер|засеки)\b", line) or not (m := _TIMER.fullmatch(line)):
        return None
    seconds = duration(m[1])
    return (seconds, m[2] or "") if seconds else None
