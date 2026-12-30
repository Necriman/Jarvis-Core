"""Анимация диктовки по удержанию клавиш: маленькая плашка внизу экрана. Знак Jarvis из четырёх полос двигается
вместе с голосом, рядом одной строкой видно последние слова.

Окно не берёт фокус, клики и клавиши, поэтому текст попадёт туда, где стоял курсор."""
import ctypes as c
import logging
import math
import threading
import time
from functools import lru_cache

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont

from desktop_theme import ACCENT, BORDER, INK, SECONDARY, SURFACE
from tray_orb import Layer

log = logging.getLogger("jarvis.dictation")
WIDTH, HEIGHT = 400, 60       # окно вместе с тенью
SMALL, TALL, TEXT = 64, 38, 290  # плашка без текста, её высота, самая длинная строка
MARK = 24                     # сторона знака
# знак Jarvis: x, середина и половина длины каждой полосы в квадрате 24 на 24
BARS = ((3, 12.5, 3.5), (9, 12.5, 8.5), (15, 9.5, 8.5), (21, 9.5, 3.5))
FINE = 4                      # во столько раз крупнее рисуем, чтобы края были гладкими


def _rgb(color, alpha=1.):
    """Цвет, умноженный на прозрачность: таким его и ждёт Windows."""
    return tuple(round(v * alpha) for v in ImageColor.getrgb(color)[:3]) + (round(255 * alpha),)


@lru_cache(maxsize=4)
def _font(size):
    return ImageFont.truetype("segoeui.ttf", size)


def tail(text: str, font, width: float) -> tuple[str, bool]:
    """Конец строки, который помещается, и отрезано ли начало: видно то, что сказано только что."""
    words = text.split()
    line = ""
    while words and font.getlength(longer := f"{words[-1]} {line}".strip()) <= width:
        line = longer
        words.pop()
    if not line and words:  # одно слово длиннее строки
        line = words.pop()
        while font.getlength(line) > width:
            line = line[1:]
        return line, True
    return line, bool(words)


class Painter:
    def __init__(self, scale: float):
        self.scale = scale
        self.wide, self.tall = round(WIDTH * scale), round(HEIGHT * scale)
        self.font = _font(round(14 * scale))
        self._body = self._words = (None, None)

    def room(self, text: str) -> float:
        """Ширина плашки для такого текста."""
        if not text:
            return SMALL
        return SMALL + 4 + self.font.getlength(tail(text, self.font, TEXT * self.scale)[0]) / self.scale + 8

    def _plate(self, width: int):
        """Тёмная плашка с тонкой кромкой и мягкой тенью. Перерисовываем, только когда меняется ширина."""
        if self._body[0] != width:
            s, f = self.scale, 3
            high = round(TALL * s)
            x, y = (self.wide - width) // 2, (self.tall - high) // 2
            shape = Image.new("L", (width * f, high * f))
            ImageDraw.Draw(shape).rounded_rectangle((0, 0, width * f - 1, high * f - 1), high * f // 2, fill=255)
            shape = shape.resize((width, high), Image.Resampling.BOX)
            mask = Image.new("L", (self.wide, self.tall))
            mask.paste(shape, (x, y))
            edge = max(1, round(s))
            inner = Image.new("L", mask.size)
            inner.paste(shape.resize((width - 2 * edge, high - 2 * edge), Image.Resampling.BILINEAR), (x + edge, y + edge))
            shadow = ImageChops.offset(mask, 0, round(2 * s)).filter(ImageFilter.GaussianBlur(5 * s)).point(lambda v: v * .45)
            plate = Image.merge("RGBa", (*[Image.new("L", mask.size)] * 3, shadow))
            plate.paste(Image.new("RGBa", mask.size, _rgb(BORDER)), mask=mask)
            plate.paste(Image.new("RGBa", mask.size, _rgb(SURFACE)), mask=inner)
            self._body = width, plate
        return self._body[1]

    def _line(self, text: str, color: str):
        """Буквы строки. Если начало не поместилось, оно плавно гаснет слева."""
        if self._words[0] != (text, color):
            line, cut = tail(text, self.font, TEXT * self.scale)
            wide, high = max(1, math.ceil(self.font.getlength(line)) + 2), round(TALL * self.scale)
            mask = Image.new("L", (wide, high))
            ImageDraw.Draw(mask).text((0, high / 2), line, font=self.font, anchor="lm", fill=255)
            if cut:
                fade = Image.linear_gradient("L").rotate(90).resize((round(46 * self.scale), high))
                mask.paste(ImageChops.multiply(mask.crop((0, 0, *fade.size)), fade), (0, 0))
            self._words = (text, color), mask
        return self._words[1]

    def _mark(self, seconds, level, mode):
        """Знак: в тишине полосы короче, громкий голос растягивает их, во время распознавания по ним бежит голубой блик."""
        side = round(MARK * self.scale)
        k = side * FINE / 24
        image = Image.new("RGBa", (side * FINE, side * FINE), _rgb(SURFACE))
        draw = ImageDraw.Draw(image)
        for i, (x, middle, half) in enumerate(BARS):
            if mode == "thinking":
                glow = max(0., math.sin(seconds * 6.5 - i * .9))
                size, color = .5 + .35 * glow, Image.blend(Image.new("RGB", (1, 1), SECONDARY), Image.new("RGB", (1, 1), ACCENT), glow).getpixel((0, 0))
                color = (*color, 255)
            elif mode == "notice":
                size, color = .55, _rgb(SECONDARY)
            else:
                sway = .5 + .5 * math.sin(seconds * (7.1 + i * 1.3) + i * 1.9)
                size, color = .42 + level * (.45 + .6 * sway), _rgb(INK)
            half = max(1.6, min(half * size * (1.35 if half < 5 else 1), 10.5))
            middle = 12 + (middle - 12) * min(1, size)
            draw.rounded_rectangle(((x - 1.35) * k, (middle - half) * k, (x + 1.35) * k, (middle + half) * k), 1.35 * k, fill=color)
        return image.resize((side, side), Image.Resampling.BOX)

    def draw(self, seconds, level, *, text="", mode="listening", width=None) -> Image.Image:
        s = self.scale
        wide = round(max(TALL, min(width if width is not None else self.room(text), WIDTH - 16)) * s)
        frame = self._plate(wide).copy()
        left, middle = (self.wide - wide) // 2, self.tall // 2
        mark = self._mark(seconds, level, mode)
        inset = min(round(20 * s), (wide - mark.width) // 2)
        frame.paste(mark, (left + inset, middle - mark.height // 2))
        if text:
            color = SECONDARY if mode == "thinking" else INK
            line = self._line(text, color)
            at = left + round((SMALL - 8) * s)
            seen = left + wide - round(14 * s) - at
            if seen > 0:
                line = line.crop((max(0, line.width - seen), 0, line.width, line.height)) if line.width > seen else line
                frame.paste(Image.new("RGBa", line.size, _rgb(color)), (at, middle - line.height // 2), line)
        return frame


class BottomLayer(Layer):
    """Тот же слой поверх окон, но внизу по центру экрана, где сейчас работает человек. Виден и на записи экрана."""

    def __init__(self):
        super().__init__()
        self.u.SetWindowDisplayAffinity(self.hwnd, 0)

    def locate(self):
        super().locate()
        from tray_orb import WorkArea

        area = WorkArea(c.sizeof(WorkArea))
        self.u.GetMonitorInfoW(self.u.MonitorFromWindow(self.u.GetForegroundWindow(), 2), c.byref(area))
        wide = round(WIDTH * self.scale)
        self.edge = (area.work.left + area.work.right + wide) // 2, area.work.bottom - round(10 * self.scale)


class Panel:
    """Живёт от нажатия до вставки текста. Поток рисует сам; диктовка только меняет поля."""

    def __init__(self, level):
        self.level = level        # функция: громкость 0..1
        self.text = ""
        self.mode = "listening"   # listening, thinking, notice
        self.hint = ""
        self._until = None        # когда закрываться
        self._wake = threading.Event()
        self._thread = threading.Thread(target=self._run, name="dictation-view", daemon=True)

    def show(self):
        self._thread.start()
        return self

    def notice(self, text, seconds=1.6):
        self.hint, self.mode = text, "notice"
        self.close(seconds)

    def close(self, after=0.):
        self._until = time.monotonic() + after
        self._wake.set()

    def join(self, timeout=None):
        self._thread.join(timeout)

    def _run(self):
        layer = None
        try:
            from desktop_commands import DesktopPreferences
            from desktop_core_view import _motion_enabled

            motion = _motion_enabled() and not DesktopPreferences().get("reduce_motion", False)
            layer = BottomLayer()
            layer.locate()
            painter = Painter(layer.scale)
            last = time.monotonic()
            level = phase = opacity = 0.
            width = float(TALL if motion else SMALL)
            while True:
                layer.pump()
                now = time.monotonic()
                step, last = min(.1, now - last), now
                closing = self._until is not None and now >= self._until
                text = self.hint if self.mode == "notice" else self.text
                want = float(TALL) if closing and motion else painter.room(text)
                width = width + (want - width) * min(1, step * 14) if motion else want
                opacity += -step / .14 if closing else step / .1
                if closing and opacity <= 0:
                    return
                opacity = min(1., opacity)
                loud = float(self.level()) if self.mode == "listening" else 0.
                level += (loud - level) * min(1, step * (22 if loud > level else 8))
                phase += step if motion else 0.
                layer.show(painter.draw(phase, level, text=text, mode=self.mode, width=width), max(0., opacity))
                self._wake.wait(max(.004, 1 / 40 - (time.monotonic() - now)))
                self._wake.clear()
        except Exception:  # noqa: BLE001 - без анимации диктовка всё равно должна работать
            log.exception("Анимация диктовки недоступна")
        finally:
            if layer:
                layer.close()
