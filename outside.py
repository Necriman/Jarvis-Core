"""Единственная дверь наружу для своего ИИ и коннекторов. Каждый запрос попадает в журнал, который видит хозяин.

Адрес берётся только из настроек, ключ уходит только на этот адрес, перенаправления с ключом не выполняются."""
import http.client
import ipaddress
import json
import socket
import ssl
import threading
import time
from urllib.parse import urljoin, urlsplit

import common
import config
import halt

JOURNAL = config.BASE_DIR / "journal.json"
KEEP = 300
_lock = threading.Lock()


class Failed(Exception):
    """Причину можно показать человеку: ключей и адресов с секретами в ней нет."""


def _local(host: str) -> bool:
    """Свой компьютер или домашняя сеть. Только туда можно без шифрования."""
    try:
        found = {ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    except (OSError, ValueError):
        return False
    return bool(found) and all(ip.is_loopback or ip.is_private or ip.is_link_local for ip in found)


def check(url: str) -> str:
    """Понятный адрес или Failed."""
    url = url.strip().replace("webcal://", "https://", 1)
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port
    except ValueError:
        raise Failed("Адрес написан с ошибкой.") from None
    if not host or parts.username or parts.password or any(c.isspace() or ord(c) < 32 for c in url):
        raise Failed("Адрес написан с ошибкой.")
    if parts.scheme != "https" and not (parts.scheme == "http" and _local(host)):
        raise Failed("Нужен адрес https://. Без шифрования можно только внутри домашней сети.")
    return url


def record(where: str, kind: str, text: str) -> None:
    """kind — что это было, text — какие слова ушли. Ключи сюда не попадают."""
    with _lock:
        items, now = common.load_json(JOURNAL, []), int(time.time())
        entry = {"t": now, "to": where, "kind": kind, "text": " ".join(text.split())[:300], "n": 1}
        for old in items:  # календарь читается каждые десять минут: одна строка со счётчиком, а не сотня одинаковых
            if (old["to"], old["kind"], old["text"]) == (where, kind, entry["text"]) and time.localtime(old["t"])[:3] == time.localtime(now)[:3]:
                entry["n"] = old.get("n", 1) + 1
                items.remove(old)
                break
        items.append(entry)
        common.save_json(JOURNAL, items[-KEEP:])


def journal() -> list:
    with _lock:
        return list(reversed(common.load_json(JOURNAL, [])))


def clear() -> None:
    with _lock:
        common.save_json(JOURNAL, [])


def summary() -> str:
    """Ответ на «что ты отправлял в интернет?»."""
    since = time.time() - 86400
    today = [i for i in journal() if i["t"] >= since]
    if not today:
        return "За сутки я ничего не отправлял: ни за справкой, ни своему ИИ, ни коннекторам. Открытые сайты и Telegram сюда не входят."
    counts = {}
    for item in today:
        counts[item["to"]] = counts.get(item["to"], 0) + item.get("n", 1)
    where = ", ".join(f"{name} — {common.plural(n, 'раз', 'раза', 'раз')}" for name, n in sorted(counts.items(), key=lambda p: -p[1])[:5])
    return f"За сутки: {where}. Что именно, видно в журнале на странице подключений."


def request(url: str, **options) -> tuple[int, dict, bytes]:
    """Чтение по «Джарвис, стоп» бросаем сразу. Отправку доводим до конца: наполовину её не отменить."""
    if options.get("body") is None and not options.get("method"):
        return halt.wait(_request, url, **options)
    halt.check()
    return _request(url, **options)


def _request(url: str, *, kind: str, text: str, body=None, headers=None, timeout: float = 20, limit: int = 2_000_000,
            follow: bool = False, method: str = "") -> tuple[int, dict, bytes]:
    """(код, заголовки, тело). follow — для календарей: их адреса иногда переезжают, а отдельного ключа в запросе нет."""
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    base = {"User-Agent": "voice-assistant/1.0", "Accept": "application/json", **({"Content-Type": "application/json"} if data else {})}
    for _ in range(4 if follow else 1):
        parts = urlsplit(check(url))
        record(parts.hostname, kind, text)
        secure = parts.scheme == "https"
        conn = (http.client.HTTPSConnection(parts.hostname, parts.port, timeout=timeout, context=common.tls())
                if secure else http.client.HTTPConnection(parts.hostname, parts.port, timeout=timeout))
        try:
            path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
            conn.request(method or ("POST" if data else "GET"), path, data, {**base, **(headers or {})})
            response = conn.getresponse()
            found = {k.lower(): v for k, v in response.getheaders()}
            if follow and response.status in (301, 302, 303, 307, 308) and found.get("location"):
                moved = urljoin(url, found["location"])
                if secure and not moved.startswith("https://"):
                    raise Failed("Сервис перенаправляет на незащищённый адрес.")
                url = moved
                continue
            if found.get("content-type", "").startswith("text/event-stream"):
                return response.status, found, _event(response, limit, time.monotonic() + timeout)
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise Failed("Слишком большой ответ.")
            return response.status, found, raw
        except (OSError, http.client.HTTPException, ValueError) as exc:
            if isinstance(exc, ssl.SSLError):
                raise Failed(f"Небезопасное соединение с {parts.hostname}.") from None
            raise Failed(f"Нет связи с {parts.hostname}.") from None
        finally:
            conn.close()
    raise Failed("Адрес всё время перенаправляет в другое место.")


def _event(response, limit: int, until: float) -> bytes:
    """Ответ коннектора потоком: берём первое сообщение с результатом и не ждём, пока сервер закроет соединение."""
    data, size = [], 0
    while time.monotonic() < until and (line := response.readline(limit)):
        size += len(line)
        if size > limit:
            raise Failed("Слишком большой ответ.")
        line = line.decode("utf-8", "replace").rstrip("\r\n")
        if line.startswith("data:"):
            data.append(line[5:].lstrip())
        elif not line and data:
            joined, data = "\n".join(data), []
            try:
                message = json.loads(joined)
            except ValueError:
                continue
            if isinstance(message, dict) and ("result" in message or "error" in message):
                return joined.encode()
    raise Failed("Сервис не прислал ответ.")
