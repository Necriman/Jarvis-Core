"""Свой ИИ по ключу: помогает, когда Qwen не справилась. Без ключа ничего никуда не уходит.

Ключ лежит в защищённом хранилище системы. Экран, файлы и история окна не отправляются, только сама фраза
и короткий контекст беседы. Действия выбираются из того же закрытого списка, что и у Qwen."""
import json
import logging
import re
import threading
import time

import bot_vault
import common
import config
import outside
from outside import Failed

log = logging.getLogger("jarvis.own_ai")
PROVIDERS = {  # название, адрес, где взять ключ
    "openai": ("OpenAI (ChatGPT)", "https://api.openai.com/v1", "https://platform.openai.com/api-keys"),
    "anthropic": ("Anthropic (Claude)", "https://api.anthropic.com/v1", "https://platform.claude.com/settings/keys"),
    "gemini": ("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "https://aistudio.google.com/apikey"),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1", "https://openrouter.ai/keys"),
    "groq": ("Groq", "https://api.groq.com/openai/v1", "https://console.groq.com/keys"),
    "deepseek": ("DeepSeek", "https://api.deepseek.com/v1", "https://platform.deepseek.com/api_keys"),
    "mistral": ("Mistral", "https://api.mistral.ai/v1", "https://console.mistral.ai/api-keys"),
    "custom": ("Другой, совместимый с OpenAI", "", ""),
}
MODES = {"help": "Если Qwen не справилась", "always": "Всегда сначала он"}
LIMIT = 100  # запросов в сутки, чтобы ошибка не потратила деньги хозяина
USAGE = config.BASE_DIR / "own_ai_usage.json"
SYSTEM = ("Ты Джарвис, голосовой помощник на компьютере. Ответь по-русски, кратко, точно и без разметки. Вопрос может быть "
          "на русском, английском или узбекском. Если не уверен в факте, скажи об этом. Не пиши, что выполнил действие: "
          "действиями занимается программа.")
NOT_CHAT = re.compile(r"embed|whisper|tts|dall|image|audio|moderation|realtime|transcri|sora|guard|rerank|ocr|speech|video|veo|imagen", re.I)
ASK = re.compile(r"(?:спроси|узнай) (?:у )?(?:мо(?:й|его)|сво(?:й|его)|умн(?:ый|ого)|больш(?:ой|ого)) (?:ии|ai|и и|нейросет\w*)[\s,:—-]+(.+)", re.I | re.S)
_lock = threading.RLock()
_settings = None
problem = ""  # что не так с последним запросом: покажет страница подключений


def _load() -> dict:
    global _settings
    with _lock:
        if _settings is None:
            try:
                _settings = bot_vault.vault("load", name="own-ai") or {}
            except Exception:  # noqa: BLE001
                log.warning("Не удалось прочитать ключ своего ИИ")
                return {}
        return _settings


def _store(settings: dict) -> None:
    global _settings
    with _lock:
        bot_vault.vault("save" if settings else "clear", settings or None, name="own-ai")
        _settings = settings


def ready() -> bool:
    s = _load()
    return bool(s.get("key") and s.get("model"))


def always() -> bool:
    return ready() and _load().get("mode") == "always"


def state() -> dict:
    """Для страницы настроек. Самого ключа здесь нет."""
    s = _load()
    return {"ready": ready(), "provider": s.get("provider", ""), "model": s.get("model", ""), "mode": s.get("mode", "help"),
            "limit": s.get("limit", LIMIT), "used": _used(), "base": s.get("base", "") if s.get("provider") == "custom" else "",
            "problem": problem, "providers": {k: {"name": v[0], "keys": v[2]} for k, v in PROVIDERS.items()}, "modes": MODES}


# ---------- запросы ----------

def _used() -> int:
    data = common.load_json(USAGE, {})
    return data.get("count", 0) if data.get("day") == time.strftime("%Y-%m-%d") else 0


def _spend(limit: int) -> None:
    with _lock:
        used = _used()
        if used >= limit:
            raise Failed(f"На сегодня исчерпан лимит своего ИИ: {limit}. Его можно изменить на странице подключений.")
        common.save_json(USAGE, {"day": time.strftime("%Y-%m-%d"), "count": used + 1})


def _call(s: dict, path: str, body, text: str, timeout: float):
    claude = s["provider"] == "anthropic"
    headers = {"x-api-key": s["key"], "anthropic-version": "2023-06-01"} if claude else {"Authorization": "Bearer " + s["key"]}
    status, _, raw = outside.request(s["base"].rstrip("/") + path, kind="Свой ИИ", text=text, body=body, headers=headers, timeout=timeout)
    if status == 400 and path == "/models":
        status = 401  # Gemini так отвечает на неверный ключ
    if status != 200:
        raise Failed({400: "Сервис не принял запрос. Попробуйте другую модель.", 401: "Ключ не подошёл. Проверьте его.",
                      402: "На счёте сервиса закончились деньги.", 403: "Сервис отказал: у ключа нет доступа или страна не поддерживается.",
                      404: "Такой модели или адреса у сервиса нет.", 429: "Сервис просит подождать или на счёте закончилась квота."}.get(
                          status, f"Сервис не ответил как надо (код {status})."))
    try:
        return json.loads(raw)
    except ValueError:
        raise Failed("Сервис ответил непонятно. Проверьте адрес.") from None


def _complete(s: dict, system: str, messages: list, text: str, timeout: float, room: int) -> str:
    if s["provider"] == "anthropic":
        got = _call(s, "/messages", {"model": s["model"], "max_tokens": room, "system": system, "messages": messages}, text, timeout)
        parts = [b.get("text", "") for b in got.get("content", []) if b.get("type") == "text"]
    else:
        # Новые модели OpenAI понимают только это имя, остальные сервисы — прежнее
        name = "max_completion_tokens" if s["provider"] == "openai" else "max_tokens"
        got = _call(s, "/chat/completions", {"model": s["model"], name: room,
                                             "messages": [{"role": "system", "content": system}, *messages]}, text, timeout)
        content = ((got.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        parts = [content] if isinstance(content, str) else [p.get("text", "") for p in content if isinstance(p, dict)]
    answer = "".join(parts).strip()
    # Рассуждения некоторых моделей приходят вместе с ответом
    return re.sub(r"<think>.*?</think>", "", answer, flags=re.S).strip()


def _guarded(system, messages, text, timeout, room) -> str:
    global problem
    s = _load()
    if not ready():
        raise Failed("Свой ИИ не подключён.")
    try:
        _spend(s.get("limit", LIMIT))
        started = time.monotonic()
        answer = _complete(s, system, messages, text, timeout, room)
        log.info("Свой ИИ %s ответил за %.1f с", s["provider"], time.monotonic() - started)
        problem = "" if answer else "Модель прислала пустой ответ. Выберите другую."
        return answer
    except Failed as exc:
        problem = str(exc)
        log.warning("Свой ИИ: %s", exc)
        raise


_history = {}


def reset(channel: str) -> None:
    _history.pop(channel, None)


def ask(channel: str, text: str) -> str | None:
    """Ответ словами. None — не вышло, причина в problem."""
    at, past = _history.get(channel, (0, []))
    if time.monotonic() - at > 180:
        past = []
    messages = [*past, {"role": "user", "content": text[:2000]}]
    try:
        answer = _guarded(SYSTEM, messages, text, 30, 1500)
    except Failed:
        return None
    if answer:
        _history[channel] = time.monotonic(), [*past[-4:], messages[-1], {"role": "assistant", "content": answer[:800]}]
    return answer or None


def choose(prompt: str, text: str, schema: dict) -> dict:
    """Ответ по схеме JSON: выбор действия из списка. Схему описываем словами, её понимают все сервисы."""
    system = f"{prompt}\n\nОтветь только одним объектом JSON по этой схеме, без пояснений:\n{json.dumps(schema, ensure_ascii=False)}"
    answer = _guarded(system, [{"role": "user", "content": text}], text, 25, 1500)
    start, end = answer.find("{"), answer.rfind("}")
    try:
        data = json.loads(answer[start:end + 1])
    except ValueError:
        data = None
    if not isinstance(data, dict) or any(k not in data for k in schema.get("required", [])):
        raise Failed("Модель ответила не по форме.")
    return data


# ---------- подключение ----------

def _candidate(provider: str, key: str, base: str) -> dict:
    if provider not in PROVIDERS:
        raise Failed("Выберите сервис.")
    old = _load()
    key = key.strip() or (old.get("key", "") if old.get("provider") == provider else "")
    address = outside.check(base) if provider == "custom" else PROVIDERS[provider][1]
    # Сохранённый ключ не уходит на другой адрес: новый адрес — новый ключ
    if provider == "custom" and old.get("provider") == "custom" and old.get("base") != address and key == old.get("key"):
        key = ""
    if not key and provider == "custom" and address.startswith("http://"):
        key = "local"  # программам на своём компьютере ключ обычно не нужен
    if not re.fullmatch(r"[\x21-\x7e]{4,400}", key) and key != "local":
        raise Failed("Вставьте ключ API целиком, без пробелов.")
    return {"provider": provider, "base": address, "key": key}


def models(provider: str, key: str, base: str = "") -> list[str]:
    """Проверить ключ и показать, какие модели он открывает."""
    got = _call(_candidate(provider, key, base), "/models", None, "Список моделей", 20)
    names = [str(m.get("id", "")).removeprefix("models/") for m in got.get("data", []) if isinstance(m, dict)]
    names = [n for n in names if n and not NOT_CHAT.search(n)]
    if not names:
        raise Failed("Сервис не показал ни одной модели.")
    return names[:400]


def connect(provider: str, key: str, base: str, model: str, mode: str, limit) -> str:
    s = _candidate(provider, key, base)
    if not re.fullmatch(r"[\w.:/@+-]{1,120}", model.strip()):
        raise Failed("Выберите модель.")
    if mode not in MODES or type(limit) is not int or not 1 <= limit <= 5000:
        raise Failed("Лимит — от 1 до 5000 запросов в сутки.")
    s.update(model=model.strip(), mode=mode, limit=limit)
    if not _complete(s, "Ответь одним словом.", [{"role": "user", "content": "Готов?"}], "Проверка связи", 30, 1000):
        raise Failed("Модель прислала пустой ответ. Выберите другую.")
    _store(s)
    global problem
    problem = ""
    return f"{PROVIDERS[provider][0]} подключён, модель {s['model']} отвечает."


def forget() -> str:
    _store({})
    _history.clear()
    return "Ключ удалён с этого компьютера."
