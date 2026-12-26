"""Независимая от app.pyw миниатюра сферы. Окно не принимает фокус, клики и клавиши."""
import ctypes as c
from ctypes import wintypes as w
from functools import lru_cache
import logging
import math
import threading
import time

from PIL import Image, ImageDraw, ImageFilter, ImageFont

log = logging.getLogger("jarvis.orb")
LABELS = {"listening": "Слушаю", "thinking": "Думаю", "speaking": "Говорю"}
ACCENTS = {"listening": (105, 225, 255), "thinking": (179, 160, 255),
           "speaking": (134, 190, 255), "notice": (255, 177, 143)}
WIDTH, HEIGHT = 166, 158


@lru_cache(maxsize=6)
def _base(scale, mode):
    p = lambda v: round(v*scale)
    tint = ACCENTS[mode]
    bg = Image.new("RGBA", (p(WIDTH), p(HEIGHT)))
    shadow = ImageDraw.Draw(bg)
    shadow.ellipse((p(31), p(8), p(135), p(112)), fill=(2, 6, 18, 170))
    shadow.rounded_rectangle((p(31), p(119), p(135), p(146)), radius=p(14), fill=(1, 5, 18, 130))
    bg = bg.filter(ImageFilter.GaussianBlur(p(5)))
    draw = ImageDraw.Draw(bg)
    draw.ellipse((p(32), p(8), p(134), p(110)), fill=(9, 13, 23, 244), outline=(*tint, 128), width=max(1,p(.6)))
    font = ImageFont.truetype("seguisb.ttf", p(13))
    return bg, font


def render(mode, seconds, level=0., dpi=1., notice="", motion=True):
    from desktop_core_view import _render, _turn

    if not motion:
        seconds, level = 0., 0.
    level = min(1., max(0., level))
    scale = max(2., dpi)
    p = lambda v: round(v*scale)
    base, font = _base(scale, mode)
    frame = base.copy()
    speed = {"listening": .88, "thinking": 1.95, "speaking": .74, "notice": .15}[mode]
    phase = 2.4 + seconds * speed
    yaw = .32 * math.sin(seconds*.7) if mode != "thinking" else seconds*.9
    side = p(98)
    particles = _render(side, side, p(92+level*6), phase, level, _turn(yaw,.12), (0.,0.), stride=5)
    mask = Image.new("L", (side, side))
    ImageDraw.Draw(mask).ellipse((0,0,side-1,side-1), fill=255)
    frame.paste(particles, (p(34), p(10)), mask)
    draw = ImageDraw.Draw(frame)
    tint = ACCENTS[mode]
    angle = -100 + (seconds*133 if mode == "thinking" else 15*math.sin(phase))
    radius = 50.0
    box = (p(83-radius), p(59-radius), p(83+radius), p(59+radius))
    for start in (angle, angle+180):
        draw.arc(box, start, start+46+level*37, fill=(*tint,245), width=p(1.35))
    label = notice or LABELS.get(mode,"")
    text_width = draw.textlength(label, font)
    half = min(p(80), round(text_width/2)+p(14 if notice else 25))
    draw.rounded_rectangle((p(83)-half,p(118),p(83)+half,p(145)), radius=p(13.5),
                           fill=(12, 17, 28, 248), outline=(84,106,135,240), width=max(1,p(.65)))
    if not notice:
        for i in range(5):
            x = p(83)-half+p(12+3*i)
            if mode == "thinking":
                h = 1.2+2.5*max(0.,math.sin(seconds*7-i*.9))
            else:
                h = (1.5,3.1,4,2.2,1.5)[i] * (.86 + level*(.6+.4*math.sin(i+seconds*13)))
            draw.rounded_rectangle((x,p(131.5-h),x+p(1.5),p(131.5+h)),p(.8),fill=(*tint,255))
    draw.text((p(83 if notice else 93), p(131)), label, font=font, anchor="mm", fill=(243,247,255,255))
    return frame.resize((round(WIDTH*dpi),round(HEIGHT*dpi)), Image.Resampling.LANCZOS)


class WorkArea(c.Structure):
    _fields_ = [("size",w.DWORD),("screen",w.RECT),("work",w.RECT),("flags",w.DWORD)]


class Bitmap(c.Structure):
    _fields_ = [("size",w.DWORD),("width",w.LONG),("height",w.LONG),("planes",w.WORD),
                ("bits",w.WORD),("compression",w.DWORD),("bytes",w.DWORD),("x",w.LONG),
                ("y",w.LONG),("colors",w.DWORD),("important",w.DWORD)]


class Blend(c.Structure):
    _fields_ = [("operation",w.BYTE),("flags",w.BYTE),("alpha",w.BYTE),("format",w.BYTE)]


class Layer:
    def __init__(self):
        self.u = u = c.WinDLL("user32", use_last_error=True)
        self.g = g = c.WinDLL("gdi32", use_last_error=True)
        u.GetForegroundWindow.restype = w.HWND
        u.MonitorFromWindow.argtypes = (w.HWND, w.DWORD)
        u.MonitorFromWindow.restype = w.HMONITOR
        u.GetMonitorInfoW.argtypes = (w.HMONITOR,c.POINTER(WorkArea))
        u.CreateWindowExW.restype = w.HWND
        u.CreateWindowExW.argtypes = (w.DWORD,w.LPCWSTR,w.LPCWSTR,w.DWORD,c.c_int,c.c_int,c.c_int,c.c_int,
                                      w.HWND,w.HMENU,w.HINSTANCE,c.c_void_p)
        u.UpdateLayeredWindow.argtypes = (w.HWND,w.HDC,c.POINTER(w.POINT),c.POINTER(w.SIZE),w.HDC,
                                         c.POINTER(w.POINT),w.DWORD,c.POINTER(Blend),w.DWORD)
        u.ShowWindow.argtypes = (w.HWND,c.c_int)
        u.DestroyWindow.argtypes = (w.HWND,)
        u.SetWindowDisplayAffinity.argtypes = (w.HWND,w.DWORD)
        g.CreateCompatibleDC.restype = w.HDC
        g.CreateDIBSection.argtypes = (w.HDC, c.POINTER(Bitmap), w.UINT, c.POINTER(c.c_void_p), w.HANDLE, w.DWORD)
        g.CreateDIBSection.restype = w.HBITMAP
        g.SelectObject.argtypes = (w.HDC, w.HANDLE)
        g.SelectObject.restype = w.HANDLE
        g.DeleteObject.argtypes = (w.HANDLE,)
        g.DeleteDC.argtypes = (w.HDC,)
        # WS_EX_LAYERED | NOACTIVATE | TOOLWINDOW | TRANSPARENT | TOPMOST
        self.hwnd = u.CreateWindowExW(0x080800A8, "Static", "Jarvis · Голос", 0x80000000,
                                      0,0,1,1,None,None,None,None)
        if not self.hwnd:
            raise c.WinError(c.get_last_error())
        u.SetWindowDisplayAffinity(self.hwnd, 0x11)
        self.dc = g.CreateCompatibleDC(None)
        self.size = self.bitmap = None

    def locate(self):
        monitor = self.u.MonitorFromWindow(self.u.GetForegroundWindow(), 2)
        area = WorkArea(c.sizeof(WorkArea))
        if not self.u.GetMonitorInfoW(monitor,c.byref(area)):
            raise c.WinError(c.get_last_error())
        x, y = w.UINT(96), w.UINT(96)
        c.windll.shcore.GetDpiForMonitor(w.HMONITOR(monitor),0,c.byref(x),c.byref(y))
        self.scale = min(3.,max(1.,x.value/96))
        self.edge = area.work.right-round(12*self.scale), area.work.bottom-round(12*self.scale)

    def _free(self):
        if self.bitmap:
            self.g.SelectObject(self.dc, self.old)
            self.g.DeleteObject(self.bitmap)
            self.bitmap = None
            self.size = None

    def show(self, frame, opacity):
        if frame.size != self.size:
            self._free()
            header = Bitmap(c.sizeof(Bitmap),frame.width,-frame.height,1,32)
            self.pixels = c.c_void_p()
            self.bitmap = self.g.CreateDIBSection(self.dc,c.byref(header),0,c.byref(self.pixels),None,0)
            if not self.bitmap or not self.pixels.value:
                raise c.WinError(c.get_last_error())
            self.old = self.g.SelectObject(self.dc, self.bitmap)
            self.size = frame.size
        raw = frame.convert("RGBa").tobytes("raw","BGRa")
        c.memmove(self.pixels, raw, len(raw))
        position = w.POINT(self.edge[0]-frame.width,self.edge[1]-frame.height)
        blend = Blend(0,0,round(255*opacity),1)
        if not self.u.UpdateLayeredWindow(self.hwnd,None,c.byref(position),c.byref(w.SIZE(*frame.size)),
                                          self.dc,c.byref(w.POINT()),0,c.byref(blend),2):
            raise c.WinError(c.get_last_error())
        self.u.ShowWindow(self.hwnd, 8)  # SW_SHOWNA

    def pump(self):
        msg = w.MSG()
        while self.u.PeekMessageW(c.byref(msg), None, 0, 0, 1):
            self.u.TranslateMessage(c.byref(msg))
            self.u.DispatchMessageW(c.byref(msg))

    def hide(self):
        self.u.ShowWindow(self.hwnd,0)

    def close(self):
        self._free()
        self.g.DeleteDC(self.dc)
        self.u.DestroyWindow(self.hwnd)


class Orb:
    def __init__(self, mic, tts, state, enabled):
        self.mic, self.tts, self.state = mic, tts, state
        self.enabled = enabled
        self.changed = threading.Event()
        self.notice = ("", 0.)
        self.ready = False

    def warn(self, text):
        self.notice = text, time.monotonic()+1.8
        self.changed.set()

    def mode(self, now):
        if not self.enabled:
            return "", ""
        if now < self.notice[1]:
            return "notice", self.notice[0]
        if self.tts.speaking:
            return "speaking", ""
        state = self.state()
        return (state if state in LABELS else ""), ""

    def run(self):
        layer = None
        try:
            from desktop_core_view import _motion_enabled, _surface
            from desktop_commands import DesktopPreferences
            _surface()
            layer = Layer()
            prefs = DesktopPreferences()
            self.ready = True
            log.info("Мини-сфера готова")
            last = ""
            opacity = level = 0.
            start = time.monotonic()
            motion = True
            while True:
                layer.pump()
                tick = time.monotonic()
                mode, notice = self.mode(tick)
                if mode and not last:
                    layer.locate()
                    start = tick
                    motion = _motion_enabled() and not prefs.get("reduce_motion", False)
                if mode:
                    opacity = min(1.,opacity+.36) if motion else 1.
                    value = self.mic.level if mode == "listening" else self.tts.level() if mode == "speaking" else 0.
                    level += (value-level)*(.65 if value>level else .27)
                    if motion or mode != last or opacity < 1:
                        frame = render(mode, tick-start, level, layer.scale, notice, motion)
                        layer.show(frame, opacity)
                    last = mode
                elif last:
                    opacity = max(0.,opacity-.25) if motion else 0.
                    if not opacity:
                        last = ""
                        level = 0.
                        layer.hide()
                    else:
                        layer.show(frame, opacity)
                delay = max(.004, 1/25-(time.monotonic()-tick)) if last else .2
                self.changed.wait(delay)
                self.changed.clear()
        except Exception:
            log.exception("Мини-сфера недоступна")
        finally:
            self.ready = False
            if layer:
                layer.close()
