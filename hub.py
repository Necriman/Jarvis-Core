"""Подключения: свой ИИ, коннекторы, сценарии и журнал. Общая часть для голоса, окна, Telegram и страницы настроек."""
import logging
import re
import threading
import time
from datetime import datetime

import connectors
import outside
import own_ai
import quick
import scenes

log = logging.getLogger("jarvis.hub")
PAGE = re.compile(r"(?:открой|покажи|настрой) (?:мои |страницу )?(?:подключени[яй]|коннекторы|настройки (?:коннекторов|подключений|ии)|свой ии|"
                  r"сценарии)", re.I)
JOURNAL = re.compile(r"(?:(?:покажи|открой) )?(?:журнал (?:приватности|запросов|отправки)|что (?:ты )?(?:отправлял|отправил|отсылал|передавал)(?: сегодня)? "
                     r"(?:в интернет|наружу|в сеть|в облако))", re.I)


class Hub:
    def __init__(self):
        self.scenes = scenes.Scenes()
        self.connectors = connectors.Connectors()

    def cancel(self, channel):
        self.scenes.cancel(channel)
        self.connectors.cancel(channel)

    def handle(self, channel: str, text: str, do) -> str | None:
        """do(команда) выполняет обычную команду Джарвиса в том же канале. None — просьба не сюда."""
        said = quick.clean(text)
        if PAGE.fullmatch(said):
            if channel.startswith("telegram"):
                return "Это на компьютере: Jarvis, Настройки, Подключения. Ключи по Telegram лучше не присылать."
            import hub_page

            return hub_page.show()
        if JOURNAL.fullmatch(said):
            return outside.summary()
        if m := own_ai.ASK.fullmatch(text.strip()):
            if not own_ai.ready():
                return "Свой ИИ не подключён. Скажите «открой подключения», там можно вставить ключ."
            return own_ai.ask(channel, m[1]) or own_ai.problem
        if (reply := self.scenes.handle(channel, text, do)) is not None:
            return reply
        return self.connectors.handle(channel, text)


def start(run_scene, tell) -> None:
    """Расписание сценариев и напоминания о встречах. run_scene(сценарий) → ответ, tell(текст) — сказать хозяину."""
    def execute(scene):
        reply = run_scene(scene)
        if reply:
            tell(reply)

    scenes.start(execute)
    done = set()

    def loop():
        while True:
            time.sleep(45)
            try:
                for text in connectors.upcoming(datetime.now(), done):
                    tell(text)
            except Exception:  # noqa: BLE001
                log.exception("Сбой напоминаний о встречах")

    threading.Thread(target=loop, name="meetings", daemon=True).start()
