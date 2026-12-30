"""Один личный бот на установку. Только исходящий HTTPS, без вебхука или входящего порта."""
import http.client
import json
import re
import secrets
import threading
import time

import bot_vault
import common
import desktop_link
import halt
import languages
import own_ai

LATE = 60       # команда шла дольше — сначала спросить: пока не было связи, она могла стать ненужной
LATE_ANSWER = 300
BUSY_WAIT = 15  # сколько ждать, пока закончится другая команда
# С телефона недоступно, даже если попросил хозяин: рядом с компьютером его может не быть.
BLOCKED = re.compile(r"\b(?:(?:выключ|перезагруз|усып)\w* (?:компьютер|комп|ноутбук|ноут|пк|мак|систему)|спящ\w+|пилот\w*|"
                     r"power ?shell|пауэ?р ?шелл?|терминал\w*|cmd|командн\w+ строк\w+|консол\w*|микрофон\w*|диктовк\w*|"
                     r"пиши|печатай)\b", re.I)
TOKEN = re.compile(r"(?<![\w-])[1-9][0-9]{4,15}:[\w-]{30,120}(?![\w-])", re.ASCII)
WELCOME = ("Готово, это ваш Jarvis. Пишите обычными словами или присылайте голосовые.\n\n"
           "Например: «какие новости», «курс доллара», «открой Chrome», «напомни через час позвонить маме».\n\n"
           "Что присылать каждый день? Нажмите нужные кнопки внизу, потом «Готово».")
SETUP = {"keyboard": [["Присылай сводку каждый день в 8"], ["Присылай новости каждый день в 9"], ["Присылай курс валют каждый день в 10"],
                      ["Предупреждай о дожде"], ["Мои подписки", "Готово"]], "resize_keyboard": True}
MENU = [{"command": c, "description": d} for c, d in (
    ("news", "Новости"), ("rates", "Курс валют"), ("today", "Планы на сегодня"), ("subs", "Мои подписки"), ("setup", "Что присылать каждый день"),
    ("status", "Состояние компьютера"), ("panel", "Кнопки управления"), ("help", "Что умеет Jarvis"))]
HELP = ("Jarvis подключён. Напишите команду или пришлите голосовое до минуты.\n"
        "«Открой Chrome», «Сверни все окна», «Включи видео про горы», «Найди погоду».\n"
        "«Напиши в Клауде: составь план встречи» — черновик, затем ответьте «отправь».\n"
        "«Добавь задачу купить кофе», «Напомни через 10 минут проверить отчёт».\n"
        "/brief текст — итоги встречи в Qwen\n"
        "/today — планы на день · /tasks — задачи\n/status — состояние ПК · /desktop — удалённый экран\n"
        "/news — новости · /rates — курсы · /subs — подписки\n"
        "«Присылай новости спорта каждый день в 9», «Сообщи, когда доллар станет ниже 12000», «Следи за сайтом …»\n"
        "«Потратил 50 тысяч на такси», «Сколько я потратил за месяц»\n"
        "«Мои сценарии», «создай сценарий» — свои команды из нескольких действий\n"
        "/setup — что присылать каждый день · /reset — сбросить диалог · /panel — пульт")
PANEL = {"keyboard": [["Тише", "Пауза", "Громче"], ["Предыдущий трек", "Следующий трек"],
                      ["Открытые окна", "Прочитай экран"], ["Планы на сегодня", "Мои задачи", "Таймеры"],
                      ["Новости", "Курс валют", "Подписки"],
                      ["Статус ПК", "Удалённый экран", "Настроить"]], "resize_keyboard": True}
SHORTCUTS = {"/status": "Статус ПК", "/today": "Планы на сегодня", "/tasks": "Мои задачи",
             "/news": "Новости", "/rates": "Курс валют", "/subs": "Подписки",
             "/desktop": "Удалённый экран", "/screen": "Прочитай экран"}


class Failed(Exception):
    pass


def request(token, method, **fields):
    """Без прокси, перенаправления и записи URL с токеном в журнал."""
    download = method.startswith("file/")
    connection = http.client.HTTPSConnection("api.telegram.org", timeout=22 if method == "getUpdates" else 8, context=common.tls())
    try:
        if download:
            path = method[5:]
            if not re.fullmatch(r"voice/[A-Za-z0-9_-]+\.(?:oga|ogg|opus)", path):
                raise Failed("Неизвестный формат записи.")
            connection.request("GET", f"/file/bot{token}/{path}")
        else:
            connection.request("POST", f"/bot{token}/{method}", json.dumps(fields),
                               {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status in (401, 404):
            raise Failed("Telegram отклонил токен. Проверьте его у @BotFather.")
        if response.status == 409:
            raise Failed("Бот уже используется. Создайте отдельного бота для этого компьютера.")
        if response.status != 200:
            raise Failed("Нет ответа от Telegram. Проверьте подключение.")
        data = response.read(4_000_001)
        if len(data) > 4_000_000:
            raise Failed("Слишком большой ответ Telegram.")
        return data if download else json.loads(data)["result"]
    finally:
        connection.close()


def command(brain, channel, text, stop, whole=True):
    with halt.command():
        try:
            return _command(brain, channel, text, stop, whole)
        except halt.Stopped:
            return halt.DONE


def _command(brain, channel, text, stop, whole=True):
    """Никаких строк из Telegram в системную оболочку. Модель отвечает текстом или выбирает действие из списка."""
    import local_actions
    import offline
    import quick
    import wake

    text = text.strip()
    if stop.is_set():
        return ""
    if text == "/reset":
        brain.reset(channel)
        return "Диалог сброшен."
    text = SHORTCUTS.get(text, text)
    if text.startswith("/") and not desktop_link.BRIEF.fullmatch(text):
        return HELP
    if wake.clearly_first(text):
        text = wake.find_command(text) or ""
    if not text:
        return "Слушаю. Пришлите команду."
    if len(text) > 2000:
        return "Пришлите команду до 2000 символов."
    if brain.pilot.running.is_set():
        return "Пилот занят. Дождитесь завершения."
    if reply := brain.links.route(channel, text, brain):
        return reply
    if whole and not BLOCKED.search(text) and (reply := brain.hub.handle(
            channel, text, lambda step: command(brain, channel, step, stop, whole=False))) is not None:
        return reply
    if not whole and not BLOCKED.search(text) and (reply := brain.hub.connectors.handle(channel, text) or brain.hub.own(channel, text)):
        return reply
    if not brain._lock.acquire(timeout=.25):
        if quick.clean(text) in {"который час", "сколько времени", "пауза", "тише", "громче"}:
            return quick.try_handle(text) or "Не удалось выполнить команду."
        if not brain._lock.acquire(timeout=BUSY_WAIT):
            return "Компьютер занят другой командой. Повторите запрос."
    try:
        if stop.is_set():
            return ""
        reply = brain.daily.handle(channel, text)
        if reply is not None:
            return reply
        cmd = quick.clean(text)
        if BLOCKED.search(cmd):
            return "Этого я по Telegram не делаю. Для ручного управления откройте /desktop."
        if not local_actions.FORBIDDEN.search(text) and (result := quick.try_handle(text)):
            return result
    finally:
        brain._lock.release()
    if cmd in {"прочитай экран", "что на экране", "что у меня на экране", "опиши экран"}:
        return brain.local.respond(channel, text) or "Не удалось прочитать экран. Проверьте разрешения."
    # Действия — только из закрытого списка: удаления, выключения и отправки сообщений в нём нет.
    reply = brain.think(channel, languages.to_russian(text))
    if reply.startswith("Эту команду я пока"):
        return "Такой команды на пульте нет. Для ручного управления откройте /desktop."
    return reply


class Session:
    def __init__(self, token, name, owner=0):
        self.token, self.name, self.owner = token, name, owner
        self.code = "" if owner else secrets.token_hex(6)
        self.expires = time.monotonic() + 300
        self.tries = 0
        self.offset = -1
        self.late = "", 0.0  # опоздавшая команда ждёт «да» до этого времени
        self.stop = threading.Event()
        self.error = ""

    def updates(self, timeout):
        return request(self.token, "getUpdates", offset=self.offset, timeout=timeout,
                       allowed_updates=["message"], limit=1 if self.offset == -1 else 10)

    def skip_backlog(self):
        last = self.updates(0)
        self.offset = last[-1]["update_id"] + 1 if last else 0

    def reply(self, text, panel=False):
        if html := getattr(text, "html", ""):  # новости: заголовки ссылками, без огромных адресов
            return self.stop.is_set() or request(self.token, "sendMessage", chat_id=self.owner, text=html, parse_mode="HTML",
                                                 link_preview_options={"is_disabled": True})
        for start in range(0, len(text), 4000):
            if self.stop.is_set():
                break
            request(self.token, "sendMessage", chat_id=self.owner, text=text[start:start+4000],
                    **({"reply_markup": SETUP if panel == "setup" else PANEL} if panel and not start else {}))


class Bot:
    def __init__(self, execute, transcribe=None):
        self.execute = execute
        self.transcribe = transcribe
        self.lock = threading.Lock()
        self.session = None
        self.problem = ""

    def push(self, message):
        """Написать хозяину без вопроса с его стороны. False — бот не подключён, ошибка связи — исключение."""
        with self.lock:
            s = self.session
        if not s or not s.owner or s.stop.is_set():
            return False
        if message is not None:
            s.reply(message)
        return True

    def _launch(self, session):
        self.session = session
        self.problem = ""
        threading.Thread(target=self._poll, args=(session,), name="personal-bot", daemon=True).start()

    def restore(self):
        with self.lock:
            if self.session:
                return
            try:
                record = bot_vault.vault("load")
                if record and TOKEN.fullmatch(record["token"]) and int(record["owner"]) > 0:
                    session = Session(**record)
                    session.offset = 0  # что пришло, пока компьютер был выключен, не выбрасываем: спросим хозяина
                    self._launch(session)
            except Exception:
                self.problem = "Не удалось прочитать ключ бота. Проверьте хранилище и переподключите бота."

    def manage(self, action, token=""):
        try:
            if action == "connect":
                found = TOKEN.search(token)  # можно вставить ответ @BotFather целиком
                if not found:
                    return {"text": "Вставьте токен из @BotFather. Это строка вида 123456789:AAH…, можно вместе со всем сообщением."}
                token = found[0]
                with self.lock:
                    if self.session:
                        return {"text": "Сначала отключите текущего бота."}
                me = request(token, "getMe")
                if not me.get("is_bot") or not re.fullmatch(r"[A-Za-z0-9_]{5,32}", me["username"]):
                    return {"text": "Не удалось проверить имя бота."}
                session = Session(token, me["username"])
                session.skip_backlog()
                with self.lock:
                    if not self.session:
                        self._launch(session)
            elif action == "disconnect":
                with self.lock:
                    if self.session:
                        self.session.stop.set()
                    self.session = None
                    self.problem = ""
                    bot_vault.vault("clear")
            elif action != "status":
                return {"text": "Неизвестное действие."}
        except Failed as exc:
            return {"text": str(exc)}
        except Exception:
            return {"text": "Не удалось удалить ключ. Проверьте хранилище." if action == "disconnect"
                    else "Проверьте соединение с Telegram и токен."}
        with self.lock:
            s = self.session
            if not s:
                return {"text": self.problem or "Бот отключён."}
            if s.error:
                return {"text": s.error}
            if s.owner:
                return {"text": f"@{s.name} · принимает команды только от привязанного аккаунта."}
            remaining = max(0, int(s.expires - time.monotonic()))
            return {"text": f"Отправьте @{s.name} в личном чате за {remaining} с\n/start {s.code}", "link": f"https://t.me/{s.name}?start={s.code}"}

    def _poll(self, s):
        while not s.stop.is_set():
            if not s.owner and time.monotonic() >= s.expires:
                with self.lock:
                    if self.session is s:
                        self.session = None
                        self.problem = "Код истёк. Подключите бота заново."
                return
            try:
                if s.offset == -1:
                    s.skip_backlog()
                updates = s.updates(12)
                s.error = ""
                for update in updates:
                    if s.stop.is_set():
                        return
                    if update["update_id"] < s.offset:
                        continue
                    s.offset = update["update_id"] + 1
                    self._handle(s, update.get("message", {}))
            except Failed as exc:
                s.error = str(exc)
                s.stop.wait(5)
            except Exception:
                s.error = "Нет связи с Telegram. Переподключаюсь."
                s.stop.wait(3)

    def _handle(self, s, message):
        chat, sender = message.get("chat", {}), message.get("from", {})
        uid = sender.get("id")
        if (s.stop.is_set() or not isinstance(uid, int) or uid <= 0 or sender.get("is_bot")
                or chat.get("type") != "private" or chat.get("id") != uid
                or "forward_origin" in message or "via_bot" in message
                or time.time() - message.get("date", 0) < -10):
            return
        text = message.get("text", "").strip()
        waited = time.time() - message.get("date", 0)
        if not s.owner:
            if waited > LATE:
                return
            if not re.fullmatch(r"/start [0-9a-f]{12}", text):
                return
            with self.lock:
                if self.session is not s or time.monotonic() >= s.expires or s.tries >= 5:
                    return
                if not secrets.compare_digest(text[7:], s.code):
                    s.tries += 1
                    if s.tries >= 5:
                        s.expires = 0
                    return
                try:
                    bot_vault.vault("save", {"token": s.token, "name": s.name, "owner": uid})
                except Exception:
                    raise Failed("Хранилище ключей недоступно. Привязка отменена.") from None
                s.owner, s.code = uid, ""
            s.reply(WELCOME, "setup")
            try:
                request(s.token, "setMyCommands", commands=MENU)  # кнопка «Меню» рядом с полем ввода
            except Exception:  # noqa: BLE001
                pass
            return
        if uid != s.owner:
            return
        if text in ("/setup", "Настроить"):
            s.reply("Что присылать каждый день? Нажмите нужное, потом «Готово». Другое время или тему просто напишите: «присылай новости спорта каждый день в 19».", "setup")
            return
        if text == "Готово":
            s.reply("Отлично. Кнопки для компьютера внизу, все возможности — /help.", True)
            return
        if text in ("/panel", "/start", "/help"):
            s.reply(HELP, True)
            return
        voice = message.get("voice")
        if not text and not voice:
            return

        done = threading.Event()

        def typing():  # «печатает…» держится пять секунд, обновляем до конца команды
            pause = .65
            while not done.wait(pause) and not s.stop.is_set():
                pause = 4
                try:
                    request(s.token, "sendChatAction", chat_id=uid, action="typing")
                except Exception:
                    pass

        threading.Thread(target=typing, name="bot-typing", daemon=True).start()
        try:
            if voice:
                if voice.get("duration", 61) > 60 or voice.get("file_size", 0) > 4_000_000:
                    return s.reply("Запись должна быть до минуты и 4 МБ.")
                if not self.transcribe:
                    return s.reply("Распознавание запускается. Пока напишите команду.")
                file = request(s.token, "getFile", file_id=voice["file_id"])
                audio = request(s.token, "file/" + file["file_path"])
                text = self.transcribe(audio).strip()
                if not text:
                    return s.reply("Не расслышал. Повторите команду.")
            if s.stop.is_set():
                return
            (late, until), s.late = s.late, ("", 0.0)
            if waited > LATE:
                s.late = text, time.monotonic() + LATE_ANSWER
                return s.reply(f"Команда дошла с опозданием: «{text[:300]}».\nВыполнить её сейчас? Ответьте «да».")
            if late and time.monotonic() < until:
                answered = text.lower().strip(" .!")
                if answered in ("нет", "не надо", "отмена"):
                    return s.reply("Хорошо, не выполняю.")
                if answered in ("да", "выполни", "выполняй", "давай"):
                    text = late
            answer = self.execute(f"telegram:{uid}", text, s.stop)
            if voice:
                heard = "Расслышал «" + text + "»"
                if getattr(answer, "html", ""):
                    s.reply(heard)
                else:
                    answer = heard + "\n" + answer
        except Exception:
            answer = "Не удалось обработать команду. Проверьте результат на компьютере."
        finally:
            done.set()
        s.reply(answer)
