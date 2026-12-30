"""Shared colors, typography and vector controls for the Jarvis desktop."""
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageDraw

SURFACE = "#0A0C0F"
FIELD = "#15181D"
CONTROL = "#20242A"
HOVER = "#2B3038"
BORDER = "#343941"
LINE = "#22262C"
INK = "#F3F5F8"
SECONDARY = "#C7CBD2"
MUTED = "#989FA9"
ACCENT = "#92C9FF"
ERROR = "#FFA59C"
FONT = "Segoe UI"
MEDIUM = "Segoe UI Semibold"


def font(size, medium=False):
    return ctk.CTkFont(family=MEDIUM if medium else FONT, size=size)


def icon(name, color=INK, size=20):
    # 24-unit grid, supersampled for fractional Windows scaling.
    image = Image.new("RGBA", (144, 144))
    draw = ImageDraw.Draw(image)
    stroke = 10

    def points(coords):
        return tuple(round(v * 6) for v in coords)

    def line(*coords):
        draw.line(points(coords), fill=color, width=stroke, joint="curve")
        for x, y in (coords[:2], coords[-2:]):
            draw.ellipse(points((x-.8, y-.8, x+.8, y+.8)), fill=color)

    def box(*coords, radius=2):
        draw.rounded_rectangle(points(coords), radius=radius*6, outline=color, width=stroke)

    match name:
        case "brand":
            for x, y, end in ((3, 9, 16), (9, 4, 21), (15, 1, 18), (21, 6, 13)):
                draw.rounded_rectangle(points((x-1.8, y, x+1.8, end)), radius=11, fill=color)
        case "mic" | "mic-off":
            box(8.4, 2, 15.6, 14.5, radius=4)
            draw.arc(points((4.1, 3.3, 19.9, 18.6)), 0, 180, fill=color, width=stroke)
            line(12, 18, 12, 21.5)
            if name == "mic-off":
                draw.line(points((4.6, 1.2, 22.4, 19)), fill=(0, 0, 0, 0), width=stroke+4)
                line(3, 2.5, 21, 20.5)
        case "send":
            line(5, 11, 12, 4, 19, 11)
            line(12, 4, 12, 20)
        case "clock" | "timer" | "pause":
            top = 5 if name == "timer" else 2
            draw.ellipse(points((top/2+1, top, 23-top/2, 22)), outline=color, width=stroke)
            if name == "timer":
                line(10, 2, 14, 2)
                line(12, 13.5, 15, 10.5)
            elif name == "pause":
                line(10, 9, 10, 15)
                line(14, 9, 14, 15)
            else:
                line(12, 7, 12, 12, 16, 14)
        case "calculator":
            box(4, 1.5, 20, 22.5)
            line(8, 7, 16, 7)
            for x in (8, 12, 16):
                for y in (12, 17):
                    draw.ellipse(points((x-1, y-1, x+1, y+1)), fill=color)
        case "folder":
            line(2.5, 19, 2.5, 4.5, 9, 4.5, 11.5, 7, 21.5, 7, 21.5, 19, 2.5, 19)
        case "note":
            box(3, 3, 21, 21)
            line(7.5, 9, 16.5, 9)
            line(7.5, 14, 14, 14)
        case "bookmark":
            line(5, 21, 5, 3, 19, 3, 19, 21, 12, 16, 5, 21)
        case "compact" | "expand":
            box(2, 4, 22, 20)
            if name == "compact":
                draw.rounded_rectangle(points((11.5, 11, 19, 17)), radius=5, fill=color)
            else:
                line(8, 15, 15, 8)
                line(10, 8, 15, 8, 15, 13)
        case "play":
            draw.polygon(points((6, 4, 20, 12, 6, 20)), fill=color)
        case "search":
            draw.ellipse(points((3, 3, 17.5, 17.5)), outline=color, width=stroke)
            line(16, 16, 21, 21)
        case "save":
            line(12, 3, 12, 15)
            line(7, 10, 12, 15, 17, 10)
            line(3, 16, 3, 20, 21, 20, 21, 16)
        case "keyboard":
            box(1, 5, 23, 19)
            for y in (9, 12):
                for x in (5, 8.5, 12, 15.5, 19):
                    draw.ellipse(points((x-.9, y-.9, x+.9, y+.9)), fill=color)
            line(8, 15.3, 16, 15.3)
        case "history":
            draw.arc(points((2, 2, 22, 22)), 195, 520, fill=color, width=stroke)
            line(2.5, 3.5, 2.5, 9, 8, 9)
            line(12, 7, 12, 12, 15.5, 14)
        case "home":
            line(3, 11, 12, 3, 21, 11)
            line(5.5, 10, 5.5, 20.5, 18.5, 20.5, 18.5, 10)
        case "bell":
            draw.arc(points((5.5, 3, 18.5, 17)), 180, 360, fill=color, width=stroke)
            line(6.2, 10, 6.2, 14.5, 3.5, 17.5, 20.5, 17.5, 17.8, 14.5, 17.8, 10)
            line(10, 21, 14, 21)
        case "spark":
            line(12, 2, 14.3, 9.7, 22, 12, 14.3, 14.3, 12, 22, 9.7, 14.3, 2, 12, 9.7, 9.7, 12, 2)
        case "globe":
            draw.ellipse(points((2, 2, 22, 22)), outline=color, width=stroke)
            draw.ellipse(points((7.5, 2, 16.5, 22)), outline=color, width=stroke)
            line(3, 12, 21, 12)
        case "phone":
            box(6, 1.5, 18, 22.5, radius=3)
            line(10.5, 18.8, 13.5, 18.8)
        case "link":
            box(1.5, 8, 13, 16, radius=4)
            box(11, 8, 22.5, 16, radius=4)
        case "list":
            for y in (5, 12, 19):
                draw.ellipse(points((2.2, y-1.4, 5, y+1.4)), fill=color)
                line(9, y, 21, y)
        case "stop":
            draw.rounded_rectangle(points((5, 5, 19, 19)), radius=18, fill=color)
        case _:
            raise ValueError(name)
    return ctk.CTkImage(light_image=image, size=(size, size))


def button(parent, text, command, *, width=100, height=40, style="neutral", glyph=None,
           icon_size=18, size=14, radius=8):
    fill, hover, ink = {
        "quiet": (SURFACE, FIELD, SECONDARY),
        "neutral": (CONTROL, HOVER, INK),
        "primary": (INK, "#DAE7F7", SURFACE),
        "field": (FIELD, HOVER, SECONDARY),
    }[style]
    control = ctk.CTkButton(
        parent, text=text, command=command, width=width, height=height, corner_radius=radius,
        fg_color=fill, hover_color=hover, text_color=ink, text_color_disabled=MUTED,
        border_width=1, border_color=fill, font=font(size, True),
        image=icon(glyph, ink, icon_size) if glyph else None,
    )
    control.resting_fill = fill
    if glyph and style == "primary":
        control.images = (control.cget("image"), icon(glyph, MUTED, icon_size))
    tk.Frame.configure(control, takefocus=True)

    def activate(_event):
        control.invoke()
        return "break"

    tk.Misc.bind(control, "<Return>", activate)
    tk.Misc.bind(control, "<space>", activate)
    tk.Misc.bind(control, "<FocusIn>", lambda _: control.configure(border_color=ACCENT))
    tk.Misc.bind(control, "<FocusOut>", lambda _: control.configure(border_color=control.cget("fg_color")))
    return control


def enable_button(control, enabled):
    fill = control.resting_fill if enabled else FIELD
    control.configure(state="normal" if enabled else "disabled", fg_color=fill,
                      border_color=ACCENT if enabled and control.focus_get() is control else fill)
    if hasattr(control, "images"):
        control.configure(image=control.images[0 if enabled else 1])
    tk.Frame.configure(control, takefocus=enabled)
