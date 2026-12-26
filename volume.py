"""Громкость Windows: узнать, поставить точно, выключить звук. Без нажатий клавиш, поэтому сразу и без ползунка на экране."""
import contextlib
from ctypes import POINTER, c_float, c_void_p, cast
from ctypes.wintypes import BOOL, DWORD, UINT

import comtypes
from comtypes import COMMETHOD, GUID, HRESULT, IUnknown


class _Volume(IUnknown):
    """IAudioEndpointVolume. Порядок методов — часть договора с Windows: лишние для нас тоже перечислены."""
    _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
    _methods_ = [
        COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], c_void_p, "notify")),
        COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], c_void_p, "notify")),
        COMMETHOD([], HRESULT, "GetChannelCount", (["out"], POINTER(UINT), "count")),
        COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], c_float, "db"), (["in"], c_void_p, "context")),
        COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], c_float, "level"), (["in"], c_void_p, "context")),
        COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], POINTER(c_float), "db")),
        COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(c_float), "level")),
        COMMETHOD([], HRESULT, "SetChannelVolumeLevel", (["in"], UINT, "channel"), (["in"], c_float, "db"),
                  (["in"], c_void_p, "context")),
        COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar", (["in"], UINT, "channel"), (["in"], c_float, "level"),
                  (["in"], c_void_p, "context")),
        COMMETHOD([], HRESULT, "GetChannelVolumeLevel", (["in"], UINT, "channel"), (["out"], POINTER(c_float), "db")),
        COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar", (["in"], UINT, "channel"),
                  (["out"], POINTER(c_float), "level")),
        COMMETHOD([], HRESULT, "SetMute", (["in"], BOOL, "mute"), (["in"], c_void_p, "context")),
        COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(BOOL), "mute")),
    ]


class _Device(IUnknown):
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], DWORD, "context"),
                  (["in"], c_void_p, "params"), (["out"], POINTER(c_void_p), "result")),
    ]


class _Devices(IUnknown):
    _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _methods_ = [
        COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], DWORD, "flow"), (["in"], DWORD, "states"),
                  (["out"], POINTER(c_void_p), "devices")),
        COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], DWORD, "flow"), (["in"], DWORD, "role"),
                  (["out"], POINTER(POINTER(_Device)), "device")),
    ]


@contextlib.contextmanager
def _speakers():
    """Регулятор колонок, которые сейчас выбраны в Windows. Команды приходят из разных потоков, COM нужен в каждом."""
    try:
        comtypes.CoInitialize()
        ours = True
    except OSError:
        ours = False  # в этом потоке COM уже готов в другом режиме, он тоже подходит
    devices = device = control = None
    try:
        devices = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), _Devices)
        device = devices.GetDefaultAudioEndpoint(0, 1)  # воспроизведение, роль «мультимедиа»
        control = cast(device.Activate(_Volume._iid_, comtypes.CLSCTX_ALL, None), POINTER(_Volume))
        yield control
    finally:
        del control, device, devices  # отпустить до CoUninitialize, иначе Python упадёт при сборке мусора
        if ours:
            comtypes.CoUninitialize()


def get() -> int:
    with _speakers() as speakers:
        return round(speakers.GetMasterVolumeLevelScalar() * 100)


def put(percent: int) -> int:
    """Поставить громкость. Выключенный звук при этом включается, как от клавиш на клавиатуре."""
    percent = max(0, min(100, round(percent)))
    with _speakers() as speakers:
        speakers.SetMasterVolumeLevelScalar(percent / 100, None)
        if percent:
            speakers.SetMute(False, None)
    return percent


def shift(delta: int) -> int:
    return put(get() + delta)


def mute(on: bool) -> None:
    with _speakers() as speakers:
        speakers.SetMute(on, None)


def muted() -> bool:
    with _speakers() as speakers:
        return bool(speakers.GetMute())
