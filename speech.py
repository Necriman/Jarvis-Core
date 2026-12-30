"""Распознавание речи (Whisper на видеокарте) и озвучка (голос Microsoft Edge)."""
import logging
import os
import re
import threading
import time

import numpy as np

import common
import config
import languages

log = logging.getLogger("jarvis.speech")


def _add_cuda_dlls() -> bool:
    """Если ставили пакеты nvidia-* (setup.ps1 -Gpu), показываем Windows, где лежат их DLL."""
    import site

    found = False
    for sp in site.getsitepackages():
        root = os.path.join(sp, "nvidia")
        if os.path.isdir(root):
            for lib in os.listdir(root):
                bin_dir = os.path.join(root, lib, "bin")
                if os.path.isdir(bin_dir):
                    os.add_dll_directory(bin_dir)
                    os.environ["PATH"] = bin_dir + os.pathsep + os.environ["PATH"]
                    found = True
    return found


HAS_CUDA_LIBS = _add_cuda_dlls()


# Подписи из субтитров, на которых Whisper учился: он «слышит» их в тишине, музыке и шуме
_SUBTITLES = re.compile(r"продолжение следует|(?:редактор )?субтитр\w*(?: .*)?|корректор .*|спасибо за просмотр|"
                        r"подпи(?:сывайтесь|шитесь) на (?:мой |наш )?канал|аплодисменты|смех|\w+ая музыка")


def is_hallucination(text: str) -> bool:
    """Вся фраза — подпись вроде «Субтитры сделал…» или «ДИНАМИЧНАЯ МУЗЫКА», а не слова человека."""
    plain = re.sub(r"[^\w\s]", "", text.lower().replace("ё", "е")).strip()
    return bool(_SUBTITLES.fullmatch(plain)) or text.isupper() and bool(re.search(r"[А-ЯЁ]{6}", text))


class SpeechToText:
    """Превращает звук в текст. Сначала пробует видеокарту, если не вышло — процессор."""

    def __init__(self):
        from faster_whisper import WhisperModel
        from huggingface_hub.errors import LocalEntryNotFoundError

        def load(name, device, compute_type):
            options = {"device": device, "compute_type": compute_type, "cpu_threads": min(8, os.cpu_count() or 4)}
            try:
                return WhisperModel(name, local_files_only=True, **options)
            except LocalEntryNotFoundError:
                return WhisperModel(name, **options)

        self.model = None
        attempts = []
        # в режиме auto видеокарту пробуем, только если установлены библиотеки NVIDIA (setup.ps1 -Gpu)
        if config.WHISPER_DEVICE == "cuda" or (config.WHISPER_DEVICE == "auto" and HAS_CUDA_LIBS):
            attempts.append(("cuda", "float16", config.WHISPER_MODEL))
        if config.WHISPER_DEVICE in ("auto", "cpu"):
            # на процессоре medium медленный, поэтому берём small
            cpu_model = "small" if config.WHISPER_MODEL.startswith(("medium", "large")) else config.WHISPER_MODEL
            attempts.append(("cpu", "int8", cpu_model))

        for device, compute_type, name in attempts:
            try:
                model = load(name, device, compute_type)
                # пробный прогон: ошибки CUDA часто всплывают только здесь
                self._decode_command(model, np.zeros(16000, dtype=np.float32))
                self.model = model
                self.device = device
                log.info("Whisper %s запущен на %s", name, device)
                break
            except Exception as e:  # noqa: BLE001
                log.warning("Whisper на %s не запустился: %s", device, e)
        if self.model is None:
            raise RuntimeError("Не удалось запустить распознавание речи (faster-whisper)")
        self.quick_model = self.model
        if self.device == "cuda" and config.WHISPER_QUICK_MODEL and config.WHISPER_QUICK_MODEL != name:
            try:
                model = load(config.WHISPER_QUICK_MODEL, "cuda", "float16")
                self._decode_command(model, np.zeros(16000, dtype=np.float32))
                self.quick_model = model
                log.info("Быстрая модель %s для команд", config.WHISPER_QUICK_MODEL)
            except Exception as e:  # noqa: BLE001
                log.warning("Быстрая модель не загрузилась, команды на основной: %s", e)
        self._lock = threading.Lock()

    def _run(self, audio, dictation: bool = False, context: str = "") -> str:
        # Подсказок с примерами фраз (initial_prompt) НЕТ: на коротких обрывках Whisper начинает «вспоминать»
        # подсказку вместо реальной речи (говоришь «сегодня 23 ноября» — получаешь «включи музыку»).
        # Исключение — диктовка: там подсказкой служит уже напечатанный ТОБОЙ текст (продолжение предложения),
        # и только для достаточно длинных кусков речи.
        on_gpu = self.device == "cuda"
        prompt = context[-200:] if dictation and context and len(audio) > 16000 * 1.2 else None
        with self._lock:
            segments, _ = self.model.transcribe(
                audio,
                language="ru",
                beam_size=5 if on_gpu else 1,  # на видеокарте точный поиск почти бесплатен
                vad_filter=not dictation,  # в диктовке речь уже вырезана по громкости — VAD съедал тихие слова
                condition_on_previous_text=False,
                temperature=0.0,
                initial_prompt=prompt,
            )
            text = " ".join(s.text.strip() for s in segments).strip()
        if prompt and text and (text in prompt or prompt.endswith(text)):
            # модель «повторила» подсказку вместо новой речи — распознаём заново без неё
            return self._run(audio, dictation=dictation, context="")
        return correct_vocabulary(text)

    @staticmethod
    def _normalize_pcm(pcm16: bytes) -> np.ndarray:
        audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if 0 < peak < 0.3:
            audio *= min(30.0, 0.5 / peak)
        return audio

    @staticmethod
    def _decode_command(model, audio: np.ndarray, language: str | None = "ru", hint: str | None = None) -> tuple[str, str]:
        """(текст, язык). language=None — определить самому.

        Подсказывать Whisper слово «Джарвис» нельзя: в чужой речи он начинает слышать его сам
        («русский интервью» → «Русский Джарвис»), и помощник откликается на видео."""
        on_gpu = getattr(getattr(model, "model", None), "device", "cpu") == "cuda"

        def run(code):
            return model.transcribe(audio, language=code, beam_size=2 if on_gpu and len(audio) <= 16000 * 8 else (5 if on_gpu else 1), vad_filter=False,
                                    condition_on_previous_text=False, temperature=0.0, without_timestamps=True,
                                    hotwords=hint)
        segments, info = run(language)
        if language is None:
            language = languages.pick(dict(info.all_language_probs or ()))
            spoken = "ru" if language == "uz" else language  # узбекскую фразу дальше разберёт своя модель
            if spoken != info.language:
                segments, _ = run(spoken)
        return " ".join(segment.text.strip() for segment in segments).strip(), language

    def transcribe_with_name(self, pcm16: bytes) -> str:
        """Вторая попытка для речи с акцентом («Jarvis» слышится как «I'm trying this»), уже с подсказкой имени.
        Подсказка может и выдумать имя, поэтому верить можно только короткому имени или понятной команде."""
        audio = self._normalize_pcm(pcm16)
        with self._lock:
            text, _ = self._decode_command(self.quick_model, audio, None, hint="Джарвис, Jarvis")
        return correct_vocabulary(text)

    def hears_name(self, pcm16: bytes) -> bool:
        """Есть ли имя в коротком отрывке — чтобы не зажигать индикатор на чужую речь."""
        from wake import has_wake_word

        if not self._lock.acquire(blocking=False):
            return False
        try:
            return has_wake_word(self._decode_command(self.quick_model, self._normalize_pcm(pcm16))[0])
        finally:
            self._lock.release()

    def transcribe_command(self, pcm16: bytes, *, save_debug=True) -> str:
        """Расшифровка одной фразы с микрофона после отсечения тишины Listener."""
        if not pcm16:
            return ""
        audio = self._normalize_pcm(pcm16)
        with self._lock:
            text, language = self._decode_command(self.quick_model, audio, None)
        if language == "uz":
            text = self._uzbek_command(audio, text)
        text = correct_vocabulary(re.sub(r"\bот ?кро?\b", "открой", text, flags=re.I))
        if save_debug and config.DEBUG_AUDIO:
            _save_debug(pcm16, text, "command")
        if is_hallucination(text):
            log.info("Не речь, а подпись из субтитров: %r", text)
            return ""
        return text

    @staticmethod
    def _uzbek_command(audio: np.ndarray, russian: str) -> str:
        """russian — что расслышал Whisper: по нему видно, назвали ли имя, и не была ли это всё-таки русская команда."""
        import quick
        import wake

        command = wake.find_command(russian)
        if quick.COMMAND.match(quick.clean(command or russian)):
            return russian
        said = languages.uzbek((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
        if command is None and wake.has_wake_word(russian):
            return russian  # имя прозвучало посреди чужой фразы
        rest = languages.without_uzbek_name(said)
        return f"Джарвис, {rest}" if command is not None or rest != said else said

    def transcribe_pcm(self, pcm16: bytes, dictation: bool = False, context: str = "") -> str:
        text = self._run(self._normalize_pcm(pcm16), dictation=dictation, context=context)
        if config.DEBUG_AUDIO:
            _save_debug(pcm16, text, "dictation" if dictation else "command")
        return text

    def transcribe_file(self, path: str) -> str:
        """Распознать аудиофайл (например, голосовое из Telegram)."""
        text = self._run(_decode_audio_file(path))
        return "" if is_hallucination(text) else text


VOCABULARY_FILE = config.BASE_DIR / "vocabulary.json"
DEFAULT_VOCABULARY = {
    # как часто слышит распознавание -> как правильно
    "чат dpd": "ChatGPT", "чата dpd": "ChatGPT", "чату dpd": "ChatGPT", "чате dpd": "ChatGPT",
    "чат gpt": "ChatGPT", "чата gpt": "ChatGPT", "чату gpt": "ChatGPT", "чате gpt": "ChatGPT",
    "чат джипити": "ChatGPT", "чата джипити": "ChatGPT", "чат gbt": "ChatGPT", "чатgpt": "ChatGPT",
    "телеграмм": "Telegram",
}
_vocab_cache = {"mtime": None, "rules": []}


def _vocabulary_rules():
    if not VOCABULARY_FILE.exists():
        common.save_json(VOCABULARY_FILE, DEFAULT_VOCABULARY, indent=1)
    mtime = VOCABULARY_FILE.stat().st_mtime
    if _vocab_cache["mtime"] != mtime:
        data = common.load_json(VOCABULARY_FILE, DEFAULT_VOCABULARY)
        # длинные фразы первыми, чтобы целые выражения имели приоритет
        _vocab_cache["rules"] = [
            (re.compile(r"(?<!\w)" + re.escape(k) + r"(?!\w)", re.IGNORECASE), v)
            for k, v in sorted(data.items(), key=lambda kv: -len(kv[0]))
        ]
        _vocab_cache["mtime"] = mtime
    return _vocab_cache["rules"]


def correct_vocabulary(text: str) -> str:
    """Исправить слова, которые распознавание стабильно слышит неправильно (словарь vocabulary.json)."""
    if not text:
        return text
    try:
        for pattern, right in _vocabulary_rules():
            text = pattern.sub(right, text)
    except Exception as e:  # noqa: BLE001
        log.debug("словарь: %s", e)
    return text


def add_vocabulary(heard: str, right: str) -> None:
    data = common.load_json(VOCABULARY_FILE, DEFAULT_VOCABULARY)
    common.save_json(VOCABULARY_FILE, {**data, heard.lower().strip(): right.strip()}, indent=1)


def _save_debug(pcm16: bytes, text: str, kind: str) -> None:
    """Последние 30 фраз с микрофона — чтобы разбирать ошибки распознавания. Хранятся только на этом ноутбуке."""
    import wave

    try:
        folder = config.BASE_DIR / "debug_audio"
        folder.mkdir(exist_ok=True)
        stamp = time.strftime("%H%M%S") + f"_{int(time.time() * 1000) % 1000:03d}"
        with wave.open(str(folder / f"{stamp}_{kind}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(pcm16)
        (folder / f"{stamp}_{kind}.txt").write_text(text, encoding="utf-8")
        # по времени файла, не по имени: в имени только часы, и после полуночи удалялись самые свежие записи
        files = sorted((f for f in folder.glob("*.wav") if not f.stem.endswith("_rejected")),
                       key=lambda f: f.stat().st_mtime)
        for old in files[:-30]:
            old.unlink(missing_ok=True)
            old.with_suffix(".txt").unlink(missing_ok=True)
    except Exception as e:  # noqa: BLE001
        log.debug("debug_audio: %s", e)


def _decode_audio_file(path: str) -> np.ndarray:
    """Декодировать любой аудиофайл (ogg из Telegram и т.п.) в 16 кГц моно.
    Свой декодер: встроенный в faster-whisper несовместим с av 19+."""
    import av

    chunks = []
    with av.open(path) as container:
        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in container.decode(audio=0):
            for f in resampler.resample(frame):
                chunks.append(f.to_ndarray().reshape(-1))
        for f in resampler.resample(None):
            chunks.append(f.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0


_MD = re.compile(r"[*_#`>|]+")

# Silero читает только кириллицу — частые латинские слова заменяем, остальное транслитерируем
_WORDS = {
    "telegram": "телеграм", "youtube": "ютуб", "code": "код", "chrome": "хром",
    "google": "гугл", "windows": "виндоус", "jarvis": "джарвис", "ok": "окей",
    "powershell": "пауэршелл", "wi-fi": "вайфай", "wifi": "вайфай", "spotify": "спотифай", "pc": "пэ цэ",
    "ai": "эй ай", "api": "эй пи ай", "email": "имейл", "e-mail": "имейл", "iphone": "айфон", "android": "андроид",
}
_LETTERS = {
    "a": "а", "b": "б", "c": "к", "d": "д", "e": "е", "f": "ф", "g": "г", "h": "х", "i": "и", "j": "дж",
    "k": "к", "l": "л", "m": "м", "n": "н", "o": "о", "p": "п", "q": "к", "r": "р", "s": "с", "t": "т",
    "u": "у", "v": "в", "w": "в", "x": "кс", "y": "й", "z": "з",
}


def _spell(number: str, **form) -> str:
    from num2words import num2words

    raw = number.replace(",", ".")
    try:
        return " " + num2words(float(raw) if "." in raw else int(raw), lang="ru", **form) + " "
    except Exception:  # noqa: BLE001
        return number


def _clock_words(m: re.Match) -> str:
    """9:00 → «девять ноль ноль», 9:05 → «девять ноль пять»."""
    hours, minutes = m[1], m[2]
    return f"{hours} " + ("ноль ноль" if minutes == "00" else f"ноль {minutes[1]}" if minutes[0] == "0" else minutes)


def _full_date(m: re.Match) -> str:
    """12.05.2026 → «12 мая 2026 года»."""
    day, month = int(m[1]), int(m[2])
    return f"{day} {common.MONTHS[month - 1]} {m[3]} года" if 0 < day < 32 and 0 < month < 13 else m[0]


_DATE = re.compile(rf"((?:сегодня|завтра|послезавтра|{'|'.join(common.WEEKDAYS)}|на|по),? )?\b(\d{{1,2}})(?= (?:{'|'.join(common.MONTHS)}))", re.I)
_FEMININE = re.compile(r"\b(\d+)(?= (?:минут|секунд|недел|задач|программ|команд|вкладк|запис)(\w*))", re.I)


def normalize_for_silero(text: str) -> str:
    text = _MD.sub("", text)
    text = re.sub(r"https?://\S+|www\.\S+", "", text)
    text = re.sub(r"(?<=\d)\u00a0(?=\d{3})", "", text)  # «12 046» — одно число
    text = re.sub(r"(\d)\s*°\s*C?", r"\1 градусов", text)
    text = re.sub(r"(\d)\s*%", r"\1 процентов", text)
    text = re.sub(r"(?<![\w])\+(?=\d)", "плюс ", text)
    text = re.sub(r"(?<![\w\d])[-−](?=\d)", "минус ", text)
    for short, unit in (("ГБ", "гигабайт"), ("МБ", "мегабайт"), ("КБ", "килобайт")):
        text = re.sub(r"(?<=\d)\s*" + short + r"\b", " " + unit, text, flags=re.I)
    text = re.sub(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", _full_date, text)
    text = re.sub(r"\d+(?:\.\d+){2,}", lambda m: m[0].replace(".", " точка "), text)  # версия 2.1.3, адрес 192.168.1.5
    text = re.sub(r"\b(\d{4})(?= (?:году|года|год)\b)(?= год(\w?))",
                  lambda m: _spell(m[1], to="ordinal", case={"у": "p", "а": "g"}.get(m[2], "n")), text)
    text = re.sub(r"\b(\d{1,2}):(\d\d)\b", _clock_words, text)
    text = re.sub(r"(\d):(\d)", r"\1 \2", text)
    # «Сегодня двадцать четвёртое декабря», но «напомню двадцать четвёртого декабря»
    text = _DATE.sub(lambda m: (m[1] or "") + _spell(m[2], to="ordinal", gender="n", case="n" if m[1] else "g"), text)
    text = re.sub(r"\b((?:до|от|около|больше|меньше) (?:минус |плюс )?)(\d+)\b(?![.,]\d)",
                  lambda m: m[1] + _spell(m[2], case="g"), text, flags=re.I)
    text = _FEMININE.sub(lambda m: _spell(m[1], gender="f", case="a" if m[2].endswith(("у", "ю")) else "n"), text)
    text = re.sub(r"\d+(?:[.,]\d+)?", lambda m: _spell(m[0]), text)

    def latin(m: re.Match) -> str:
        w = m.group(0)
        if w.lower() in _WORDS:
            return _WORDS[w.lower()]
        return "".join(_LETTERS.get(ch, ch) for ch in w.lower())

    text = re.sub(r"[A-Za-z][A-Za-z\-]*", latin, text)
    text = re.sub(r"\s+", " ", text)
    return re.sub(r" (?=[.,:;!?)])|(?<=\() ", "", text).strip()


# ======================= голоса =======================

MODELS_DIR = config.BASE_DIR / "models"
VOSK_TTS_DIR = MODELS_DIR / "vosk-model-tts-ru-0.7-multi"
SETTINGS_FILE = config.BASE_DIR / "settings.json"
PREVIEW_TEXT = "Добрый вечер, сэр. Я Джарвис, ваш личный ассистент. Все системы работают в штатном режиме."

VOICES = {
    "silero5:eugene_low": ("Евгений — спокойный, пониже (офлайн)", MODELS_DIR / "silero_v5_ru.pt"),
    "mat:dima": ("Mat-TTS — Дима (офлайн)", MODELS_DIR / "mat-tts-v1" / "voice.json"),
    "mat:ruslan": ("Mat-TTS — Руслан (офлайн)", MODELS_DIR / "mat-tts-v1" / "voice.json"),
    "vosk:3": ("Vosk — Михаил (офлайн)", VOSK_TTS_DIR / "model.onnx"),
    "vosk:4": ("Vosk — Дмитрий (офлайн)", VOSK_TTS_DIR / "model.onnx"),
    "silero5:aidar": ("Silero v5 — Айдар", MODELS_DIR / "silero_v5_ru.pt"),
    "silero5:eugene": ("Silero v5 — Евгений", MODELS_DIR / "silero_v5_ru.pt"),
    "silero4:aidar": ("Silero v4 — Айдар", MODELS_DIR / "silero_v4_ru.pt"),
    "silero4:eugene": ("Silero v4 — Евгений", MODELS_DIR / "silero_v4_ru.pt"),
    "piper:dmitri": ("Piper — Дмитрий", MODELS_DIR / "piper" / "ru_RU-dmitri-medium.onnx"),
    "piper:denis": ("Piper — Денис", MODELS_DIR / "piper" / "ru_RU-denis-medium.onnx"),
    "piper:ruslan": ("Piper — Руслан", MODELS_DIR / "piper" / "ru_RU-ruslan-medium.onnx"),
}
_VOICE_FALLBACKS = ("piper:denis", "silero5:eugene", "silero4:eugene", "silero4:aidar")


def _load_settings() -> dict:
    return common.load_json(SETTINGS_FILE, {})


def _save_settings(data: dict) -> None:
    common.save_json(SETTINGS_FILE, {**_load_settings(), **data}, indent=2)


class TextToSpeech:
    """Озвучивает ответы и заранее готовит короткие реплики для голосового режима."""

    def __init__(self, *, background=False):
        self._lock = threading.Lock()
        self._selection_lock = threading.Lock()
        self.speaking = False
        self._hushed = False  # «стоп»: оборвать только эту фразу
        self.barged = threading.Event()  # хозяин перебил — молчим до следующей команды
        self.current_text = ""  # что сейчас произносится (защита от срабатывания на собственное «Джарвис»)
        self._spoke_at = 0.0  # когда закончил говорить (эхо в комнате затихает не сразу)
        self._env = None  # огибающая громкости текущей фразы (30 значений в секунду) — для анимации
        self._env_start = 0.0
        self._engines: dict = {}  # загруженные модели
        self._prepared: dict[tuple[str, str], tuple[np.ndarray, int]] = {}
        self._prepare_default = (f"Секунду, {config.USER_TITLE}.",
                                 f"Принял, {config.USER_TITLE}.",
                                 f"Хорошо, {config.USER_TITLE}.", "Слушаю.", "Остановил.")
        available = self.available_ids()
        wanted = _load_settings().get("voice") or config.VOICE
        candidates = [v for v in dict.fromkeys((wanted, *_VOICE_FALLBACKS)) if v in available]
        self.voice_id = candidates[0]
        self._warmup = None
        if background:
            self._warmup = threading.Thread(target=self._prepare_voice, args=(candidates,),
                                            name="voice-warmup", daemon=True)
            self._warmup.start()
        else:
            self._prepare_voice(candidates)

    def _prepare_voice(self, candidates):
        for voice_id in candidates:
            if self.prepare(*self._prepare_default, voice_id=voice_id):
                # Не сбрасывать голос, выбранный пользователем во время загрузки.
                with self._selection_lock:
                    if self.voice_id == candidates[0]:
                        self.voice_id = voice_id
                break

    # ---------- выбор голоса ----------
    def available_ids(self) -> list[str]:
        import mat_voice

        vosk_ready = all((VOSK_TTS_DIR / name).is_file() for name in ("model.onnx", "config.json", "dictionary"))
        mat_ready = all((mat_voice.ROOT / name).is_file() for name in mat_voice.FILES)
        return [vid for vid, (_, path) in VOICES.items()
                if not vid.startswith("mat:") or mat_ready
                if path is None or (vosk_ready if vid.startswith("vosk:") else path.is_file())]

    def available_voices(self) -> list[dict]:
        return [{"id": vid, "label": VOICES[vid][0]} for vid in self.available_ids()]

    def set_voice(self, voice_id: str, save: bool = False) -> bool:
        if voice_id not in self.available_ids():
            return False
        with self._selection_lock:
            self.voice_id = voice_id
        if save:
            _save_settings({"voice": voice_id})
        log.info("Выбран голос %s", voice_id)
        threading.Thread(target=self.prepare, args=self._prepare_default,
                         kwargs={"voice_id": voice_id}, daemon=True).start()
        return True

    def preview(self, voice_id: str) -> None:
        self.speak(PREVIEW_TEXT, voice_id=voice_id)

    def prepare(self, *phrases: str, voice_id: str | None = None) -> bool:
        """Кэширует PCM заданных реплик выбранного офлайн-голоса без вывода звука."""
        voice_id = voice_id or self.voice_id
        with self._lock:
            try:
                for phrase in phrases:
                    text = _MD.sub("", phrase).strip()
                    key = (voice_id, text)
                    if text and key not in self._prepared:
                        self._prepared[key] = self._synth(voice_id, text)
                log.info("Голос %s подготовлен", voice_id)
                return True
            except Exception as e:  # noqa: BLE001
                log.warning("Голос %s не подготовлен: %s", voice_id, e)
                return False

    # ---------- синтез ----------
    def _silero(self, version: str):
        key = f"silero{version}"
        if key not in self._engines:
            import torch

            torch.set_num_threads(min(8, os.cpu_count() or 4))
            model = torch.package.PackageImporter(str(MODELS_DIR / f"silero_v{version}_ru.pt")).load_pickle("tts_models", "model")
            model.to(torch.device("cpu"))
            self._engines[key] = model
        return self._engines[key]

    def _piper(self, name: str):
        key = f"piper:{name}"
        if key not in self._engines:
            from piper import PiperVoice

            self._engines[key] = PiperVoice.load(str(VOICES[key][1]))
        return self._engines[key]

    def _vosk(self):
        if "vosk" not in self._engines:
            from vosk_tts import Model, Synth

            self._engines["vosk"] = Synth(Model(model_path=VOSK_TTS_DIR))
        return self._engines["vosk"]

    def _synth(self, voice_id: str, text: str) -> tuple[np.ndarray, int]:
        engine, name = voice_id.split(":", 1)
        clean = normalize_for_silero(text)
        if engine == "mat":
            if engine not in self._engines:
                from mat_voice import MatVoice

                self._engines[engine] = MatVoice()
            return self._engines[engine].render(clean, name, speed=1.05)
        parts = [p for p in re.split(r"(?<=[.!?…])\s+", clean) if re.search(r"[а-яё]", p, re.I)]
        if engine == "vosk":
            rate = 22050  # Частота PCM в модели ru-0.7-multi.
            synth = self._vosk()
            audio = [synth.synth_audio(part, speaker_id=int(name)) for part in parts]
            samples = np.concatenate(audio).astype(np.float32) / 32768.0 if audio else np.zeros(0, np.float32)
            return samples, rate
        if engine.startswith("silero"):
            import torch

            lowered = name == "eugene_low"
            if lowered:
                name = "eugene"
            model, rate, audio = self._silero(engine[-1]), 48000, []
            with torch.no_grad():
                for p in parts:
                    audio.append(model.apply_tts(text=p[:900], speaker=name, sample_rate=rate,
                                                 put_accent=True, put_yo=True).numpy())
                    audio.append(np.zeros(int(rate * 0.12), dtype=np.float32))
            samples = np.concatenate(audio) if audio else np.zeros(0, np.float32)
            if lowered and samples.size:
                from scipy.signal import resample_poly

                # Тембр и скорость выбранной пробы (95,8%), с обычной частотой вывода Windows.
                samples = resample_poly(samples, 500, 479).astype(np.float32)
            return samples, rate
        if engine == "piper":
            voice = self._piper(name)
            rate = voice.config.sample_rate
            chunks = []
            if hasattr(voice, "synthesize_stream_raw"):  # piper-tts 1.2
                for raw in voice.synthesize_stream_raw(" ".join(parts)):
                    chunks.append(np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0)
            else:  # piper-tts 1.3+
                for chunk in voice.synthesize(" ".join(parts)):
                    chunks.append(np.asarray(chunk.audio_float_array, dtype=np.float32))
            return (np.concatenate(chunks) if chunks else np.zeros(0, np.float32)), rate
        raise ValueError(f"{voice_id} — не офлайн-голос")

    # --- перебивание: хозяин сказал «Джарвис», пока Джарвис говорит ---
    def stop_for_barge(self) -> None:
        """Замолчать сразу. До resume() остальные фразы этого ответа не произносятся.
        Звук прерывает сам поток озвучки (он проверяет флаг каждые 50 мс)."""
        self.barged.set()

    def hush(self) -> None:
        """Оборвать фразу, которая звучит сейчас. Следующие произносятся как обычно."""
        self._hushed = self.speaking

    def resume(self) -> None:
        self.barged.clear()

    def speak(self, text: str, voice_id: str | None = None) -> None:
        text = _MD.sub("", text or "").strip()
        if not text or self.barged.is_set():
            return
        if self._warmup is not None:
            self._warmup.join()
        voice_id = voice_id or self.voice_id
        with self._lock:
            if self.barged.is_set():
                return
            self.current_text = text
            self._hushed = False
            self.speaking = True
            try:
                try:
                    import sounddevice as sd

                    prepared = self._prepared.get((voice_id, text))
                    audio, rate = prepared if prepared is not None else self._synth(voice_id, text)
                    if audio.size:
                        step = max(1, rate // 30)
                        frames = audio[: len(audio) // step * step].reshape(-1, step)
                        env = np.sqrt(np.mean(frames ** 2, axis=1))
                        self._env = np.clip(env / (env.max(initial=0.0) or 1.0), 0, 1)
                        self._env_start = time.monotonic()
                        # Играем кусками в этом же потоке: перебивание просто перестаёт подавать звук.
                        # sd.stop() из другого потока мог намертво повесить звуковую систему.
                        block = max(256, rate // 20)  # 50 мс
                        data = np.asarray(audio, dtype=np.float32).reshape(-1)
                        with common.SOUND, sd.OutputStream(samplerate=rate, channels=1, dtype="float32",
                                                           latency="low") as stream:
                            for start in range(0, len(data), block):
                                if self.barged.is_set() or self._hushed:
                                    break
                                stream.write(data[start:start + block])
                    return
                except Exception as e:  # noqa: BLE001
                    log.warning("Голос %s не озвучил фразу, пробую голос Windows (%s)", voice_id, type(e).__name__)
                    # Текст локальных ответов, включая прочитанное с экрана, остаётся на ПК.
                    self._speak_offline(text)
                    return
            except Exception as e:  # noqa: BLE001
                log.error("Ошибка озвучки: %s", e)
            finally:
                self._env = None
                self.speaking = False
                self._spoke_at = time.monotonic()

    def level(self) -> float:
        """Громкость голоса Джарвиса прямо сейчас (0..1) — для анимации «говорит»."""
        env = self._env
        if env is None or not self.speaking:
            return 0.0
        i = int((time.monotonic() - self._env_start) * 30)
        return float(env[i]) if 0 <= i < len(env) else 0.0

    def is_busy(self) -> bool:
        """Говорит сейчас или только что закончил — микрофон в это время не слушаем."""
        return self.speaking or time.monotonic() - self._spoke_at < 0.6

    @staticmethod
    def _speak_offline(text: str) -> None:
        """Последний запасной вариант без интернета — встроенный голос Windows."""
        import subprocess

        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "[Console]::InputEncoding=[System.Text.Encoding]::UTF8; "
             "Add-Type -AssemblyName System.Speech; "
             "(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak([Console]::In.ReadToEnd())"],
            input=text.encode("utf-8"),
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=60,
        )
