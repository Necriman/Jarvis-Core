"""Compact Windows desktop subtitles that leave keyboard focus in the active app."""

import ctypes
import sys
import tkinter as tk
from ctypes import wintypes
from tkinter import font as tkfont


from desktop_theme import ACCENT, BORDER, FIELD as BACKGROUND, INK as TEXT

# Extended styles apply to Tk's native wrapper window, which owns the z-order.
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_NOACTIVATE = 0x08000000
HWND_TOPMOST = wintypes.HWND(-1)
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SWP_NOOWNERZORDER = 0x0200
MONITOR_DEFAULTTONEAREST = 2


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
    ]


def _native_function(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


class DesktopOverlay:
    def __init__(self, parent):
        self.parent = parent
        self.window = None
        self._visible = False
        self._font_scale = None
        self._placement = None
        self._content = None
        if sys.platform != "win32":
            return

        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        hwnd, boolean = wintypes.HWND, wintypes.BOOL
        integer = ctypes.c_int
        self._foreground = _native_function(user32, "GetForegroundWindow", hwnd)
        self._monitor = _native_function(user32, "MonitorFromWindow", wintypes.HMONITOR, hwnd, wintypes.DWORD)
        self._monitor_info = _native_function(user32, "GetMonitorInfoW", boolean, wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo))
        self._get_style = _native_function(user32, "GetWindowLongW", wintypes.LONG, hwnd, integer)
        self._set_style = _native_function(user32, "SetWindowLongW", wintypes.LONG, hwnd, integer, wintypes.LONG)
        self._position = _native_function(user32, "SetWindowPos", boolean, hwnd, hwnd, integer, integer, integer, integer, wintypes.UINT)
        self._set_region = _native_function(user32, "SetWindowRgn", integer, hwnd, wintypes.HRGN, boolean)
        self._round_region = _native_function(gdi32, "CreateRoundRectRgn", wintypes.HRGN, *([integer] * 6))
        self._delete_region = _native_function(gdi32, "DeleteObject", boolean, wintypes.HGDIOBJ)
        try:
            self._monitor_dpi = _native_function(
                ctypes.windll.shcore, "GetDpiForMonitor", wintypes.LONG, wintypes.HMONITOR, integer,
                ctypes.POINTER(wintypes.UINT), ctypes.POINTER(wintypes.UINT),
            )
        except (AttributeError, OSError):
            self._monitor_dpi = None

        self.window = tk.Toplevel(parent, takefocus=False)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-alpha", 0.0)
        self.window.attributes("-topmost", True)
        self.canvas = tk.Canvas(self.window, bg=BACKGROUND, bd=0, highlightthickness=0, takefocus=False)
        self.canvas.pack(fill="both", expand=True)
        self._border = self.canvas.create_polygon(
            0, 0, 0, 0, 0, 0, outline=BORDER, fill="", smooth=True, splinesteps=16,
        )
        self._stripe = self.canvas.create_line(0, 0, 0, 0, capstyle="round")
        self._role = self.canvas.create_text(0, 0, anchor="nw")
        self._body = self.canvas.create_text(0, 0, anchor="nw", justify="left", fill=TEXT)
        self.role_font = tkfont.Font(self.window, family="Segoe UI", weight="bold")
        self.body_font = tkfont.Font(self.window, family="Segoe UI")
        self.canvas.itemconfigure(self._role, font=self.role_font)
        self.canvas.itemconfigure(self._body, font=self.body_font)
        self.window.update_idletasks()
        self._hwnd = int(self.window.frame(), 16)
        self._disable_activation()

    def _disable_activation(self):
        style = self._get_style(self._hwnd, GWL_EXSTYLE)
        style |= WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT
        self._set_style(self._hwnd, GWL_EXSTYLE, style & ~WS_EX_APPWINDOW)

    def _work_area(self):
        foreground = self._foreground()
        target = self._monitor(foreground, MONITOR_DEFAULTTONEAREST)
        if not target:
            target = self._monitor(self._hwnd, MONITOR_DEFAULTTONEAREST)
        monitor = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
        if not target or not self._monitor_info(target, ctypes.byref(monitor)):
            return (0, 0, self.parent.winfo_screenwidth(), self.parent.winfo_screenheight()), 1.0

        dpi_x, dpi_y = wintypes.UINT(96), wintypes.UINT(96)
        if self._monitor_dpi is not None:
            self._monitor_dpi(target, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
        work = monitor.work
        return (work.left, work.top, work.right, work.bottom), max(0.75, dpi_x.value / 96)

    def _fit(self, text, width, ending=""):
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if self.body_font.measure(text[:middle].rstrip() + ending) <= width:
                low = middle
            else:
                high = middle - 1
        return text[:low].rstrip()

    def _lines(self, text, width):
        if self.body_font.measure(text) <= width:
            return [text]
        fitted = self._fit(text, width)
        end = len(fitted)
        if end == 0:
            return ["…"]
        if text[end:end + 1] not in ("", " ") and " " in fitted:
            end = fitted.rfind(" ")
        first, rest = text[:end], text[end:].lstrip()
        second = rest if self.body_font.measure(rest) <= width else self._fit(rest, width, "…") + "…"
        return [first, second]

    def show(self, role, text, color=None):
        if self.window is None:
            return
        text = " ".join(text.split())
        if not text:
            self.hide()
            return

        (left, top, right, bottom), scale = self._work_area()
        accent = color or ACCENT
        if self._font_scale != scale:
            self.role_font.configure(size=-max(1, round(11 * scale)))
            self.body_font.configure(size=-max(1, round(18 * scale)))
            self._font_scale = scale

        # Use a stable width so partial transcripts don't move along the screen while growing.
        screen_width = right - left
        screen_padding = min(round(20 * scale), screen_width // 10)
        width = min(round(544 * scale), max(1, screen_width - 2 * screen_padding))
        content = (role, text, accent, scale, width)
        if content != self._content:
            self._dimensions = self._paint(role, text, accent, scale, width)
            self._content = content
        height, edge = self._dimensions

        x = left + (right - left - width) // 2
        y = max(top, bottom - height - round(78 * scale))
        placement = (x, y, width, height, edge)
        remap = not self._visible
        if remap or placement != self._placement:
            resize = self._placement is None or placement[2:] != self._placement[2:]
            if resize:
                self.window.geometry(f"{width}x{height}")
            if remap:
                # The first Tk map is transparent until the click-through window is positioned.
                self.window.attributes("-alpha", 0.0)
                self.window.deiconify()
                self._disable_activation()
            if remap or resize:
                self.window.update_idletasks()
            self._position(
                self._hwnd, HWND_TOPMOST, x, y, width, height,
                SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER,
            )
            if resize:
                region = self._round_region(0, 0, width + 1, height + 1, edge * 2, edge * 2)
                if region and not self._set_region(self._hwnd, region, True):
                    self._delete_region(region)
            self._placement = placement
        if remap:
            self.window.attributes("-alpha", 0.985)
        self._visible = True

    def _paint(self, role, text, accent, scale, width):
        gutter = min(round(27 * scale), width // 5)
        end_pad = min(round(21 * scale), width // 5)
        pad = max(1, round(12 * scale))
        lines = self._lines(text, max(1, width - gutter - end_pad))
        role_height = self.role_font.metrics("linespace")
        line_height = self.body_font.metrics("linespace")
        gap = round(4 * scale)
        height = 2 * pad + role_height + gap + len(lines) * line_height
        edge = min(width // 2, height // 2, round(14 * scale))
        right, bottom = width - 1, height - 1
        self.canvas.coords(
            self._border, edge, 1, right - edge, 1, right, 1, right, edge,
            right, bottom - edge, right, bottom, right - edge, bottom,
            edge, bottom, 1, bottom, 1, bottom - edge, 1, edge, 1, 1,
        )

        rail_x = gutter // 2
        rail_pad = pad + round(3 * scale)
        self.canvas.coords(self._stripe, rail_x, rail_pad, rail_x, height - rail_pad)
        self.canvas.itemconfigure(self._stripe, fill=accent, width=max(1, round(2.5 * scale)))

        self.canvas.coords(self._role, gutter, pad)
        self.canvas.itemconfigure(self._role, text=role, fill=accent)
        self.canvas.coords(self._body, gutter, pad + role_height + gap)
        self.canvas.itemconfigure(self._body, text="\n".join(lines))
        return height, edge

    def hide(self):
        if self.window is not None and self._visible:
            self.window.withdraw()
            self._visible = False

    def close(self):
        if self.window is not None:
            self.window.destroy()
            self.window = None
            self._visible = False
