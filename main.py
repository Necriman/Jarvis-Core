"""Точка входа: запускает голосового Джарвиса."""
import ctypes
import importlib
import logging
import os
import subprocess
import queue
import re
import sys
import threading
import time

import config
import daily
import desktop_link
import halt
import island
import dictation
import events
import hotkeys
import languages
import local_actions
import mic
import quick
import speaker
import talk
import wake
from wake import has_wake_word, is_wake_token

from logging.handlers import RotatingFileHandler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s: %(message)s",
    # лог не растёт бесконечно: 2 МБ, плюс две прошлые копии
    handlers=[RotatingFileHandler(config.LOG_FILE, maxBytes=2_000_000, backupCount=2, encoding="utf-8")]
    + ([logging.StreamHandler(sys.stdout)] if sys.stdout else []),
)
log = logging.getLogger("jarvis")
for _name in ("httpx", "httpx2", "httpcore", "faster_whisper", "primp", "ddgs"):
    logging.getLogger(_name).setLevel(logging.WARNING)

class _WakeStripper:
    """Отрезает всё до имени включительно: «…хвост чужой речи, Джердис, открой ютуб» -> «открой ютуб».
    Имя ищется нечётко: распознавание слышит «Джердис», «Джорвис», «Джервис», «Чарвис», «Jarvis»."""

    @staticmethod
    def sub(_repl: str, text: str) -> str:
        for m in re.finditer(r"\w+", text):
            if is_wake_token(m.group(0)):
                return text[m.end():].lstrip(" ,.!?…—-:;")
        return text


WAKE_PREFIX = _WakeStripper()
STOP_WORDS = ("стоп", "отбой", "отмена", "спасибо, всё", "ничего", "хватит", "закончи диалог",
              "выключи режим диалога")
TALK_NEXT_SEC = 6  # сколько ждать следующую фразу в уже идущем разговоре
DIALOG_START = re.compile(r"(?:(?:включи|запусти|начни) )?(?:режим диалога|диалог)|давай поговорим")


_MUTEX = None


def single_instance() -> bool:
    global _MUTEX
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _MUTEX = kernel32.CreateMutexW(None, False, "Local\\JarvisLocalAssistantMutex")
    return ctypes.get_last_error() != 183  # 183 = ERROR_ALREADY_EXISTS, Джарвис уже запущен


def _strip_leading_wake(text: str) -> str:
    while (word := re.match(r"\W*(\w+)", text)) and is_wake_token(word.group(1)):
        text = text[word.end():].lstrip(" ,.!?…—-:;")
    return text.strip()


# Для этого нужен уверенно узнанный голос: выключить, удалить, отправить, подтвердить, передать управление пилоту.
NEEDS_SURE_VOICE = re.compile(
    r"\b(?:выключ\w*|отключ\w*|выруб\w*)\s+(?:\w+\s+)?(?:компьютер|комп|ноут|пк|систем)|перезагр|перезапус|удал|сотри|"
    r"стер|очист|отправ|подтвержд|подтвержу|напиши|набери|напечатай|вставь|введи|передай|парол|оплат|купи|формат|пилот|спящ|усып|установ", re.I)


def _listen_for_command(stt, listener, tray) -> str | None:
    """Ждать «Джарвис …» и вернуть команду (или None — ложное срабатывание / тишина)."""
    audio = listener.wait_for_wake()  # при слове «Джарвис» значок станет зелёным (listener.on_wake)
    if listener.last_interrupted or not audio:
        return None
    verified = speaker.accepts(audio)
    if listener.last_forced and not verified:
        listener.result = "speaker_rejected"
        tray.notice("Не узнал голос")
        return None
    t0 = time.monotonic()
    # Короткого имени может не хватить для идентификации. До проверки команды
    # разрешён лишь переход в режим прослушивания, без хранения чужого аудио.
    text = stt.transcribe_command(audio, save_debug=verified)
    text = re.sub(r"\b(?:джар|жар|джер)[ -]+вис\b", "джарвис", text, flags=re.I)
    if listener.last_forced:  # нажали кнопку микрофона в приложении — имя говорить не нужно
        command = _strip_leading_wake(text)
    else:
        if not has_wake_word(text):
            again = stt.transcribe_with_name(audio)
            if wake.only_name(again, text) or verified and wake.named_command(again) and wake.consistent(text, again):
                text = again
        if not has_wake_word(text):
            listener.result = "unconfirmed_name"
            log.info("Не откликнулся: имя «Джарвис» не расслышано (распознал %d слов)", len(text.split()))
            return None
        command = wake.find_command(text)
        if command is None:
            listener.result = "unconfirmed_name"
            log.info("Не откликнулся: имя прозвучало посреди чужой фразы (распознал %d слов)", len(text.split()))
            return None
        command = _strip_leading_wake(command)
        named = wake.clearly_first(text)
        if len(command.strip(" .,!?…")) < 2:
            listener.result = "awaiting_command"
            tray.set_state("listening")
            name_audio = audio
            audio = listener.record_after_wake(acknowledge=verified)
            if not audio:
                listener.result = "no_command"
                return None
            # После «Джарвис,» люди делают паузу 0,4–0,9 с, и фраза рвётся на два коротких куска. По одному куску
            # голос узнаётся плохо (сходство 0,35–0,5), по всей фразе целиком — 0,5–0,66. Проверяем целиком.
            audio, command_audio = name_audio + audio, audio
            verified = speaker.accepts(audio)
            if not verified and not (named and speaker.plausible(audio)):
                listener.result = "speaker_rejected"
                log.info("Не откликнулся: голос не совпал с профилем хозяина (команда после имени)")
                tray.notice("Не узнал голос")
                return None
            tray.set_state("thinking")
            t0 = time.monotonic()
            command = _strip_leading_wake(stt.transcribe_command(command_audio, save_debug=verified))
        if not verified and named and speaker.plausible(audio):
            # Чужая речь иногда распознаётся парой нерусских слов. Целую фразу после ясного «Джарвис» принимаем,
            # кроме опасных слов: русский список NEEDS_SURE_VOICE английского и узбекского не знает.
            foreign = (not re.search(r"[а-яё]", command, re.I) and not languages.is_command(command)
                       and (len(command.split()) < 3 or bool(local_actions.FORBIDDEN.search(command))))
            if (foreign or NEEDS_SURE_VOICE.search(command) or desktop_link.parse(command)) and not daily.KEEP_ON.fullmatch(quick.clean(command)):
                listener.result = "speaker_rejected"
                log.info("Не выполнил: для такой команды нужен уверенно узнанный голос")
                tray.notice("Повторите ближе к микрофону")
                return None
            log.info("Голос похож на хозяина, имя расслышано ясно — выполняю обычную команду")
            verified = True
    if not verified:
        listener.result = "speaker_rejected"
        log.info("Не откликнулся: голос не совпал с профилем хозяина")
        tray.notice("Не узнал голос")
        return None
    tray.set_state("thinking")
    listener.result = "accepted" if len(command.strip(" .,!?…")) >= 2 else "no_command"
    log.info("Распознано за %.2f с", time.monotonic() - t0)
    return command if len(command.strip(" .,!?…")) >= 2 else None


_stopped = threading.Event()  # эту команду остановили голосом


def _stop_everything(brain, tts) -> None:
    """«Джарвис, стоп»: оборвать команду и замолчать."""
    _stopped.set()
    tts.hush()
    halt.stop()
    if brain.pilot.running.is_set():
        brain.pilot.stop()


ACK_AFTER_SEC = 0.55
ACK_COMMAND = f"Принял, {config.USER_TITLE}."
ACK_QUESTION = f"Секунду, {config.USER_TITLE}."
QUESTION_START = talk.QUESTION


def ask_with_ack(brain, tts, command: str, listener=None) -> tuple[str, bool]:
    """Озвучивать готовые предложения, пока Ollama дописывает ответ."""
    reply = "Не удалось выполнить команду."
    sentences = queue.SimpleQueue()

    def run():
        nonlocal reply
        started = time.monotonic()
        try:
            reply = brain.ask("voice", command, on_sentence=sentences.put) or "Ответ не получен."
        except Exception:  # noqa: BLE001
            log.exception("Сбой обработки голосовой команды")
        finally:
            sentences.put(None)
            log.info("Команда обработана за %.2f с", time.monotonic() - started)

    worker = threading.Thread(target=run, name="brain", daemon=True)
    start = time.monotonic()
    island.ask(command)
    shown = []
    driving = listener is not None and brain.pilot.routing("voice", command)
    finished = threading.Event()
    _stopped.clear()
    worker.start()
    if listener is not None:
        monitor = threading.Thread(target=listener.watch_stop, args=(finished, driving), name="stop-word", daemon=True)
        monitor.start()
    streamed = False
    try:
        item = sentences.get(timeout=None if driving else ACK_AFTER_SEC)
    except queue.Empty:
        is_question = command.rstrip().endswith("?") or bool(QUESTION_START.match(command))
        if not _stopped.is_set():
            tts.speak(ACK_QUESTION if is_question else ACK_COMMAND)
        item = sentences.get()
    while item is not None:
        if not streamed:
            log.info("Первая фраза готова к озвучке за %.2f с", time.monotonic()-start)
        streamed = True
        shown.append(item)
        if not _stopped.is_set() and island.worth(command, " ".join(shown)):
            island.answer(command, " ".join(shown), more=True)
        elif island.acted(" ".join(shown)):
            island.hide("ask")  # дело уже делается, вопрос на экране больше не нужен
        if not _stopped.is_set():
            tts.speak(item)
        item = sentences.get()
    worker.join()
    finished.set()
    if listener is not None:
        monitor.join()
    if reply == halt.DONE:
        streamed = False
    _panel(command, reply)
    return reply, streamed


def _panel(command: str, reply: str) -> None:
    """Ответ на панель сверху. «Открываю Ютуб» показывать незачем, а сводка уже на экране."""
    if reply != halt.DONE and island.worth(command, reply) and not island.showing("board"):
        island.answer(command, reply)
    else:
        island.hide("answer" if reply == halt.DONE else "ask")


def _may_follow(command: str, listener, casual: bool) -> bool:
    """Продолжение без имени: опасное — только уверенно узнанному голосу. Если профиля голоса нет,
    в свободной беседе принимаем лишь понятные команды и вопросы, иначе за хозяина ответил бы телевизор."""
    if not command:
        return False
    if not listener.followup_sure and (NEEDS_SURE_VOICE.search(command) or desktop_link.parse(command)):
        log.info("Не выполнил: для такой команды нужен уверенно узнанный голос")
        return False
    return not casual or config.SPEAKER_PROFILE.exists() or talk.clear(command)


def _show_listening(stt, listener, tray) -> None:
    """Зажечь «слушаю», только если в звуке и правда есть имя: быстрый детектор путает его с похожими словами."""
    if listener.last_forced:
        tray.set_state("listening")
        return

    def check(audio):
        if stt.hears_name(audio) and listener.hearing and tray.current == "idle":
            tray.set_state("listening")
    threading.Thread(target=check, args=(listener.wake_head,), name="wake-check", daemon=True).start()


def _hotkey(brain, tts, phrase: str) -> None:
    """Команда по своему сочетанию клавиш: то же, что написать её в окне, но ответ звучит вслух."""
    events.add("user", phrase, "app")
    island.ask(phrase)
    reply = brain.ask("app", phrase)
    events.add("jarvis", reply, "app")
    _panel(phrase, reply)
    tts.speak(getattr(reply, "spoken", reply))


def voice_loop(brain, stt, tts, listener) -> None:
    import tray

    listener.flush()
    pending = None  # команда, сказанная посреди диктовки
    while True:
        tray.set_state("idle")
        if pending is None and dictation.REQUEST.is_set():  # попросили писать под диктовку
            dictation.REQUEST.clear()
            pending = dictation.run(listener, stt, tts, tray, config.USER_TITLE)
            continue
        if pending is not None:
            command, pending = pending, None
        else:
            command = _listen_for_command(stt, listener, tray)
            if not command:
                continue

        # Режим включается явно на одну беседу. Каждую реплику проверяет голосовой фильтр.
        dialog_until = 0
        talking = offered = own_question = False
        while command:
            clean = command.lower().strip(" .,!?")
            if clean in STOP_WORDS or clean in halt.WORDS:
                halt.stop()  # до cancel: тот ждёт, пока освободится прерванная команда
                brain.cancel("voice")
                tray.set_state("speaking")
                tts.speak(f"Хорошо, {config.USER_TITLE}.")
                break
            if own_question and talk.enough(command):  # ответ на «что-нибудь ещё?»
                events.add("user", command, "voice")
                reply = talk.goodbye(command)
                events.add("jarvis", reply, "voice")
                tray.set_state("speaking")
                tts.speak(reply)
                break
            tray.set_state("thinking")
            started = time.monotonic()
            events.add("user", command, "voice")
            if DIALOG_START.fullmatch(clean):
                streamed = False
                if config.SPEAKER_PROFILE.exists():
                    dialog_until = time.monotonic() + 90
                    reply = f"Слушаю, {config.USER_TITLE}. Можно без имени."
                else:
                    reply = "Сначала настройте фильтр в разделе «Мой голос»."
            else:
                reply, streamed = ask_with_ack(brain, tts, command, listener)
            if reply == halt.DONE:
                events.add("jarvis", reply, "voice")
                tray.set_state("speaking")
                tts.speak(reply)
                break
            more, question = talk.after_reply(reply, command, talking, offered, time.monotonic() - started)
            if dictation.REQUEST.is_set() or mic.is_off() or brain.pilot.active():
                question = ""
            own_question = bool(question) or talk.greeting(command)
            if question:
                offered = True
            events.add("jarvis", f"{reply} {question}".strip(), "voice")
            if not streamed:
                tray.set_state("speaking")
                tts.speak(f"{getattr(reply, 'spoken', reply)} {question}".strip())  # на панели больше, чем вслух
            elif question:
                tts.speak(question)
            listener.flush()
            if listener.barge_pending():
                break  # перебили — новая команда уже записывается, её примет wait_for_wake
            dialogue = (time.monotonic() < dialog_until or brain.pilot.active()) and config.SPEAKER_PROFILE.exists()
            if dictation.REQUEST.is_set() or mic.is_off() or (not dialogue and not more):
                break
            tray.set_state("listening")
            audio = listener.record_followup(wait_sec=8 if dialogue or question or not talking else TALK_NEXT_SEC, silence_sec=0.55 if dialogue else 1.0, max_sec=30 if dialogue else 120)
            tray.set_state("thinking")
            command = _strip_leading_wake(stt.transcribe_command(audio)) if audio else ""
            if not dialogue and not _may_follow(command, listener, own_question or talking):
                command = ""
            talking = talking or own_question
            log.info("Ответ пользователя: %r", command)
        # Следующее обращение по имени уже не является ответом на вопрос о черновике.
        brain.links.cancel("voice")
        listener.flush()


def _start_integrations(brain, tts) -> None:
    """Всё, что работает само по себе. Не запустилось одно — остальное не страдает."""
    say, write = tts.speak, None
    for name, *args in (("timers", say, write), ("power", say, write)):
        try:
            importlib.import_module(name).start(*args)
        except Exception as e:  # noqa: BLE001
            log.error("Модуль %s не запустился: %s", name, e)


def _until_ready(what: str, create, tray, pause: float = 30):
    """Пробовать, пока не получится: при входе в Windows ещё может не быть сети или устройства."""
    said = None
    while True:
        try:
            return create()
        except Exception as e:  # noqa: BLE001
            if str(e) != said:
                said = str(e)
                log.error("%s: не запустилось (%s: %s), пробую каждые %.0f с", what, type(e).__name__, e, pause)
            tray.set_state("error")
            time.sleep(pause)


def _early(what: str, create, tray):
    """Загружать в фоне, пока поднимается остальное. Вернуть функцию, которая дождётся готового."""
    box = queue.SimpleQueue()
    threading.Thread(target=lambda: box.put(_until_ready(what, create, tray)), name="early", daemon=True).start()
    return box.get


PID_FILE = config.BASE_DIR / "jarvis.pid"


def main() -> None:
    if not single_instance():
        log.info("Джарвис уже запущен")
        return
    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # чтобы клики попадали точно на экранах с масштабом
    except Exception:  # noqa: BLE001
        pass
    import common
    import tools
    import tray
    import offline
    from api import Api
    from brain import Brain
    from speech import SpeechToText, TextToSpeech, _load_settings as speech_settings

    common.fix_keyboard()
    mic.restore(speech_settings().get("mic_off"))
    tray.start()
    tray.set_state("thinking")
    from listener import Listener

    whisper = _early("Распознавание речи", SpeechToText, tray)
    ears = _early("Слово «Джарвис»", Listener, tray)
    brain = Brain()
    tts = TextToSpeech(background=True)
    tools.NOTIFY_VOICE = tts.speak

    api = None
    try:
        api = Api(brain, tts)
        api.start()
    except Exception:  # noqa: BLE001
        log.exception("API для приложения не запустился")

    threading.Thread(target=_start_integrations, args=(brain, tts), name="integrations", daemon=True).start()

    stt = whisper()
    if api is not None:
        import io
        api.bot.transcribe = lambda data: stt.transcribe_file(io.BytesIO(data))
    listener = ears()
    listener.on_wake = lambda: _show_listening(stt, listener, tray)
    mic.attach(listener)
    mic.on_change = tray.refresh
    listener.on_name_only = lambda: tts.speak("Слушаю.")
    listener.on_outage = lambda lost: tray.set_state("error" if lost else "idle")
    listener.is_muted = tts.is_busy
    listener.interrupt = dictation.REQUEST.is_set
    # Перебивание: «Джарвис» поверх ответа останавливает речь. Если Джарвис сам произносит своё имя,
    # это эхо из колонок, а не хозяин.
    listener.on_barge = tts.stop_for_barge
    listener.on_barge_resume = tts.resume
    listener.on_stop = lambda: _stop_everything(brain, tts)
    listener.barge_allowed = lambda: not has_wake_word(tts.current_text)
    if config.BARGE_IN:
        listener.start_barge_watch()
    tray.attach_orb(listener, tts)
    island.start(tts)
    if api is not None:
        api.listener = listener
    offline.warmup()
    hotkeys.start(lambda held, released: dictation.hold(held, released, listener, stt, tts), lambda phrase: _hotkey(brain, tts, phrase))

    while True:
        try:
            voice_loop(brain, stt, tts, listener)
        except Exception:  # noqa: BLE001
            log.exception("Сбой голосового цикла, перезапускаю")
            time.sleep(2)


if __name__ == "__main__":
    main()
