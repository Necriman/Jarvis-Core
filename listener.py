"""Микрофон: ждёт слово «Джарвис» (без интернета, через Vosk) и записывает команду."""
import collections
from functools import lru_cache
import contextlib
import json
import logging
import queue
import threading
import time

import numpy as np
import sounddevice as sd

import common
import config
import halt
import speaker

log = logging.getLogger("jarvis.listener")

RATE = 16000
CHUNK = 1600  # 0,1 секунды
CHUNK_SEC = CHUNK / RATE
COMMAND_SILENCE_SEC = 0.4
NAME_PAUSE_SEC = 0.9  # после «Джарвис,» люди делают паузу 0,4–0,9 с — это ещё не конец фразы
NAME_TAIL_FRAMES = 3  # столько громких кусков после имени — ещё его хвост, а не команда
WAIT_COMMAND_SEC = 6.0  # сказали только «Джарвис» — столько ждём команду (без лишних «Да, сэр?»)
MAX_COMMAND_SEC = 15.0
NO_MICROPHONE = (sd.PortAudioError, ValueError, queue.Empty)  # нет устройства, нет такого имени, устройство молчит

DISTRACTORS = [
    "да", "нет", "вот", "это", "что", "как", "так", "ну", "там", "тут", "все", "всё", "он", "она", "они", "мы", "вы",
    "ты", "я", "не", "и", "а", "но", "в", "на", "с", "по", "за", "из", "к", "у", "о", "же", "бы", "ли", "уже", "ещё",
    "еще", "просто", "очень", "можно", "надо", "есть", "был", "была", "было", "будет", "сейчас", "потом", "тогда",
    "когда", "где", "почему", "зачем", "кто", "чей", "сервис", "дарвин", "жалко", "шарик", "чарли", "давай", "слушай",
    "смотри", "знаешь", "привет", "пока", "спасибо", "хорошо", "ладно", "короче", "типа", "вообще", "значит", "человек",
    "время", "работа", "день", "дела", "раз", "два", "три", "один", "одна", "ребята", "друг", "жизнь", "сказал",
    "говорит", "делать", "сделать", "видео", "канал", "подписывайтесь", "музыка", "игра", "деньги",
]


# Обычные команды рядом со «стоп»: без них «Джарвис, поставь музыку» слышится как «Джарвис, стоп».
NOT_STOP = ["останови", "поставь", "стоит", "открой", "закрой", "включи", "выключи", "скажи", "напиши",
            "найди", "запусти", "покажи", "расскажи", "громче", "тише", "пауза", "следующий", "сколько", "какая", "какой",
            "установи", "сверни", "добавь", "напомни", "переведи", "отмени", "музыку", "погода"]


@lru_cache(maxsize=4)
def _speech_window(size):
    """Частоты и окно зависят только от размера блока, звука здесь нет."""
    window = np.hanning(size)
    freqs = np.fft.rfftfreq(size, 1 / RATE)
    band = slice(freqs.searchsorted(300), freqs.searchsorted(3400, side="right"))
    return window, band, size * np.sum(window ** 2)


class Listener:
    # Значения по умолчанию для перебивания (тесты создают объект без __init__)
    _barge_head = None
    _readers = 0
    _readers_lock = threading.Lock()
    _pushback = ()
    _loud_frames = 0
    is_muted = on_outage = None
    off = staticmethod(lambda: False)  # выключен ли микрофон (mic.py)
    followup_sure = False  # продолжение без имени сказал точно хозяин
    hearing = False  # имя услышано, фраза ещё записывается
    wake_head = b""  # звук, в котором послышалось имя
    on_barge_resume = _stop_rec = on_stop = None  # «Джарвис, стоп», пока выполняется команда
    _stop_fed = False
    _stop_seen = 0  # сколько кусков подряд слышен «стоп»
    _tap = None  # диктовка по удержанию клавиш: пока она идёт, сюда приходит копия звука
    _recent = ()

    def __init__(self):
        from vosk import KaldiRecognizer, Model, SetLogLevel

        SetLogLevel(-1)
        if not config.VOSK_MODEL_DIR.exists():
            raise RuntimeError(f"Нет модели Vosk в {config.VOSK_MODEL_DIR}. Запусти setup.ps1")
        self._model = Model(str(config.VOSK_MODEL_DIR))
        # «Отвлекающие» частые слова: без них любая речь вокруг притягивается к единственному слову «джарвис»
        # и детектор срабатывает на каждый разговор или видео. С ними обычная речь узнаётся как эти слова.
        names = [word.casefold() for word in config.WAKE_WORDS]
        if set(names) & {"джарвис", "жарвис", "джарвиз", "jarvis"}:
            names.extend(["джарвис", "джервис", "джар вис", "жар вис"])
        def known(phrase):
            return all(self._model.vosk_model_find_word(w) >= 0 for w in phrase.split())
        self._wake_words = list(dict.fromkeys(word for word in names if known(word)))
        if not self._wake_words:
            self._wake_words = ["джарвис", "джервис"]
        others = [w for w in DISTRACTORS if known(w)]
        grammar = json.dumps(self._wake_words + others + ["[unk]"], ensure_ascii=False)
        self._rec = KaldiRecognizer(self._model, RATE, grammar)
        # Отдельный распознаватель для перебивания: слушает, пока Джарвис говорит сам.
        self._barge_rec = KaldiRecognizer(self._model, RATE, grammar)
        self._barge_ring = collections.deque(maxlen=int(2.0 / CHUNK_SEC))
        self._barge_head = None  # звук «Джарвис…», сказанного поверх ответа, — продолжит запись команды
        self._readers = 0  # сколько основных циклов сейчас читает микрофон (тогда наблюдатель не читает)
        self._readers_lock = threading.Lock()
        self._pushback = collections.deque()
        self.on_barge = None  # функция: остановить озвучку
        self.on_barge_resume = None  # функция: снова разрешить озвучку
        self.barge_allowed = None  # функция: False, если Джарвис сам сейчас произносит своё имя
        # «Джарвис, стоп» ловим без Whisper: команда должна оборваться сразу, а не через секунду.
        stops = [w for w in halt.WORDS if known(w)]
        self._stop_rec = KaldiRecognizer(self._model, RATE, json.dumps(
            self._wake_words + stops + [w for w in others + NOT_STOP if w not in stops and known(w)] + ["[unk]"], ensure_ascii=False))
        # Вторая попытка только на границе короткого высказывания, с более узким словарём.
        short = self._wake_words + ["сервис", "дарвин", "сейчас", "привет", "да", "нет", "[unk]"]
        self._short = KaldiRecognizer(self._model, RATE, json.dumps(short, ensure_ascii=False))
        self.level = 0.0  # громкость микрофона 0..1 — для анимации в приложении

        self.on_wake = None  # вызывается в момент, когда услышал «Джарвис» (значок в трее)
        self.on_name_only = None
        self.is_muted = None  # функция: True, пока Джарвис сам говорит — чтобы не слышать себя
        self.on_outage = None  # функция: микрофон пропал (True) или вернулся (False)
        self._force = threading.Event()  # кнопка микрофона в приложении
        self.last_forced = False
        self.interrupt = None  # функция: True — прервать ожидание (например, попросили начать диктовку из Telegram)
        self.last_interrupted = False
        self.enrollment = speaker.Enrollment()
        self._sample_request = None
        self._q: "queue.Queue[bytes]" = queue.Queue()
        self._ring = collections.deque(maxlen=int(2.0 / CHUNK_SEC))
        self._gain = 1.0
        self._ambient = collections.deque(maxlen=40)
        self._stream = None
        self._recent = collections.deque(maxlen=3)  # чтобы диктовка не потеряла первый слог
        self._last_input = self._last_wake = 0.
        self._input_rms = 0
        self._wake_count = self._restarts = 0
        self.result = "ready"
        self._noise = 0.0
        self.threshold = self._speech_threshold()
        try:
            self._open_input()
        except NO_MICROPHONE as e:  # подключат позже — _next() дождётся
            log.warning("Микрофон недоступен: %s", str(e) or "не отдаёт звук")

    def _close_input(self):
        stream, self._stream = self._stream, None  # второй раз закрывать тот же поток нельзя
        if stream is not None:
            stream.close()

    def _open_input(self):
        self._close_input()
        self.flush()
        device = config.MIC_DEVICE or None
        if device and device.isdigit():
            device = int(device)
        self._stream = sd.RawInputStream(
            samplerate=RATE, blocksize=CHUNK, dtype="int16", channels=1,
            device=device, callback=self._callback, latency="low",
        )
        self._stream.start()
        self._noise = self._calibrate()
        self.threshold = self._speech_threshold()
        self._ambient.clear()
        log.info("Микрофон готов, порог тишины %s", self.threshold)

    def _callback(self, indata, frames, time_info, status):  # noqa: ARG002
        self._last_input = time.monotonic()
        data = bytes(indata)
        self._recent.append(data)
        if (tap := self._tap) is not None:
            tap.put(data)
        self._q.put(data)

    @contextlib.contextmanager
    def tap(self):
        """Звук для диктовки, пока держат клавиши. Основной цикл в это время микрофон не слушает: продиктованное
        не должно стать командой. Если микрофон выключен, он открывается только на это время."""
        chunks: "queue.Queue[bytes]" = queue.Queue()
        own = None
        if self._stream is None or self.off():
            device = config.MIC_DEVICE or None
            own = sd.RawInputStream(samplerate=RATE, blocksize=CHUNK, dtype="int16", channels=1, latency="low",
                                    device=int(device) if device and device.isdigit() else device,
                                    callback=lambda data, *_: chunks.put(bytes(data)))
            own.start()
        else:
            for chunk in list(self._recent):
                chunks.put(chunk)
        self._tap = chunks if own is None else queue.Queue()
        try:
            yield chunks
        finally:
            self._tap = None
            if own is not None:
                own.close()

    def loudness(self, chunk: bytes) -> tuple[float, bool]:
        """Громкость куска 0..1 для анимации и слышна ли в нём речь."""
        level = self._speech_level(chunk)
        return max(0.0, min(1.0, (level - self.threshold * 0.5) / (self.threshold * 6))), level > self.threshold

    def health(self):
        now = time.monotonic()
        return {"fresh": now - self._last_input < 2, "rms": round(self._input_rms),
                "threshold": round(self.threshold), "wake_count": self._wake_count,
                "wake_age": round(now-self._last_wake, 1) if self._last_wake else None,
                "result": self.result, "restarts": self._restarts}

    def _next(self):
        if self._pushback:
            return self._pushback.popleft()
        if self.off():
            self._wait_until_on()
        tries = 0
        while True:
            try:
                chunk = self._q.get(timeout=2)
                break
            except queue.Empty:
                tries += 1
            # После сна Windows поток иногда остаётся открытым и перестаёт отдавать звук, а микрофон могли и отключить.
            if tries == 1:
                log.warning("Нет данных микрофона, переподключаю вход")
                self.result = "reconnecting"
                if self.on_outage:
                    self.on_outage(True)
            else:
                time.sleep(min(10, 2 ** (tries - 2)))
                self._refresh_devices()
            self._restarts += 1
            try:
                self._open_input()
            except NO_MICROPHONE as e:
                if tries == 1:
                    log.warning("Микрофон не открылся (%s), жду его", str(e) or "не отдаёт звук")
        if tries:
            log.info("Микрофон снова работает")
            self.result = "ready"
            if self.on_outage:
                self.on_outage(False)
        return chunk

    def _wait_until_on(self):
        """Микрофон выключен: закрыть вход (в Windows погаснет его значок) и ждать, пока включат."""
        self._close_input()
        self._ring.clear()
        self.level, self.result = 0.0, "off"
        while self.off():
            time.sleep(0.1)
        self.result = "ready"
        try:
            self._open_input()
        except NO_MICROPHONE as e:
            log.warning("Микрофон не открылся (%s), жду его", str(e) or "не отдаёт звук")

    def _refresh_devices(self):
        """PortAudio запоминает список устройств при запуске: снова подключённый микрофон он увидит только после
        перезапуска. Пока Джарвис говорит, перезапускать нельзя — оборвётся звук."""
        if common.SOUND.acquire(blocking=False):
            try:
                self._close_input()
                sd._terminate()
                sd._initialize()
            finally:
                common.SOUND.release()

    @staticmethod
    def _rms(chunk: bytes) -> float:
        a = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
        return float(np.sqrt(np.mean(a * a))) if a.size else 0.0

    @staticmethod
    def _speech_level(chunk: bytes) -> float:
        """Громкость только в полосе речи (300–3400 Гц). Гул вентилятора и басы лежат ниже 300 Гц: по общей
        громкости паузы между фразами не видны, и несколько команд записывались одним куском."""
        a = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
        if a.size < 64:
            return 0.0
        window, band, norm = _speech_window(a.size)
        spectrum = np.fft.rfft((a - a.mean()) * window)
        power = (np.abs(spectrum[band]) ** 2).sum()
        return float(np.sqrt(2 * power / norm))

    def _calibrate(self) -> float:
        levels = [self._speech_level(self._q.get(timeout=3)) for _ in range(15)]
        return float(np.percentile(levels, 25 if config.FAR_FIELD else 50))

    def _speech_threshold(self) -> float:
        if config.FAR_FIELD:
            return min(800.0, max(18.0, self._noise * 2.0 + 5))
        return min(800.0, max(60.0, self._noise * 3.0))

    def _track_noise(self, level: float) -> None:
        """Плавно подстраивать порог под фон комнаты (по тихим отрезкам, без речи)."""
        if config.FAR_FIELD:
            # Нижний квартиль устойчив к отдельным слогам и щелчкам. Обновляем
            # и при повышении шума, иначе после смены фона запись не остановится.
            self._ambient.append(level)
            if len(self._ambient) < 10:
                return
            floor = sorted(self._ambient)[len(self._ambient) // 4]
            self._noise += (floor - self._noise) * (0.16 if floor < self._noise else 0.04)
        elif level < self.threshold:
            self._noise = 0.98 * self._noise + 0.02 * level
        self.threshold = self._speech_threshold()

    def _wake_audio(self, chunk: bytes) -> bytes:
        """Усиление только для Vosk. Энергию и профиль голоса считаем по исходному PCM."""
        if not config.FAR_FIELD:
            return chunk
        samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
        peak = float(np.max(np.abs(samples), initial=1.0))
        target = max(1.0, min(16.0, 130.0 / max(self._noise, 1), 30000.0 / peak))
        self._gain = min(target, self._gain + 0.2 * (target - self._gain))
        return (samples * self._gain).astype(np.int16).tobytes() if self._gain > 1 else chunk

    def _set_level(self, rms: float) -> None:
        self._input_rms = rms
        # 0..1 относительно порога речи: тишина ~0, обычная речь 0,4–1
        self.level = max(0.0, min(1.0, (rms - self.threshold * 0.5) / (self.threshold * 6)))

    def flush(self) -> None:
        """Выбросить звук, записанный пока Джарвис говорил сам."""
        if self._barge_head is not None:
            return  # хозяин перебил: в очереди продолжение его команды, его нельзя выбрасывать
        self._pushback.clear()
        while not self._q.empty():
            try:
                self._q.get_nowait()
            except queue.Empty:
                break
        self._ring.clear()
        self._rec.Reset()

    # ---------- перебивание ----------

    def barge_pending(self) -> bool:
        return self._barge_head is not None

    def _reading(self):
        listener = self

        class _Reading:
            def __enter__(self):
                with listener._readers_lock:
                    listener._readers += 1

            def __exit__(self, *exc):
                with listener._readers_lock:
                    listener._readers -= 1

        return _Reading()

    def _said_stop(self, text: str, single=False) -> bool:
        """«Джарвис, стоп». Имя обязательно: «стоп» бывает и в кино. single — пилот водит мышью, хватит и слова."""
        words = f" {text} "
        for name in self._wake_words:
            if (at := words.rfind(f" {name} ")) >= 0:
                after = words[at + len(name) + 2:].split()
                words = " ".join(after[after[:1] in (["ну"], ["всё"], ["все"]):][:1])
                break
        else:
            if not single:
                self._stop_seen = 0
                return False
        # Первая догадка Vosk часто меняется со следующим куском: «стоп…» оказывается «поставь».
        # «Останови» — просьба, только если за ним ничего не последовало («останови музыку»).
        sure = any(w in halt.WORDS for w in words.split())
        self._stop_seen = self._stop_seen + 1 if sure or words.strip() == "останови" else 0
        return self._stop_seen >= (2 if sure else 6)

    def _stop_feed(self, chunk: bytes, single=False) -> bool:
        """Пока идёт команда, искать в звуке просьбу остановиться. Голос не сверяем: остановить может любой,
        вреда от этого нет, а «стоп» слишком коротко, чтобы уверенно узнать хозяина."""
        if self._stop_rec is None or not halt.busy() or (
                self.is_muted and self.is_muted() and self.barge_allowed is not None and not self.barge_allowed()):
            if self._stop_fed:
                self._stop_rec.Reset()
                self._stop_fed = False
            return False
        self._stop_fed = True
        if self._stop_rec.AcceptWaveform(self._wake_audio(chunk)):
            text = json.loads(self._stop_rec.Result()).get("text", "")
        else:
            text = json.loads(self._stop_rec.PartialResult()).get("partial", "")
        if not self._said_stop(text, single):
            return False
        self._stop_rec.Reset()
        self._stop_fed, self._stop_seen = False, 0
        log.info("Услышал «стоп» во время команды")
        if self.on_stop:
            self.on_stop()
        return True

    def watch_stop(self, finished, single=False) -> None:
        """Слушать, пока команда выполняется: «Джарвис, стоп» её обрывает, «Джарвис» поверх речи — перебивает."""
        kept = []  # начало новой команды, сказанной поверх ответа: его дочитает wait_for_wake
        with self._reading():
            while not finished.is_set():
                try:
                    chunk = self._q.get(timeout=.1)
                except queue.Empty:
                    continue
                if self._tap is not None:
                    continue
                if self._barge_head is not None:
                    kept.append(chunk)
                if self._stop_feed(chunk, single):
                    self._barge_head = None
                    self._barge_reset()
                    kept.clear()
                    if self.on_barge_resume:
                        self.on_barge_resume()
                elif self._barge_head is None and config.BARGE_IN and self.is_muted and self.is_muted():
                    self._barge_feed(chunk)
            if self._barge_head is not None:
                self._pushback.extend(kept)

    def _barge_reset(self) -> None:
        self._barge_ring.clear()
        self._barge_rec.Reset()

    def _barge_feed(self, chunk: bytes) -> bool:
        """Кусок звука, записанный пока Джарвис говорит. True — хозяин сказал «Джарвис», надо замолчать."""
        self._barge_ring.append(chunk)
        if self.barge_allowed is not None and not self.barge_allowed():
            self._barge_rec.Reset()  # Джарвис сам произносит своё имя — это не перебивание
            return False
        if self._barge_rec.AcceptWaveform(self._wake_audio(chunk)):
            text = json.loads(self._barge_rec.Result()).get("text", "")
        else:
            text = json.loads(self._barge_rec.PartialResult()).get("partial", "")
        if not self._heard_wake(text):
            return False
        audio = b"".join(self._barge_ring)
        self._barge_reset()
        now = time.monotonic()
        if now - getattr(self, "_last_barge", 0.0) < 3.0:
            return False  # не чаще раза в 3 с: серия срабатываний — это эхо или музыка, а не человек
        # Музыка и звук из колонок тоже иногда «звучат» как «Джарвис» — перебивать может только хозяин
        if not speaker.accepts(audio):
            log.info("Перебивание отклонено: голос не совпал с профилем хозяина")
            self._last_barge = now
            return False
        self._last_barge = now
        self._barge_head = audio
        log.info("Перебили: услышал «Джарвис» во время ответа")
        if self.on_barge:
            self.on_barge()
        return True

    def _take_barge(self) -> bytes | None:
        """Если хозяин перебил — дописать его команду и вернуть звук целиком."""
        head, self._barge_head = self._barge_head, None
        if head is None:
            return None
        if self.on_barge_resume:
            self.on_barge_resume()
        self._last_wake = time.monotonic()
        self._wake_count += 1
        self.result = "wake"
        self._rec.Reset()
        self.wake_head = head
        if self.on_wake:
            self.on_wake()
        tail = self._record(already_speaking=True, silence_sec=COMMAND_SILENCE_SEC, max_sec=MAX_COMMAND_SEC)
        return head + (tail or b"")

    def start_barge_watch(self) -> None:
        """Фоновый наблюдатель: пока Джарвис говорит, а основной цикл микрофон не читает, ищет «Джарвис»."""
        def watch():
            active = False
            while True:
                speaking = bool(self.is_muted and self.is_muted())
                if not speaking or self._readers or self._barge_head is not None:
                    if active:
                        self._barge_reset()
                        active = False
                    time.sleep(0.05)
                    continue
                try:
                    chunk = self._q.get(timeout=0.1)
                except queue.Empty:
                    continue
                if self._readers:  # основной цикл начал читать — вернуть кусок ему
                    self._pushback.append(chunk)
                    continue
                active = True
                try:
                    self._barge_feed(chunk)
                except Exception:  # noqa: BLE001
                    log.exception("Ошибка проверки перебивания")
                    self._barge_reset()

        threading.Thread(target=watch, name="barge-in", daemon=True).start()

    def _heard_wake(self, text: str) -> bool:
        return any(f" {w} " in f" {text} " for w in self._wake_words)

    def _short_wake(self, speech_frames):
        if not 2 <= speech_frames <= 13:
            return False
        self._short.Reset()
        samples = b"".join(list(self._ring)[-speech_frames-6:])
        self._short.AcceptWaveform(self._wake_audio(samples))
        result = json.loads(self._short.FinalResult()).get("text", "")
        return self._heard_wake(result)

    def force_listen(self) -> None:
        """Начать слушать команду без слова «Джарвис» (кнопка в приложении)."""
        self._force.set()

    def record_sample(self) -> bytes:
        """Запрос из настроек. Только основной цикл читает поток микрофона."""
        result = queue.Queue(maxsize=1)
        self._sample_request = result
        try:
            return result.get(timeout=7)
        except queue.Empty:
            raise ValueError("Микрофон занят. Повторите, когда Джарвис освободится.") from None
        finally:
            self._sample_request = None

    def wait_for_wake(self) -> bytes:
        """Блокирует, пока не услышит «Джарвис». Возвращает записанную фразу целиком."""
        with self._reading():
            try:
                return self._wait_for_wake()
            finally:
                self.hearing = False

    def _wait_for_wake(self) -> bytes:
        self.last_forced = False
        self.last_interrupted = False
        quiet_frames = 0
        speech_frames = 0
        while True:
            barged = self._take_barge()
            if barged is not None:
                return barged
            request = self._sample_request
            if request is not None:
                self._sample_request = None
                self.flush()
                request.put(b"".join(self._next() for _ in range(45)))
                self.flush()
                quiet_frames = 0
                continue
            if self.interrupt and self.interrupt():
                self.last_interrupted = True
                return b""
            if self._force.is_set():
                self._force.clear()
                self.flush()
                self.last_forced = True
                if self.on_wake:
                    self.on_wake()
                return self._record(already_speaking=False, silence_sec=COMMAND_SILENCE_SEC,
                                    max_sec=30, wait_sec=8) or b""
            chunk = self._next()
            self._stop_feed(chunk)  # команду из окна или Telegram тоже можно остановить голосом
            if self._tap is not None:  # человек диктует, держа клавиши
                self._ring.clear()
                self._rec.Reset()
                speech_frames = quiet_frames = 0
                continue
            if self.is_muted and self.is_muted():
                # Джарвис говорит сам (в том числе пример голоса из приложения) — обычный поиск имени не ведём,
                # слушаем только перебивание «Джарвис»
                self._ring.clear()
                self._rec.Reset()
                speech_frames = quiet_frames = 0
                if config.BARGE_IN:
                    self._barge_feed(chunk)
                continue
            if getattr(self, "_barge_ring", None):
                self._barge_reset()
            self._ring.append(chunk)
            rms = self._speech_level(chunk)
            self._set_level(rms)
            self._track_noise(rms)
            quiet_frames = quiet_frames + 1 if rms <= self.threshold else 0
            if not quiet_frames:
                speech_frames += 1
            if self._rec.AcceptWaveform(self._wake_audio(chunk)):
                text = json.loads(self._rec.Result()).get("text", "")
            else:
                text = json.loads(self._rec.PartialResult()).get("partial", "")
            matched = self._heard_wake(text)
            if quiet_frames == 4 and speech_frames:
                if not matched:
                    final = json.loads(self._rec.FinalResult()).get("text", "")
                    matched = self._heard_wake(final) or self._short_wake(speech_frames)
                    self._rec.Reset()
                speech_frames = 0
            if not matched:
                continue
            self._last_wake = time.monotonic()
            self._wake_count += 1
            self.result = "wake"
            self._rec.Reset()
            # Whisper один раз проверит имя вместе с командой после окончания фразы.
            head = self.wake_head = b"".join(self._ring)
            self.hearing = True
            if self.on_wake:
                self.on_wake()
            self._ring.clear()
            tail = self._record(already_speaking=True, silence_sec=COMMAND_SILENCE_SEC,
                                max_sec=MAX_COMMAND_SEC, quiet_frames=min(quiet_frames, 4))
            if self._loud_frames <= NAME_TAIL_FRAMES:
                # Пока прозвучало только имя. Ждём команду в той же записи: целую фразу и голос узнаёт
                # увереннее, и Whisper расшифровывает точнее, чем два обрывка.
                tail = (tail or b"") + (self._record(False, COMMAND_SILENCE_SEC, MAX_COMMAND_SEC,
                                                     wait_sec=NAME_PAUSE_SEC) or b"")
            return head + (tail or b"")

    def record_after_wake(self, *, acknowledge=False) -> bytes | None:
        """Не перебивать уже начатую команду. Отклик только после отдельного имени и паузы."""
        if acknowledge and self.on_name_only:
            early = self._record(False, COMMAND_SILENCE_SEC, MAX_COMMAND_SEC, wait_sec=.4)
            if early:
                return early
            self.on_name_only()
            self.flush()
        return self._record(already_speaking=False, silence_sec=COMMAND_SILENCE_SEC,
                            max_sec=MAX_COMMAND_SEC, wait_sec=WAIT_COMMAND_SEC)

    def record_followup(self, wait_sec: float = 6.0, silence_sec: float = 1.6, max_sec: float = 90) -> bytes | None:
        """Ответ без слова-триггера (когда Джарвис задал вопрос). None, если человек молчит."""
        audio = self._record(already_speaking=False, silence_sec=silence_sec, max_sec=max_sec, wait_sec=wait_sec)
        self.followup_sure = bool(audio) and speaker.accepts(audio)
        # короткое «да» или «открой ютуб» узнаётся хуже длинной фразы; опасное по такому голосу не выполняется
        return audio if self.followup_sure or audio and speaker.plausible(audio) else None

    def _record(self, already_speaking: bool, silence_sec: float, max_sec: float,
                wait_sec: float = 6.0, quiet_frames: int = 0) -> bytes | None:
        with self._reading():
            return self._record_raw(already_speaking, silence_sec, max_sec, wait_sec, quiet_frames)

    def _record_raw(self, already_speaking: bool, silence_sec: float, max_sec: float,
                    wait_sec: float = 6.0, quiet_frames: int = 0) -> bytes | None:
        frames = []
        speaking = already_speaking
        waiting_frames = 0
        peak = 0.0
        self._loud_frames = 0
        start = time.monotonic()
        while quiet_frames * CHUNK_SEC < silence_sec and time.monotonic() - start < max_sec:
            chunk = self._next()
            self._stop_feed(chunk)
            if self._tap is not None:  # это диктовка, а не ответ Джарвису: забыть начатое и ждать заново
                frames, speaking, peak = [], False, 0.0
                waiting_frames = quiet_frames = 0
                start = time.monotonic()
                continue
            rms = self._speech_level(chunk)
            self._set_level(rms)
            # Для продолжения слова достаточно более слабого сигнала, чем для начала.
            threshold = self.threshold
            if config.FAR_FIELD and speaking:
                # 6% от пика фразы: рядом с громким голосом тихий фон и эхо комнаты — это уже пауза
                threshold = max(threshold * 0.72, self._noise * 1.35, peak * 0.06)
            loud = rms > threshold
            if not speaking:
                if loud:
                    speaking = True
                    frames.extend(list(self._ring)[-3:])  # 300 мс до начала речи
                    self._ring.clear()
                else:
                    self._ring.append(chunk)
                    waiting_frames += 1
                    if waiting_frames * CHUNK_SEC >= wait_sec:
                        self._ring.clear()
                        return None
                    continue
            frames.append(chunk)
            peak = max(peak, rms)
            self._loud_frames += loud
            quiet_frames = 0 if loud else quiet_frames + 1
        self._rec.Reset()
        return b"".join(frames)
