"""Сводка на экране: погода, курс, планы и новости одной аккуратной панелью. Здесь данные и слова, рисует island.py."""
import logging
import re
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime

import common
import facts
import halt
import news
import watch
from outside import Failed

log = logging.getLogger("jarvis.board")
SHOW = re.compile(r"(?:(?:покажи|выведи|открой|дай|давай|включи|сделай|расскажи|мне|мою) )*(?:(?:утренн\w+|дневн\w+|вечерн\w+|мо\w) )?сводк[ауи]"
                  r"(?: (?:дня|на (?:сегодня|день|утро|вечер|экран\w*)|за день|утром|сегодня|пожалуйста))*|"
                  r"(?:покажи|выведи|открой) (?:мне )?(?:панель|дашборд)(?: (?:со сводкой|на экран\w*|дня))*")
HIDE = re.compile(r"(?:убери|закрой|скрой|спрячь|сверни) (?:(?:эту|этот|всю|утреннюю|верхнюю) )?(?:панель|панельку|шторку|сводку|ответ)"
                  r"(?: (?:на утро|на сегодня|на день|дня|сверху|с экрана))*")


def greeting(now: datetime) -> str:
    return ("Доброй ночи" if now.hour < 5 else "Доброе утро" if now.hour < 12 else "Добрый день" if now.hour < 18 else "Добрый вечер")


def _weather() -> dict | None:
    city = facts.settings()["city"]
    if not city:
        return None
    got = facts._get("https://api.open-meteo.com/v1/forecast", "Погода", city["name"], latitude=city["lat"], longitude=city["lon"],
                     current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m,is_day", timezone="auto", forecast_days=1,
                     wind_speed_unit="ms", daily="temperature_2m_max,temperature_2m_min,precipitation_probability_max")
    now, day = got["current"], {k: v[0] for k, v in got["daily"].items()}
    code = int(now["weather_code"])
    return {"city": city["name"], "temp": round(now["temperature_2m"]), "feels": round(now["apparent_temperature"]), "wind": round(now["wind_speed_10m"]),
            "code": code, "sky": facts._SKY.get(code, "без осадков"), "night": not now.get("is_day", 1), "low": round(day["temperature_2m_min"]),
            "high": round(day["temperature_2m_max"]), "rain": round(day["precipitation_probability_max"] or 0)}


def _rates() -> list[dict]:
    home, table, found = facts.home_money(), facts.bank(), []
    for code in ("USD", "EUR", "RUB", "CNY"):
        if code != home and len(found) < 3:
            moved = table[2][code][1] if table and code in table[2] else None
            found.append({"code": code, "name": facts._FORMS[code][0], "price": facts.rate(code, home), "home": home, "moved": moved})
    return found


def _plans() -> list[str]:
    lines = (watch._plans() if watch._plans else "").split("\n")[1:]  # первая строка — дата
    return [re.sub(r"^\s*(?:[•\-–]|\d+[.)])\s*", "", x) for x in watch._birthday_lines(datetime.now().date()) + lines if x.strip() and "пока пусто" not in x]


_kept = {}  # раздел: (когда получен, данные). Источник не ответил — покажем последнее, если оно свежее
FRESH, OLD, PATIENCE = 300, 3 * 3600, 8


def gather(changed=lambda data: None) -> dict:
    """Всё спрашиваем одновременно и сразу показываем, что пришло. Что так и не ответило, того на панели не будет."""
    jobs = {"weather": _weather, "rates": _rates, "plans": _plans, "news": lambda: news.latest("", 4)}
    started = time.monotonic()
    data = {"now": datetime.now(), "wait": set(), **dict.fromkeys(jobs)}
    place = str(facts.settings())
    pool, running = ThreadPoolExecutor(4), {}
    for name, job in jobs.items():
        at, value, where = _kept.get(name, (-1e9, None, ""))
        if name != "plans" and where == place and started - at < FRESH:
            data[name] = value
        else:
            data["wait"].add(name)
            running[pool.submit(job)] = name
    changed({**data, "wait": set(data["wait"])})
    try:
        while running and time.monotonic() - started < PATIENCE:
            halt.check()
            done, _ = wait(running, timeout=.1, return_when=FIRST_COMPLETED)
            for job in done:
                name = running.pop(job)
                try:
                    data[name] = job.result()
                    _kept[name] = time.monotonic(), data[name], place
                except Exception as exc:  # noqa: BLE001 - без одной части сводка всё равно нужна
                    log.warning("Сводка без раздела %s (%s)", name, type(exc).__name__)
                data["wait"].discard(name)
            if done and running:
                changed({**data, "wait": set(data["wait"])})
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    for name in jobs:
        at, value, where = _kept.get(name, (-1e9, None, ""))
        if data.get(name) is None and where == place and started - at < OLD:
            data[name] = value
    data["wait"] = set()
    return data


def spoken(data: dict) -> str:
    """Коротко вслух: на панели всё видно и так."""
    now, parts = data["now"], []
    parts.append(f"{greeting(now)}. Сегодня {common.day_name(now)}.")
    if w := data.get("weather"):
        parts.append(f"{w['city']}: сейчас {facts._degrees(w['temp'])}, {w['sky']}, за день до {'минус ' * (w['high'] < 0)}{abs(w['high'])}."
                     + (f" Вероятность осадков {w['rain']} процентов." if w["rain"] >= 40 else ""))
    if data.get("rates"):
        r = data["rates"][0]
        moved = r["moved"]
        parts.append(f"{r['name'].capitalize()} {facts._money(r['price'], r['home'])}"
                     + (f", за день {'плюс' if moved > 0 else 'минус'} {facts.number(abs(moved), 0 if abs(moved) >= 10 else 2)}" if moved and abs(moved) >= .005 else "") + ".")
    if data.get("plans"):
        parts.append(f"На сегодня: {'; '.join(data['plans'][:3])}.")
    if data.get("news"):
        parts.append(f"Главная новость: {data['news'][0]['title'].rstrip('.')}.")
    if len(parts) == 1:
        raise Failed("Не смог собрать сводку. Проверьте интернет и город в настройках.")
    return " ".join(parts)


def show() -> str:
    """Собрать сводку, вывести на экран и вернуть слова для голоса."""
    import island

    try:
        data = gather(island.board)
        text = spoken(data)
    except BaseException:  # «стоп» или совсем нет сети: пустую панель не оставляем
        island.hide("board")
        raise
    island.board(data)
    return text
