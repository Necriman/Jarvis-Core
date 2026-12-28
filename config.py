"""Настройки локального помощника."""
import os
from pathlib import Path

from dotenv import load_dotenv

# A packaged Mac app must never write data or load configuration inside its signed bundle.
BASE_DIR = (Path(os.environ["JARVIS_DATA_DIR"]) if os.environ.get("JARVIS_DATA_DIR")
            else Path(__file__).resolve().parent)
if os.environ.get("JARVIS_DATA_DIR"):
    BASE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
load_dotenv(BASE_DIR / ".env")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()

USER_TITLE = _env("JARVIS_USER_TITLE", "сэр")
WAKE_WORDS = [w.strip() for w in _env("JARVIS_WAKE_WORDS", "джарвис,жарвис,джарвиз").split(",") if w.strip()]
# Перебивание: «Джарвис» во время его ответа останавливает речь. Пока выключено (1 — включить):
# после его появления Джарвис перестал узнавать голос хозяина, причина проверяется.
BARGE_IN = _env("JARVIS_BARGE_IN", "0") == "1"

# --- Голос (озвучка) ---
# Голос выбирается в приложении (сохраняется в settings.json). Здесь — значение по умолчанию:
VOICE = _env("JARVIS_VOICE", "silero5:eugene_low")

# --- Распознавание речи ---
# На CPU для больших моделей автоматически используется small.
WHISPER_MODEL = _env("JARVIS_WHISPER_MODEL", "large-v3-turbo")
# GPU-модель для команд в микрофон; пусто — использовать основную для всех задач.
WHISPER_QUICK_MODEL = _env("JARVIS_WHISPER_QUICK_MODEL", "large-v3-turbo")
WHISPER_DEVICE = _env("JARVIS_WHISPER_DEVICE", "auto")  # auto / cuda / cpu
VOSK_MODEL_DIR = BASE_DIR / "models" / "vosk-model-small-ru-0.22"
MIC_DEVICE = _env("JARVIS_MIC_DEVICE")  # пусто = микрофон по умолчанию в Windows
FAR_FIELD = _env("JARVIS_FAR_FIELD", "1") != "0"
SPEAKER_PROFILE = BASE_DIR / "speaker_profile.npy"
SPEAKER_MODEL = BASE_DIR / "models" / "voxceleb_resnet34_LM.onnx"
OLLAMA_MODEL = _env("JARVIS_OLLAMA_MODEL", "qwen3.5:2b")
OLLAMA_WARMUP = _env("JARVIS_OLLAMA_WARMUP", "1") == "1"
LOCAL_FIRST = _env("JARVIS_LOCAL_FIRST", "1") == "1"
_keep_alive = _env("JARVIS_OLLAMA_KEEP_ALIVE", "-1")
OLLAMA_KEEP_ALIVE = int(_keep_alive) if _keep_alive in ("-1", "0") else _keep_alive
# сохранять последние 30 фраз с микрофона в папку debug_audio (для разбора ошибок распознавания); 0 — выключить
DEBUG_AUDIO = _env("JARVIS_DEBUG_AUDIO", "0") != "0"

SAMSUNG_TV_IP = _env("JARVIS_TV_IP")
SAMSUNG_TV_MAC = _env("JARVIS_TV_MAC")
LOG_FILE = BASE_DIR / "jarvis.log"
