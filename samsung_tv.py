"""Управление телевизором Samsung (Tizen) по домашней сети.

Кнопки и приложения — через WebSocket-API телевизора (порт 8002). При первом подключении телевизор
показывает запрос «Разрешить», после этого токен хранится в samsung_tv_token.txt.
Точная громкость — через UPnP (порт 9197). Включение из выключенного состояния — Wake-on-LAN.
"""
import base64
import json
import logging
import socket
import ssl
import time
import urllib.error
import urllib.request
from contextlib import contextmanager

import config
import halt

log = logging.getLogger("jarvis.tv")

TOKEN_FILE = config.BASE_DIR / "samsung_tv_token.txt"
CLIENT_NAME = "Jarvis"

APPS = {
    "youtube": "111299001912",
    "netflix": "3201907018807",
    "browser": "3202010022079",  # Samsung Internet (на этой модели нет org.tizen.browser)
    "spotify": "3201606009684",
    "prime": "3201910019365",
}

_ip_cache: str | None = None


# ---------- поиск телевизора ----------

def _info(ip: str, timeout: float = 1.2) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://{ip}:8001/api/v2/", timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _discover(timeout: float = 2.0) -> str | None:
    """Найти телевизор Samsung в сети через SSDP."""
    msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
           "MX: 2\r\nST: urn:samsung.com:device:RemoteControlReceiver:1\r\n\r\n").encode()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        for _ in range(2):
            s.sendto(msg, ("239.255.255.250", 1900))
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                data, (addr, _port) = s.recvfrom(4096)
            except socket.timeout:
                break
            if b"Samsung" in data and _info(addr):
                return addr
    finally:
        s.close()
    return None


def tv_ip() -> str | None:
    global _ip_cache
    for ip in (config.SAMSUNG_TV_IP, _ip_cache):
        if ip and _info(ip):
            _ip_cache = ip
            return ip
    _ip_cache = _discover()
    if _ip_cache:
        log.info("Телевизор найден: %s", _ip_cache)
    return _ip_cache


# ---------- WebSocket ----------

def _token() -> str:
    try:
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return ""


@contextmanager
def _session(ip: str, pair_timeout: float = 30.0):
    from websockets.sync.client import connect

    name = base64.b64encode(CLIENT_NAME.encode()).decode()
    url = f"wss://{ip}:8002/api/v2/channels/samsung.remote.control?name={name}"
    if _token():
        url += f"&token={_token()}"
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # у телевизора самоподписанный сертификат, это локальная сеть
    with connect(url, ssl=ctx, open_timeout=5, max_size=None) as ws:
        # без токена телевизор ждёт нажатия «Разрешить» на экране
        msg = json.loads(ws.recv(timeout=pair_timeout))
        event = msg.get("event")
        if event == "ms.channel.unauthorized":
            raise PermissionError("Телевизор не разрешил подключение")
        if event != "ms.channel.connect":
            raise ConnectionError(f"Неожиданный ответ телевизора: {event}")
        new_token = (msg.get("data") or {}).get("token")
        if new_token and new_token != _token():
            TOKEN_FILE.write_text(new_token, encoding="utf-8")
            log.info("Телевизор разрешил подключение, токен сохранён")
        yield ws


def _send(payloads: list[dict], pause: float = 0.15) -> None:
    ip = tv_ip()
    if not ip:
        raise ConnectionError("телевизор выключен или не в сети")
    with _session(ip) as ws:
        for p in payloads:
            ws.send(json.dumps(p))
            halt.sleep(pause)


def _key(key: str) -> dict:
    return {"method": "ms.remote.control",
            "params": {"Cmd": "Click", "DataOfCmd": key, "Option": "false", "TypeOfRemote": "SendRemoteKey"}}


def pair() -> str:
    """Первое подключение: телевизор покажет запрос, его нужно разрешить пультом."""
    ip = tv_ip()
    if not ip:
        return "Телевизор не найден в сети"
    with _session(ip, pair_timeout=40):
        pass
    return "Подключение к телевизору разрешено"


# ---------- действия ----------

def power_state() -> str:
    """on / standby / off"""
    ip = tv_ip()
    if not ip:
        return "off"
    info = _info(ip) or {}
    return "on" if info.get("device", {}).get("PowerState", "on") == "on" else "standby"


def _wake_on_lan(mac: str) -> None:
    raw = bytes.fromhex(mac.replace(":", "").replace("-", ""))
    packet = b"\xff" * 6 + raw * 16
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    for _ in range(3):
        s.sendto(packet, ("255.255.255.255", 9))
    s.close()


def power(on: bool) -> str:
    state = power_state()
    if on:
        if state == "on":
            return "Телевизор уже включён"
        if state == "standby":
            _send([_key("KEY_POWER")])
            return "Включаю телевизор"
        target = _ip_cache or config.SAMSUNG_TV_IP
        if config.SAMSUNG_TV_MAC and target:
            _wake_on_lan(config.SAMSUNG_TV_MAC)
            for i in range(20):
                halt.sleep(1)
                if i % 5 == 4:
                    _wake_on_lan(config.SAMSUNG_TV_MAC)
                info = _info(target, timeout=1)
                if info:
                    if info.get("device", {}).get("PowerState") == "standby":
                        _send([_key("KEY_POWER")])
                    return "Включаю телевизор"
        return ("Телевизор не отвечает по сети. Включите на нём: Настройки → Общие → Диспетчер внешних "
                "устройств → «Включение с мобильного устройства», тогда Джарвис сможет его будить")
    if state != "on":
        return "Телевизор уже выключен"
    _send([_key("KEY_POWER")])
    return "Выключаю телевизор"


def press(keys: list[str]) -> str:
    _send([_key(k if k.startswith("KEY_") else f"KEY_{k.upper()}") for k in keys])
    return "Нажал: " + ", ".join(keys)


def _upnp(action: str, args: str, service: str = "RenderingControl") -> str:
    ip = tv_ip()
    if not ip:
        raise ConnectionError("телевизор выключен или не в сети")
    if service == "RenderingControl":
        args = f"<Channel>Master</Channel>{args}"
    body = ('<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{action} xmlns:u="urn:schemas-upnp-org:service:{service}:1">'
            f'<InstanceID>0</InstanceID>{args}</u:{action}></s:Body></s:Envelope>')
    req = urllib.request.Request(
        f"http://{ip}:9197/upnp/control/{service}1", data=body.encode(), method="POST",
        headers={"Content-Type": 'text/xml; charset="utf-8"',
                 "SOAPACTION": f'"urn:schemas-upnp-org:service:{service}:1#{action}"'})
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.read().decode("utf-8", "replace")


def show_image(url: str, title: str = "Jarvis") -> str:
    """Показать картинку на весь экран встроенным просмотрщиком фото (DLNA). Телевизор сам скачает её по url."""
    from xml.sax.saxutils import escape

    didl = ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/"><item id="1" parentID="0" restricted="1">'
            f'<dc:title>{escape(title)}</dc:title><upnp:class>object.item.imageItem.photo</upnp:class>'
            f'<res protocolInfo="http-get:*:image/png:*">{escape(url)}</res></item></DIDL-Lite>')
    try:  # пока показывается прошлая картинка, новую телевизор не принимает (ошибка 500)
        _upnp("Stop", "", service="AVTransport")
        halt.sleep(1)
    except Exception:  # noqa: BLE001
        pass
    _upnp("SetAVTransportURI", f"<CurrentURI>{escape(url)}</CurrentURI><CurrentURIMetaData>{escape(didl)}"
          "</CurrentURIMetaData>", service="AVTransport")
    _upnp("Play", "<Speed>1</Speed>", service="AVTransport")
    return "Показываю на телевизоре"


def set_volume(percent: int) -> str:
    percent = max(0, min(100, int(percent)))
    _upnp("SetVolume", f"<DesiredVolume>{percent}</DesiredVolume>")
    return f"Громкость телевизора {percent}"


def get_volume() -> int | None:
    import re

    try:
        m = re.search(r"<CurrentVolume>(\d+)</CurrentVolume>", _upnp("GetVolume", ""))
        return int(m.group(1)) if m else None
    except Exception:  # noqa: BLE001
        return None


def open_app(app: str) -> str:
    """Запустить приложение. Этот телевизор игнорирует запуск через WebSocket (ed.apps.launch),
    поэтому — через REST. Передать адрес странице браузера так нельзя: для картинок есть show_image."""
    app_id = APPS.get(app.lower().strip(), app)
    ip = tv_ip()
    if not ip:
        raise ConnectionError("Телевизор не найден в сети")
    req = urllib.request.Request(f"http://{ip}:8001/api/v2/applications/{app_id}", method="POST", data=b"")
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return f"На телевизоре нет приложения {app}. Есть: {', '.join(APPS)}"
        raise
    names = {"youtube": "Ютуб", "netflix": "Нетфликс", "spotify": "Спотифай", "browser": "браузер", "prime": "Прайм"}
    return f"Открываю {names.get(app.lower().strip(), app)} на телевизоре"  # кириллицей — синтезатор не читает латиницу


def status() -> str:
    ip = tv_ip()
    if not ip:
        return "Телевизор не в сети"
    dev = (_info(ip) or {}).get("device", {})
    vol = get_volume()
    return (f"Телевизор {dev.get('modelName', 'Samsung')}: {power_state()}, "
            f"сеть {dev.get('networkType', '?')}, IP {ip}" + (f", громкость {vol}" if vol is not None else ""))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("Смотрите на телевизор: нажмите «Разрешить» пультом...")
    print(pair())
    print(status())
