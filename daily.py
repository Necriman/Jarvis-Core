"""Личные команды: напоминания, задачи, планы, сон и выключение ноутбука.
Обрабатываются до обращения к языковой модели."""
import ctypes
import logging
import re
import shutil
import sys
import time
from datetime import datetime, timedelta
from functools import partial

import common
import config
import power
import quick
import timers
import tools
import when

log = logging.getLogger("jarvis.daily")
TASKS = config.BASE_DIR / "personal_tasks.json"
FINE = "Хорошо."
COMPUTER = r"(?:(?:мой|этот|свой) )?(?:пк|комп|компьютер|ноутбук|ноут)"
SLEEP = re.compile(rf"спящий режим|усыпи {COMPUTER}|(?:переведи|отправь) {COMPUTER} в (?:спящий режим|сон)")
TURN_OFF = re.compile(rf"(?:((?:через|в) .+?) )?(?:((?:выключи|выруби) {COMPUTER}|заверши работу(?: компьютера| ноутбука)?)|"
                      rf"(?:перезагрузи|перезапусти) {COMPUTER})(?: ((?:через|в) .+))?")
KEEP_ON = re.compile(rf"(?:отмени|отмена|останови) (?:выключени\w|перезагрузк\w)|не (?:выключай|перезагружай)(?:ся| {COMPUTER})?")
BATTERY = re.compile(rf"{quick.TELL}(?:(?:какой|сколько|что с|как там|каков)(?: у (?:меня|тебя|ноутбука))?(?: сейчас)?(?: осталось)?"
                     r"(?: уровень| процентов| процент)? )?(?:заряд\w*|батаре\w*|аккумулятор\w*)(?: батареи| ноутбука| осталось)?")
DISK = re.compile(rf"{quick.TELL}(?:сколько (?:свободно(?:го)? |осталось )*места|место|что с местом)(?: свободно| осталось| на диске| на компьютере)*")
STATUS = re.compile(rf"(?:статус|состояние|как) {COMPUTER}|(?:статус|состояние) (?:компьютера|ноутбука)")
WINDOWS = re.compile(r"(?:покажи )?открытые (?:окна|приложения|программы)|список окон|"
                     r"(?:что|какие)(?: у меня)?(?: сейчас)?(?: (?:окна|приложения|программы))?(?: у меня)?(?: сейчас)? открыт\w*(?: приложения| окна| программы)?")
TIMERS = re.compile(r"(?:(?:покажи|какие|мои|активные|список|есть ли|что за|сколько)(?: у меня)?(?: сейчас)?(?: стоят| есть)? )*"
                    r"(?:таймер(?:ы|ов)|напоминани[яй]|будильник(?:и|ов))(?: у меня)?(?: стоят| есть)?|"
                    r"сколько осталось(?: на таймере| до таймера| времени на таймере)")
CANCEL_TIMER = re.compile(r"(?:отмени|удали|сбрось|останови|выключи|убери|отключи) (.*?)(?:таймер|напоминан|будильник)\w*(.*)")
ABILITIES = re.compile(r"что (?:ты )?(?:умеешь|можешь)(?: делать)?|(?:покажи |список )?команды|помощь")
CAN_DO = ("Открываю программы, сайты и видео, управляю громкостью, музыкой, окнами, яркостью и телевизором. Ставлю таймеры и "
          "напоминания, веду список дел и расходов, рассказываю новости, погоду и курс валют, диктую текст, делаю снимки экрана. "
          "Скажите «присылай новости каждый день в 9», «сообщи, когда доллар станет ниже 12000» или «напоминай каждый день в 10 пить воду». "
          "Могу прочитать экран и управлять программами в режиме пилота. Скажите «создай сценарий» или «открой подключения».")


# ---------- состояние ноутбука ----------

def disk_text() -> str:
    if sys.platform == "darwin":
        return f"На диске свободно {shutil.disk_usage(config.BASE_DIR).free // 2**30} ГБ."
    return f"На диске {config.BASE_DIR.drive} свободно {shutil.disk_usage(config.BASE_DIR.anchor).free // 2**30} ГБ."


def pc_status() -> str:
    if sys.platform == "darwin":
        return " ".join((power.battery_text(), disk_text()))
    class Memory(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32), ("values", ctypes.c_uint64 * 7)]

    kernel32, memory = ctypes.WinDLL("kernel32"), Memory()
    memory.length = ctypes.sizeof(memory)
    kernel32.GetTickCount64.restype = ctypes.c_uint64
    result = [f"Компьютер работает {common.span(kernel32.GetTickCount64() // 60000 * 60)}."]
    if kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
        result.append(f"Занято {memory.load}% памяти.")
    return " ".join((*result, power.battery_text(), disk_text()))


# ---------- задачи и планы ----------

def _tasks() -> list:
    return common.load_json(TASKS, [])


def _save(tasks):
    common.save_json(TASKS, tasks, indent=2)


def tasks_text() -> str:
    return "\n".join(f"{n}. {t}" for n, t in enumerate(_tasks(), 1)) or "Список задач пуст."


def day_items(day) -> tuple[list[str], str]:
    entries = []
    for item in timers.load():
        at = datetime.fromtimestamp(item["due"])
        if at.date() == day:
            entries.append((at, f"{at:%H:%M} — {'таймер' if item['text'] == timers.PLAIN else item['text']}"))
    import connectors

    events, notice = connectors.day_events(day)
    whole = [connectors.say_event(e) for e in events if e["whole"]]
    entries += [(e["at"], connectors.say_event(e)) for e in events if not e["whole"]]
    return whole + [text for _, text in sorted(entries)], notice


def agenda(tomorrow=False) -> str:
    day = datetime.now().date() + timedelta(days=int(tomorrow))
    lines, notice = day_items(day)
    if not tomorrow:
        lines += [f"Задача — {task}" for task in _tasks()[:5]]
    title = f"{'Завтра' if tomorrow else 'Сегодня'} {common.day_name(day)}."
    return "\n".join(filter(None, (title, *(lines or ["В списке пока пусто."]), notice)))


class Daily:
    """Вызывается под блокировкой Brain. Подтверждение одноразовое и привязано к диалогу."""

    def __init__(self):
        self.pending = {}

    def cancel(self, channel):
        self.pending.pop(channel, None)

    def _confirm(self, channel, preview, phrase, action):
        self.pending[channel] = time.monotonic() + 60, phrase, action
        return f"{preview}\nДля подтверждения скажите «{phrase}» в течение минуты. Подтвердить?"

    def handle(self, channel, text):
        try:
            return self._handle(channel, text)
        except PermissionError as exc:
            return str(exc) if not exc.errno else "Нет доступа к данным на ПК."
        except Exception as exc:
            log.warning("Ошибка локального действия (%s: %s)", type(exc).__name__, exc)
            return "Не удалось завершить действие. Проверьте подключение и результат на ПК."

    def _handle(self, channel, text):
        raw = re.sub(r"^(?:джарвис|жарвис|jarvis)[,!\s]+", "", text.strip(), flags=re.I)
        said = " ".join(raw.lower().replace("ё", "е").strip(" ,.!?").split())
        pending = self.pending.pop(channel, None)
        if pending:
            deadline, phrase, action = pending
            if said == phrase and time.monotonic() < deadline:
                return action()
            if said in ("нет", "отмена", "отбой", "стоп"):
                return "Отменено."
            if said in ("да", "подтверждаю", "ок", "давай"):
                return "Команда отменена. Для подтверждения нужна полная фраза."
        if re.fullmatch("подтверждаю (?:отправку|сон|выключение|перезагрузку)", said):
            return "Нет ожидающего подтверждения. Повторите исходную команду."
        if said in ("отмена", "отбой", "стоп", "хватит", "ничего", "не надо"):
            return "Отменил, ноутбук остаётся включённым." if power.forget() else FINE

        cmd = quick.clean(raw)  # та же фраза без «пожалуйста» и с глаголами в одной форме
        personal = channel in ("app", "voice")
        if answer := self._power(channel, cmd, personal, confirmed=said.endswith("подтверждаю")):
            return answer
        if BATTERY.fullmatch(cmd):
            return power.battery_text()
        if DISK.fullmatch(cmd):
            return disk_text()
        if STATUS.fullmatch(cmd):
            return pc_status()
        if ABILITIES.fullmatch(cmd):
            return CAN_DO
        return self._personal(channel, raw, cmd) if personal or re.fullmatch(r"telegram:\d+", channel) else None

    def _power(self, channel, cmd, personal, confirmed):
        """Сон, выключение и перезагрузка — только владельцу и только с подтверждением."""
        if KEEP_ON.fullmatch(cmd):
            return power.cancel() if personal else None
        off = TURN_OFF.fullmatch(cmd)
        if not off and not SLEEP.fullmatch(cmd):
            return None
        if not personal:
            return "Попросите об этом с компьютера или в личном чате."
        if not off:
            action, phrase = partial(tools._system_action, "sleep"), "подтверждаю сон"
            preview = "После перехода в сон связь с Jarvis прервётся."
        else:
            now, moment = datetime.now(), off[1] or off[3]
            at = when.moment(moment, now) if moment else now + timedelta(seconds=20)
            if at is None:
                return "Не понял, когда выключить. Скажите, например, «выключи компьютер через час»."
            action = partial(power.shut_down, not off[2], (at - now).total_seconds())
            phrase = "подтверждаю выключение" if off[2] else "подтверждаю перезагрузку"
            preview = f"Ноутбук {'выключится' if off[2] else 'перезагрузится'}{' ' + timers.moment(at.timestamp()) if moment else ''}."
        return action() if confirmed else self._confirm(channel, preview, phrase, action)

    def _personal(self, channel, raw, cmd):
        if WINDOWS.fullmatch(cmd):
            return tools._list_windows()

        # таймеры и напоминания
        now = datetime.now()
        if TIMERS.fullmatch(cmd):
            return timers.listing()
        if m := CANCEL_TIMER.fullmatch(cmd):
            return timers.cancel(f"{m[1]} {m[2]}")
        found = when.reminder(raw, now)
        if found:
            at, what = found
            timers.add(at.timestamp(), what)
            left = (at - now).total_seconds()
            return f"Напомню {'через ' + common.span(left) if left < 3600 else timers.moment(at.timestamp())}: {what}."
        if at := when.alarm(raw, now):
            timers.add(at.timestamp(), timers.ALARM)
            return f"Разбужу {timers.moment(at.timestamp())}. Ноутбук должен остаться включённым."

        # планы и задачи
        if re.fullmatch(r"(?:(?:покажи|скажи|какие|мои) )?(?:планы|расписание|встречи|что у меня|что в календаре)"
                        r"(?: у меня)?(?: на)? (?:сегодня|завтра)", cmd):
            return agenda(cmd.endswith("завтра"))
        if re.fullmatch(r"(?:(?:покажи|какие у меня|мои) )?(?:мои )?(?:список )?(?:задачи|задач|дела|дел)", cmd):
            return tasks_text()
        if m := re.fullmatch(r"(?:добавь|создай|запиши) (?:задачу|в список дел)[,:]?\s+(.{1,350})", raw, re.I):
            task = m[1].strip(" .")
            tasks = _tasks()
            if not task:
                return "Укажите задачу."
            if task.casefold() in {item.casefold() for item in tasks}:
                return "Такая задача уже есть."
            _save([*tasks, task])
            return f"Добавил задачу {len(tasks)+1}. {task}."
        if m := re.fullmatch(r"(?:заверши|закрой|выполнил|удали) задачу (?:номер )?(\d+)", when.digits(cmd)):
            number, tasks = int(m[1]), _tasks()
            if not 1 <= number <= len(tasks):
                return "Нет задачи с таким номером."
            task = tasks.pop(number-1)
            _save(tasks)
            return f"Готово. {task}."

        return None
