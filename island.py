"""Панель, которая выезжает сверху экрана: вопрос, ответ на него или сводка дня.

Окно не берёт фокус и клики, поэтому работе не мешает. Пока на панели лежит указатель мыши, она не исчезает.
Рисует отдельный поток; остальные только меняют, что показывать. Там, где такого окна нет (Mac), все вызовы ничего не делают."""
import ctypes as c
import logging
import math
import sys
import threading
import time
from functools import lru_cache

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont

import common
from desktop_theme import ACCENT, BORDER, CONTROL, ERROR, FIELD, INK, LINE, MUTED, SECONDARY, SURFACE

log = logging.getLogger("jarvis.island")
ASK, ANSWER, BOARD = 440, 560, 780   # ширина панели: вопрос, ответ, сводка
EDGE = 26                            # место под тень с каждой стороны
ROUND = 20
LINES = 13                           # длиннее на панель не помещаем: целиком ответ виден в окне
GREEN = "#86DDAE"
SOON = .45                           # вопрос показываем, только если ответа нет дольше
AFTER = {"answer": 1.5, "board": 3.}  # сколько секунд панель видна, когда Jarvis договорил или с неё убрали мышь


@lru_cache(maxsize=40)
def _font(size: int, bold: bool = False):
    return ImageFont.truetype("seguisb.ttf" if bold else "segoeui.ttf", size)


def wrap(text: str, font, width: float, most: int = 99) -> list[str]:
    """Строки, которые помещаются в ширину. Лишнее кончается многоточием."""
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split():
            while font.getlength(word) > width:  # длинная ссылка
                cut = next(n for n in range(len(word), 0, -1) if font.getlength(word[:n]) <= width)
                lines += [line] if line else []
                line, word = word[:cut], word[cut:]
                lines.append(line)
                line = ""
            if line and font.getlength(f"{line} {word}") > width:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        if line:
            lines.append(line)
    if len(lines) > most:
        lines = lines[:most]
        while lines[-1] and font.getlength(lines[-1] + "…") > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] = lines[-1].rstrip(" ,.;:") + "…"
    return lines


def reading_time(text: str) -> float:
    """Сколько секунд нужно на чтение, считая с появления ответа. Список читают по строкам, это дольше."""
    return min(20., max(3., 1.5 + len(text) / 22 + text.count("\n")))


class Painter:
    def __init__(self, scale: float):
        self.scale = scale

    def p(self, value: float) -> int:
        return round(value * self.scale)

    def font(self, size: float, bold: bool = False):
        return _font(self.p(size), bold)

    # ---------- плашка ----------
    @lru_cache(maxsize=2)
    def _tile(self):
        """Небольшая плашка с тенью и кромкой: из неё тянется плашка любого размера."""
        p, side = self.p, self.p(ROUND) * 2 + 8
        full = side + 2 * p(EDGE)
        fine = Image.new("L", (side * 4, side * 4))
        ImageDraw.Draw(fine).rounded_rectangle((0, 0, side * 4 - 1, side * 4 - 1), p(ROUND) * 4, fill=255)
        mask = Image.new("L", (full, full))
        mask.paste(fine.resize((side, side), Image.Resampling.BOX), (p(EDGE), p(EDGE)))
        edge = max(1, p(1))
        inner = Image.new("L", mask.size)
        inner.paste(fine.resize((side - 2 * edge,) * 2, Image.Resampling.BOX), (p(EDGE) + edge, p(EDGE) + edge))
        shadow = ImageChops.offset(mask, 0, p(5)).filter(ImageFilter.GaussianBlur(p(9))).point(lambda v: v * .55)
        black = Image.new("L", mask.size)
        tile = Image.merge("RGBa", (black, black, black, shadow))
        tile.paste(Image.new("RGBa", mask.size, (*ImageColor.getrgb(BORDER), 255)), mask=mask)
        tile.paste(Image.new("RGBa", mask.size, (*ImageColor.getrgb(SURFACE), 255)), mask=inner)
        return tile, inner

    def _stretch(self, tile, width, height):
        """Углы как есть, середина растянута. Верхнего ряда нет: панель выходит прямо из края экрана."""
        corner = self.p(EDGE) + self.p(ROUND) + 2
        far = tile.width - corner
        frame = Image.new(tile.mode, (width, height))
        middle, body = max(1, width - 2 * corner), max(1, height - corner)
        row = tile.crop((0, corner, tile.width, corner + 1))
        foot = tile.crop((0, far, tile.width, tile.height))
        for part, y, high in ((row, 0, body), (foot, body, foot.height)):
            frame.paste(part.crop((0, 0, corner, part.height)).resize((corner, high)), (0, y))
            frame.paste(part.crop((corner, 0, corner + 1, part.height)).resize((middle, high)), (corner, y))
            frame.paste(part.crop((far, 0, tile.width, part.height)).resize((corner, high)), (corner + middle, y))
        return frame

    def frame(self, content: Image.Image, width: float, height: float, shown: float) -> Image.Image:
        """Плашка нынешнего размера и содержимое на ней. width и height — уже в точках экрана."""
        edge = self.p(EDGE)
        tile, inner = self._tile()
        high = max(self.p(ROUND) + 4, round(height))
        full = round(width) + 2 * edge, high + edge
        plate = self._stretch(tile, *full)
        if shown > .02:
            layer = Image.new("RGBa", full)
            layer.paste(content, (edge + (round(width) - content.width) // 2, high - content.height if high < content.height else 0))
            mask = self._stretch(inner, *full)
            if shown < 1:
                mask = mask.point(lambda v: v * shown)
            plate.paste(Image.composite(layer, plate, mask), (0, 0))
        return plate

    # ---------- содержимое ----------
    def _sheet(self, width, height):
        image = Image.new("RGB", (self.p(width), self.p(height)), SURFACE)
        return image, ImageDraw.Draw(image)

    def mark(self, seconds, level, mode):
        from dictation_view import Painter as Small

        if not hasattr(self, "_small"):
            self._small = Small(self.scale)
        return self._small._mark(seconds, level, mode)

    def ask(self, question: str) -> Image.Image:
        p, font = self.p, self.font(15)
        lines = wrap(question, font, p(ASK - 52 - 22), 2)
        image, draw = self._sheet(ASK, 28 + 22 * len(lines))
        for n, line in enumerate(lines):
            draw.text((p(52), p(25 + 22 * n)), line, font=font, fill=SECONDARY, anchor="lm")
        return image

    def answer(self, question: str, text: str) -> Image.Image:
        p, small, body = self.p, self.font(14), self.font(16)
        room = p(ANSWER - 52 - 26)
        asked, said = wrap(question, small, room, 2), wrap(text, body, room, 999)
        cut = len(said) > LINES
        if cut:
            said = wrap(text, body, room, LINES)
        top = 28 + 20 * len(asked)
        image, draw = self._sheet(ANSWER, top + 24 * len(said) + (30 if cut else 0) + 18)
        for n, line in enumerate(asked):
            draw.text((p(52), p(25 + 20 * n)), line, font=small, fill=MUTED, anchor="lm")
        for n, line in enumerate(said):
            draw.text((p(52), p(top + 13 + 24 * n)), line, font=body, fill=INK, anchor="lm")
        if cut:
            draw.text((p(52), p(top + 24 * len(said) + 18)), "Целиком: окно Jarvis, «Диалог»", font=self.font(13), fill=MUTED, anchor="lm")
        return image

    def board(self, data: dict) -> Image.Image:
        p, now = self.p, data["now"]
        import board

        pad, gap = 24, 12
        inner = BOARD - 2 * pad
        weather, rates, plans, news = (data.get(k) for k in ("weather", "rates", "plans", "news"))
        half = (inner - gap) / 2
        body, head = self.font(15), self.font(13, True)
        planned = [wrap(x, body, p((half if news or "news" in data.get("wait", ()) else inner) - 46), 2) for x in (plans or [])[:4]]
        titled = [wrap(x["title"], body, p((half if plans else inner) - 34), 2) for x in (news or [])[:4 if not plans else 3]]
        coming = data.get("wait", ())
        first = 142 if weather or rates or {"weather", "rates"} & set(coming) else 0
        second = max(96 if "news" in coming else 0, 46 + sum(21 * len(x) + 9 for x in planned) if planned else 0, 46 + sum(21 * len(x) + 25 for x in titled) if titled else 0)
        image, draw = self._sheet(BOARD, 78 + first + (gap if first and second else 0) + second + pad)

        def card(x, y, width, height):
            box = tuple(p(v) for v in (x, y, x + width, y + height))
            fine = Image.new("L", ((box[2] - box[0]) * 3, (box[3] - box[1]) * 3))
            ImageDraw.Draw(fine).rounded_rectangle((0, 0, fine.width - 1, fine.height - 1), p(14) * 3, fill=255)
            image.paste(FIELD, box[:2] + (box[0] + fine.width // 3, box[1] + fine.height // 3), fine.resize((fine.width // 3, fine.height // 3), Image.Resampling.BOX))
        draw.text((p(pad + 34), p(39)), board.greeting(now), font=self.font(21, True), fill=INK, anchor="lm")
        draw.text((p(BOARD - pad), p(39)), f"{common.day_name(now)}, {now:%H:%M}", font=self.font(14), fill=MUTED, anchor="rm")
        y, x = 78, pad

        def soon(x, y, wide, high, name):
            card(x, y, wide, high)
            draw.text((p(x + 18), p(y + 22)), name, font=head, fill=ACCENT, anchor="lm")
            draw.text((p(x + 18), p(y + 52)), "Загружаю…", font=body, fill=MUTED, anchor="lm")
        if not weather and "weather" in coming:
            soon(x, y, half, first, "Погода")
            x += half + gap
        elif weather:
            wide = half if rates or "rates" in coming else inner
            card(x, y, wide, first)
            image.paste(self.sky(weather["code"], weather["night"], p(74)), (p(x + 18), p(y + 18)))
            draw.text((p(x + 112), p(y + 50)), f"{weather['temp']}°", font=self.font(46, True), fill=INK, anchor="lm")
            draw.text((p(x + wide - 18), p(y + 30)), weather["city"], font=self.font(14), fill=MUTED, anchor="rm")
            line = wrap(f"{weather['sky'].capitalize()}, ощущается как {weather['feels']}°", body, p(wide - 36), 1)[0]
            draw.text((p(x + 18), p(y + 101)), line, font=body, fill=SECONDARY, anchor="lm")
            draw.text((p(x + 18), p(y + 123)), f"За день {weather['low']}…{weather['high']}°   осадки {weather['rain']}%   ветер {weather['wind']} м/с",
                      font=self.font(13), fill=MUTED, anchor="lm")
            x += wide + gap
        if not rates and "rates" in coming:
            soon(x, y, half, first, "Курс валют")
        elif rates:
            wide = half if weather or "weather" in coming else inner
            card(x, y, wide, first)
            for n, r in enumerate(rates[:3]):
                line = y + 28 + 43 * n
                if n:
                    draw.line((p(x + 18), p(line - 21), p(x + wide - 18), p(line - 21)), fill=LINE, width=max(1, p(1)))
                draw.text((p(x + 18), p(line)), r["name"].capitalize(), font=body, fill=SECONDARY, anchor="lm")
                price = f"{r['price']:,.0f}" if r["price"] >= 1000 else f"{r['price']:,.2f}"
                draw.text((p(x + wide - 92), p(line)), price.replace(",", " ").replace(".", ","), font=self.font(18, True), fill=INK, anchor="rm")
                moved = r["moved"]
                if moved and abs(moved) >= .005:
                    color, up = (GREEN, 1) if moved > 0 else (ERROR, -1)
                    middle, left = line, x + wide - 78
                    draw.polygon([(p(left), p(middle + 3.5 * up)), (p(left + 9), p(middle + 3.5 * up)), (p(left + 4.5), p(middle - 4 * up))], fill=color)
                    amount = f"{abs(moved):.0f}" if abs(moved) >= 10 else f"{abs(moved):.2f}".replace(".", ",")
                    draw.text((p(left + 15), p(line)), amount, font=self.font(14), fill=color, anchor="lm")
        y, x = y + first + (gap if first else 0), pad
        if planned:
            wide = half if titled or "news" in coming else inner
            card(x, y, wide, second)
            draw.text((p(x + 18), p(y + 22)), "Планы", font=head, fill=ACCENT, anchor="lm")
            line = y + 50
            for item in planned:
                draw.ellipse(tuple(p(v) for v in (x + 18, line - 3, x + 24, line + 3)), fill=ACCENT)
                for text in item:
                    draw.text((p(x + 34), p(line)), text, font=body, fill=INK, anchor="lm")
                    line += 21
                line += 9
            x += wide + gap
        if not titled and "news" in coming:
            soon(x, y, half if planned else inner, second, "Новости")
        elif titled:
            wide = half if planned else inner
            card(x, y, wide, second)
            draw.text((p(x + 18), p(y + 22)), "Новости", font=head, fill=ACCENT, anchor="lm")
            line = y + 50
            for item, source in zip(titled, news):
                for text in item:
                    draw.text((p(x + 18), p(line)), text, font=body, fill=INK, anchor="lm")
                    line += 21
                draw.text((p(x + 18), p(line - 1)), source.get("source", ""), font=self.font(12), fill=MUTED, anchor="lm")
                line += 25
        return image

    def sky(self, code: int, night: bool, side: int) -> Image.Image:
        """Рисунок погоды: солнце или луна, облако, дождь, снег, гроза, туман."""
        k = side * 4 / 24
        image = Image.new("RGB", (side * 4, side * 4), FIELD)
        draw = ImageDraw.Draw(image)

        def dot(x, y, r, color):
            draw.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), fill=color)

        def stroke(x1, y1, x2, y2, color, width=1.3):
            draw.line((x1 * k, y1 * k, x2 * k, y2 * k), fill=color, width=round(width * k))
            dot(x1, y1, width / 2, color)
            dot(x2, y2, width / 2, color)
        clear, cloud = code <= 1, code >= 2
        if code <= 2:
            x, y, r = (12, 12, 5) if clear else (9, 9, 3.8)
            if night:
                dot(x, y, r + 1.5, SECONDARY)
                dot(x + 3, y - 2, r + 1.2, FIELD)
            else:
                dot(x, y, r, "#FFD27A")
                for n in range(8):
                    a = n * math.pi / 4
                    stroke(x + math.cos(a) * (r + 2.2), y + math.sin(a) * (r + 2.2), x + math.cos(a) * (r + 4), y + math.sin(a) * (r + 4), "#FFD27A", 1.1)
        if cloud:
            color, y = (SECONDARY if code <= 3 else MUTED), 13 if code in (2, 3) else 10
            for x, up, r in ((8.5, 1, 4), (13, -1.2, 5), (17.2, 1.4, 3.6)):
                dot(x, y + up, r, color)
            draw.rounded_rectangle((5 * k, (y + 1) * k, 20.6 * k, (y + 5) * k), 2 * k, fill=color)
        if code in (45, 48):
            for n in range(2):
                stroke(5 + n * 2, 18 + n * 3, 17 + n * 2, 18 + n * 3, MUTED)
        elif 71 <= code <= 77 or code in (85, 86):
            for x, y in ((8, 18.5), (13, 18.5), (18, 18.5), (10.5, 21.5), (15.5, 21.5)):
                dot(x, y, 1, INK)
        elif code >= 95:
            draw.polygon([(v[0] * k, v[1] * k) for v in ((13.6, 15.5), (9.8, 20), (12.4, 20), (11, 23.6), (15.8, 18.6), (13, 18.6))], fill="#FFD27A")
        elif code >= 51:
            for x in (8.5, 13, 17.5):
                stroke(x, 17.5, x - 1.4, 21.5, ACCENT)
        return image.resize((side, side), Image.Resampling.BOX)


class Island:
    """Одна панель на весь компьютер."""

    def __init__(self, level=lambda: 0., speaking=lambda: False):
        self.level, self.speaking = level, speaking
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self.view = None       # ("ask", вопрос) | ("answer", вопрос, ответ) | ("board", данные)
        self._from = 0.        # раньше не показывать
        self._until = math.inf
        self._since = 0.       # когда появился нынешний ответ
        self._thread = None

    @staticmethod
    def allowed() -> bool:
        from desktop_commands import DesktopPreferences

        return sys.platform == "win32" and DesktopPreferences().get("island", True) is not False

    def _set(self, view, delay=0., stay=math.inf):
        with self._lock:
            now = time.monotonic()
            self.view, self._from, self._until = view, now + delay, now + stay
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="island", daemon=True)
                self._thread.start()
        self._wake.set()

    def ask(self, question):
        self._set(("ask", question), SOON, 120)

    def answer(self, question, text, more=False):
        """more — фразы ещё идут. Время на чтение идёт с первого показа: после озвучки оно не начинается заново."""
        now, text = time.monotonic(), text.strip()
        with self._lock:
            old = self.view if self.view and now < self._until else None
            if not old or old[:2] != ("answer", question):
                self._since = now
            view = old if old == ("answer", question, text) else ("answer", question, text)
            left = self._since + reading_time(text) - now
        self._set(view, 0, 60 if more else max(AFTER["answer"], left))

    def board(self, data):
        self._set(("board", data), 0, 12)

    def hide(self, only=""):
        """Убрать панель. only — лишь если на ней сейчас это."""
        with self._lock:
            if self.view and (not only or self.view[0] == only):
                self._until = 0
        self._wake.set()

    def _run(self):
        layer = None
        try:
            from desktop_commands import DesktopPreferences
            from desktop_core_view import _motion_enabled

            layer = TopLayer()
            motion = _motion_enabled() and not DesktopPreferences().get("reduce_motion", False)
            shown_view = content = painter = None
            width = height = opacity = fade = phase = level = 0.
            still = None  # что уже нарисовано и не меняется
            last = time.monotonic()
            while True:
                layer.pump()
                now = time.monotonic()
                step, last = min(.1, now - last), now
                with self._lock:
                    view, start, until = self.view, self._from, self._until
                    speaking = self.speaking()
                    if view and view[0] != "ask" and until and (speaking or layer.hovered()):
                        self._until = until = max(until, now + AFTER[view[0]])
                    closing = view is None or now >= until
                    if closing and opacity <= 0:
                        self.view = None
                        if view is None or shown_view is None or view is shown_view or now >= until:
                            self._thread = None
                            return
                if not closing and now < start and shown_view is None:
                    self._wake.wait(max(.005, min(.1, start - now)))
                    self._wake.clear()
                    continue
                if not closing and view is not shown_view and now >= start:
                    if shown_view is None:
                        layer.locate()
                        painter = Painter(layer.scale)
                    content = getattr(painter, view[0])(*view[1:])
                    layer.capture(view[0] != "ask")
                    if shown_view is None:
                        width, height = content.width * (.8 if motion else 1), painter.p(ROUND) if motion else content.height
                    fade = .0 if motion and (shown_view is None or shown_view[0] != view[0]) else fade
                    shown_view = view
                if content is None:
                    with self._lock:
                        self.view, self._thread = None, None
                    return
                want = (content.width * .85, painter.p(ROUND)) if closing else content.size
                pull = min(1, step * (16 if closing else 13)) if motion else 1
                width += (want[0] - width) * pull
                height += (want[1] - height) * pull
                opacity = max(0., min(1., opacity + (-step / .16 if closing else step / .1)))
                fade = max(0., min(1., fade + (-step / .1 if closing else step / .22)))
                loud = float(self.level()) if speaking else 0.
                level += (loud - level) * min(1, step * 18)
                phase += step if motion else 0
                moving = closing or fade < 1 or opacity < 1 or abs(want[1] - height) > .5 or abs(want[0] - width) > .5
                busy = moving or speaking or shown_view[0] == "ask"
                if not busy and still is content:
                    self._wake.wait(.15)
                    self._wake.clear()
                    continue
                still = None if busy else content
                picture = content.copy()
                mark = painter.mark(phase, level, "thinking" if shown_view[0] == "ask" else "listening" if speaking else "notice")
                picture.paste(mark.convert("RGBA").convert("RGB"), (painter.p(18), painter.p(27 if shown_view[0] == "board" else 13)))
                layer.show(painter.frame(picture.convert("RGBa"), width, height, fade), opacity)
                self._wake.wait(max(.004, (1 / 40 if busy and motion else .15) - (time.monotonic() - now)))
                self._wake.clear()
        except Exception:  # noqa: BLE001 - без панели Jarvis всё равно отвечает
            log.exception("Панель сверху недоступна")
            with self._lock:
                self.view, self._thread = None, None
        finally:
            if layer:
                layer.close()


def _layer():
    """Класс окна создаём при первом показе: на Mac такого окна нет."""
    from ctypes import wintypes as w

    from tray_orb import Layer, WorkArea

    class Top(Layer):
        """Тот же слой поверх окон, но у верхнего края экрана по центру."""

        def __init__(self):
            super().__init__()
            self._box = self._rest = None

        def locate(self):
            super().locate()
            self._rest = self._pointer()  # мышь, которая просто стояла вверху экрана, панель не держит
            area = WorkArea(c.sizeof(WorkArea))
            self.u.GetMonitorInfoW(self.u.MonitorFromWindow(self.u.GetForegroundWindow(), 2), c.byref(area))
            self.middle, self.top = (area.work.left + area.work.right) // 2, area.work.top

        def capture(self, seen: bool):
            """Пока Jarvis смотрит на экран, панель в снимок не попадает. Готовый ответ на записи экрана виден."""
            self.u.SetWindowDisplayAffinity(self.hwnd, 0 if seen else 0x11)

        def show(self, frame, opacity):
            self.edge = self.middle + frame.width - frame.width // 2, self.top + frame.height
            self._box = self.middle - frame.width // 2, self.top, *self.edge
            super().show(frame, opacity)

        def hovered(self) -> bool:
            point = self._pointer()
            if not self._box or point == self._rest:
                return False
            self._rest = None
            x1, y1, x2, y2 = self._box
            side = round(EDGE * self.scale)
            return x1 + side <= point[0] < x2 - side and y1 <= point[1] < y2 - side

        def _pointer(self):
            point = w.POINT()
            self.u.GetCursorPos(c.byref(point))
            return point.x, point.y
    return Top


def TopLayer():
    return _layer()()


ISLAND = Island()


def start(tts) -> None:
    """Панель двигается вместе с голосом Jarvis и не исчезает, пока он говорит."""
    ISLAND.level, ISLAND.speaking = tts.level, lambda: tts.speaking


def ask(question: str) -> None:
    if ISLAND.allowed():
        ISLAND.ask(question)


def answer(question: str, text: str, more: bool = False) -> None:
    if ISLAND.allowed():
        ISLAND.answer(question, text, more)


def board(data: dict) -> None:
    """Сводку просят показать прямо, поэтому выключатель панели её не касается."""
    if sys.platform == "win32":
        ISLAND.board(data)


def hide(only: str = "") -> None:
    ISLAND.hide(only)


def showing(kind: str) -> bool:
    return bool(ISLAND.view and ISLAND.view[0] == kind)


_ACTION = ("открываю", "включаю", "выключаю", "закрываю", "сворачиваю", "разворачиваю", "запускаю", "ставлю", "готово", "сделал", "хорошо", "остановил",
           "громкость", "пауза", "беседа", "слушаю", "переключил", "отменил", "не удалось выполнить")


def acted(text: str) -> bool:
    """Это «Открываю Ютуб», а не ответ на вопрос."""
    return len(text) < 90 and text.strip().lower().startswith(_ACTION)


def worth(question: str, text: str) -> bool:
    """Стоит ли показывать: ответы на вопросы — да, «Открываю Ютуб» — нет."""
    return bool(text.strip()) and not acted(text) and (
        len(text) > 40 or question.rstrip().endswith("?"))
