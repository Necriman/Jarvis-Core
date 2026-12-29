"""Локальная проверка диктора. Хранятся только векторы WeSpeaker: профиль из трёх образцов и уточнение к нему.

Профиль записан вблизи микрофона, и тот же голос издалека или другим тоном давал сходство 0,28–0,38 при пороге 0,40:
команда проходила через раз. Поэтому профиль уточняется уверенно узнанными фразами. На 40 записях хозяин поднялся
до 0,50–0,70, а чужие голоса остались не выше 0,25."""
import hashlib
import logging
import threading
import time
from functools import lru_cache

import numpy as np

import config

log = logging.getLogger("jarvis.speaker")
MODEL_HASH = "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"
# Записи хозяина дают сходство 0,50–0,66, посторонние звуки — 0,06–0,18. Порог 0,50 стоял впритык
# к голосу хозяина: чуть дальше от микрофона или другой фон — и голос «не узнан».
MIN_SIMILARITY = float(config._env("JARVIS_SPEAKER_MIN", "0.40") or 0.40)


@lru_cache(maxsize=1)
def _model():
    import onnxruntime as ort

    model = config.SPEAKER_MODEL.read_bytes()
    if hashlib.sha256(model).hexdigest() != MODEL_HASH:
        raise ValueError("Неверная контрольная сумма модели WeSpeaker.")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    return ort.InferenceSession(model, options, providers=["CPUExecutionProvider"])


@lru_cache(maxsize=1)
def _mel_bank():
    # Kaldi Fbank, 16 кГц, 80 треугольных фильтров от 20 Гц до Найквиста.
    freqs = np.log1p(np.fft.rfftfreq(512, 1 / 16000) / 700)
    edges = np.linspace(np.log1p(20 / 700), freqs[-1], 82)
    return np.maximum(0, 1 - abs(freqs[:, None] - edges[1:-1]) / (edges[1] - edges[0])).astype("f")


def _unit(v):
    norm = float(np.linalg.norm(v))
    if v.shape != (256,) or not np.isfinite(norm) or norm < 1e-6:
        raise ValueError("Нет голосового образца.")
    return v / norm


def embedding(pcm: bytes, enrolling=False):
    x = np.frombuffer(pcm, dtype=np.int16).astype("f")
    if len(x) < 8000:
        raise ValueError("Скажите фразу целиком.")
    if enrolling and np.max(np.abs(x)) <= 2:
        raise ValueError("Нет сигнала. Проверьте клавишу с перечёркнутым микрофоном и вход звука Windows.")
    frames = np.lib.stride_tricks.sliding_window_view(x, 400)[::160].copy()
    frames -= frames.mean(axis=1, keepdims=True)
    levels = np.sqrt(np.mean(frames ** 2, axis=1))
    speech = np.flatnonzero(levels > max(15, np.percentile(levels, 95) * 0.12))
    if len(speech) < (110 if enrolling else 30):
        raise ValueError("Слишком мало речи. Говорите чуть дольше или подойдите ближе.")
    frames = frames[max(0, speech[0]-5):speech[-1]+6]
    frames[:, 1:] -= 0.97 * frames[:, :-1]
    frames[:, 0] *= 0.03
    frames *= np.hanning(400) ** 0.85
    power = (np.abs(np.fft.rfft(frames, n=512)) ** 2).astype("f")
    features = np.log(np.maximum(power @ _mel_bank(), np.finfo("f").eps))
    features -= features.mean(axis=0)
    return _unit(_model().run(["embs"], {"feats": features[None]})[0][0])


# Профиль — один вектор, и на одних и тех же словах он даёт хозяину то 0,60, то 0,29 (расстояние, интонация).
# Если Whisper ясно расслышал «Джарвис» в начале, для обычной команды хватает и этого порога.
SOFT_SIMILARITY = float(config._env("JARVIS_SPEAKER_SOFT", "0.25") or 0.25)


LEARN_FROM = 0.50   # учимся только на фразах, которые и без уточнения узнаны с запасом, иначе профиль уплывёт к чужому
LEARN_SECONDS = 1.5
LEARN_KEEP = 40
_learning = threading.Lock()


def _learned_file():
    return config.SPEAKER_PROFILE.with_name(config.SPEAKER_PROFILE.stem + "_learned.npy")


def _learned():
    try:
        vectors = np.load(_learned_file(), allow_pickle=False)
        return vectors if vectors.ndim == 2 and vectors.shape[1] == 256 and np.isfinite(vectors).all() else None
    except (OSError, ValueError):
        return None


def _similarity(sample) -> tuple[float, float]:
    """Сходство с записанным профилем и с уточнённым."""
    base = _unit(np.load(config.SPEAKER_PROFILE, allow_pickle=False))
    vectors = _learned()
    best = base if vectors is None or len(vectors) < 5 else _unit(base + _unit(vectors.mean(axis=0)))
    return float(base @ sample), float(best @ sample)


def _learn(sample) -> None:
    with _learning:
        vectors = _learned()
        vectors = sample[None] if vectors is None else np.vstack([vectors, sample])[-LEARN_KEEP:]
        tmp = _learned_file().with_suffix(".tmp")
        with tmp.open("wb") as f:
            np.save(f, vectors.astype("f"), allow_pickle=False)
        tmp.replace(_learned_file())


def plausible(pcm: bytes) -> bool:
    """Похоже на хозяина, но без уверенности. Только вместе с расслышанным именем и не для опасных команд."""
    if not config.SPEAKER_PROFILE.exists():
        return False
    try:
        return _similarity(embedding(pcm))[1] >= SOFT_SIMILARITY
    except Exception:  # noqa: BLE001
        return False


def accepts(pcm: bytes) -> bool:
    if not config.SPEAKER_PROFILE.exists():
        return True
    try:
        sample = embedding(pcm)
        base, score = _similarity(sample)
    except Exception as exc:
        log.warning("Голос не подтверждён (%s: %s), длина %.1f с", type(exc).__name__, exc, len(pcm) / 32000)
        _keep_rejected(pcm)
        return False
    ok = score >= MIN_SIMILARITY
    log.info("Сходство голоса с профилем %.2f (порог %.2f) — %s", score, MIN_SIMILARITY, "да" if ok else "нет")
    if not ok:
        _keep_rejected(pcm)
    elif base >= LEARN_FROM and len(pcm) >= LEARN_SECONDS * 32000:
        try:
            _learn(sample)
        except OSError as exc:
            log.warning("Профиль голоса не уточнён: %s", exc)
    return ok


def _keep_rejected(pcm: bytes) -> None:
    """Последние 10 отклонённых фраз — в debug_audio, чтобы разобрать, почему голос не узнан."""
    if not config.DEBUG_AUDIO:
        return
    try:
        import wave

        folder = config.BASE_DIR / "debug_audio"
        folder.mkdir(exist_ok=True)
        with wave.open(str(folder / f"{time.strftime('%H%M%S')}_rejected.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(pcm)
        for old in sorted(folder.glob("*_rejected.wav"), key=lambda f: f.stat().st_mtime)[:-10]:
            old.unlink()
    except Exception:  # noqa: BLE001
        pass


class Enrollment:
    """Три отдельных образца. Сохраняем только после удачной проверки всех трёх."""

    def __init__(self):
        self._samples = []
        self._until = 0
        self._lock = threading.Lock()

    def request(self, step: int, record) -> dict:
        if not self._lock.acquire(blocking=False):
            return {"error": "Запись уже идёт."}
        try:
            if step == -1:
                config.SPEAKER_PROFILE.unlink(missing_ok=True)
                _learned_file().unlink(missing_ok=True)
                self._samples.clear()
                return {"ok": True}
            if step == 0 or time.monotonic() > self._until:
                self._samples.clear()
            if step != len(self._samples) or step not in (0, 1, 2):
                return {"error": "Начните запись заново.", "reset": True}
            if not config.SPEAKER_MODEL.is_file():
                return {"error": "Нет WeSpeaker. Запустите setup.ps1."}
            sample = embedding(record(), enrolling=True)
            if self._samples and any(v @ sample < MIN_SIMILARITY for v in self._samples):
                return {"error": "Голос отличается. Повторите без музыки и посторонних звуков."}
            if step == 2:
                dest = config.SPEAKER_PROFILE
                tmp = dest.with_suffix(".tmp")
                try:
                    with tmp.open("wb") as f:
                        np.save(f, _unit(np.mean([*self._samples, sample], axis=0)), allow_pickle=False)
                    tmp.replace(dest)
                    _learned_file().unlink(missing_ok=True)  # уточнение относилось к прежнему профилю
                finally:
                    tmp.unlink(missing_ok=True)
                self._samples.clear()
            else:
                self._samples.append(sample)
                self._until = time.monotonic() + 120
            return {"ok": True}
        except ValueError as exc:
            return {"error": str(exc)}
        except Exception:
            log.exception("Ошибка создания голосового профиля")
            return {"error": "Не удалось записать профиль. Проверьте микрофон и модель."}
        finally:
            self._lock.release()
