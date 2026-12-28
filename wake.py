"""Обращаются ли к Джарвису: похоже ли слово на имя и стоит ли оно там, где стоит обращение."""
import re
from difflib import SequenceMatcher

import config

# похожи на «Джарвис» по буквам, но это другие слова и имена
_OTHER = re.compile(r"(?:парвиз|дарвин|дарвил|дариус|давид|давил|дави[сц]|жари[тмл]|жаро|аджари|джази|барвист|сервис|гарвис|марвис)")
# что говорят перед именем: «эй, Джарвис», «окей, Jarvis», «hoy Jarvis»
_LEAD = {"эй", "ой", "ок", "окей", "ну", "так", "а", "и", "э", "слушай", "привет", "алло", "hey", "hi", "hello", "ok", "okay",
         "yo", "hoy", "ey", "salom", "добрый", "доброе", "день", "вечер", "утро"}


def _likeness(word: str) -> float:
    w = word.lower().replace("ё", "е")
    if _OTHER.match(w):
        return 0.0
    if w in config.WAKE_WORDS or "jarvis" in w or "арвис" in w or "арвиз" in w:
        return 1.0
    # «джердис» 0,71, «джорвис» 0,86 — да; «дарвин» 0,62 — нет
    return SequenceMatcher(None, w, "джарвис").ratio() if 5 <= len(w) <= 10 else 0.0


def is_wake_token(word: str) -> bool:
    return _likeness(word) >= 0.68


def has_wake_word(text: str) -> bool:
    return any(is_wake_token(word) for word in re.findall(r"\w+", text))


def clearly_first(text: str) -> bool:
    """Фраза начинается с имени, и оно расслышано хорошо — тогда к голосу можно быть мягче."""
    word = re.match(r"\W*(\w+)", text)
    return bool(word) and _likeness(word[1]) >= 0.8


def _is_command(text: str) -> bool:
    import languages
    import quick

    return bool(quick.COMMAND.match(quick.clean(text))) or languages.is_command(text)


def only_name(text: str, heard: str) -> bool:
    """Прозвучало одно короткое имя: с подсказкой «Джарвис», без неё — одно-два невнятных слова («Ярис»)."""
    words = re.findall(r"\w+", text)
    return len(words) == 1 and is_wake_token(words[0]) and len(re.findall(r"\w+", heard)) <= 2


def named_command(text: str) -> bool:
    """Имя в начале и сразу за ним понятная команда."""
    return clearly_first(text) and _is_command(find_command(text) or "")


def find_command(text: str) -> str | None:
    """Команда из «Джарвис, открой ютуб», «…конец чужой речи. Джарвис, открой ютуб» или «Открой ютуб, Джарвис».
    Пусто — назвали только имя. None — имя прозвучало посреди рассказа: «слово, не похожее на Джарвис, и он…»."""
    for m in re.finditer(r"\w+", text):
        if not is_wake_token(m[0]):
            continue
        before, after = text[:m.start()], text[m.end():].lstrip(" ,.!?…—-:;")
        lead = re.findall(r"\w+", re.split(r"[.!?…]+", before)[-1].lower())
        if set(lead) <= _LEAD:
            if not after and _is_command(before):  # «Закрой телеграм. Джарвис!»
                return before.strip(" ,.!?…—-:;")
            return after
        if not after and _is_command(before):
            return before.strip(" ,.!?…—-:;")
        if after and _is_command(after):
            return after
    return None
