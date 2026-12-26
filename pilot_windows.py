"""Windows UI Automation для Пилота. Координаты не принимаются от модели."""
import asyncio
import base64
import ctypes as c
from ctypes import wintypes as w
import io
from pathlib import Path
import time
import threading
from urllib.parse import urlencode
import webbrowser

import screen_reader
import tools
from pilot import BLOCKED, RESTRICTED, Halt, Item, View, calculator, launch, signature, target

user = c.WinDLL("user32", use_last_error=True)
kernel = c.WinDLL("kernel32", use_last_error=True)
user.GetForegroundWindow.restype = w.HWND
user.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
user.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
user.GetWindowRect.argtypes = [w.HWND, c.POINTER(w.RECT)]
user.WindowFromPoint.argtypes = [w.POINT]
user.WindowFromPoint.restype = w.HWND
user.GetAncestor.argtypes = [w.HWND, w.UINT]
user.GetAncestor.restype = w.HWND
kernel.OpenProcess.restype = w.HANDLE
kernel.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD)]
kernel.CloseHandle.argtypes = [w.HANDLE]
ROLES = ("Button Edit ComboBox CheckBox Hyperlink ListItem MenuItem RadioButton TabItem Text TreeItem "
         "DataItem Document SplitButton Slider Image").split()


def _window(hwnd):
    if not hwnd:
        raise Halt("Нет активного окна.")
    pid = w.DWORD()
    user.GetWindowThreadProcessId(hwnd, c.byref(pid))
    handle = kernel.OpenProcess(0x1000, False, pid.value)
    if not handle:
        raise Halt("Windows не разрешает доступ к этому окну.")
    try:
        path, size = c.create_unicode_buffer(2048), w.DWORD(2048)
        if not kernel.QueryFullProcessImageNameW(handle, 0, path, c.byref(size)):
            raise Halt("Не удалось проверить активное приложение.")
    finally:
        kernel.CloseHandle(handle)
    title = c.create_unicode_buffer(512)
    user.GetWindowTextW(hwnd, title, len(title))
    return hwnd, pid.value, Path(path.value).stem.lower(), title.value


def _cursor():
    pt = w.POINT()
    if not user.GetCursorPos(c.byref(pt)):
        raise Halt("Рабочий стол недоступен.")
    return pt.x, pt.y


class Keyboard(c.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", c.c_size_t)]


class Mouse(c.Structure):
    _fields_ = [("x", w.LONG), ("y", w.LONG), ("data", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("extra", c.c_size_t)]


class Data(c.Union):
    _fields_ = [("key", Keyboard), ("mouse", Mouse)]


class Input(c.Structure):
    _fields_ = [("type", w.DWORD), ("data", Data)]


def _send(packets):
    array = (Input * len(packets))(*packets)
    if user.SendInput(len(packets), array, c.sizeof(Input)) != len(packets):
        raise Halt("Windows не разрешила ввод. Проверьте окно.")


def _unicode(text, before):
    # KEYEVENTF_UNICODE, без подмены буфера обмена, раскладки или отправки Enter.
    for i in range(0, len(text), 24):
        before()
        packets = []
        for unit in memoryview(text[i:i+24].encode("utf-16-le")).cast("H"):
            for flags in (4, 6):
                packets.append(Input(1, Data(key=Keyboard(0, unit, flags))))
        _send(packets)


def _mods_down():
    return any(user.GetAsyncKeyState(key) & 0x8000 for key in (1, 2, 16, 17, 18, 91, 92))


class Windows:
    def __enter__(self):
        import comtypes
        import comtypes.client as client

        comtypes.CoInitialize()
        try:
            self.u = client.GetModule("UIAutomationCore.dll")
            self.ui = client.CreateObject(self.u.CUIAutomation8, interface=self.u.IUIAutomation2)
            self.ui.ConnectionTimeout = 1500
            self.ui.TransactionTimeout = 1800
            self.roles = {getattr(self.u, f"UIA_{name}ControlTypeId"): name for name in ROLES}
            self.cache = self.ui.CreateCacheRequest()
            for prop in ("Name", "ControlType", "IsEnabled", "IsOffscreen", "IsPassword",
                         "HasKeyboardFocus", "BoundingRectangle", "AutomationId"):
                self.cache.AddProperty(getattr(self.u, f"UIA_{prop}PropertyId"))
            self.visible = self.ui.CreatePropertyCondition(self.u.UIA_IsOffscreenPropertyId, False)
            self.pointer = _cursor()
            self.cancelled = threading.Event()
            self.finished = threading.Event()
            threading.Thread(target=self._watch_escape, name="pilot-escape", daemon=True).start()
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        import comtypes

        if hasattr(self, "finished"):
            self.finished.set()
        self.cache = self.visible = self.ui = None
        comtypes.CoUninitialize()

    def _watch_escape(self):
        while not self.finished.wait(.025):
            if user.GetAsyncKeyState(27) & 0x8000:
                self.cancelled.set()
                return

    def interrupted(self):
        x, y = _cursor()
        return self.cancelled.is_set() or abs(x-self.pointer[0]) + abs(y-self.pointer[1]) > 40

    def foreground(self):
        return user.GetForegroundWindow()

    def _controls(self, hwnd):
        root = self.ui.ElementFromHandle(hwnd)
        elements = root.FindAllBuildCache(self.u.TreeScope_Descendants, self.visible, self.cache)
        items = []
        protected = False
        edit_text = ""
        for i in range(min(800, elements.Length)):
            el = elements.GetElement(i)
            role = self.roles.get(el.CachedControlType)
            if el.CachedIsPassword:
                protected = True
                continue
            if not role or el.CachedIsOffscreen or not el.CachedIsEnabled:
                continue
            r = el.CachedBoundingRectangle
            if r.right <= r.left or r.bottom <= r.top:
                continue
            label = " ".join((el.CachedName or "").split())[:140]
            if BLOCKED.search(label):
                protected = True
                continue
            aid = (el.CachedAutomationId or "")[:80]
            focused = bool(el.CachedHasKeyboardFocus)
            if not label and role == "Text":
                continue
            if focused and role in ("Edit", "Document", "ComboBox"):
                try:
                    p = el.GetCurrentPattern(self.u.UIA_ValuePatternId)
                    if p:
                        edit_text = p.QueryInterface(self.u.IUIAutomationValuePattern).CurrentValue[-2048:]
                    else:
                        p = el.GetCurrentPattern(self.u.UIA_TextPatternId)
                        if p:
                            edit_text = p.QueryInterface(self.u.IUIAutomationTextPattern).DocumentRange.GetText(4096)
                except Exception:
                    pass
            items.append(Item(role, label or aid, (r.left, r.top, r.right, r.bottom), aid, focused))
        return items, protected, edit_text

    def _visual(self, hwnd, items):
        """Только область активного окна. OCR даёт дополнительные адресуемые строки."""
        import mss
        from PIL import Image, ImageDraw

        rect = w.RECT()
        if not user.GetWindowRect(hwnd, c.byref(rect)):
            raise Halt("Не вижу границы окна.")
        with mss.mss() as sct:
            bounds = sct.monitors[0]
            x, y = max(rect.left, bounds["left"]), max(rect.top, bounds["top"])
            x2 = min(rect.right, bounds["left"] + bounds["width"])
            y2 = min(rect.bottom, bounds["top"] + bounds["height"])
            shot = sct.grab((x, y, x2, y2))
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        png = io.BytesIO()
        img.save(png, "PNG", compress_level=1)
        try:
            lines = asyncio.run(screen_reader.read_png(png.getvalue(), boxes=True))
        except Exception:
            lines = []
        labels = {it.label.casefold() for it in items}
        for line in lines[:80]:
            text = " ".join(word for word, _ in line)
            if not text or text.casefold() in labels or BLOCKED.search(text):
                continue
            box = (x + int(min(r.x for _, r in line)), y + int(min(r.y for _, r in line)),
                   x + int(max(r.x+r.width for _, r in line)), y + int(max(r.y+r.height for _, r in line)))
            items.append(Item("OCR", text[:120], box))
        ratio = min(1, 960 / max(img.size))
        img.thumbnail((960, 960), Image.Resampling.BILINEAR)
        draw = ImageDraw.Draw(img)
        for index, item in enumerate(items[:100], 1):
            if item.role in {"Text", "Document"}:
                continue
            left, top = item.box[:2]
            pos = ((left-x)*ratio, max(0, (top-y)*ratio-9))
            draw.rectangle(draw.textbbox(pos, str(index)), fill="#123580")
            draw.text(pos, str(index), fill="white")
        data = io.BytesIO()
        img.save(data, "JPEG", quality=82)
        return base64.b64encode(data.getvalue()).decode("ascii")

    def view(self, visual=False):
        key = _window(self.foreground())
        hwnd, _, app, title = key
        if RESTRICTED.search(app) or RESTRICTED.search(title) or BLOCKED.search(title):
            return View(*key, protected=True)
        items, protected, edit_text = self._controls(hwnd)
        picture = self._visual(hwnd, items) if not protected and (visual or not items) else ""
        if self.foreground() != hwnd:
            raise Halt("Во время чтения сменилось окно. Остановился.")
        return View(*key, tuple(items), picture, protected, edit_text)

    def _mouse(self, view, step, item, guard):
        left, top, right, bottom = item.box
        x, y = (left+right)//2, (top+bottom)//2
        def verify():
            guard()
            under = user.WindowFromPoint(w.POINT(x, y))
            if (self.foreground() != view.hwnd or user.GetAncestor(under, 2) != view.hwnd or _mods_down()):
                raise Halt("Цель перекрыта или окно сменилось. Остановился.")
        verify()
        if item.role != "OCR":
            # В одном окне может появиться всплывающее меню поверх прежней кнопки.
            hit = self.ui.ElementFromPoint(w.POINT(x, y))
            for _ in range(6):
                if not hit or hit.CurrentIsPassword:
                    break
                rect = hit.CurrentBoundingRectangle
                if ((rect.left, rect.top, rect.right, rect.bottom) == item.box and
                        self.roles.get(hit.CurrentControlType) == item.role and
                        (" ".join((hit.CurrentName or "").split())[:140] or hit.CurrentAutomationId[:80]) == item.label):
                    break
                hit = self.ui.ControlViewWalker.GetParentElement(hit)
            else:
                raise Halt("На месте кнопки появился другой элемент.")
            if not hit or hit.CurrentIsPassword:
                raise Halt("Не удалось проверить элемент в точке клика.")
        verify()
        if not tools.point_cursor(x, y):
            raise Halt("Не удалось навести курсор.")
        self.pointer = x, y
        if step.action == "point":
            return
        verify()
        if _cursor() != self.pointer:
            raise Halt("Курсор сместился. Остановился.")
        flags = (8, 16) if step.action == "right" else (2, 4)
        packets = [Input(0, Data(mouse=Mouse(0, 0, 0, flag))) for flag in flags]
        _send(packets * (2 if step.action == "double" else 1))

    def _open(self, step, guard):
        a, v = step.action, step.value
        if a == "switch":
            matches = tools._find_windows(v)
            if len(matches) != 1:
                raise Halt("Не нашёл единственное окно с таким именем.")
            hwnd = matches[0]["Handle"]
            guard()
            user.ShowWindow(w.HWND(hwnd), 9)
            user.SetForegroundWindow(w.HWND(hwnd))
            time.sleep(.18)
            if self.foreground() != hwnd:
                raise Halt("Windows не перевела фокус в нужное окно.")
            return
        if a in {"search", "youtube"}:
            url = ("https://www.youtube.com/results?" + urlencode({"search_query":v}) if a == "youtube"
                   else "https://www.google.com/search?" + urlencode({"q":v}))
        else:
            kind, name = launch(v)
            if kind == "app":
                if not tools.find_app(name):
                    raise Halt("Приложение не найдено в меню Пуск.")
                guard()
                tools._open_app(name)
                return
            if kind == "folder":
                guard()
                if tools._open_path(name).startswith("Путь не найден"):
                    raise Halt("Не нашёл папку.")
                return
            url = "https://" + name
        guard()
        if not webbrowser.open(url):
            raise Halt("Браузер не открыл страницу.")

    def _input(self, view, step, guard):
        def ensure():
            guard()
            if _window(self.foreground())[:3] != view.key[:3] or _mods_down():
                raise Halt("Сменилось окно или нажата клавиша. Остановился.")
            focused = self.ui.GetFocusedElement()
            if not focused or focused.CurrentIsPassword:
                raise Halt("Нет безопасного поля ввода.")
            if step.action == "type":
                r = focused.CurrentBoundingRectangle
                if (self.roles.get(focused.CurrentControlType) != view.focus.role or
                        (r.left, r.top, r.right, r.bottom) != view.focus.box):
                    raise Halt("Фокус ввода переместился.")

        if step.action == "type":
            _unicode(step.value, ensure)
        elif step.action == "calculate" and calculator(view):
            import pyautogui
            keys = {"+":"add", "-":"subtract", "*":"multiply", "/":"divide"}
            for key in ["delete", *(keys.get(ch, ch) for ch in step.value), "enter"]:
                ensure()
                pyautogui.press(key, _pause=False)
        elif step.action in ("press", "scroll"):
            import pyautogui
            ensure()
            key = "page" + step.value if step.action == "scroll" else step.value
            pyautogui.hotkey(*key.split("+"), _pause=False)
        else:
            raise Halt("Неизвестный способ ввода.")

    def act(self, view, step, guard):
        # Обновляем дерево после планирования, в том числе после ответа на подтверждение.
        current = self.view(bool(view.image))
        if signature(current, step) != signature(view, step):
            raise Halt("Цель изменилась во время планирования. Остановился.")
        guard()
        if step.action in ("open", "switch", "search", "youtube"):
            self._open(step, guard)
            end = time.monotonic() + 3.5
            while time.monotonic() < end:
                guard()
                if self.foreground() and _window(self.foreground()) != view.key:
                    break
                time.sleep(.1)
        elif item := target(current, step):
            self._mouse(current, step, item, guard)
        else:
            self._input(current, step, guard)
