"""Расходы: «потратил 50 тысяч на такси», «сколько я потратил за месяц». Лежат только на этом компьютере."""
import re
import threading
from datetime import date, datetime, timedelta

import common
import config
import facts

FILE = config.BASE_DIR / "spending.json"
_lock = threading.RLock()
_SPENT = re.compile(r"(?:я )?(?:(?:сегодня|вчера) )?(?:потратил[аи]?|израсходовал[аи]?|(?:запиши|добавь|внеси) (?:расход|трату|в расходы))(?: (?:сегодня|вчера))? (.+)")
_ASK = re.compile(r"(?:(?:покажи|скажи|посчитай) )?(?:сколько (?:я )?(?:потратил[аи]?|ушло|израсходовал[аи]?)(?: денег)?|(?:мои )?(?:расходы|траты))(?: (?:я )?на (?!этой|прошлой)(.+?))?"
                  r"(?: (за сегодня|сегодня|за вчера|вчера|(?:за|на)(?: (?:эту|этой|последнюю))? недел[юе]|(?:за|в)(?: (?:этот|этом|последний))? месяц\w*|за(?: прошлый| этот)? год|за прошлый месяц|в прошлом месяце|за все время))?"
                  r"(?: на (.+))?")
_UNDO = re.compile(r"(?:удали|отмени|убери) (?:последн(?:ий|юю) )(?:расход|трату)")


def load() -> list[dict]:
    with _lock:
        return common.load_json(FILE, [])


def _total(items) -> str:
    """Разные валюты не складываем."""
    sums = {}
    for i in items:
        sums[i["money"]] = sums.get(i["money"], 0) + i["sum"]
    return " и ".join(facts._money(amount, code) for code, amount in sums.items())


def _since(period: str, today: date) -> tuple[date, date, str]:
    """(с какого дня, до какого не включая, как сказать)."""
    tomorrow, month = today + timedelta(days=1), today.replace(day=1)
    if "вчера" in period:
        return today - timedelta(days=1), today, "вчера"
    if "сегодня" in period:
        return today, tomorrow, "сегодня"
    if "недел" in period:
        return today - timedelta(days=today.weekday()), tomorrow, "за эту неделю"
    if "прошл" in period and "месяц" in period:
        return (month - timedelta(days=1)).replace(day=1), month, "за прошлый месяц"
    if "все время" in period:
        return date.min, tomorrow, "за всё время"
    if "год" in period:
        first = today.replace(month=1, day=1)
        return (first.replace(year=first.year - 1), first, "за прошлый год") if "прошл" in period else (first, tomorrow, "за этот год")
    return month, tomorrow, "за этот месяц"


def handle(text: str, now: datetime | None = None) -> str | None:
    now = now or datetime.now()
    said = re.sub(r"\b(?:пожалуйста|джарвис|мне)\b", " ", facts.large(text))
    said = " ".join(said.split())
    if _UNDO.fullmatch(said):
        with _lock:
            items = load()
            if not items:
                return "Расходов пока нет."
            gone = items.pop()
            common.save_json(FILE, items)
        return f"Удалил: {facts._money(gone['sum'], gone['money'])}, {gone['what']}."
    if m := _ASK.fullmatch(said):
        return _report(m[2] or "", (m[1] or m[3] or "").strip(), now.date())
    if not (m := _SPENT.fullmatch(said)) or not (n := re.search(r"\b\d+\b", m[1])):
        return None
    if re.search(r"\b(?:минут\w*|час\w*|дн\w+|день|недел\w*|месяц\w*|лет|год\w*|сил\w*|калори\w*|процент\w*)\b", m[1]):
        return None  # «потратил 2 часа на дорогу» — не про деньги
    after = m[1][n.end():].split()
    code = facts._coin(after[0]) if after else ""
    what = " ".join((m[1][:n.start()].split() + after[1 if code else 0:]))
    what = re.sub(r"^(?:(?:на|за|в|для|сегодня|вчера)\b ?)+", "", what).strip() or "разное"
    amount = int(n[0])
    if not 0 < amount < 10 ** 12:
        return None
    day = now.date() - timedelta(days=int("вчера" in said))
    item = {"day": day.isoformat(), "sum": amount, "money": code if code in facts._FORMS else facts.home_money(), "what": what[:80]}
    with _lock:
        common.save_json(FILE, [*load(), item])
    today = [i for i in load() if i["day"] == item["day"]]
    return f"Записал: {facts._money(amount, item['money'])}, {item['what']}. Всего {'вчера' if 'вчера' in said else 'сегодня'} {_total(today)}."


def _report(period: str, about: str, today: date) -> str:
    since, until, name = _since(period, today)
    items = [i for i in load() if since.isoformat() <= i["day"] < until.isoformat()]
    if about:
        stem = about[:max(3, len(about) - 2)]
        items = [i for i in items if re.search(rf"\b{re.escape(stem)}", i["what"].lower())]
    if not items:
        return f"Расходов{f' на {about}' if about else ''} {name} не записано."
    head = f"{name[0].upper()}{name[1:]}{f' на {about}' if about else ''}: {_total(items)}."
    groups = {}
    for i in items:
        groups.setdefault((i["what"].lower(), i["money"]), []).append(i)
    top = sorted(groups.values(), key=lambda g: -sum(i["sum"] for i in g))[:5]
    return head if about or len(groups) < 2 else head + " Больше всего: " + ", ".join(f"{g[0]['what']} — {_total(g)}" for g in top) + "."
