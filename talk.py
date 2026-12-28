"""Разговор без имени: общие правила для Windows и Mac.

Он начинается с приветствия или вопроса Джарвиса и сам заканчивается, когда говорить больше не о чем."""
import re

import config
import quick
import wake

QUESTION = re.compile(r"^\W*(какая|какой|какое|какие|сколько|что|как|почему|зачем|когда|где|кто|чей|есть ли)\b", re.I)
ENOUGH = re.compile(r"(?:(?:нет|не|все|всё|пока|больше|no|yo'q)[ ,]*)*(?:нет|все|всё|пока|спасибо|ничего|не надо|не нужно|хватит|свободен|"
                    r"no|thanks|thank you|nothing|yo'q|rahmat)(?:[ ,]*(?:спасибо|пока|все|всё|не надо|не нужно|больше|джарвис))*")
OFFER = "Что-нибудь ещё?"


def after_reply(reply: str, command: str, talking: bool, offered: bool, took: float) -> tuple[bool, str]:
    """(слушать ли дальше без имени, что спросить). Одиночная команда «открой ютуб» разговора не начинает.
    Спрашиваем один раз за беседу: после долгой работы или когда человек уже разговаривает с Джарвисом."""
    if reply.rstrip().endswith("?"):
        return True, ""
    if greeting(command):
        return quick.clean(command) not in quick.FAREWELLS, ""
    if not (talking or took >= 8):
        return False, ""
    return True, "" if offered else OFFER


def greeting(command: str) -> bool:
    return quick.clean(command) in quick.GREETINGS


def enough(command: str) -> bool:
    """«Нет, спасибо», «всё», «ничего» в ответ на «чем помочь?» и «что-нибудь ещё?»."""
    return bool(ENOUGH.fullmatch(command.lower().strip(" .,!?")))


def goodbye(command: str) -> str:
    return "Пожалуйста." if "спасибо" in command.lower() else f"Хорошо, {config.USER_TITLE}."


def clear(command: str) -> bool:
    """Понятная просьба или вопрос. Нужна там, где голос хозяина не проверяется: иначе ответил бы телевизор."""
    return wake.understood(command) or bool(QUESTION.match(command)) or enough(command)
