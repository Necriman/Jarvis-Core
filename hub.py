"""Подключения: свой ИИ, коннекторы, сценарии, подписки и журнал. Общая часть для голоса, окна, Telegram и страницы настроек."""
import logging
import re
import sys
import threading
import time
from datetime import datetime

import connectors
import outside
import own_ai
import quick
import scenes
import spending
import tidy
import watch

log = logging.getLogger("jarvis.hub")
PAGE = re.compile(r"(?:открой|покажи|настрой) (?:мои |страницу )?(?:подключени[яй]|коннекторы|настройки (?:коннекторов|подключений|ии)|свой ии|"
                  r"сценарии)", re.I)
SETUP = re.compile(r"(?:как |помоги |давай |начни |начать |хочу )*(?:тебя |все |это )*(?:настрой|настроить|настройку|настройка|настроим)(?: (?:тебя|себя|все|по шагам|джарвиса|жарвиса|программу|помощника))*", re.I)
KEYS = re.compile(r"(?:(?:открой|покажи|настрой|настроить|измени|поменяй|какие|мои|сделай|добавь|назначь) )*(?:горячие клавиши|горячую клавишу|сочетани[ея] клавиш|клавиши диктовки)", re.I)
JOURNAL = re.compile(r"(?:(?:покажи|открой) )?(?:журнал (?:приватности|запросов|отправки)|что (?:ты )?(?:отправлял|отправил|отсылал|передавал)(?: сегодня)? "
                     r"(?:в интернет|наружу|в сеть|в облако))", re.I)


class Hub:
    def __init__(self):
        self.scenes = scenes.Scenes()
        self.connectors = connectors.Connectors()
        self.watch = watch.Watch()
        self.tidy = tidy.Tidy()

    def cancel(self, channel):
        self.scenes.cancel(channel)
        self.watch.cancel(channel)
        self.tidy.cancel(channel)
        self.connectors.cancel(channel)

    def handle(self, channel: str, text: str, do) -> str | None:
        """do(команда) выполняет обычную команду Джарвиса в том же канале. None — просьба не сюда."""
        said, far = quick.clean(text), channel.startswith(("telegram", "phone"))
        if KEYS.fullmatch(said) and not far:
            import hub_page

            return hub_page.show("keys")
        if SETUP.fullmatch(said):
            if far:
                return "Напишите /setup: выберете кнопками, что присылать. Остальное настраивается на компьютере."
            import hub_page

            return hub_page.show() + " Там три шага: город, Телеграм и что присылать."
        if PAGE.fullmatch(said):
            if far:
                return "Это на компьютере, в окне Jarvis, вкладка «Настройки». Ключи по Telegram лучше не присылать."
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
        if (reply := self.connectors.handle(channel, text)) is not None:
            return reply
        return self.own(channel, text)

    def own(self, channel: str, text: str) -> str | None:
        """Сводка на экране, подписки, новости, расходы и загрузки: всё своё, без чужих служб с ключами."""
        try:
            if channel in ("voice", "app") and sys.platform == "win32":
                import board
                import island  # рисует окно, на Mac его нет

                said = quick.clean(text)
                if board.HIDE.fullmatch(said):
                    island.hide()
                    return "Убрал."
                if board.SHOW.fullmatch(said):
                    return board.show()
            if (reply := self.tidy.handle(channel, quick.clean(text))) is not None:
                return reply
            if (reply := spending.handle(text)) is not None:
                return reply
            return self.watch.handle(channel, text)
        except Exception:  # noqa: BLE001
            log.exception("Подписки или расходы: сбой")
            return None


def start(run_scene, tell, push=None) -> None:
    """Расписание сценариев, подписки и напоминания о встречах. run_scene(сценарий) → ответ, tell(текст) — сказать хозяину,
    push(сообщение) — отправить в Telegram и вернуть, дошло ли."""
    import daily

    watch.start(push, tell, daily.agenda)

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
