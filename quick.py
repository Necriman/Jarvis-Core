"""Быстрые команды: выполняются сразу, без обращения к языковой модели (экономит 2–10 секунд).
Всё, что здесь не распознано, уходит в «мозг» как обычно.

Команда — строка таблицы RULES: как её говорят и что она делает. Срабатывает первая подходящая."""
import logging
import re
import sys
import threading
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode

import common
import config
import languages
import mic
import timers
import tools
import when
from when import NUMBER_WORDS

log = logging.getLogger("jarvis.quick")

SITES = {
    "ютуб": "youtube.com", "youtube": "youtube.com", "гугл": "google.com", "google": "google.com",
    "яндекс": "ya.ru", "почту": "mail.google.com", "почта": "mail.google.com", "gmail": "mail.google.com",
    "вконтакте": "vk.com", "вк": "vk.com", "chatgpt": "chatgpt.com", "чат gpt": "chatgpt.com",
    "яндекс музыку": "music.yandex.ru", "яндекс музыка": "music.yandex.ru", "github": "github.com", "гитхаб": "github.com",
    "инстаграм": "instagram.com", "тикток": "tiktok.com", "твич": "twitch.tv", "википедию": "ru.wikipedia.org",
    "переводчик": "translate.google.com", "гугл карты": "google.com/maps", "гугл диск": "drive.google.com",
}

# ---------- что сказано ----------

SEPARATOR = r"[,;]+|[.!?]+\s+|\b(?:(?:а|и) )?(?:потом|затем|также|еще)\b|\bи\b"
# Распознавание путает формы глагола: «открою ютуб», «от Крой Ютуб», «откройте». В начале команды всё это — «открой».
VERBS = {
    "открой": ("(?:от ?|о)кро(?:й|ю|йте|ем|ет|и)|открыва(?:й|ю)", "открыть"),
    "закрой": ("за ?кро(?:й|ю|йте|ем|ет)|закрыва(?:й|ю)", "закрыть"),
    "включи": ("включ(?:и|у|ите|им|ай)|в ключи", "включить"),
    "выключи": ("выключ(?:и|у|ите|им|ай)", "выключить"),
    "запусти": ("запу(?:сти|щу|стите|стим|скай)", "запустить"),
    "поставь": ("постав(?:ь|лю|ьте|им)", "поставить"),
    "сделай": ("сдела(?:й|ю|йте|ем|ет)", "сделать"),
    "сверни": ("сверн(?:и|у|ите|ем)", "свернуть"),
    "разверни": ("разверн(?:и|у|ите|ем)", "развернуть"),
    "найди": ("найд(?:и|у|ите|ем)", "найти"),
    "покажи": ("покаж(?:и|у|ите|ем)", "показать"),
    "прибавь": ("прибав(?:ь|лю|ьте)", "прибавить"),
    "убавь": ("убав(?:ь|лю|ьте)", "убавить"),
}
_FORMS = [(re.compile(rf"(^|(?:{SEPARATOR})\s*)(?:{forms})\b"), re.compile(rf"^{infinitive}\b"), verb)
          for verb, (forms, infinitive) in VERBS.items()]
_FILLERS = re.compile(r"^(?:(?:ну|а|и|так|слушай|окей|ладно|давай|теперь|быстро|(?:ты )?(?:можешь|мог бы)|можно|нужно|надо|хочу)[ ,]+)+(?=\w)")


def clean(text: str) -> str:
    text = text.lower().replace("ё", "е")
    text = re.sub(r"\bяндекс\W+музык", "яндекс музык", text)
    text = re.sub(r"[^\w\s+,;.!?%:/@&\-]", " ", text)
    text = re.sub(r"\b(пожалуйста|please|джарвис|жарвис|мне)\b", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;.!?")
    text = _FILLERS.sub("", text)
    text = re.sub(r",? подтверждаю$|(?: (?:на|в) (?:моем |этом )?(?:компьютере|ноутбуке|компе|пк))+$", "", text)
    for form, infinitive, verb in _FORMS:
        text = infinitive.sub(verb, form.sub(rf"\1{verb}", text))
    return re.sub(r"\s+([,;.!?])", r"\1", text)


NUMBER = rf"(?:\d+|(?:{'|'.join(NUMBER_WORDS)})(?:\s+(?:{'|'.join(w for w, n in NUMBER_WORDS.items() if 1 <= n < 10)}))?)"


def _number(text: str) -> int | None:
    if text.isdecimal():
        return int(text)
    parts = [NUMBER_WORDS[word] for word in text.split()]
    if len(parts) == 1 or 20 <= parts[0] <= 90 and parts[0] % 10 == 0:
        return sum(parts)
    return None


# ---------- что сделать: пара (действие, ответ). Нет ответа — Джарвис скажет то, что вернуло действие ----------

def _tool(tool: str, reply: str | None = None, /, **args):
    return (lambda: tools.execute(tool, args, "")), reply


def _say(text: str):
    return (lambda: text), None


def _press(combo: str):
    return (lambda: tools.navigate(combo)), None


def _tv(action: str, value: str = "", reply: str | None = None):
    return _tool("tv_control", reply, action=action, value=value)


def _media(key: str, reply: str, times: int = 1):
    return _tool("media_key", reply, key=key, times=times)


def _level(number: str | None, word: str | None, low: int = 5) -> int:
    return min(100, int(number)) if number else {"минимум": low, "половину": 50, "наполовину": 50}.get(word, 100)


def _date(m):
    word = m[1] or m[2] or "сегодня"
    day = datetime.now() + timedelta(days=("сегодня", "завтра", "послезавтра").index(word))
    return _say(f"{word.capitalize()} {common.day_name(day)}")


def _louder(up: bool, by: str | None):
    if by:
        return (lambda: tools.change_volume(int(by) if up else -int(by))), None
    return _media("volume_up" if up else "volume_down", "Громче." if up else "Тише.", 5)


def _brighter(up: bool, by: str | None):
    step = int(by or 10)
    return (lambda: tools.laptop_brightness(step if up else -step, relative=True)), None


def _own_app(m):
    def show():
        if hasattr(tools, "show_jarvis"):
            return tools.show_jarvis()
        import tray

        tray.open_app()
        return "ok"
    return show, "Открываю своё окно."


def _this_window(m):
    action, reply = {"закрой": ("close", "Закрыл."), "сверни": ("minimize", "Свернул."),
                     "разверни": ("maximize", "Развернул.")}[m[1]]
    return _tool("window_action", reply, name="", action=action)


# ---------- как это говорят. Числа словами к этому моменту уже цифры ----------

TV = r"(?:телевизор\w*|телик\w*|тв|телек\w*)"
TV_APPS = {"ютуб": "youtube", "youtube": "youtube", "нетфликс": "netflix", "netflix": "netflix",
           "спотифай": "spotify", "spotify": "spotify", "браузер": "browser", "прайм": "prime"}
TELL = r"(?:(?:под)?скажи )?"
DAYS = "сегодня|завтра|послезавтра"
LEVEL = r"(?:(\d{1,3})(?: ?%| процент\w*)?|(максимум|полную|всю|минимум|половину|наполовину))"
BY = r"(?: на (\d{1,3})(?: ?%| процент\w*)?)?"
A_BIT = r"(?:чуть |чуть-чуть |немного |намного |сильно )?"
MORE, LESS = "прибавь|увеличь|подними|добавь|повысь", "убавь|уменьши|понизь|снизь|сбавь"
SET = "(?:(?:сделай|поставь|установи|измени) )?"
PLAYING = r"(?:музык[ау]|видео|песн[юя]|трек|фильм|сериал|ролик|клип)"
SCREEN = "(?:экран|яркость экрана|яркость ноутбука|яркость)"

NAVIGATION = {
    "ctrl+tab": ("следующая вкладка", "следующую вкладку", "переключи вкладку", "переключись на следующую вкладку"),
    "ctrl+shift+tab": ("предыдущая вкладка", "предыдущую вкладку", "переключись на предыдущую вкладку"),
    "ctrl+t": ("открой новую вкладку", "новая вкладка", "создай вкладку"),
    "ctrl+w": ("закрой вкладку", "закрой эту вкладку", "закрой текущую вкладку"),
    "ctrl+shift+t": ("верни закрытую вкладку", "верни вкладку", "восстанови вкладку"),
    "f5": ("обнови страницу", "обнови вкладку", "перезагрузи страницу"),
    "alt+left": ("назад в браузере", "вернись на предыдущую страницу"),
    "alt+right": ("вперед в браузере", "перейди на следующую страницу"),
    "pagedown": ("прокрути вниз", "пролистай вниз", "листай вниз", "страницу вниз"),
    "pageup": ("прокрути вверх", "пролистай вверх", "листай вверх", "страницу вверх"),
    "ctrl+home": ("в начало страницы", "прокрути в самое начало"),
    "ctrl+end": ("в конец страницы", "прокрути в самый низ"),
    "ctrl+=": ("увеличь масштаб", "приблизь страницу"),
    "ctrl+-": ("уменьши масштаб", "отдали страницу"),
    "ctrl+0": ("сбрось масштаб", "верни обычный масштаб"),
}
KEY_FOR_PHRASE = {phrase: key for key, phrases in NAVIGATION.items() for phrase in phrases}
GREETINGS = {
    "привет": "Здравствуйте. Чем помочь?", "здравствуй": "Здравствуйте. Чем помочь?",
    "здравствуйте": "Здравствуйте. Чем помочь?", "добрый вечер": "Добрый вечер. Чем помочь?",
    "добрый день": "Добрый день. Чем помочь?", "как дела": "Всё в порядке.", "как ты": "На связи.",
    "ты здесь": "На связи.", "ты тут": "На связи.", "ты на связи": "На связи.",
    "спасибо": "Пожалуйста.", "спокойной ночи": "Спокойной ночи.",
}
FAREWELLS = {"спасибо", "спокойной ночи"}

RULES = [(re.compile(pattern), plan) for pattern, plan in (
    # телевизор
    (rf"(?:включи|запусти|вруби) {TV}", lambda m: _tv("on")),
    (rf"(?:выключи|выруби) {TV}", lambda m: _tv("off")),
    (rf"(?:включи|открой|запусти|поставь) ({'|'.join(TV_APPS)}) (?:на|в) {TV}", lambda m: _tv("open_app", TV_APPS[m[1]])),
    (rf"{SET}(?:громкость |звук )?(?:на )?{TV} (?:громкость |звук )?(?:на )?{LEVEL}",
     lambda m: _tv("volume", str(_level(m[1], m[2])))),
    (rf"{SET}(?:громкость|звук) (?:на )?{LEVEL} на {TV}", lambda m: _tv("volume", str(_level(m[1], m[2])))),
    (rf"{SET}{A_BIT}(?:по)?громче (?:на )?{TV}|{SET}{TV} {A_BIT}(?:по)?громче|(?:{MORE}) (?:звук |громкость )?(?:на )?{TV}",
     lambda m: _tv("keys", "VOLUP,VOLUP,VOLUP", "Громче на телевизоре.")),
    (rf"{SET}{A_BIT}(?:по)?тише (?:на )?{TV}|{SET}{TV} {A_BIT}(?:по)?тише|(?:{LESS}) (?:звук |громкость )?(?:на )?{TV}",
     lambda m: _tv("keys", "VOLDOWN,VOLDOWN,VOLDOWN", "Тише на телевизоре.")),
    (rf"(?:выключи|включи|отключи) звук (?:на )?{TV}", lambda m: _tv("keys", "MUTE", "Готово.")),
    (rf"(?:поставь )?(?:на )?пауз[ау] (?:на )?{TV}|поставь {TV} на паузу", lambda m: _tv("keys", "PAUSE", "Пауза на телевизоре.")),
    # время
    (rf"{TELL}(?:(?:который|какой) (?:сейчас |уже )?час|сколько (?:сейчас |уже )?врем(?:я|ени)(?: сейчас)?|"
     r"какое (?:сейчас )?время|(?:текущее |точное )?время|сколько на часах)", lambda m: _say(f"Сейчас {datetime.now():%H:%M}")),
    (rf"{TELL}как(?:ое|ой|ая)(?: ({DAYS}))? (?:число|день(?: недели)?|дата)(?: ({DAYS}))?", _date),
    # вкладки
    (r"(?:перейди на |открой |покажи )?вкладк[ау] (?:номер )?([1-9])", lambda m: _press("ctrl+" + m[1])),
    (rf"(?:перейди на |открой |покажи )?({when.NTH})\w* вкладк[ау]", lambda m: _press(f"ctrl+{when.ORDER.index(m[1]) + 1}")),
    (r"(?:перейди на |открой |покажи )?последн\w* вкладк[ау]", lambda m: _press("ctrl+9")),
    # яркость
    (rf"{SET}{SCREEN} (?:на |до )?{LEVEL}|(?:{MORE}|{LESS}) {SCREEN} до {LEVEL}",
     lambda m: ((lambda: tools.laptop_brightness(_level(m[1] or m[3], m[2] or m[4], low=1))), None)),
    (rf"(?:сделай )?(?:экран )?{A_BIT}(?:по)?ярче(?: экран)?{BY}|(?:{MORE}) {SCREEN}{BY}", lambda m: _brighter(True, m[1] or m[2])),
    (rf"(?:сделай )?(?:экран )?{A_BIT}(?:по)?темнее(?: экран)?{BY}|(?:{LESS}) {SCREEN}{BY}", lambda m: _brighter(False, m[1] or m[2])),
    # музыка и видео
    (rf"(?:(?:поставь|включи|нажми|сделай) )?(?:{PLAYING} )?(?:на )?пауз[ау](?: {PLAYING})?|стоп {PLAYING}|"
     rf"(?:останови|приостанови) (?:{PLAYING}|воспроизведение)|выключи {PLAYING}", lambda m: _media("play_pause", "Пауза.")),
    (rf"(?:продолжи|продолжай|играй|возобнови)(?: {PLAYING}| воспроизведение)?|"
     rf"(?:сними|убери)(?: {PLAYING})?(?: с)? пауз[уы](?: {PLAYING})?", lambda m: _media("play_pause", "Продолжаю.")),
    (rf"(?:(?:включи|переключи)(?: на)? )?(?:следующ\w+|дальше)(?: трек| песн\w*| композици\w*| видео)?|переключи(?: {PLAYING})?",
     lambda m: _media("next", "Следующий трек.")),
    (r"(?:(?:включи|переключи)(?: на)? )?(?:предыдущ\w+|назад)(?: трек| песн\w*| композици\w*| видео)?",
     lambda m: _media("previous", "Предыдущий трек.")),
    # звук
    (rf"{SET}(?:громкость|звук) (?:на |до )?{LEVEL}|(?:{MORE}|{LESS}) (?:громкость|звук) до {LEVEL}",
     lambda m: _tool("set_volume", f"Громкость {_level(m[1] or m[3], m[2] or m[4])} процентов.",
                     percent=_level(m[1] or m[3], m[2] or m[4]))),
    (rf"(?:сделай )?(?:музыку |звук |видео |громкость )?{A_BIT}(?:по)?громче(?: музыку| звук| видео)?{BY}|"
     rf"(?:прибавь|(?:{MORE}) (?:громкость|звук|музыку)){BY}", lambda m: _louder(True, m[1] or m[2])),
    (rf"(?:сделай )?(?:музыку |звук |видео |громкость )?{A_BIT}(?:по)?тише(?: музыку| звук| видео)?{BY}|"
     rf"(?:убавь|сбавь|(?:{LESS}) (?:громкость|звук|музыку)){BY}", lambda m: _louder(False, m[1] or m[2])),
    (r"(?:выключи|отключи|убери|заглуши) звук|без звука", lambda m: ((lambda: tools.mute(True)), None)),
    (r"(?:включи|верни) звук(?: обратно| снова)?", lambda m: ((lambda: tools.mute(False)), None)),
    (r"(?:слишком|очень|больно) громко(?:,? сделай (?:по)?тише)?", lambda m: _louder(False, None)),
    (r"(?:слишком|очень|совсем) тихо(?:,? сделай (?:по)?громче)?|(?:ничего |почти |плохо )?не слышно(?: ничего)?(?:,? сделай (?:по)?громче)?|плохо слышно",
     lambda m: _louder(True, None)),
    (r"(?:слишком|очень) ярко|(?:экран )?(?:слепит|режет) глаза?", lambda m: _brighter(False, "20")),
    (r"(?:слишком|очень) темно|(?:ничего |плохо )не видно на экране", lambda m: _brighter(True, "20")),
    (r"перемотай (вперед|назад)(?: на (.+))?", lambda m: _seek(m)),
    (r"как(?:ая|ой) (?:сейчас |у меня )?(?:громкость|звук)(?: сейчас)?", lambda m: ((lambda: tools.volume_text()), None)),
    # микрофон
    (r"(?:выключи|отключи|заглуши|убери) (?:свой )?микрофон(?: на (.+))?|(?:не|перестань|хватит) (?:меня )?слуша(?:й|ть)(?: меня)?(?: (.+))?",
     lambda m: ((lambda: mic.switch(False, when.duration(m[1] or m[2] or ""))), None)),
    (r"(?:включи|верни) (?:свой )?микрофон|слушай (?:меня )?снова", lambda m: ((lambda: mic.switch(True)), None)),
    # окна и экран
    (r"сверни (?:все|окна)(?: открытые)?(?: окна| приложения| программы| вкладки)?|(?:покажи|открой) рабочий стол",
     lambda m: _tool("system_action", "Свернул все окна.", action="minimize_all")),
    (r"(закрой|сверни|разверни) (?:(?:это|текущее|активное|открытое) )?окно(?: на весь экран)?", _this_window),
    (r"(сверни|разверни)(?: на весь экран)?", _this_window),
    (r"(?:заблокируй|залочь)(?: компьютер| экран| ноутбук| пк)?", lambda m: _tool("system_action", "Блокирую.", action="lock")),
    (r"(?:(?:сделай|сохрани) )?(?:скриншот|скрин|снимок)(?: экрана)?|заскринь(?: экран)?",
     lambda m: ((lambda: tools.save_screenshot()), "Снимок экрана сохранён в изображениях.")),
    (r"(?:открой|покажи|запусти) (?:(?:свое |твое )?приложение|свое окно|себя)", _own_app),
    # тексты
    (r"(?:пиши|печатай|печатать|диктуй|диктовка|начни писать|начинай писать|пиши за мной|пиши что я говорю|начни печатать|"
     r"записывай|запиши|пиши текст|начни диктовку|начинай диктовку|начинаю диктовку|начинаем диктовку|начнем диктовку|"
     r"включи диктовку|режим диктовки|диктую|буду диктовать|сейчас буду диктовать|я диктую|начинай печатать|начинаем печатать|"
     r"начни набирать|набирай|набирай текст|печатай текст|начни записывать|начинай записывать|продолжай печатать|"
     r"продолжай писать)(?: ему| туда| там| в него| за мной)?", lambda m: _tool("start_dictation", "Пишу.")),
    (r"(?:открой|создай) (?:текстовый документ|текстовый файл|новый документ|документ|блокнот|заметку)",
     lambda m: _tool("new_note", "Создал документ.")),
)]

# ---------- команды с произвольным текстом ----------

VIDEO = re.compile(r"(?:включи|поставь|найди|покажи|открой|запусти) (?:видео|видос|ролик)\w*(?: про| о| об| с)? (.+)")
NEWEST = re.compile(r"(?:включи|поставь|найди|покажи|открой|запусти) (?:самое )?(?:последнее|новое|свежее) (?:видео|видос|ролик) "
                    r"(?:от |у |на канале |с канала )?(.+)")
SONG = re.compile(r"(?:включи|поставь|вруби|сыграй) ((?:песн[юия]|трек|клип|композицию) .+|музыку (?!на )(?:для|из|от|группы|про) .+|.+ на (?:ютубе|youtube))")
SEARCH = re.compile(r"(?:найди|поищи) (?:(?:в|на) (гугле|google|ютубе|youtube) (.+)|(.+?) (?:в|на) (гугле|google|ютубе|youtube))")
CLOSE = re.compile(r"(?:закрой) (?:приложение |программу |окно )?(.+)")
MINIMIZE = re.compile(r"сверни (?:приложение |программу |окно )?(.+)")
SWITCH = re.compile(r"(?:переключись на|перейди в|перейди на|разверни) (.+)")
OPEN = re.compile(r"(открой|запусти|включи|зайди в|зайди на|перейди на|перейди в) (?:приложение |программу |сайт )?(.+)")
# это не «открыть приложение», а задачи для мозга
NOT_APPS = re.compile(r"музык|песн|трек|плейлист|волн|видео|ролик|задани|файл|папк|вкладк")
CONTEXT_TARGETS = {"это", "его", "ее", "все"}
_WORD_VERBS = {"открой", "создай", "сделай", "запусти", "включи", "начни", "создать"}
_WORD_FILL = {"новый", "новую", "чистый", "пустой", "документ", "документа", "файл", "в", "во", "word",
              "ворд", "ворде", "ворда", "microsoft", "майкрософт", "лист", "страницу"}


def _word_request(cmd: str) -> bool:
    """«Открой ворд», «создай новый документ в ворде», «открой новый word-документ»."""
    words = cmd.replace("-", " ").split()
    return (len(words) >= 2 and words[0] in _WORD_VERBS and set(words[1:]) <= _WORD_FILL
            and bool({"word", "ворд", "ворде", "ворда"} & set(words)))


def _site(name: str) -> str | None:
    """Адрес известного сайта или сам адрес, если назвали его («открой сайт habr.com»)."""
    return SITES.get(name) or (name if re.fullmatch(r"(?:[a-z\d-]+\.)+[a-z]{2,}", name) else None)


_UP_TO = {"пяти": 5, "десяти": 10, "пятнадцати": 15, "двадцати": 20, "тридцати": 30, "сорока": 40, "пятидесяти": 50, "шестидесяти": 60,
          "семидесяти": 70, "восьмидесяти": 80, "девяноста": 90, "ста": 100}


def _seek(m):
    seconds = when.duration(m[2] or "") or 10
    key = "right" if m[1].startswith("впер") else "left"

    def press():
        for _ in range(min(60, max(1, round(seconds / 5)))):  # стрелка перематывает на пять секунд
            answer = tools.navigate(key)
        return answer
    return press, None if sys.platform == "darwin" else "Перемотал."


def _plan(cmd: str):
    """Разобрать одну простую команду. Вернуть (действие, ответ) или None, если это задача для мозга."""
    if cmd in GREETINGS:
        return _say(GREETINGS[cmd])
    if cmd in KEY_FOR_PHRASE:
        return _press(KEY_FOR_PHRASE[cmd])
    if _word_request(cmd):
        return _tool("word_new_document", "Открываю новый документ в Ворде.")
    numbers = when.digits(re.sub(rf"\bдо ({'|'.join(_UP_TO)})(?: (пяти))?\b", lambda m: f"до {_UP_TO[m[1]] + (5 if m[2] else 0)}", cmd))
    for pattern, plan in RULES:
        if m := pattern.fullmatch(numbers):
            return plan(m)

    if found := when.timer(cmd):
        seconds, label = found
        return ((lambda: timers.add(time.time() + seconds, f"таймер {label}" if label else "")["text"]),
                f"Таймер на {common.span(seconds)}{' ' + label if label else ''}.")
    if m := SEARCH.fullmatch(cmd):
        site, query = (m[1], m[2]) if m[1] else (m[4], m[3])
        url = ("google.com/search?" + urlencode({"q": query}) if site in ("гугле", "google")
               else "youtube.com/results?" + urlencode({"search_query": query}))
        return _tool("open_url", "Открываю результаты поиска.", url=url)
    if m := NEWEST.fullmatch(cmd):
        return (lambda: tools.youtube_newest(m[1])), "Включаю новое видео."
    if re.fullmatch(r"как (?:у тебя |твои |ваши |у вас )?дела(?: у тебя)?(?: сегодня)?", cmd):
        return _say("Всё в порядке, спасибо. Чем помочь?")
    if (m := re.fullmatch(r"(?:хочу |давай )?послуша(?:ть|ем) (.+)", cmd)):
        return _tool("youtube_play", "Включаю.", query=m[1])
    if m := SONG.fullmatch(cmd):
        return _tool("youtube_play", "Включаю.", query=m[1])
    if m := VIDEO.fullmatch(cmd):
        return _tool("youtube_play", "Включаю видео.", query=m[1])
    for pattern, name, reply, args in ((CLOSE, "close_app", "Закрываю.", {}),
                                       (MINIMIZE, "window_action", "Свернул.", {"action": "minimize"}),
                                       (SWITCH, "focus_window", "Переключаюсь.", {})):
        if (m := pattern.fullmatch(cmd)) and m[1] not in CONTEXT_TARGETS and tools._find_windows(m[1]):
            return _tool(name, reply, name=m[1], **args)
    if (m := re.fullmatch(r"(?:нужен|нужна|нужны|нужно открыть|хочу открыть) (.+)", cmd)) and (_site(m[1]) or not NOT_APPS.search(m[1]) and tools.find_app(m[1])):
        cmd = "открой " + m[1]
    if m := OPEN.fullmatch(cmd):
        verb, target = m[1], m[2]
        folder = target.removeprefix("папку ")
        if (folder in tools.KNOWN_FOLDERS and verb in ("открой", "зайди в")
                and (folder != target or folder not in ("музыка", "видео"))):
            return _tool("open_path", "Открываю папку.", path=folder)
        if (url := _site(target)) and not (verb == "включи" and target.startswith("яндекс музык")):
            return _tool("open_url", "Открываю.", url=url)
        if not NOT_APPS.search(target) and tools.find_app(target):
            return _tool("open_app", "Открываю.", name=target)
    return None


# ---------- несколько команд в одной фразе ----------

SPLIT = re.compile(rf"\s*(?:{SEPARATOR})\s*")
COMMAND = re.compile(rf"(?:{'|'.join(VERBS)}|зайди|перейди|переключи|переключись|установи|поищи|создай|пиши|запиши|печатай|начни|"
                     r"диктуй|(?:по)?громче|(?:по)?тише|пауза|останови|заблокируй|продолжи|сними|напомни|разбуди|отмени|"
                     r"увеличь|уменьши|расскажи|скажи|переведи|посчитай|громкость|яркость|таймер|как дела|сколько|"
                     r"который час|следующ\w*|предыдущ\w*)\b")
CHAIN = re.compile(rf"\s*(?:{SEPARATOR})\s*(?=(?:(?:а|и|ну|так)\s+)?{COMMAND.pattern})")
INHERIT_VERB = {"открой", "запусти", "закрой"}


def try_handle(text: str) -> str | None:
    """Если ВСЯ фраза состоит из простых команд — выполнить их сразу и вернуть ответ, иначе None (решает мозг).
    Пример: «открой калькулятор и сделай громкость 30» — две быстрые команды подряд."""
    plans, verb = [], ""
    for clause in CHAIN.split(clean(text)):
        if not clause:
            continue
        app_list = clause.split()[0] in INHERIT_VERB and not (VIDEO.match(clause) or SEARCH.match(clause))
        # «открой калькулятор и загрузки» -> «открой калькулятор», «открой загрузки».
        plans_for_clause, verb = _plan_fragments(SPLIT.split(clause) if app_list else [clause], verb)
        if not plans_for_clause:
            return None
        plans.extend(plans_for_clause)
    return _run_plans(plans) if plans else None


def _plan_fragments(fragments: list[str], verb: str) -> tuple[list, str]:
    plans = []
    for fragment in fragments:
        part = re.sub(r"^(а|и|ну|так)\s+", "", fragment).strip(" ,;.!?")
        if not part:
            continue
        if verb and not COMMAND.match(part):
            part = f"{verb} {part}"
        plan = _plan(part)
        if plan is None:
            return [], ""
        plans.append((part, plan))
        first = part.split()[0]
        verb = first if first in INHERIT_VERB else ""
    return plans, verb


def _run_plans(plans: list) -> str | None:
    replies = []
    for part, (action, reply) in plans:
        try:
            result = action()
        except Exception:  # действие могло уже начаться, повторять его нельзя
            log.exception("Не удалось выполнить быструю команду %r", part)
            return f"Не удалось выполнить команду «{part}»."
        log.info("Быстрая команда %r -> %s", part, result)
        if isinstance(result, str):
            if result.startswith(("Не нашёл", "На YouTube ничего")):
                return None if len(plans) == 1 else result
            if result.startswith(("Путь не найден", "Телевизор не разрешил", "Не получилось", "Не удалось", "Сейчас впереди")):
                return result
        replies.append(reply if reply is not None else str(result))
    replies = list(dict.fromkeys(replies))
    if len(replies) == 1 and replies[0].endswith("?"):
        hello, _, question = replies[0].rpartition(". ")
        return f"{hello}, {config.USER_TITLE}. {question}" if hello else replies[0]
    if len(replies) == 1:
        return f"{replies[0].rstrip('.')}, {config.USER_TITLE}."
    if "Пишу." in replies:  # «открой … и пиши» — говорим коротко и начинаем диктовку
        return f"{replies[0].rstrip('.')}. Пишу, {config.USER_TITLE}."
    return f"Готово, {config.USER_TITLE}. Выполнил команд: {len(plans)}."
