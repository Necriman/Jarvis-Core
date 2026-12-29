"""Секрет личного бота. DPAPI текущего пользователя Windows или связка ключей Mac."""
import ctypes as c
import json
import os
from pathlib import Path
import sys
import tempfile


def _protect(data, decrypt):
    class Blob(c.Structure):
        _fields_ = [("size", c.c_uint32), ("data", c.c_void_p)]

    buf = c.create_string_buffer(data)
    source = Blob(len(data), c.addressof(buf))
    result = Blob()
    crypt = c.windll.crypt32
    call = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not call(c.byref(source), None, None, None, None, 1, c.byref(result)):
        raise c.WinError()
    try:
        return c.string_at(result.data, result.size)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(result.data))


def _keychain(action, data):
    sec = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
    core = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    service, account = b"Jarvis Core Telegram", b"paired-bot"
    key = (None, len(service), service, len(account), account)
    length, content, item = c.c_uint32(), c.c_void_p(), c.c_void_p()
    status = sec.SecKeychainFindGenericPassword(*key, c.byref(length), c.byref(content), c.byref(item))
    if status == -25300:  # errSecItemNotFound
        if action != "save":
            return None
        status = sec.SecKeychainAddGenericPassword(*key, len(data), data, None)
    elif status == 0:
        try:
            if action == "load":
                return c.string_at(content, length.value)
            if action == "save":
                status = sec.SecKeychainItemModifyAttributesAndData(item, None, len(data), data)
            else:
                status = sec.SecKeychainItemDelete(item)
        finally:
            sec.SecKeychainItemFreeContent(None, content)
            core.CFRelease(item)
    if status:
        raise OSError("Keychain unavailable")


def vault(action, record=None):
    assert action in ("load", "save", "clear")
    data = json.dumps(record).encode()
    if sys.platform == "darwin":
        data = _keychain(action, data)
        return json.loads(data) if data else None
    path = Path(os.environ["LOCALAPPDATA"]) / "Jarvis Core" / "telegram.dpapi"
    if action == "clear":
        path.unlink(missing_ok=True)
    elif action == "load":
        if path.exists():
            return json.loads(_protect(path.read_bytes(), True))
    else:
        path.parent.mkdir(exist_ok=True, parents=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            name = Path(f.name)
            f.write(_protect(data, False))
        try:
            name.replace(path)
        finally:
            name.unlink(missing_ok=True)
