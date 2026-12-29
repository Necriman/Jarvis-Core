"""Русский, английский и узбекский: на каком языке сказали, узбекская речь и перевод простых команд.

Whisper хорошо слышит русский и английский, а узбекский принимает за турецкий, азербайджанский или персидский
и пишет с ошибками. Поэтому узбекскую фразу расшифровывает отдельная модель Vosk (без интернета).
Простые команды переводятся в русские («open YouTube» → «открой youtube») и выполняются сразу, без модели."""
import json
import logging
import re
import threading

import config

log = logging.getLogger("jarvis.languages")
UZ_MODEL = config.BASE_DIR / "models" / "vosk-model-small-uz-0.22"
# за какие языки Whisper принимает узбекский
_TURKIC = ("uz", "tr", "az", "kk", "tk", "tt", "ba", "fa", "tg", "ar", "ur")
_lock = threading.Lock()
_uzbek = None


def pick(probs: dict) -> str:
    """ru, en или uz по вероятностям Whisper. Сомнение — в пользу русского."""
    if probs.get("ru", 0) < 0.3:
        if probs.get("en", 0) >= 0.6:
            return "en"
        if UZ_MODEL.is_dir() and sum(probs.get(code, 0) for code in _TURKIC) >= 0.6:
            return "uz"
    return "ru"


def uzbek(pcm16: bytes) -> str:
    """Расшифровать узбекскую фразу. Имени «Джарвис» в словаре модели нет: в начале вместо него «jar ves», «james»."""
    global _uzbek
    from vosk import KaldiRecognizer, Model

    with _lock:
        if _uzbek is None:
            _uzbek = Model(str(UZ_MODEL))
        rec = KaldiRecognizer(_uzbek, 16000)
        rec.AcceptWaveform(pcm16)
        return json.loads(rec.FinalResult()).get("text", "")


_UZ_NAME = re.compile(r"^(?:(?:jar|jalb|jarvi|jarvis|charvis)(?: (?:ves|biz|west|esa|vis|bis|etib))?|james)\b[ ,]*")


def without_uzbek_name(text: str) -> str:
    return _UZ_NAME.sub("", text, count=1)


# ---------- перевод простых команд в русские ----------

_EN_NUMBERS = {w: n for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen".split())} | {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
                                     "eighty": 80, "ninety": 90, "hundred": 100}
_UZ_NUMBERS = {"bir": 1, "ikki": 2, "uch": 3, "to'rt": 4, "besh": 5, "olti": 6, "yetti": 7, "sakkiz": 8, "to'qqiz": 9,
               "o'n": 10, "yigirma": 20, "o'ttiz": 30, "qirq": 40, "ellik": 50, "oltmish": 60, "yetmish": 70,
               "sakson": 80, "to'qson": 90, "yuz": 100}
_THINGS = {  # как называют программы и сайты → как их знают русские команды
    "calculator": "калькулятор", "kalkulyator": "калькулятор", "kalkulyatorni": "калькулятор",
    "settings": "настройки", "sozlamalar": "настройки", "browser": "браузер", "brauzer": "браузер",
    "camera": "камеру", "kamera": "камеру", "notepad": "блокнот", "bloknot": "блокнот",
    "downloads": "загрузки", "documents": "документы", "explorer": "проводник",
    "yutub": "youtube", "yotib endi": "youtube", "yotib": "youtube", "you tube": "youtube", "telegram": "телеграм", "xrom": "хром", "chrome": "хром",
    "google chrome": "хром", "word": "ворд", "microphone": "микрофон", "mikrofon": "микрофон",
}
_EN_UNITS = {"s": "секунд", "m": "минут", "h": "часов"}


def _numbers(text: str, table: dict) -> str:
    """«twenty five» → «25», «o'n besh» → «15»."""
    out, total = [], None
    for word in text.split():
        n = table.get(word)
        if n is None:
            if total is not None:
                out.append(str(total))
                total = None
            out.append(word)
        elif total is not None and total >= 10 and n < 10:
            total += n
        else:
            if total is not None:
                out.append(str(total))
            total = n
    if total is not None:
        out.append(str(total))
    return " ".join(out)


def _thing(name: str) -> str:
    name = re.sub(r"^(?:the|my|a|an)\s+|\s+(?:app|application|website|program|dasturini|dasturi|saytini)$", "", name.strip())
    return _THINGS.get(name, name)


def _unit(word: str) -> str:
    return _EN_UNITS[word[0]] if word[0] in "smh" else ""


_ENGLISH = [(re.compile(p), r) for p, r in (
    (r"(?:open|launch|start|go to)(?: up)? (.+)", lambda m: f"открой {_thing(m[1])}"),
    (r"(?:close|quit|exit) (.+)", lambda m: f"закрой {_thing(m[1])}"),
    (r"(?:set )?(?:a |the )?timer (?:for|to) (\d+) (second|minute|hour)s?", lambda m: f"таймер на {m[1]} {_unit(m[2])}"),
    (r"set (?:a |the )?(\d+)[ -](second|minute|hour)s? timer", lambda m: f"таймер на {m[1]} {_unit(m[2])}"),
    (r"(?:set |turn )?(?:the )?(?:volume|sound) (?:to|at) (\d+)(?: ?%| percent)?", lambda m: f"громкость {m[1]}"),
    (r"(?:turn (?:it |the (?:volume|sound|music) )?up|(?:turn up|increase|raise) the (?:volume|sound)|volume up|louder)", "громче"),
    (r"(?:turn (?:it |the (?:volume|sound|music) )?down|(?:turn down|decrease|lower) the (?:volume|sound)|volume down|quieter)", "тише"),
    (r"mute(?: the sound)?", "выключи звук"), (r"unmute(?: the sound)?", "включи звук"),
    (r"(?:pause|stop)(?: (?:the )?(?:music|video|song))?", "пауза"),
    (r"(?:resume|continue|play)(?: (?:the )?(?:music|video|song))?", "продолжи"),
    (r"next(?: (?:track|song|video))?", "следующий трек"), (r"previous(?: (?:track|song|video))?", "предыдущий трек"),
    (r"(?:what time is it|what's the time|what is the time)(?: now)?", "который час"),
    (r"(?:take a )?screenshot", "сделай скриншот"), (r"lock (?:the |my )?(?:computer|laptop|screen|pc)", "заблокируй компьютер"),
    (r"minimize (?:all|everything)(?: windows)?", "сверни все окна"),
    (r"(?:turn off|switch off|disable|mute) (?:the |your )?mic(?:rophone)?|stop listening", "выключи микрофон"),
    (r"(?:turn on|switch on|enable|unmute) (?:the |your )?mic(?:rophone)?", "включи микрофон"),
    (r"(?:show |list |what are )?my tasks|(?:show|list) tasks|to do list", "мои задачи"),
    (r"(?:add|create|new)(?: a)? task(?: to)? (.+)", lambda m: f"добавь задачу {m[1]}"),
    (r"(?:complete|finish) task (?:number )?(\d+)", lambda m: f"заверши задачу {m[1]}"),
    (r"remind me in (\d+) (second|minute|hour)s? (?:to |about )?(.+)", lambda m: f"напомни через {m[1]} {_unit(m[2])} {m[3]}"),
    (r"(?:show |list )?(?:my |active )?(?:timers|reminders)", "мои таймеры"), (r"cancel all timers", "отмени все таймеры"),
    (r"battery(?: level| status)?|how much battery(?: do i have| is left)?", "сколько заряда"),
    (r"read (?:my |the )?screen", "прочитай экран"), (r"what(?:'s| is) on my screen", "что на экране"),
    (r"(?:what(?:'s| is) )?(?:the |today's )?date(?: today)?|what day is it(?: today)?", "какое сегодня число"),
    (r"brighter|increase (?:the )?brightness", "ярче"), (r"darker|dimmer|decrease (?:the )?brightness", "темнее"),
    (r"(?:find|play|search for) (.+) on youtube", lambda m: f"включи видео {m[1]}"),
    (r"(?:google|search for|search google for) (.+)", lambda m: f"найди в гугле {m[1]}"),
)]
_CASE = r"(?:ni|n|li)?"  # винительный падеж: «telegramni och». «li» — так модель слышит «ni» в «xromni»
_UZBEK = [(re.compile(p), r) for p, r in (
    (rf"ovoz(?:ni|ini)? (?:balandlat\w*|ko'tar\w*)|balandroq", "громче"),
    (rf"ovoz(?:ni|ini)? (?:pasaytir\w*|tushir\w*)|pastroq", "тише"),
    (rf"ovoz(?:ni|ini)? (?:o'chir\w*|och[ai]r)", "выключи звук"), (r"ovoz(?:ni|ini)? yoq\w*", "включи звук"),
    (rf"mikrofon{_CASE} (?:o'chir\w*|och[ai]r)", "выключи микрофон"), (rf"mikrofon{_CASE} yoq\w*", "включи микрофон"),
    (r"(?:musiqa|video|qo'shiq)(?:ni)? to'?xtat\w*|pauza|to'xta", "пауза"),
    (r"(?:musiqa|video|qo'shiq)(?:ni)? davom ett?ir\w*|davom et\w*", "продолжи"),
    (r"(?:musiqa|qo'shiq)(?:ni)? (?:qo'y\w*|yoq\w*)", "включи видео музыка"),
    (r"keyingi(?: qo'shiq| video)?", "следующий трек"), (r"oldingi(?: qo'shiq| video)?", "предыдущий трек"),
    (r"(?:hozir )?soat (?:necha|nechi)(?: bo'ldi)?", "который час"),
    (r"(\d+) (daqiqa|minut|soat|sekund|soniya)(?:ga|lik)? taymer(?: (?:qo'?y\w*))?|taymer(?:ni)? (\d+) (daqiqa|minut|soat|sekund|soniya)(?:ga)?(?: qo'?y\w*)?",
     lambda m: f"таймер на {m[1] or m[3]} " + {"d": "минут", "m": "минут"}.get((m[2] or m[4])[0], "часов" if (m[2] or m[4]) == "soat" else "секунд")),
    (r"(?:hamma|barcha) (?:oyna|deraza)\w* (?:yig'\w*|yop\w*)", "сверни все окна"),
    (r"(?:mening )?vazifalarim", "мои задачи"), (r"batareya(?: necha| qancha)?(?: foiz)?", "сколько заряда"),
    (r"ekranni o'qi\w*", "прочитай экран"), (r"bugun (?:qaysi kun|nechanchi(?: sana)?)", "какое сегодня число"),
    (r"(?:kompyuter|ekran)(?:ni)? (?:qulfla\w*|blokla\w*)", "заблокируй компьютер"),
    (r"skrinshot(?: qil\w*| ol\w*)?|ekranni suratga ol\w*", "сделай скриншот"),
    (r"(.+?) (?:och|ochib ber|oching)", lambda m: f"открой {_thing(_nominative(m[1]))}"),
    # «telegramni yop» модель порой слышит как «telegramni yo'q»; «нет телеграма» с винительным падежом не говорят
    (r"(.+?ni) yo'q|(.+?) (?:yop|yoping|yopib qo'y)", lambda m: f"закрой {_thing(_nominative(m[1] or m[2]))}"),
)]


def _nominative(name: str) -> str:
    return re.sub(r"(?<=\w{3})\s?(?:ni|li)$", "", name.strip())


def to_russian(text: str) -> str:
    """Русская команда для простой английской или узбекской; остальное возвращается как есть — разберётся модель."""
    if re.search(r"[а-яё]", text, re.I):
        return text
    plain = re.sub(r"[‘’ʻʼ`]", "'", text.lower())
    plain = re.sub(r"[^\w\s'%-]", " ", plain)
    plain = re.sub(r"\s+", " ", re.sub(r"\b(?:please|iltimos|jarvis)\b", " ", plain)).strip()
    plain = re.sub(r"^(?:can|could|would) you (?:please )?", "", plain)
    for table, rules in ((_EN_NUMBERS, _ENGLISH), (_UZ_NUMBERS, _UZBEK)):
        said = _numbers(plain, table)
        for pattern, russian in rules:
            if m := pattern.fullmatch(said):
                return russian if isinstance(russian, str) else russian(m)
    return text


def is_command(text: str) -> bool:
    return to_russian(text) != text
