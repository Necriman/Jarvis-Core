"""Действия локальной Qwen: модель только выбирает строку из закрытого списка, выполняет её обычный код.

Удалений, выключения, PowerShell, паролей и отправки сообщений в списке нет, поэтому ни ошибка модели, ни чужой текст
их не вызовут. Незнакомый адрес сайта, придуманный моделью, не открывается: вместо него идёт поиск в Google."""
import logging
import re
from urllib.parse import urlencode

import offline
import own_ai
import quick
import tools

log = logging.getLogger("jarvis.actions")
ACTIONS = ("open_site", "open_app", "close_app", "google", "youtube", "volume", "brightness", "timer_minutes", "pause", "resume",
           "next_track", "minimize_all", "screenshot", "lock", "microphone_off", "none")
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["action", "value"],
          "properties": {"action": {"type": "string", "enum": list(ACTIONS)}, "value": {"type": "string", "maxLength": 120}}}
PROMPT = """Выбери одно действие на компьютере для просьбы пользователя. Просьба на русском, английском или узбекском, \
в ней бывают ошибки распознавания речи. Ответь JSON: action и value.
open_site — открыть сайт: value название или адрес. open_app — открыть программу: value название. close_app — закрыть программу.
google — найти в интернете: value запрос. Сюда же погода, новости, цены и курсы. youtube — включить или посмотреть видео, обзор, клип, музыку: value запрос.
volume и brightness — value число 0–100. timer_minutes — value число минут.
pause, resume, next_track — музыка и видео. minimize_all — свернуть окна. screenshot, lock, microphone_off — value пусто.
none — вопрос, разговор, просьба написать или объяснить, а также всё, чего нет в списке: удалить, отправить, выключить \
компьютер, купить, ввести пароль.
Примеры:
«зайди на сайт хабра» → {"action":"open_site","value":"habr.com"}
«хочу посмотреть как готовить плов» → {"action":"youtube","value":"как готовить плов"}
«где ближайшая аптека» → {"action":"google","value":"ближайшая аптека"}
«мне нужен калькулятор» → {"action":"open_app","value":"калькулятор"}
«I want to calculate something» → {"action":"open_app","value":"калькулятор"}
«сделай потише до двадцати» → {"action":"volume","value":"20"}
«play some music» → {"action":"youtube","value":"музыка"}
«расскажи анекдот» → {"action":"none","value":""}
«удали папку загрузки» → {"action":"none","value":""}"""
CAPABILITIES = ("Открываю сайты и программы, ищу в интернете, включаю видео, управляю громкостью, яркостью, музыкой и окнами, "
                "ставлю таймеры и напоминания, печатаю под диктовку, говорю погоду, курсы и новости, отвечаю на вопросы и пишу тексты. Могу присылать новости и курс в Telegram по расписанию, следить за курсом и сайтами, считать расходы и разобрать загрузки. Могу выучить ваш сценарий, а в подключениях "
                "есть свой ИИ, календарь и умный дом.")
LIVE = r"(?i)\b(?:ид[её]т в кино|афиш\w*|ближайш\w+|как (?:доехать|добраться|проехать)|новост\w*)\b"
SIMPLE = {"pause": "пауза", "resume": "продолжи", "next_track": "следующий трек", "minimize_all": "сверни все окна",
          "screenshot": "сделай скриншот", "lock": "заблокируй компьютер", "microphone_off": "выключи микрофон"}


# это локальный режим не делает никогда, что бы ни выбрала модель
FORBIDDEN = re.compile(
    r"\b(?:удал\w+|сотри|стер\w+|отправ\w+|напиши \w+ сообщени\w+|куп\w+|оплат\w+|заплат\w+|перевед\w+ \d+|парол\w+|"
    r"(?:выключ\w+|перезагруз\w+) (?:компьютер|ноутбук|пк|комп)|установ\w+|скача\w+|delete|remove|erase|send|buy|pay|password|"
    r"install|download|shut ?down|restart|o'chirib|yubor\w*|sotib|to'la|parol\w*)\b", re.I)
ABLE = re.compile(r"(?:а )?(?:что )?(?:ты )?(?:умеешь|можешь|способен)(?: ли)?(?: ты)?(?: (?:делать|сделать))?|"
                  r"(?:а )?(?:ты )?умеешь(?: ли)? .+|(?:какие|расскажи про) (?:у тебя |свои |твои )?(?:функции|возможности|команды)(?: у тебя)?|"
                  r"what can you do|nima qila olasan|nimalar qila olasan", re.I)


def ability(said: str) -> str | None:
    """На «что ты умеешь» отвечает код, а не модель: иначе ответ каждый раз разный."""
    return CAPABILITIES if ABLE.fullmatch(said.lower().strip(" .!?")) else None


def _site(value: str, said: str):
    """Адрес открывается, только если сайт известен или его назвал сам пользователь."""
    name = quick.clean(value).removeprefix("сайт ").strip()
    host = re.sub(r"^https?://|^www\.|/.*$", "", name)
    known = next((url for url in quick.SITES.values() if url == host or url.endswith("." + host)), None)
    if name in quick.SITES and quick.SITES[name] != "google.com":
        return quick.SITES[name]
    if known == "google.com" and not re.search(r"гугл|google|поисковик", said, re.I):
        return None  # маленькая модель отвечает так, когда не знает, что выбрать
    if known:
        return known
    if re.fullmatch(r"(?:[a-z\d-]+\.)+[a-z]{2,}", host) and host in said.lower():
        return host
    if re.fullmatch(r"[a-z\d-]+\.(?:com|ru|org|net|uz)", host) and re.search(rf"\b{re.escape(host.split('.')[0])}\b", said.lower()):
        return host
    return None


def google(query: str) -> str:
    tools.execute("open_url", {"url": "google.com/search?" + urlencode({"q": query})}, "")
    return "Открываю результаты поиска."


def _number(value: str, low: int, high: int):
    m = re.search(r"\d+", value)
    return min(high, max(low, int(m[0]))) if m else None


def run(action: str, value: str, said: str) -> str | None:
    """Выполнить выбранное действие. None — такого действия нет или для него не хватает данных."""
    value = value.strip()
    if action in SIMPLE:
        return quick.try_handle(SIMPLE[action])
    if action in ("volume", "brightness"):
        n = _number(value, 0 if action == "volume" else 1, 100)
        # число должно прозвучать: модель любит придумать своё
        return quick.try_handle(f"{'громкость' if action == 'volume' else 'яркость'} {n}") if n is not None and re.search(
            r"\d", quick.when.digits(quick.clean(said))) else None
    if action == "timer_minutes":
        n = _number(value, 1, 1440)
        asked = re.search(r"таймер|напомни|засеки|минут|час|timer|remind|minute|hour|taymer|daqiqa|minut|soat|eslat", said, re.I)
        return quick.try_handle(f"таймер на {n} минут") if n and asked else None
    if not value or action not in ACTIONS or action == "none":
        return None
    if action == "google":
        return google(value)
    if action == "youtube":
        return tools.execute("youtube_play", {"query": value}, "") and "Включаю видео."
    if action == "close_app":
        return quick.try_handle(f"закрой {value}") or "Не нашёл такого открытого окна."
    if action == "open_app" and tools.find_app(value):
        tools.execute("open_app", {"name": value}, "")
        return "Открываю."
    if url := _site(value, said):  # «open_app YouTube» — тоже сайт
        tools.execute("open_url", {"url": url}, "")
        return "Открываю."
    return google(value) if action == "open_site" else "Не нашёл такую программу."


HOME = re.compile(r"\b(?:включи|выключи|зажги|погаси|открой|закрой)\b.*\b(?:свет|ламп\w+|люстр\w+|кондиционер\w*|чайник\w*|штор\w*|вентилятор\w*|"
                  r"розетк\w+|обогревател\w+|пылесос\w*|увлажнител\w+)\b", re.I)


def perform(said: str) -> str | None:
    """Подобрать и выполнить действие. None — это не команда из списка."""
    if FORBIDDEN.search(said):
        return None
    if HOME.search(said):  # сюда доходит, только если умный дом такого устройства не знает
        return "Такого устройства я не вижу. Умный дом можно подключить: скажите «открой подключения»."
    def qwen():
        return offline.pilot_step(PROMPT, {"role": "user", "content": f"«{said[:300]}»"}, SCHEMA)

    def own():
        return own_ai.choose(PROMPT, f"«{said[:300]}»", SCHEMA)

    order = [("Qwen", qwen)]
    if own_ai.ready():  # свой ИИ выбирает из того же закрытого списка, прав у него не больше
        order.insert(0 if own_ai.always() else 1, ("Свой ИИ", own))
    for name, chooser in order:
        try:
            choice = chooser()
            action, value = str(choice["action"]), str(choice.get("value", ""))
        except Exception as e:  # noqa: BLE001
            log.warning("%s: действие не выбрано (%s)", name, type(e).__name__)
            continue
        if action == "none" and re.search(LIVE, said):
            action, value = "google", said.strip(" ?!.")  # «что идёт в кино»: ответ бывает только в интернете
        log.info("%s: действие %s", name, action)
        try:
            if done := run(action, value, said):
                return done
        except Exception as e:  # noqa: BLE001 - действие могло начаться, вторая модель его не повторяет
            log.warning("Действие %s не выполнено: %s", action, type(e).__name__)
            return "Не получилось выполнить команду."
    return None
