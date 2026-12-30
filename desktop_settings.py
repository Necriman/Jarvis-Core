"""Все настройки прямо в окне Jarvis: слева разделы, справа содержимое.

Сама ничего не хранит. Действия выполняет служба, те же, что и для страницы в браузере (hub_page.ACTIONS)."""
import json
import re
import secrets
import tkinter as tk
import webbrowser
from datetime import datetime

import customtkinter as ctk

import desktop_link
import hotkeys
from desktop_theme import (
    ACCENT, BORDER, CONTROL, ERROR, FIELD, HOVER, INK, LINE, MUTED, SECONDARY, SURFACE, button, enable_button, font, icon,
)

SECTIONS = (("start", "Начало", "home"), ("voice", "Голос и окно", "mic"), ("keys", "Диктовка", "keyboard"),
            ("bot", "Telegram", "send"), ("sub", "Рассылки", "bell"), ("ai", "Свой ИИ", "spark"), ("web", "Справка", "globe"),
            ("tel", "С телефона", "phone"), ("con", "Коннекторы", "link"), ("sc", "Сценарии", "list"), ("log", "Журнал", "history"))
DAILY = (("brief", "Утренняя сводка", "Погода, курс, планы и главные новости", "08:00"),
         ("news", "Новости", "Свежие заголовки со ссылками", "09:00"),
         ("rates", "Курс валют", "Курс Центробанка и изменение за день", "10:00"),
         ("rain", "Предупреждать о дожде", "Только если дождь вероятен", "08:00"))
TOPICS = ("главные", "мир", "спорт", "экономика", "технологии", "наука", "культура", "здоровье")
DAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
CONNECT = {
    "calendar": ("Календарь", "Скажите «что у меня сегодня» или «когда следующая встреча». Только чтение.\nGoogle: настройки календаря, «Закрытый "
                 "адрес в формате iCal». Outlook: «Опубликовать календарь», ссылка ICS. iCloud: «Общий календарь».",
                 "Закрытая ссылка iCal", "https://calendar.google.com/calendar/ical/…/basic.ics", "", "Мой календарь"),
    "home": ("Умный дом", "«Включи свет на кухне», «выключи вентилятор», «какая температура в спальне». Замки и сигнализация не управляются.\n"
             "Токен: Home Assistant, ваш профиль, «Безопасность», «Долгосрочные токены».",
             "Адрес Home Assistant", "http://homeassistant.local:8123", "Долгосрочный токен", "Дом"),
    "webhook": ("Вебхук", "Ваша фраза отправляет текст в n8n, Make, Zapier или свой сервер, а оттуда куда угодно: в таблицу, Notion, CRM. "
                "Если сервис вернёт JSON с полем reply, Jarvis его прочитает.",
                "Адрес вебхука", "https://hook.example.com/…", "Ключ, если нужен", "Расходы"),
    "mcp": ("MCP", "MCP — общий стандарт коннекторов для ИИ. Скажите «через», название и просьбу. Перед действием, которое может что-то изменить, "
            "Jarvis спросит разрешения. Вход через браузер пока не поддерживается.",
            "Адрес сервера MCP", "https://example.com/mcp", "Ключ доступа, если нужен", "Справочник"),
}
SUB_EXAMPLES = ("присылай новости спорта каждый день в 9", "присылай сводку каждое утро в 8", "присылай курс валют по будням в 10",
                "сообщи, когда доллар станет ниже 12000", "предупреждай о дожде", "напоминай каждые 2 часа размяться")
KEY_EXAMPLES = ("сверни все окна", "какие новости", "курс доллара", "планы на сегодня", "пауза")
SILENT = "Jarvis не отвечает. Проверьте, что он запущен."
WIDEST = 640  # шире строки трудно читать
_VK = {code: name for name, code in hotkeys.KEYS.items()}


def clock(text: str) -> str:
    """«8», «8.30», «0830» → «08:00», «08:30». Непонятное — пустая строка."""
    m = re.fullmatch(r"\s*(\d{1,2})(?:[:. ]?(\d\d))?\s*", text)
    return f"{int(m[1]):02d}:{m[2] or '00'}" if m and int(m[1]) < 24 and int(m[2] or 0) < 60 else ""


def russian_clipboard(root) -> None:
    """При русской раскладке Tk не узнаёт Ctrl + V: ему приходит «м». Узнаём клавишу по месту, а не по букве."""
    actions = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>", 65: "<<SelectAll>>"}

    def press(event):
        if event.state & 0x20001 or event.keysym.lower() in "vcxa" or event.keycode not in actions:
            return None
        event.widget.event_generate(actions[event.keycode])
        return "break"
    for kind in ("Entry", "Text"):
        root.bind_class(kind, "<Control-KeyPress>", press, add="+")


class Body:
    """Одна прокручиваемая страница и кирпичики, из которых она собрана."""

    def __init__(self, view, parent):
        self.view = view
        self.frame = ctk.CTkScrollableFrame(parent, corner_radius=0, fg_color=SURFACE, scrollbar_button_color=BORDER,
                                            scrollbar_button_hover_color=MUTED)
        self.canvas = self.frame._parent_canvas
        self.labels, self.width, self.fill = [], 0, lambda data: None
        self._seen = self._shown = None
        self.canvas.bind("<Configure>", self._resize, add="+")
        self.canvas.configure(yscrollcommand=self._scrolled)

    def _resize(self, event):
        width = min(WIDEST, int(event.width / self.frame._get_widget_scaling()) - 24)
        if width > 80 and width != self.width:
            self.width = width
            for label, margin in [x for x in self.labels if x[0].winfo_exists()]:
                label.configure(wraplength=width - margin)

    def _scrolled(self, first, last):
        """Полосу двигаем один раз после всех перемен: на каждую она заново считала бы весь раздел."""
        if self._seen is None:
            self.frame.after_idle(self._bar)
        self._seen = float(first), float(last)

    def _bar(self):
        seen, self._seen = self._seen, None
        if seen and seen != self._shown:
            self._shown, bar = seen, self.frame._scrollbar
            needed = seen[1] - seen[0] < .995  # место под полосу занято всегда, иначе текст прыгал бы
            bar.configure(button_color=BORDER if needed else SURFACE, button_hover_color=MUTED if needed else SURFACE)
            bar.set(*seen)

    # --- кирпичики
    def text(self, parent, text, size=14, color=SECONDARY, medium=False, pad=(0, 0), margin=0):
        label = ctk.CTkLabel(parent, text=text, font=font(size, medium), text_color=color, justify="left", anchor="w",
                             wraplength=max(80, (self.width or 420) - margin))
        label.pack(fill="x", pady=pad)
        self.labels.append((label, margin))
        return label

    def title(self, text, about=""):
        self.text(self.frame, text, 24, INK, True, (0, 4))
        return self.text(self.frame, about, 14, MUTED, pad=(0, 6)) if about else None

    def head(self, text):
        return self.text(self.frame, text, 16, INK, True, (18, 2))

    def card(self, parent=None, pad=(8, 0)):
        """Плашка с содержимым. Вернуть внутреннюю рамку."""
        outer = ctk.CTkFrame(parent or self.frame, fg_color=FIELD, corner_radius=12)
        outer.pack(fill="x", pady=pad)
        inner = ctk.CTkFrame(outer, fg_color=FIELD, corner_radius=0)
        inner.pack(fill="x", padx=16, pady=12)
        inner.outer = outer
        return inner

    def row(self, parent, pad=(8, 0)):
        row = ctk.CTkFrame(parent, fg_color="transparent", corner_radius=0)
        row.pack(fill="x", pady=pad)
        return row

    def line(self, parent):
        tk.Frame(parent, bg=LINE if parent.cget("fg_color") == SURFACE else BORDER, height=1).pack(fill="x", pady=8)

    def entry(self, parent, hint="", secret=False, name="", width=0):
        """Поле ввода. name — подпись над ним; width — короткое поле в строке."""
        if name:
            self.text(parent, name, 13, SECONDARY, pad=(8, 3), margin=32)
        field = ctk.CTkEntry(parent, height=38, width=width or 140, corner_radius=8, placeholder_text=hint, show="•" if secret else "", font=font(14),
                             fg_color=SURFACE, border_color=BORDER, border_width=1, text_color=INK, placeholder_text_color=MUTED)
        if not width:
            field.pack(fill="x")
        field.bind("<FocusIn>", lambda _: field.configure(border_color=ACCENT), add="+")
        field.bind("<FocusOut>", lambda _: field.configure(border_color=BORDER), add="+")
        return field

    def area(self, parent, height, name=""):
        if name:
            self.text(parent, name, 13, SECONDARY, pad=(8, 3), margin=32)
        box = ctk.CTkTextbox(parent, height=height, corner_radius=8, fg_color=SURFACE, border_color=BORDER, border_width=1, text_color=INK,
                             font=font(14), wrap="word", scrollbar_button_color=BORDER, scrollbar_button_hover_color=MUTED)
        box.pack(fill="x")
        box.bind("<FocusIn>", lambda _: box.configure(border_color=ACCENT), add="+")
        box.bind("<FocusOut>", lambda _: box.configure(border_color=BORDER), add="+")
        return box

    def button(self, parent, text, command, width=0, style="neutral", side="left", pad=(0, 8)):
        control = button(parent, text, command, width=width or 34 + round(font(14, True).measure(text) / self.view.zoom()), height=36, style=style)
        if style == "quiet":  # на плашке тихая кнопка не должна темнеть пятном
            control.configure(fg_color="transparent", border_width=0, hover_color=HOVER)
        control.pack(side=side, padx=pad if side == "left" else pad[::-1])
        return control

    def switch(self, parent, text, about, value, command):
        """Строка с переключателем справа. command(включено)."""
        row = self.row(parent, (0, 0))
        control = ctk.CTkSwitch(row, text="", width=46, height=30, switch_width=42, switch_height=23, fg_color=BORDER, progress_color=ACCENT,
                                button_color=INK, button_hover_color=SECONDARY, command=lambda: command(bool(control.get())))
        control.pack(side="right", padx=(10, 0))
        names = ctk.CTkFrame(row, fg_color="transparent")
        names.pack(side="left", fill="x", expand=True)
        label = ctk.CTkLabel(names, text=text, font=font(15), text_color=INK, anchor="w", cursor="hand2", height=24)
        label.pack(fill="x")
        label.bind("<Button-1>", lambda _: control.toggle())
        if about:
            self.text(names, about, 13, MUTED, margin=190)
        control.select() if value else control.deselect()
        tk.Frame.configure(control, takefocus=True)
        tk.Misc.bind(control, "<space>", lambda _: control.toggle())
        tk.Misc.bind(control, "<FocusIn>", lambda _: label.configure(text_color=ACCENT))
        tk.Misc.bind(control, "<FocusOut>", lambda _: label.configure(text_color=INK))
        control.names = names
        return control

    def menu(self, parent, values, command=None, width=150):
        return ctk.CTkOptionMenu(parent, values=list(values), command=command, height=36, width=width, corner_radius=8, dynamic_resizing=False,
                                 anchor="w", fg_color=CONTROL, button_color=CONTROL, button_hover_color=HOVER, text_color=INK,
                                 dropdown_fg_color=CONTROL, dropdown_hover_color=HOVER, dropdown_text_color=INK, font=font(14), dropdown_font=font(14))

    def pick(self, parent, options, chosen, command=None):
        """Выбор одного из нескольких: ряд кнопок. Вернуть функцию, отдающую выбранное."""
        row = self.row(parent, (6, 0))
        state, buttons = {"now": chosen}, {}

        def choose(value, tell=True):
            state["now"] = value
            for key, control in buttons.items():
                control.configure(fg_color=INK if key == value else CONTROL, text_color=SURFACE if key == value else SECONDARY,
                                  hover_color="#DAE7F7" if key == value else HOVER, border_color=INK if key == value else CONTROL)
            if tell and command:
                command(value)
        for key, name in options:
            buttons[key] = self.button(row, name, lambda k=key: choose(k), pad=(0, 6))
        choose(chosen, False)

        def get():
            return state["now"]
        get.set = lambda value: choose(value, False)
        return get

    def steps(self, parent, items):
        for number, text in enumerate(items, 1):
            row = self.row(parent, (7, 0))
            ctk.CTkLabel(row, text=str(number), font=font(13, True), text_color=ACCENT, width=20, anchor="nw").pack(side="left", anchor="n")
            holder = ctk.CTkFrame(row, fg_color="transparent")
            holder.pack(side="left", fill="x", expand=True)
            self.text(holder, text, margin=60)

    def clear(self, holder):
        for child in holder.winfo_children():
            child.destroy()
        self.labels = [x for x in self.labels if x[0].winfo_exists()]


class SettingsView(ctk.CTkFrame):
    """app даёт: _session_request, preferences, speak_var, overlay_var, motion_var и действия с голосами."""

    def __init__(self, parent, app):
        super().__init__(parent, fg_color=SURFACE, corner_radius=0)
        self.app, self.data, self.tab = app, None, "start"
        self.pages, self.marks, self.nav, self._drawn = {}, {}, {}, {}
        self._note_timer = self._wait_timer = None
        self._asking = False
        self.voice_menu = None
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        side = ctk.CTkFrame(self, fg_color=SURFACE, corner_radius=0, width=196)
        side.grid(row=0, column=0, sticky="ns", padx=(0, 26))
        side.grid_propagate(False)
        side.grid_columnconfigure(0, weight=1)
        for row, (key, name, glyph) in enumerate(SECTIONS):
            item = button(side, " " + name, lambda k=key: self.open(k), width=196, height=33, style="quiet", size=14)
            item.configure(anchor="w", image=icon(glyph, MUTED, 18), border_spacing=6)
            item.glyphs = icon(glyph, MUTED, 18), icon(glyph, ACCENT, 18)
            item.grid(row=row, column=0, sticky="ew")
            mark = tk.Label(side, text="", bg=SURFACE, fg=MUTED, font=("Segoe UI", 9))
            self.nav[key], self.marks[key] = item, mark
        side.grid_rowconfigure(len(SECTIONS), weight=1)
        authors = ctk.CTkFrame(side, fg_color=SURFACE)
        authors.grid(row=len(SECTIONS) + 1, column=0, sticky="ew", padx=8, pady=(6, 0))
        for name, role in (("@tonnelbusiness", "Founder"), ("@ibodullosafarovv", "Co-founder")):
            ctk.CTkLabel(authors, text=name, font=font(12, True), text_color=SECONDARY, height=15, anchor="w").pack(fill="x")
            ctk.CTkLabel(authors, text=role, font=font(11), text_color=MUTED, height=13, anchor="w").pack(fill="x", pady=(0, 2))
        self.stage = ctk.CTkFrame(self, fg_color=SURFACE, corner_radius=0)
        self.stage.grid(row=0, column=1, sticky="nsew")
        self.stage.grid_columnconfigure(0, weight=1)
        self.stage.grid_rowconfigure(0, weight=1)
        self.note = ctk.CTkLabel(self.stage, text="", font=font(14), text_color=INK, fg_color=CONTROL, corner_radius=9, justify="left",
                                 anchor="w", wraplength=400)

    def zoom(self):
        return self._get_widget_scaling()

    # ---------- переходы и связь со службой ----------
    def open(self, tab="start"):
        self.tab = tab = tab if tab in self.nav else "start"
        for key, item in self.nav.items():
            on = key == tab
            item.configure(fg_color=FIELD if on else SURFACE, text_color=INK if on else SECONDARY, image=item.glyphs[on], border_color=FIELD if on else SURFACE)
            self.marks[key].configure(bg=FIELD if on else SURFACE)
        self.update_idletasks()  # нажатие видно сразу, даже если раздел ещё собирается
        if tab not in self.pages:
            page = self.pages[tab] = Body(self, self.stage)
            page.fill = getattr(self, "_" + tab)(page) or page.fill
            for child in page.frame.winfo_children():
                child.pack_configure(padx=(0, 10))
        self._paint_tab()
        for key, page in self.pages.items():
            page.frame.grid(row=0, column=0, sticky="nsew") if key == tab else page.frame.grid_forget()
        self.refresh()

    def refresh(self):
        """Спросить у службы, что настроено. Пока ответа нет, на экране остаётся прежнее."""
        if self._asking or not self.winfo_ismapped() and self.data:
            return
        self._asking = True

        def got(result):
            self._asking = False
            if isinstance(result, dict) and "facts" in result:
                self.data = result
                self._badges()
                self._paint_tab()
                if result.get("link") and self._wait_timer is None:  # бот найден, ждём, пока хозяин нажмёт «Запустить»
                    self._wait_timer = self.after(3000, self._again)
            elif self.data is None and self.tab != "voice":
                self.say("Jarvis ещё запускается. Настройки появятся через минуту.")
        self.app._session_request("/hub/api", {"name": "state", "data": {}}, got, timeout=15)

    def _again(self):
        self._wait_timer = None
        self.refresh()

    def _paint_tab(self):
        """Перерисовать раздел, только если его данные изменились: иначе сбивался бы ввод."""
        if self.data is None:
            return
        seen = json.dumps(self.data, sort_keys=True, default=str)
        if self._drawn.get(self.tab) != seen:
            self._drawn[self.tab] = seen
            self.pages[self.tab].fill(self.data)

    def act(self, name, data=None, done=None, control=None, timeout=40):
        """Выполнить действие в службе, показать ответ и обновить раздел."""
        words = control.cget("text") if control is not None else ""
        if control is not None:
            if control.cget("state") == "disabled":
                return
            control.configure(state="disabled", text="Подождите…")

        def got(result):
            if control is not None and control.winfo_exists():
                control.configure(state="normal", text=words)
            if result is None or result.get("error"):
                self.say((result or {}).get("error") or SILENT, bad=True)
            elif result.get("text"):
                self.say(result["text"])
            if result is not None and not result.get("error") and done:
                done(result)
            self.refresh()
        self.app._session_request("/hub/api", {"name": name, "data": data or {}}, got, timeout=timeout)

    def say(self, text, bad=False):
        if self._note_timer is not None:
            self.after_cancel(self._note_timer)
        self.note.configure(text=text, text_color=ERROR if bad else INK, wraplength=max(200, round(self.stage.winfo_width() / self.zoom()) - 60))
        self.note.place(relx=0, rely=1, x=0, y=-6, anchor="sw")
        self.note.lift()
        self._note_timer = self.after(9000 if bad else 5000, self._hush)

    def _hush(self):
        self._note_timer = None
        self.note.place_forget()

    def sure(self, control, question, action):
        """Опасная кнопка срабатывает со второго нажатия."""
        words = control.cget("text")
        if words == question:
            action()
            return
        control.configure(text=question, text_color=ERROR)

        def back():
            if control.winfo_exists() and control.cget("text") == question:
                control.configure(text=words, text_color=SECONDARY)
        control.after(4000, back)

    def copy(self, text, note="Скопировано."):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.say(note)

    def paired(self):
        return bool(self.data) and self.data["bot"].startswith("@")

    def _badges(self):
        d = self.data
        done = [bool(d["facts"]["online"] and d["facts"]["city"]), self.paired(), bool(d["daily"]) or any(s["kind"] == "send" for s in d["subs"])]
        marks = {"start": f"{sum(done)} из 3" if sum(done) < 3 else "✓", "bot": "✓" if self.paired() else "", "ai": "✓" if d["ai"]["ready"] else "",
                 "web": "✓" if d["facts"]["online"] else "", "sub": len(d["subs"]) or "", "con": len(d["connectors"]) or "", "sc": len(d["scenes"]) or "",
                 "keys": len(d["keys"]["items"]) + bool(d["keys"]["dictation"]["keys"]) or ""}
        for row, (key, *_rest) in enumerate(SECTIONS):
            text = str(marks.get(key, ""))
            self.marks[key].configure(text=text, fg=ACCENT if text == "✓" else MUTED)
            if text:
                self.marks[key].grid(row=row, column=0, sticky="e", padx=(0, round(12 * self.zoom())))
                self.marks[key].bind("<Button-1>", lambda _, k=key: self.open(k))
            else:
                self.marks[key].grid_forget()

    # ---------- Начало ----------
    def _start(self, b):
        lead = b.title("Настроим Jarvis", " ")
        cards = []
        for number, name in enumerate(("Ваш город", "Telegram", "Что присылать каждый день"), 1):
            card = b.card()
            top = b.row(card, (0, 2))
            badge = ctk.CTkFrame(top, width=26, height=26, corner_radius=13, fg_color=CONTROL)
            badge.pack(side="left", padx=(0, 10))
            dot = ctk.CTkLabel(badge, text=str(number), width=14, height=18, text_color=SECONDARY, font=font(13, True))
            dot.place(relx=.5, rely=.5, anchor="center")
            dot.badge = badge
            ctk.CTkLabel(top, text=name, font=font(16, True), text_color=INK).pack(side="left")
            cards.append((card, dot, number))
        first, second, third = (c[0] for c in cards)
        b.text(first, "Чтобы погода, курс валют и новости были местными.", 14, MUTED, margin=36)
        row = b.row(first)
        save = b.button(row, "Сохранить", lambda: city_save(), style="primary", side="right", pad=(0, 0))
        city = b.entry(row, "Например, Ташкент", width=120)
        city.pack(side="left", fill="x", expand=True, padx=(0, 10))
        city.bind("<Return>", lambda _: city_save())

        def city_save():
            self.act("facts", {"online": True, "city": city.get()}, control=save)
        about = b.text(second, " ", 14, MUTED, margin=36)
        row = b.row(second)
        to_bot = b.button(row, "Подключить", lambda: self.open("bot"), style="primary")
        b.button(row, "Как управлять с телефона", lambda: self.open("tel"), style="quiet")
        where = b.text(third, " ", 14, MUTED, margin=36)
        daily = ctk.CTkFrame(third, fg_color=FIELD)
        daily.pack(fill="x")
        example = b.button(b.row(third), "Показать пример сводки", lambda: self.act("example", done=lambda r: sample.configure(text=r["example"]), control=example))
        sample = b.text(third, "", 13, SECONDARY, pad=(6, 0), margin=36)
        b.head("Попробуйте сказать")
        b.text(b.frame, "«Джарвис, какие новости?», «Джарвис, курс доллара», «Джарвис, напомни через час позвонить маме», «Джарвис, что ты умеешь?». "
               "Чтобы прервать начатое, скажите «Джарвис, стоп».", pad=(0, 12))
        shown = {}

        def fill(d):
            done = [bool(d["facts"]["online"] and d["facts"]["city"]), self.paired(), bool(d["daily"]) or any(s["kind"] == "send" for s in d["subs"])]
            for (_, dot, number), ok in zip(cards, done):
                dot.configure(text="✓" if ok else str(number), text_color=SURFACE if ok else SECONDARY, fg_color=ACCENT if ok else CONTROL)
                dot.badge.configure(fg_color=ACCENT if ok else CONTROL)
            lead.configure(text="Всё настроено. Здесь можно поменять город и рассылки." if all(done) else
                           "Три шага, около трёх минут. Любой можно пропустить и вернуться позже.")
            if self.focus_get() is not city._entry and city.get() != d["facts"]["city"]:
                city.delete(0, "end")
                city.insert(0, d["facts"]["city"])
            about.configure(text=f"Подключён {d['bot'].split(' ')[0]}. Пишите ему обычными словами или голосом." if self.paired() else
                            "Jarvis будет писать вам в Telegram, а вы сможете давать ему команды с телефона. Нужен свой бот, он бесплатный и слушает только вас.")
            quiet = self.paired()  # уже подключён: зовущая белая кнопка ни к чему
            to_bot.configure(text="Сменить бота" if quiet else "Продолжить" if d.get("link") else "Подключить", fg_color=CONTROL if quiet else INK,
                             hover_color=HOVER if quiet else "#DAE7F7", text_color=INK if quiet else SURFACE, border_color=CONTROL if quiet else INK)
            where.configure(text="Придёт в Telegram, если компьютер включён." if self.paired() else "Пока Telegram не подключён, Jarvis скажет это вслух.")
            if shown.get("daily") != d["daily"]:
                shown["daily"] = d["daily"]
                b.clear(daily)
                for kind, name, note, at in DAILY:
                    self._daily_row(b, daily, kind, name, note, d["daily"].get(kind), at)
        return fill

    def _daily_row(self, b, parent, kind, name, note, now, at):
        b.line(parent)
        control = b.switch(parent, name, note, now, lambda _on: save())
        row = b.row(control.names, (2, 0)) if now else None
        topic = None
        time = None

        def save():
            when = clock(time.get()) if time else at
            if not when:
                return self.say("Напишите время, например 8:30.", bad=True)
            about = topic.get() if topic else ""
            self.act("daily", {"kind": kind, "on": bool(control.get()), "at": when, "about": "" if about == TOPICS[0] else about})
        if row is None:
            return
        ctk.CTkLabel(row, text="В", font=font(13), text_color=MUTED).pack(side="left", padx=(0, 6))
        time = b.entry(row, "08:00", width=66)
        time.insert(0, now["at"])
        time.pack(side="left")
        time.bind("<Return>", lambda _: save())
        time.bind("<FocusOut>", lambda _: clock(time.get()) != now["at"] and save(), add="+")
        if kind == "news":
            own = now.get("about") or TOPICS[0]
            topic = b.menu(row, TOPICS if own in TOPICS else (*TOPICS, own), lambda _v: save(), 136)
            topic.set(own)
            topic.pack(side="left", padx=8)

    # ---------- Голос и окно ----------
    def _voice(self, b):
        app = self.app
        b.title("Голос и окно")
        card = b.card()
        b.text(card, "Голос ассистента", 13, MUTED, margin=36)
        self.voice_menu = b.menu(card, ["Голоса недоступны"], app._voice_selection_changed)
        self.voice_menu.pack(fill="x", pady=(4, 0))
        tk.Misc.bind(self.voice_menu, "<Up>", lambda _: app._cycle_voice(-1))
        tk.Misc.bind(self.voice_menu, "<Down>", lambda _: app._cycle_voice(1))
        row = b.row(card, (10, 0))
        self.apply_button = b.button(row, "Применить", app._apply_selected, style="primary")
        self.preview_button = b.button(row, "Прослушать", app._preview_selected)
        card = b.card()
        b.text(card, "Чтобы Jarvis слушался только вас, запишите три короткие фразы. Голосовой профиль останется на этом компьютере.", 14, MUTED, margin=36)
        b.button(b.row(card), "Мой голос", app._speaker_dialog)
        b.head("Окно")
        card = b.card()
        for i, (text, about, variable, command) in enumerate((
                ("Отвечать вслух на набранное", "На голосовые Jarvis отвечает вслух всегда.", app.speak_var, lambda: app._save_preference("speak_text", app.speak_var)),
                ("Ответы на панели сверху", "Вопрос и ответ выезжают сверху экрана. Клики проходят сквозь панель.", app.island_var,
                 lambda: app._save_preference("island", app.island_var)),
                ("Подсказки поверх других окон", "Показывают, что печатается во время диктовки в беседе.", app.overlay_var, app._toggle_overlay),
                ("Уменьшить движение", "Меньше анимации и меньше нагрузка на компьютер.", app.motion_var, app._toggle_motion))):
            if i:
                b.line(card)
            b.switch(card, text, about, variable.get(), lambda on, v=variable, c=command: (v.set(on), c()))
        b.head("Клавиши в этом окне")
        row = b.row(b.frame, (4, 14))
        for keys, action in (("F2", "говорить"), ("F8", "мини-окно"), ("Ctrl + F", "поиск"), ("Ctrl + L", "ввод")):
            ctk.CTkLabel(row, text=keys, font=font(12, True), text_color=SECONDARY, fg_color=FIELD, corner_radius=5, height=24).pack(side="left")
            ctk.CTkLabel(row, text=action, font=font(12), text_color=MUTED).pack(side="left", padx=(5, 12))
        app.show_voices()

    # ---------- Диктовка и клавиши ----------
    def combo(self, b, parent, done, text="Нажмите сюда, потом клавиши"):
        """Поле, которое запоминает нажатое сочетание. done(сочетание)."""
        box = button(parent, text, lambda: start(), width=220, height=38, style="neutral")
        box.configure(fg_color=SURFACE, border_color=BORDER, hover_color=SURFACE, font=font(14))
        box.keys = ""
        state = {"on": False, "was": text}

        def start():
            state.update(on=True, was=box.cget("text"))
            box.configure(text="Нажмите клавиши…", border_color=ACCENT)
            tk.Frame.focus_set(box)

        def stop(words=None):
            state["on"] = False
            box.configure(text=words or state["was"], border_color=BORDER)

        def press(event):
            if not state["on"]:
                return None
            if event.keysym == "Escape":
                stop()
                return "break"
            down = hotkeys.ctypes.windll.user32.GetAsyncKeyState
            mods = [m for m, (_, codes) in hotkeys.MODS.items() if any(down(c) & 0x8000 for c in codes)]
            key = _VK.get(event.keycode)
            if key is None:
                box.configure(text=hotkeys.label("+".join(mods)) + " + …" if mods else "Нажмите клавиши…")
                return "break"
            box.keys = "+".join([*mods, key])
            stop(hotkeys.label(box.keys))
            done(box.keys)
            return "break"
        tk.Misc.bind(box, "<KeyPress>", press)
        for keys in ("<Return>", "<space>"):  # те же клавиши нажимают саму кнопку
            tk.Misc.bind(box, keys, lambda event: press(event) or (start(), "break")[1])
        tk.Misc.bind(box, "<FocusOut>", lambda _: state["on"] and stop())
        box.show = lambda words: state["on"] or box.configure(text=words)
        return box

    def _keys(self, b):
        b.title("Диктовка и клавиши", "Работают в любой программе, пока запущен Jarvis. Он узнаёт только об этих сочетаниях и не видит, что вы печатаете.")
        card = b.card()
        b.text(card, "Диктовка", 16, INK, True, margin=36)
        b.text(card, "Держите клавиши и говорите. Отпустите, и текст вставится туда, где стоит курсор.", 14, MUTED, margin=36)
        row = b.row(card)
        hold = self.combo(b, row, lambda keys: self.act("key_dictation", {"keys": keys}))
        hold.pack(side="left", padx=(0, 8))
        off = b.button(row, "Выключить", lambda: self.act("key_dictation", {"keys": ""}), style="quiet")
        b.head("Свои сочетания")
        items = ctk.CTkFrame(b.frame, fg_color=SURFACE)
        items.pack(fill="x")
        card = b.card()
        b.text(card, "Новое сочетание", 13, SECONDARY, pad=(0, 3), margin=36)
        new = self.combo(b, card, lambda _keys: do.focus_set())
        new.pack(fill="x")
        do = b.entry(card, "сверни все окна", name="Что сделать: любая фраза, которую вы сказали бы вслух")

        def add():
            def done(_result):
                do.delete(0, "end")
                new.keys = ""
                new.show("Нажмите сюда, потом клавиши")
            self.act("key_add", {"keys": new.keys, "do": do.get()}, done, save)
        do.bind("<Return>", lambda _: add())
        row = b.row(card, (10, 0))
        save = b.button(row, "Добавить", add, style="primary")
        self._examples(b, b.frame, KEY_EXAMPLES, do)

        def fill(d):
            k = d["keys"]
            hold.show(k["dictation"]["label"] or "Выключено")
            off.pack(side="left") if k["dictation"]["keys"] else off.pack_forget()
            b.clear(items)
            for i in k["items"]:
                self._item(b, items, i["label"], i["do"] + (". Занято другой программой, выберите другие клавиши" if i["busy"] else ""),
                           "Убрать", lambda c, n=i["id"]: self.act("key_remove", {"id": n}, control=c))
            if not k["items"]:
                b.text(items, "Пока нет. Добавьте первое ниже.", 14, MUTED)
        return fill

    def _examples(self, b, parent, phrases, field):
        """Примеры столбиком: нажатие подставляет фразу в поле."""
        b.head("Примеры")
        for phrase in phrases:
            item = button(parent, phrase, lambda p=phrase: put(p), width=80, height=30, style="quiet", size=13)
            item.configure(anchor="w", text_color=SECONDARY)
            item.pack(anchor="w", pady=1)

        def put(phrase):
            field.delete(0, "end")
            field.insert(0, phrase)
            field.focus_set()

    def _item(self, b, parent, name, about, action, command, question=""):
        """Строка списка: название, пояснение и кнопка справа."""
        card = b.card(parent, (6, 0))
        control = button(card, action, lambda: self.sure(control, question, lambda: command(None)) if question else command(control),
                         width=92, height=32, style="quiet", size=13)
        control.configure(fg_color="transparent", border_width=0, hover_color=HOVER)
        control.pack(side="right", anchor="n", padx=(10, 0))
        names = ctk.CTkFrame(card, fg_color="transparent")
        names.pack(side="left", fill="x", expand=True)
        b.text(names, name, 15, INK, True, margin=150)
        if about:
            b.text(names, about, 13, MUTED, margin=150)
        return card

    # ---------- Telegram ----------
    def _bot(self, b):
        b.title("Telegram", "Свой бот управляет только этим компьютером и слушает только вас. Он бесплатный.")
        state = b.card()
        name = b.text(state, "Проверяю…", 15, INK, True, margin=36)
        note = b.text(state, "", 14, MUTED, margin=36)
        row = row_state = b.row(state, (10, 0))
        link = b.button(row, "Открыть моего бота", lambda: self.data and webbrowser.open(self.data["link"]), style="primary")
        restart = b.button(row, "Перезапустить Jarvis", lambda: self.act("restart", control=restart), style="primary")
        off = b.button(row, "Отключить бота", lambda: self.sure(off, "Точно отключить?", lambda: self.act("bot", {"action": "disconnect"})), style="quiet")
        title = b.head("Подключить за две минуты")
        card = b.card()
        b.steps(card, ("Откройте BotFather, это официальный бот Telegram, который создаёт других ботов, и отправьте ему /newbot",
                       "Придумайте имя, подойдёт любое. Потом адрес, он должен кончаться на bot",
                       "BotFather пришлёт сообщение с ключом. Скопируйте его целиком и вставьте сюда. Другим этот ключ не показывайте"))
        row = b.row(card, (10, 0))
        address = f"jarvis_{secrets.randbelow(900000) + 100000}_bot"
        b.button(row, "Открыть BotFather", lambda: webbrowser.open("https://t.me/BotFather"))
        b.button(row, "Скопировать /newbot", lambda: self.copy("/newbot"), style="quiet")
        b.button(b.row(card, (2, 0)), "Скопировать готовый адрес", lambda: self.copy(address, f"Скопировано: {address}"), style="quiet")
        row = b.row(card, (12, 0))
        save = b.button(row, "Подключить", lambda: connect(), style="primary", side="right", pad=(0, 0))
        token = b.entry(row, "Сообщение от BotFather", secret=True, width=120)
        token.pack(side="left", fill="x", expand=True, padx=(0, 10))

        def connect():
            value = token.get()[:3000]
            token.delete(0, "end")
            if value.strip():
                self.act("bot", {"action": "connect", "token": value}, control=save)
        token.bind("<Return>", lambda _: connect())
        b.text(b.frame, "Ключ увидел кто-то ещё? Отправьте BotFather команду /revoke, выберите бота и вставьте сюда новый ключ.", 13, MUTED, pad=(10, 14))

        def fill(d):
            waiting = bool(d.get("link"))
            for control, on in ((link, waiting), (restart, bool(d.get("restart"))), (off, self.paired() or waiting)):
                control.pack(side="left", padx=(0, 8)) if on else control.pack_forget()
            linked = waiting or self.paired()
            note.pack(fill="x") if linked else note.pack_forget()
            row_state.pack(fill="x", pady=(10, 0)) if linked or d.get("restart") else row_state.pack_forget()  # пустая рамка занимала бы 200 точек
            name.configure(text="Бот найден, осталось показать ему хозяина" if waiting else d["bot"] or "Бот не подключён.")
            note.configure(text=f"Откройте бота и нажмите «Запустить». Не открылся? Найдите {d['bot'].split(' ')[1]} в Telegram и отправьте: /start "
                           f"{d['link'].split('start=')[-1]}. Код действует пять минут." if waiting else
                           "Пишите обычными словами или присылайте голосовые: «открой Ютуб», «сделай тише», «какие окна открыты»." if self.paired() else "")
            title.configure(text="Сменить бота" if self.paired() else "Подключить за две минуты")
        return fill

    # ---------- Рассылки ----------
    def _sub(self, b):
        b.title("Рассылки", "Новости, курс, погода и напоминания придут в Telegram, а без него Jarvis скажет их вслух. Компьютер в это время должен быть включён.")
        items = ctk.CTkFrame(b.frame, fg_color=SURFACE)
        items.pack(fill="x")
        card = b.card(pad=(12, 0))
        b.text(card, "Напишите так, как сказали бы вслух", 13, SECONDARY, pad=(0, 3), margin=36)
        row = b.row(card, (0, 0))
        save = b.button(row, "Добавить", lambda: add(), style="primary", side="right", pad=(0, 0))
        phrase = b.entry(row, "присылай новости каждый день в 9", width=120)
        phrase.pack(side="left", fill="x", expand=True, padx=(0, 10))

        def add():
            self.act("sub_add", {"text": phrase.get()}, lambda r: r.get("added") and phrase.delete(0, "end"), save)
        phrase.bind("<Return>", lambda _: add())
        self._examples(b, b.frame, SUB_EXAMPLES, phrase)

        def fill(d):
            b.clear(items)
            for i in d["subs"]:
                self._item(b, items, i["text"][:1].upper() + i["text"][1:], "", "Убрать", lambda c, n=i["id"]: self.act("sub_remove", {"id": n}, control=c))
            if not d["subs"]:
                b.text(items, "Рассылок пока нет.", 14, MUTED)
        return fill

    # ---------- Свой ИИ ----------
    def _ai(self, b):
        lead = b.title("Свой ИИ", "Qwen отвечает прямо на компьютере и бесплатно, но знает не всё. Подключите ИИ по своему ключу, и он поможет там, где Qwen не справится.")
        card = b.card()
        now = b.text(card, "Проверяю…", 15, INK, True, margin=36)
        trouble = b.text(card, "", 13, ERROR, margin=36)
        forget = b.button(b.row(card, (6, 0)), "Удалить ключ", lambda: self.sure(forget, "Точно удалить?", lambda: self.act("ai_forget")), style="quiet")
        card = b.card()
        b.text(card, "Сервис", 13, SECONDARY, pad=(0, 3), margin=36)
        names = {}
        service = b.menu(card, [""], lambda _name: changed())
        service.pack(fill="x")
        base_box = ctk.CTkFrame(card, fg_color=FIELD)
        base = b.entry(base_box, "https://api.example.com/v1", name="Адрес API. Подойдёт и программа на этом компьютере, например LM Studio")
        key_box = ctk.CTkFrame(card, fg_color=FIELD)
        key_box.pack(fill="x")
        key = b.entry(key_box, "", secret=True, name="Ключ API")
        row = b.row(card, (10, 0))
        show = b.button(row, "Показать модели", lambda: models())
        get = b.button(row, "Получить ключ", lambda: webbrowser.open(self.data["ai"]["providers"][provider()]["keys"]), style="quiet")
        model_box = ctk.CTkFrame(card, fg_color=FIELD)
        model_name = b.text(model_box, "Модель", 13, SECONDARY, pad=(8, 3), margin=36)
        model = b.menu(model_box, [""])
        model.pack(fill="x")
        mode_box = ctk.CTkFrame(card, fg_color=FIELD)
        mode_box.pack(fill="x", pady=(8, 0))
        b.text(mode_box, "Когда спрашивать", 13, SECONDARY, margin=36)
        limit = b.entry(card, "100", name="Запросов в сутки, не больше. Их оплачиваете вы по тарифу сервиса")
        save = b.button(b.row(card, (12, 0)), "Подключить", lambda: connect(), style="primary")
        b.head("Что уходит в сервис")
        what = b.text(b.frame, "Ваша фраза и несколько последних реплик беседы. Снимки экрана и файлы остаются на компьютере. Удалять, покупать и "
                      "отправлять сообщения свой ИИ не умеет.", pad=(0, 14))
        box = {}

        def provider():
            return names.get(service.get(), "")

        def changed():
            ai, p = self.data["ai"], provider()
            same = ai["ready"] and ai["provider"] == p
            base_box.pack(fill="x", before=key_box) if p == "custom" else base_box.pack_forget()
            get.pack(side="left") if ai["providers"].get(p, {}).get("keys") else get.pack_forget()
            key.configure(placeholder_text="Сохранён. Вставьте новый, чтобы заменить" if same else "Вставьте ключ")
            model.configure(values=[ai["model"]] if same else [""])
            model.set(ai["model"] if same else "")
            model_box.pack(fill="x", before=mode_box) if same else model_box.pack_forget()

        def models():
            def done(result):
                found = result["models"]
                model.configure(values=found)
                if model.get() not in found:
                    model.set(found[0] if found else "")
                model_name.configure(text=f"Модель, всего {len(found)}. Выберите и нажмите «Подключить»")
                model_box.pack(fill="x", before=mode_box)
            self.act("ai_models", {"provider": provider(), "key": key.get(), "base": base.get()}, done, show)

        def connect():
            if not model.get():
                return self.say("Сначала нажмите «Показать модели» и выберите одну.", bad=True)
            number = limit.get().strip()
            self.act("ai_connect", {"provider": provider(), "key": key.get(), "base": base.get(), "model": model.get(), "mode": box["mode"](),
                                    "limit": int(number) if number.isdecimal() else 100}, lambda _r: (key.delete(0, "end"), changed()), save)

        def fill(d):
            ai = d["ai"]
            if d.get("ai_note"):
                lead.configure(text=d["ai_note"])
                what.configure(text="Ваша фраза и несколько последних реплик беседы. Снимки экрана и файлы туда не уходят. Компьютером управляет основной ИИ, "
                               "а этот только отвечает словами.")
            now.configure(text=f"{ai['providers'][ai['provider']]['name']}, {ai['model']}. Сегодня запросов: {ai['used']} из {ai['limit']}" if ai["ready"] else "Не подключён")
            trouble.configure(text=f"Последний запрос не удался: {ai['problem']}")
            trouble.pack(fill="x", after=now) if ai["ready"] and ai["problem"] else trouble.pack_forget()
            forget.master.pack(fill="x", pady=(6, 0)) if ai["ready"] else forget.master.pack_forget()
            if not names:  # формы заполняем один раз, дальше их правит человек
                names.update({v["name"]: k for k, v in ai["providers"].items()})
                service.configure(values=list(names))
                service.set(next((n for n, k in names.items() if k == ai["provider"]), next(iter(names))))
                base.insert(0, ai["base"] or "")
                limit.insert(0, str(ai["limit"]))
                modes = {**ai["modes"], **({"help": d["help_mode"]} if d.get("help_mode") else {})}
                box["mode"] = b.pick(mode_box, list(modes.items()), ai["mode"])
                changed()
        return fill

    # ---------- Справка ----------
    def _web(self, b):
        b.title("Погода, курсы и факты", "ИИ легко ошибается в датах и именах. Поэтому погоду, курсы и ответы вроде «кто написал…» Jarvis берёт из "
                "открытых источников: Open-Meteo, Центробанка вашей страны, Википедии. Ключи не нужны.")
        card = b.card()
        online = b.switch(card, "Искать точные ответы в интернете", "Счёт, даты и единицы компьютер считает сам, даже без интернета.", False, lambda _on: save())
        b.line(card)
        b.text(card, "Ваш город", 13, SECONDARY, pad=(0, 3), margin=36)
        row = b.row(card, (0, 0))
        control = b.button(row, "Сохранить", lambda: save(control), style="primary", side="right", pad=(0, 0))
        city = b.entry(row, "Ташкент", width=120)
        city.pack(side="left", fill="x", expand=True, padx=(0, 10))
        city.bind("<Return>", lambda _: save(control))

        def save(pressed=None):
            self.act("facts", {"online": bool(online.get()), "city": city.get()}, control=pressed)
        b.head("Что уходит")
        b.text(b.frame, "Только текст самого вопроса или название города. Каждый запрос виден в разделе «Журнал».", pad=(0, 14))

        def fill(d):
            online.select() if d["facts"]["online"] else online.deselect()
            if self.focus_get() is not city._entry and city.get() != d["facts"]["city"]:
                city.delete(0, "end")
                city.insert(0, d["facts"]["city"])
        return fill

    # ---------- С телефона ----------
    def _tel(self, b):
        b.title("Управление с телефона", "Компьютер должен быть включён, с интернетом и не спать. Выберите, что вам нужнее, можно и всё сразу.")
        card = b.card()
        b.text(card, "Команды через Telegram", 16, INK, True, margin=36)
        bot = b.text(card, " ", 14, MUTED, margin=36)
        b.steps(card, ("Откройте своего бота на телефоне и нажмите «Запустить»", "Пишите обычными словами или присылайте голосовые",
                       "Кнопки управления открывает команда /panel, список возможностей — /help"))
        b.button(b.row(card, (10, 0)), "Настроить бота", lambda: self.open("bot"))
        app_card = b.card()
        b.text(app_card, "Приложение «Джарвис» на Android", 16, INK, True, margin=36)
        phone = b.text(app_card, " ", 14, MUTED, margin=36)
        b.steps(app_card, ("Откройте приложение на телефоне. В первый раз телефон и компьютер должны быть в одной сети Wi-Fi", "Получите код и введите его в приложении",
                           "Чтобы увидеть экран компьютера, нажмите значок экрана вверху приложения"))
        row = b.row(app_card, (10, 0))
        ask = b.button(row, "Показать код", lambda: self.act("phone_code", done=lambda r: code.configure(text=r["code"]), control=ask))
        code = ctk.CTkLabel(row, text="", font=font(20, True), text_color=ACCENT)
        code.pack(side="left", padx=8)
        net = b.text(app_card, " ", 13, MUTED, pad=(8, 0), margin=36)
        card = b.card()
        b.text(card, "Весь экран на телефоне", 16, INK, True, margin=36)
        b.text(card, "Видно рабочий стол, можно нажимать и печатать. Это бесплатная программа Google, она работает отдельно от Jarvis.", 14, MUTED, margin=36)
        b.steps(card, ("На компьютере откройте страницу удалённого доступа и войдите в свой Google",
                       "В блоке «Настройка удалённого доступа» нажмите кнопку загрузки и установите программу Google",
                       "Назовите компьютер и придумайте PIN не короче шести цифр. Никому его не говорите",
                       "На телефоне откройте remotedesktop.google.com/access, войдите в тот же аккаунт и введите PIN"))
        b.button(b.row(card, (10, 0)), "Открыть удалённый доступ", lambda: webbrowser.open(desktop_link.DESKTOP))
        b.text(b.frame, "Не подключается? Проверьте, что компьютер не уснул: «Параметры», «Система», «Питание». Закрытая крышка обычно тоже усыпляет его.",
               13, MUTED, pad=(10, 14))

        def fill(d):
            bot.configure(text=f"Подключён {d['bot'].split(' ')[0]}." if self.paired() else "Сначала подключите своего бота, это пара минут.")
            if d.get("phone"):
                p = d["phone"]
                phone.configure(text=f"Подключён телефон: {p['name']}. Новый телефон заменит его." if p["name"] else "Телефон ещё не подключён.")
                net.configure(text=f"Вне дома приложение находит компьютер через Tailscale, он уже работает. Адрес, если спросит: {p['remote']}" if p["remote"] else
                              "Чтобы приложение работало и вне дома, установите Tailscale на компьютер и телефон и войдите в один аккаунт.")
            else:
                app_card.outer.pack_forget()
        return fill

    # ---------- Коннекторы ----------
    def _con(self, b):
        b.title("Коннекторы", "Свяжите Jarvis с календарём, умным домом и другими сервисами. Ключи хранятся в защищённом хранилище системы.")
        items = ctk.CTkFrame(b.frame, fg_color=SURFACE)
        items.pack(fill="x")
        card = b.card(pad=(12, 0))
        b.text(card, "Что подключаем", 13, SECONDARY, margin=36)
        kind = b.pick(card, [(k, v[0]) for k, v in CONNECT.items()], "calendar", lambda _k: changed())
        about = b.text(card, "", 14, MUTED, pad=(10, 0), margin=36)
        name = b.entry(card, name="Название")
        phrase_box = ctk.CTkFrame(card, fg_color=FIELD)
        phrase = b.entry(phrase_box, "запиши расход", name="Фраза. Всё, что скажете после неё, уйдёт в сервис")
        url_box = ctk.CTkFrame(card, fg_color=FIELD)
        url_box.pack(fill="x")
        url = b.entry(url_box, name="Адрес")
        url_name = b.labels[-1][0]
        key_box = ctk.CTkFrame(card, fg_color=FIELD)
        key = b.entry(key_box, secret=True, name="Ключ")
        key_name = b.labels[-1][0]
        remind_box = ctk.CTkFrame(card, fg_color=FIELD)
        remind = b.switch(remind_box, "Напоминать за 10 минут до встречи", "", True, lambda _on: None)
        row = b.row(card, (12, 14 - 14))
        save = b.button(row, "Подключить", lambda: add(), style="primary")

        def changed():
            k = kind()
            _, text, address, hint, secret, title = CONNECT[k]
            about.configure(text=text)
            url_name.configure(text=address)
            key_name.configure(text=secret or "Ключ")
            for field in (name, phrase, url, key):
                field.delete(0, "end")
            url.configure(placeholder_text=hint)
            name.configure(placeholder_text=title)
            for box, on, before in ((phrase_box, k == "webhook", url_box), (key_box, bool(secret), row), (remind_box, k == "calendar", row)):
                box.pack(fill="x", before=before, pady=(8 if box is remind_box else 0, 0)) if on else box.pack_forget()

        def add():
            k = kind()
            self.act("connector_add", {"kind": k, "name": name.get() or CONNECT[k][5], "url": url.get(), "key": key.get() if CONNECT[k][4] else "",
                                       "phrase": phrase.get(), "remind": bool(remind.get())}, lambda _r: changed(), save)
        changed()

        def fill(d):
            b.clear(items)
            for c in d["connectors"]:
                self._item(b, items, c["name"], f"{c['kind_name']} · {c['host']}\n{c['info']}", "Удалить",
                           lambda _c, n=c["id"]: self.act("connector_remove", {"id": n}), "Точно удалить?")
            if not d["connectors"]:
                b.text(items, "Пока ничего не подключено.", 14, MUTED)
        return fill

    # ---------- Сценарии ----------
    def _sc(self, b):
        b.title("Сценарии", "Одна ваша фраза запускает несколько действий. Можно и по расписанию.")
        items = ctk.CTkFrame(b.frame, fg_color=SURFACE)
        items.pack(fill="x")
        card = b.card(pad=(12, 0))
        title = b.text(card, "Новый сценарий", 16, INK, True, margin=36)
        name = b.entry(card, "начинаем работу", name="Фраза")
        steps = b.area(card, 116, "Действия, каждое с новой строки. «Скажи …» произнесёт ваши слова, «подожди 5 секунд» сделает паузу")
        b.text(card, "Время, если нужно само. По каким дням (не выбрано — каждый день)", 13, SECONDARY, pad=(8, 3), margin=36)
        row = b.row(card, (0, 0))
        at = b.entry(row, "08:30", width=70)
        at.pack(side="left", padx=(0, 10))
        days, marks = set(), []

        def toggle(n):
            days.symmetric_difference_update({n})
            paint()

        def paint():
            for n, control in enumerate(marks):
                control.configure(fg_color=INK if n in days else CONTROL, text_color=SURFACE if n in days else SECONDARY, border_color=INK if n in days else CONTROL)
        for n, day in enumerate(DAYS):
            control = button(row, day, lambda n=n: toggle(n), width=36, height=34, size=13)
            control.pack(side="left", padx=(0, 4))
            marks.append(control)
        paint()
        row = b.row(card, (12, 0))
        save = b.button(row, "Сохранить", lambda: store(), style="primary")
        cancel = b.button(row, "Отменить правку", lambda: edit({}), style="quiet")
        cancel.pack_forget()
        card = b.card(pad=(10, 14))
        given = b.area(card, 70, "Вставьте сценарий, который вам прислали. Сначала вы увидите все его шаги")
        read = b.button(b.row(card, (10, 0)), "Прочитать", lambda: self.act("scene_read", {"text": given.get("1.0", "end")}, received, read))
        state = {"old": ""}

        def edit(scene, old=""):
            state["old"] = old
            title.configure(text=f"Изменить «{old}»" if old else "Новый сценарий")
            for field, value in ((name, scene.get("name", "")), (at, scene.get("at") or "")):
                field.delete(0, "end")
                field.insert(0, value) if value else None
            steps.delete("1.0", "end")
            steps.insert("1.0", "\n".join(scene.get("steps", ())))
            days.clear()
            days.update(int(n) for n in scene.get("days") or ())
            paint()
            cancel.pack(side="left") if old else cancel.pack_forget()
            if scene:
                b.frame.update_idletasks()
                b.canvas.yview_moveto(max(0, title.master.outer.winfo_y() - 8) / max(1, b.frame.winfo_height()))
                name.focus_set()

        def received(result):
            given.delete("1.0", "end")
            edit(result["scene"])
            self.say("Проверьте шаги и нажмите «Сохранить».")

        def store():
            when = clock(at.get()) if at.get().strip() else ""
            if at.get().strip() and not when:
                return self.say("Напишите время, например 8:30.", bad=True)
            self.act("scene_save", {"name": name.get(), "steps": steps.get("1.0", "end").strip(), "at": when, "days": sorted(days), "old": state["old"]},
                     lambda _r: edit({}), save)

        def fill(d):
            b.clear(items)
            for s in d["scenes"]:
                when = f"Сам в {s['at']}, " + (", ".join(DAYS[int(n)] for n in s["days"]) if s["days"] else "каждый день") + "\n" if s.get("at") else ""
                box = b.card(items, (6, 0))
                b.text(box, f"«{s['name']}»", 15, INK, True, margin=36)
                b.text(box, when + "\n".join(f"{n}. {step}" for n, step in enumerate(s["steps"], 1)), 13, MUTED, margin=36)
                row = b.row(box)
                go = b.button(row, "Запустить", None, pad=(0, 4))
                go.configure(command=lambda c=go, n=s["name"]: self.act("scene_run", {"name": n}, control=c, timeout=300))
                b.button(row, "Изменить", lambda s=s: edit(s, s["name"]), style="quiet", pad=(0, 0))
                b.button(row, "Поделиться", lambda s=s: self.copy(s["share"], "Сценарий скопирован. Вставьте его в сообщение другу."), style="quiet", pad=(0, 0))
                drop = b.button(row, "Удалить", None, style="quiet", pad=(0, 0))
                drop.configure(command=lambda c=drop, n=s["name"]: self.sure(c, "Точно?", lambda: self.act("scene_delete", {"name": n})))
            if not d["scenes"]:
                b.text(items, "Сценариев пока нет. Создайте первый ниже или скажите «создай сценарий».", 14, MUTED)
        return fill

    # ---------- Журнал ----------
    def _log(self, b):
        b.title("Что ушло с компьютера", "Каждый запрос к справке, своему ИИ и коннекторам: куда и с какими словами. Журнал лежит только на этом компьютере. "
                "Сайты, которые вы открываете, и сообщения Telegram-бота в него не входят.")
        items = ctk.CTkFrame(b.frame, fg_color=SURFACE)
        items.pack(fill="x")
        row = b.row(b.frame, (10, 14))
        wipe = b.button(row, "Очистить журнал", lambda: self.sure(wipe, "Точно очистить?", lambda: self.act("journal_clear")))

        def fill(d):
            b.clear(items)
            for j in d["journal"][:40]:
                when = datetime.fromtimestamp(j["t"]).strftime("%d.%m %H:%M")
                b.text(items, f"{j['to']}{' · ' + str(j['n']) + ' раз за день' if j['n'] > 1 else ''} · {when}", 14, INK, pad=(8, 0))
                b.text(items, f"{j['kind']}: {j['text']}", 13, MUTED)
            if not d["journal"]:
                b.text(items, "Пусто: с компьютера ничего не уходило.", 14, MUTED)
            row.pack(fill="x", pady=(10, 14)) if d["journal"] else row.pack_forget()
        return fill
