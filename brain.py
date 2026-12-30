"""Быстрые команды, пилот и локальная модель. Подключений к внешним моделям нет."""
import logging
import re
import threading
import time

import daily
import desktop_link
import facts
import halt
import hub
import languages
import local_actions
import offline
import own_ai
import pilot
import power
import quick
import screen_reader
import tools

log = logging.getLogger("jarvis.brain")
BUSY_WAIT = 15  # сколько команда ждёт, пока закончится предыдущая, прежде чем отказаться
REPEAT = re.compile(r"повтори(?: (?:это|еще раз|ответ|последн\w+))?|что ты (?:только что )?(?:сказал|ответил)|"
                    r"(?:я )?не (?:расслышал|услышал)(?:,? повтори)?")

SEARCH_IT = re.compile(r"(?:да|давай|ага|конечно|поищи|найди|ищи|погугли|открой)(?:,? (?:да|давай|поищи|найди|ищи|это|ответ|конечно))*(?: (?:в|на) (?:интернете|гугле|сети))?")


class Brain:
    def __init__(self):
        self.daily = daily.Daily()
        self.links = desktop_link.Links()
        self.hub = hub.Hub()
        self.facts = facts.Facts()
        self._unanswered = {}  # канал -> (до какого времени, вопрос): Джарвис предложил поискать его в интернете
        self.local = offline.Dialog()
        self.pilot = pilot.Pilot()
        self._last_reply = {}
        self._lock = threading.Lock()
        tools.warm_start_apps()

    def reset(self, channel):
        self.links.cancel(channel)
        self.hub.cancel(channel)
        self.facts.cancel(channel)
        self._unanswered.pop(channel, None)
        own_ai.reset(channel)
        if channel == "voice":
            self.pilot.stop()
        with self._lock:
            self.daily.cancel(channel)
            self.local.reset(channel)
            self._last_reply.pop(channel, None)

    def cancel(self, channel):
        self.links.cancel(channel)
        self.hub.cancel(channel)
        power.forget()
        if channel == "voice":
            self.pilot.stop()
        with self._lock:
            self.daily.cancel(channel)

    def ask(self, channel: str, text: str, on_sentence=None) -> str:
        if halt.asked(text) and halt.busy() and not self.pilot.running.is_set():
            halt.stop()
            return halt.DONE
        with halt.command() as outer:
            try:
                return self._reply(channel, text, on_sentence)
            except halt.Stopped:
                if not outer:
                    raise
                log.info("Команда остановлена")
                self.links.cancel(channel)
                self.hub.cancel(channel)
                return halt.DONE

    def _reply(self, channel: str, text: str, on_sentence) -> str:
        if (direct := self.links.route(channel, text, self)) is not None:
            self._last_reply[channel] = direct
            return direct
        # Подтверждение сна или выключения важнее коннекторов: его ждёт список дел
        if not self.daily.pending.get(channel) and (own := self.hub.handle(channel, text, lambda step: self.step(channel, step))) is not None:
            self._last_reply[channel] = own
            return own
        text = languages.to_russian(text)  # «open YouTube», «telegramni och» → готовая русская команда
        if channel in self._last_reply and REPEAT.fullmatch(quick.clean(text)):
            return self._last_reply[channel]
        self._last_reply[channel] = reply = self._ask(channel, text, on_sentence)
        return reply

    def step(self, channel: str, text: str) -> str:
        """Одно действие сценария. Сам сценарий отсюда не запустить: повторов по кругу не будет."""
        if (reply := self.links.route(channel, text, self)) is None:
            reply = self.hub.connectors.handle(channel, text)
        if reply is None:
            reply = self.hub.own(channel, text)
        if reply is None:
            reply = self._ask(channel, languages.to_russian(text), None)
        if reply.rstrip().endswith("?"):  # спрашивать некого, вопрос не должен ждать чужого «да»
            self.links.cancel(channel)
            self.hub.cancel(channel)
            with self._lock:
                self.daily.cancel(channel)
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
            if not self._lock.acquire(timeout=BUSY_WAIT):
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
        return self.think(channel, text, on_sentence)

    def think(self, channel: str, text: str, on_sentence=None) -> str:
        """Всё, для чего нет готовой команды: точный ответ, действие из списка, факт из Википедии, разговор."""
        if (able := local_actions.ability(text)) is not None:
            return able
        until, question = self._unanswered.pop(channel, (0, ""))
        if until > time.monotonic() and SEARCH_IT.fullmatch(quick.clean(text)):
            return local_actions.google(question)
        local_only = bool(offline.LOCAL.fullmatch(text.strip()))
        screen = screen_reader.intent(text)
        if not screen and not local_only and (exact := self.facts.handle(channel, text)):
            self.local.remember(channel, text, exact)
            return exact
        command = offline.needs_tools(text) and not (screen or local_only)
        # Экран всегда разбирает только Qwen: снимок не уходит с компьютера
        chat = not command and not screen and not local_only
        if chat and own_ai.always() and (own := halt.wait(own_ai.ask, channel, text)):
            return own
        if chat and not own_ai.ready() and (why := facts.risky(text)):
            return self._offer(channel, text, why)
        factual = not screen and not local_only and self.facts.factual(channel, text)
        if factual and (found := self.facts.look_up(channel, text)):
            self.local.remember(channel, text, found)
            return found
        if command and (done := local_actions.perform(text)):
            return done
        if factual and own_ai.ready() and (own := halt.wait(own_ai.ask, channel, text)):
            return own
        if factual and not command:  # на вопрос о фактах маленькая модель без источника выдумывает
            return self._offer(channel, text, "Википедия просит подождать минуту." if facts.resting() else "Точного ответа у меня нет.")
        answer = halt.wait(self.local.respond, channel, text, on_sentence, allow_chat=True)
        if answer is None and command and not re.search(r"[а-яё]", text, re.I):
            answer = halt.wait(offline.answer, text)  # вопрос на английском или узбекском
        if answer is not None:
            return answer
        if chat and self.local.refused and (done := local_actions.perform(text)):
            return done  # «мне нужен калькулятор»: по словам — разговор, по смыслу — просьба
        if (chat or command) and own_ai.ready():
            return halt.wait(own_ai.ask, channel, text) or f"Qwen не справилась, а свой ИИ не помог. {own_ai.problem}"
        if command:
            return "Эту команду я пока не выполняю. Скажите «что ты умеешь» или включите пилот для управления экраном."
        if self.local.refused:
            return self._offer(channel, text)
        return "Локальная модель не ответила. Проверьте установку Qwen и Ollama."

    def _offer(self, channel, text, why="Точного ответа у меня нет."):
        self._unanswered[channel] = time.monotonic() + 60, text
        return why + " Поискать в интернете?"
