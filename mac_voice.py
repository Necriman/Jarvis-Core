"""Голосовые Telegram на Mac. Декодирование в памяти, та же русская модель, что у микрофона."""
import ctypes as c
import io
import json
from pathlib import Path
import sys


def recognize(data):
    import soundfile

    resources = Path(sys.executable).resolve().parents[1]
    with soundfile.SoundFile(io.BytesIO(data)) as audio:
        rate = audio.samplerate
        if (audio.format != "OGG" or audio.channels != 1 or not 16000 <= rate <= 48000
                or not 0 < audio.frames <= 61 * rate):
            raise ValueError("voice format")
        pcm = bytes(audio.buffer_read(frames=61 * rate, dtype="int16"))
    lib = c.CDLL(str(resources.parent / "Frameworks/libvosk.dylib"))
    lib.vosk_model_new.restype = c.c_void_p
    lib.vosk_recognizer_new.restype = c.c_void_p
    lib.vosk_recognizer_final_result.restype = c.c_char_p
    lib.vosk_recognizer_result.restype = c.c_char_p
    lib.vosk_set_log_level(-1)
    model = c.c_void_p(lib.vosk_model_new(bytes(resources / "vosk-model-small-ru-0.22")))
    if not model:
        raise RuntimeError("Vosk")
    try:
        recognizer = c.c_void_p(lib.vosk_recognizer_new(model, c.c_float(rate)))
        if not recognizer:
            raise RuntimeError("Vosk")
        try:
            parts = []
            for index in range(0, len(pcm), 8192):
                chunk = pcm[index:index + 8192]
                rc = lib.vosk_recognizer_accept_waveform(recognizer, chunk, len(chunk))
                if rc < 0:
                    raise RuntimeError("voice")
                if rc:
                    parts.append(json.loads(lib.vosk_recognizer_result(recognizer))["text"])
            parts.append(json.loads(lib.vosk_recognizer_final_result(recognizer))["text"])
            return " ".join(parts).strip()
        finally:
            lib.vosk_recognizer_free(recognizer)
    finally:
        lib.vosk_model_free(model)
