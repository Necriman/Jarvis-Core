"""Быстрые команды, пилот и локальная модель. Подключений к внешним моделям нет."""
import logging
import re
import threading

import daily
import desktop_link
import languages
import local_actions
import offline
import pilot
import power
import quick
import screen_reader
import tools

log = logging.getLogger("jarvis.brain")
REPEAT = re.compile(r"повтори(?: (?:это|еще раз|ответ|последн\w+))?|что ты (?:только что )?(?:сказал|ответил)|"
                    r"(?:я )?не (?:расслышал|услышал)(?:,? повтори)?")


class Brain:
    def __init__(self):
        self.daily = daily.Daily()
        self.links = desktop_link.Links()
        self.local = offline.Dialog()
        self.pilot = pilot.Pilot()
        self._last_reply = {}
        self._lock = threading.Lock()
        tools.warm_start_apps()

    def reset(self, channel):
        self.links.cancel(channel)
        if channel == "voice":
            self.pilot.stop()
        with self._lock:
            self.daily.cancel(channel)
            self.local.reset(channel)
            self._last_reply.pop(channel, None)

    def cancel(self, channel):
        self.links.cancel(channel)
        power.forget()
        if channel == "voice":
            self.pilot.stop()
        with self._lock:
            self.daily.cancel(channel)

    def ask(self, channel: str, text: str, on_sentence=None) -> str:
        if (direct := self.links.route(channel, text, self)) is not None:
            self._last_reply[channel] = direct
            return direct
        text = languages.to_russian(text)  # «open YouTube», «telegramni och» → готовая русская команда
        if channel in self._last_reply and REPEAT.fullmatch(quick.clean(text)):
            return self._last_reply[channel]
        self._last_reply[channel] = reply = self._ask(channel, text, on_sentence)
        return reply

    def _ask(self, channel: str, text: str, on_sentence) -> str:
        if self.pilot.running.is_set():
            if channel in ("app", "voice") and (pilot.clean(text) in pilot.STOP or pilot.END.fullmatch(pilot.clean(text))):
                return self.pilot.stop()
            return "Пилот управляет компьютером. Дождитесь завершения или остановите его."
        if self.pilot.routing(channel, text):
            # Не ставим задачу на выполнение после завершения чужого управления.
            if not self._lock.acquire(blocking=False):
                return "Компьютер занят другой командой. Повторите запрос."
            try:
                if channel == "voice":
                    self.daily.cancel(channel)
                return self.pilot.handle(channel, text)
            finally:
                self._lock.release()
        if not self._lock.acquire(timeout=.25):
            # Независимые команды не должны ждать многоходовой операции или менять фокус ввода.
            if re.fullmatch(r"который час|сколько времени|тише|громче|пауза|громкость (?:100|\d{1,2})", quick.clean(text)):
                if answer := quick.try_handle(text):
                    return answer
            return "Компьютер занят другой командой. Повторите запрос после её завершения."
        try:
            result = self.daily.handle(channel, text)
            if result is not None:
                return result
            try:
                fast = quick.try_handle(text)
                if fast:
                    return fast
            except Exception:
                log.exception("Ошибка быстрой команды")
                return "Не получилось выполнить команду."
        finally:
            self._lock.release()
        if channel not in ("voice", "app"):
            return "Доступно только в локальном приложении."
        if (able := local_actions.ability(text)) is not None:
            return able
        command = offline.needs_tools(text) and not (screen_reader.intent(text) or offline.LOCAL.fullmatch(text.strip()))
        if command and (done := local_actions.perform(text)):
            return done
        answer = self.local.respond(channel, text, on_sentence, allow_chat=True)
        if answer is None and command and not re.search(r"[а-яё]", text, re.I):
            answer = offline.answer(text)  # вопрос на английском или узбекском
        if answer is not None:
            return answer
        if command:
            return "Эту команду я пока не выполняю. Скажите «что ты умеешь» или включите пилот для управления экраном."
        return "Локальная модель не ответила. Проверьте установку Qwen и Ollama."
