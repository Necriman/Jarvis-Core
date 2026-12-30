"""Свои команды: одна фраза запускает несколько действий, по желанию — по расписанию.

Шаги — обычные команды Джарвиса, те же слова, что можно сказать вслух. Поэтому сценарий можно прочитать глазами
и переслать другу обычным сообщением: скрытого кода в нём нет."""
import logging
import re
import threading
import time
from datetime import datetime

import common
import config
import halt
import local_actions
import quick

log = logging.getLogger("jarvis.scenes")
FILE = config.BASE_DIR / "scenes.json"
MAX_STEPS, MAX_SCENES = 12, 60
DAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
RESERVED = {"стоп", "отмена", "да", "нет", "отбой", "хватит", "пауза", "джарвис", "тише", "громче", "повтори", "привет", "спасибо"}
CREATE = re.compile(r"(?:создай|создать|сделай|добавь|запомни|новый) (?:новый )?сценарий(?:\s+(.+))?", re.I | re.S)
START = re.compile(r"(?:запусти|включи|выполни|начни) сценарий (.+)", re.I)
DELETE = re.compile(r"(?:удали|забудь|убери) сценарий (.+)", re.I)
LIST = re.compile(r"(?:(?:покажи|какие|назови|мои|список)(?: у меня)?(?: есть)? )*сценари(?:и|ев)", re.I)
WAIT = re.compile(r"(?:подожди|жди|пауза на) (\d{1,2}) ?(?:с|сек\w*)?", re.I)
SAY = re.compile(r"(?:скажи|произнеси|объяви)[\s:]+(.+)", re.I | re.S)
BAD = re.compile(r"^(?:Не |Нет |Эту команду|Компьютер з|Локальная модель|Такой команды|Этого я|Пилот |Какой именно|Свой ИИ)", re.I)
# Включать пилота и создавать сценарии сценарием нельзя: такой запуск никто не контролирует
FORBIDDEN = re.compile(r"\b(?:пилот\w*|сценари\w+|диктовк\w*|power ?shell|терминал\w*|подтверждаю)\b", re.I)
_lock = threading.RLock()


class Bad(ValueError):
    """Почему сценарий не сохранить."""


def load() -> list:
    return common.load_json(FILE, [])


def _key(name: str) -> str:
    return quick.clean(name).strip(" «»\"'")


def check(scene: dict) -> dict:
    """Проверенная копия. Правила одни для голоса, страницы и присланного текста."""
    name = " ".join(str(scene.get("name", "")).split()).strip(" «»\"'.,!?:")
    steps = [" ".join(str(s).split()).strip(" .;") for s in scene.get("steps", []) if str(s).strip(" .;\n")]
    if not 2 <= len(name) <= 60 or not re.search(r"\w{2}", name):
        raise Bad("Назовите сценарий: от 2 до 60 букв.")
    if _key(name) in RESERVED:
        raise Bad(f"«{name}» — уже занятое слово. Выберите другое название.")
    if not 1 <= len(steps) <= MAX_STEPS:
        raise Bad(f"В сценарии должно быть от 1 до {MAX_STEPS} действий.")
    for step in steps:
        if len(step) > 300:
            raise Bad("Слишком длинное действие.")
        if not SAY.fullmatch(step) and (FORBIDDEN.search(step) or local_actions.FORBIDDEN.search(step)):
            raise Bad(f"Действие «{step[:60]}» в сценарий нельзя: удаление, покупки, отправка и выключение требуют вас лично.")
    at, days = str(scene.get("at", "") or ""), scene.get("days") or []
    if at and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", at):
        raise Bad("Время пишется так: 09:00.")
    if not isinstance(days, list) or any(type(d) is not int or not 0 <= d <= 6 for d in days):
        raise Bad("Неверные дни недели.")
    return {"name": name, "steps": steps, "at": at, "days": sorted(set(days)) if at else []}


def save(scene: dict, replace: str = "") -> dict:
    scene = check(scene)
    with _lock:
        items = [s for s in load() if _key(s["name"]) not in (_key(scene["name"]), _key(replace) if replace else None)]
        if len(items) >= MAX_SCENES:
            raise Bad("Сценариев уже слишком много. Удалите ненужные.")
        common.save_json(FILE, [*items, scene], indent=1)
    return scene


def delete(name: str) -> bool:
    with _lock:
        items = load()
        left = [s for s in items if _key(s["name"]) != _key(name)]
        common.save_json(FILE, left, indent=1)
        return len(left) < len(items)


def find(name: str) -> dict | None:
    return next((s for s in load() if _key(s["name"]) == _key(name)), None)


# ---------- поделиться ----------

def to_text(scene: dict) -> str:
    when = f"Когда: {scene['at']}" + (f" ({', '.join(DAYS[d] for d in scene['days'])})" if scene["days"] else "") + "\n" if scene.get("at") else ""
    return f"Сценарий Jarvis «{scene['name']}»\n{when}" + "\n".join(f"{n}. {s}" for n, s in enumerate(scene["steps"], 1))


def from_text(text: str) -> dict:
    """Прочитать присланный сценарий. Не сохраняет: сначала хозяин посмотрит на шаги."""
    head = re.search(r"Сценарий Jarvis\s*[«\"](.+?)[»\"]", text[:4000], re.I)
    if not head:
        raise Bad("Это не похоже на сценарий Jarvis. Вставьте сообщение целиком.")
    rest = text[:8000][head.end():]
    when = re.search(r"^Когда:\s*(\d\d:\d\d)(?:\s*\(([^)]*)\))?", rest, re.M)
    days = [DAYS.index(d.strip()) for d in (when[2] or "").split(",") if d.strip() in DAYS] if when else []
    return check({"name": head[1], "steps": re.findall(r"^\s*\d{1,2}[.)]\s*(.+)$", rest, re.M), "at": when[1] if when else "", "days": days})


# ---------- выполнение ----------

def run(scene: dict, do) -> str:
    """do(шаг) → ответ. Ошибка одного шага не мешает остальным, но мы о ней скажем."""
    said, failed = [], []
    for step in scene["steps"]:
        halt.check()  # «Джарвис, стоп» посреди сценария
        if m := WAIT.fullmatch(step):
            halt.sleep(min(60, int(m[1])))
        elif m := SAY.fullmatch(step):
            said.append(m[1].strip())
        else:
            try:
                reply = do(step) or ""
            except Exception as exc:  # noqa: BLE001
                log.warning("Шаг сценария не выполнен (%s)", type(exc).__name__)
                reply = "Не вышло"
            # Черновик в Claude остаётся ждать хозяина, это и есть результат шага
            if BAD.match(reply) or reply.rstrip().endswith("?") and not reply.startswith("Написал"):
                failed.append(step)
            elif re.search(r"\d", reply) and not quick.COMMAND.match(quick.clean(step)):
                said.append(reply)  # время, планы, заряд: ради ответа и спрашивали
    if failed:
        done = len(scene["steps"]) - len(failed)
        said.append(f"Сделал {done} из {len(scene['steps'])}. Не вышло: {'; '.join(f'«{s}»' for s in failed)}.")
    return " ".join(said) or f"{scene['name']}: готово."


class Scenes:
    """Разговор о сценариях: создать, запустить, удалить."""

    def __init__(self):
        self.waiting = {}  # канал -> (до какого времени, название)

    def cancel(self, channel):
        self.waiting.pop(channel, None)

    def handle(self, channel: str, text: str, do) -> str | None:
        said = text.strip(" .!?\n")
        until, name = self.waiting.pop(channel, (0, None))
        if until > time.monotonic():
            if _key(said) in RESERVED:
                return "Хорошо, не создаю."
            if name is None:
                return self._ask_steps(channel, said)
            return self._create(name, text)
        if m := CREATE.fullmatch(said):
            if not m[1]:
                self.waiting[channel] = time.monotonic() + 90, None
                return "Как назвать сценарий?"
            name, colon, steps = m[1].partition(":")
            return self._create(name, steps) if colon and steps.strip() else self._ask_steps(channel, name)
        if m := DELETE.fullmatch(said):
            return f"Удалил сценарий «{m[1]}»." if delete(m[1]) else "Не нашёл такого сценария."
        if LIST.fullmatch(said):
            names = [s["name"] for s in load()]
            return "Сценарии: " + ", ".join(names) + "." if names else "Сценариев пока нет. Скажите «создай сценарий» и название."
        if scene := find(m[1] if (m := START.fullmatch(said)) else said):
            return run(scene, do)
        return "Не нашёл такого сценария." if m else None

    def _ask_steps(self, channel, name):
        try:
            check({"name": name, "steps": ["тише"]})
        except Bad as exc:
            return str(exc)
        self.waiting[channel] = time.monotonic() + 90, name
        return f"Перечислите действия по порядку. Что делать по команде «{name.strip()}»?"

    def _create(self, name, steps):
        try:
            scene = save({"name": name, "steps": split(steps)})
        except Bad as exc:
            return str(exc)
        return f"Запомнил. Скажите «{scene['name']}», и я сделаю: {', '.join(scene['steps'])}."


def split(text: str) -> list[str]:
    """«открой хром, сделай громкость 30 и включи музыку» → три действия."""
    steps = []
    for line in re.split(r"[\n;]+", text):
        steps += [re.sub(r"^\s*(?:\d{1,2}[.)]\s*|(?:сначала|потом|затем|и|а)\s+)+", "", p, flags=re.I) for p in quick.CHAIN.split(line)]
    return [s.strip(" ,.") for s in steps if s and s.strip(" ,.")]


# ---------- расписание ----------

def due(now: datetime, done: dict) -> list:
    """Кому пора. Опоздали больше чем на пять минут (компьютер спал) — сегодня уже не запускаем."""
    found = []
    for scene in load():
        if not scene.get("at") or scene["days"] and now.weekday() not in scene["days"]:
            continue
        hour, minute = map(int, scene["at"].split(":"))
        late = (now - now.replace(hour=hour, minute=minute, second=0, microsecond=0)).total_seconds()
        stamp = f"{now:%Y-%m-%d} {scene['at']}"
        if 0 <= late < 300 and done.get(scene["name"]) != stamp:
            done[scene["name"]] = stamp
            found.append(scene)
    return found


def start(execute) -> None:
    """execute(сценарий) — выполнить и сообщить хозяину."""
    done = {}

    def loop():
        while True:
            try:
                for scene in due(datetime.now(), done):
                    log.info("Сценарий по расписанию")
                    execute(scene)
            except Exception:  # noqa: BLE001
                log.exception("Сбой расписания сценариев")
            time.sleep(15)

    threading.Thread(target=loop, name="scenes", daemon=True).start()
