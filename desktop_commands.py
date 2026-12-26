"""Панель быстрых команд и локальные настройки окна Jarvis."""

import json
import os
import tempfile
import threading
import tkinter as tk
from pathlib import Path

import customtkinter as ctk

from desktop_theme import ACCENT, BORDER, ERROR, FIELD, INK, LINE, MUTED, SECONDARY, SURFACE, button, font, icon


PRESETS = (
    ("history", "Планы на сегодня"),
    ("note", "Мои задачи"),
    ("expand", "Что у меня сейчас на экране?"),
    ("search", "Объясни ошибку на экране."),
    ("expand", "Что справа внизу на экране?"),
    ("note", "Прочитай экран"),
    ("compact", "Статус ПК"),
    ("clock", "Который час?"),
    ("timer", "Поставь таймер на пять минут."),
    ("calculator", "Открой калькулятор."),
    ("folder", "Открой загрузки."),
    ("note", "Создай заметку."),
    ("pause", "Поставь на паузу."),
)
FAVORITES_KEY = "favorite_commands"


class DesktopPreferences:
    """JSON-настройки рабочего окна Jarvis.

    get(key, default=None) читает текущее значение или возвращает default.
    set(key, value) атомарно сохраняет JSON-совместимое значение и возвращает True.
    При ошибке записи set пробрасывает OSError.
    """

    _write_lock = threading.Lock()

    def __init__(self, path=None):
        self.path = Path(path) if path is not None else Path(__file__).resolve().with_name("desktop_settings.json")

    def _read(self):
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}

    def get(self, key, default=None):
        try:
            return self._read().get(key, default)
        except OSError:
            return default

    def set(self, key, value) -> bool:
        with self._write_lock:
            settings = self._read()
            if key in settings and settings[key] == value:
                return True
            settings[key] = value
            destination = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=self.path.parent,
                    prefix=f".{self.path.name}.", suffix=".tmp", delete=False,
                ) as file:
                    destination = Path(file.name)
                    json.dump(settings, file, ensure_ascii=False, indent=2, allow_nan=False)
                    file.write("\n")
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(destination, self.path)
                destination = None
            finally:
                if destination is not None:
                    destination.unlink(missing_ok=True)
        return True


class CommandsView(ctk.CTkFrame):
    """Готовые и сохранённые фразы. on_pick(text) переносит текст в поле ввода."""

    def __init__(self, parent, store: DesktopPreferences, on_pick):
        super().__init__(parent, corner_radius=0, fg_color="transparent")
        self._store = store
        self._on_pick = on_pick
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        title = ctk.CTkFrame(self, fg_color=SURFACE)
        title.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(title, text="Быстрые команды", text_color=INK,
                     font=font(24, True), height=44).pack(side="left")
        self._feedback_label = ctk.CTkLabel(title, text="", font=font(13), text_color=MUTED)
        self._feedback_label.pack(side="right")
        form = ctk.CTkFrame(self, fg_color=SURFACE)
        form.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        form.grid_columnconfigure(0, weight=1)
        self.command_entry = ctk.CTkEntry(
            form, height=44, corner_radius=9, placeholder_text="Добавьте свою фразу",
            font=font(15), fg_color=FIELD, border_color=BORDER, border_width=1,
            text_color=INK, placeholder_text_color=MUTED,
        )
        self.command_entry.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.command_entry.bind("<Return>", self._save_favorite)
        self.command_entry.bind("<FocusIn>", lambda _: self.command_entry.configure(border_color=ACCENT))
        self.command_entry.bind("<FocusOut>", lambda _: self.command_entry.configure(border_color=BORDER))
        self.save_button = button(form, "Сохранить", self._save_favorite, width=116, height=44, style="primary")
        self.save_button.grid(row=0, column=1)
        self.rows = ctk.CTkScrollableFrame(
            self, corner_radius=0, fg_color=SURFACE, scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=MUTED,
        )
        self.rows.grid(row=2, column=0, sticky="nsew")
        self.rows.grid_columnconfigure(0, weight=1)
        self.rows.bind("<Configure>", self._fit_rows, add="+")
        self.rows._parent_canvas.bind("<Configure>", self._fit_rows, add="+")
        self._phrase_font = font(15)
        self._custom = []
        self._render_commands()

    def _fit_rows(self, _event):
        canvas = self.rows._parent_canvas
        if self.rows.winfo_height() > canvas.winfo_height():
            self.rows._scrollbar.grid()
        else:
            self.rows._scrollbar.grid_remove()
        # Keep the full phrase in the callback even when the row only fits a preview.
        available = canvas.winfo_width()/self._get_widget_scaling() - 252
        if available < 40:
            return
        for item, phrase in self._custom:
            preview = phrase
            if self._phrase_font.measure(preview) > available:
                left, right = 0, len(phrase)
                while left < right:
                    mid = (left+right+1)//2
                    if self._phrase_font.measure(phrase[:mid] + "…") <= available:
                        left = mid
                    else:
                        right = mid - 1
                preview = phrase[:left].rstrip() + "…"
            if item.cget("text") != preview:
                item.configure(text=preview)

    def _saved_phrases(self):
        value = self._store.get(FAVORITES_KEY, [])
        if not isinstance(value, list):
            return []
        return list(dict.fromkeys(phrase.strip() for phrase in value if isinstance(phrase, str) and phrase.strip()))

    def _render_commands(self):
        self._custom.clear()
        for row in self.rows.winfo_children():
            row.destroy()
        items = [("bookmark", text) for text in self._saved_phrases()]
        for index, (symbol, phrase) in enumerate([*items, *PRESETS]):
            row = ctk.CTkFrame(self.rows, corner_radius=0, fg_color=SURFACE)
            row.grid(row=index, column=0, sticky="ew")
            row.grid_columnconfigure(0, weight=1)
            tk.Frame(row, bg=LINE, height=1).grid(row=1, column=0, columnspan=3, sticky="ew")
            def pick(p=phrase):
                self._on_pick(p)

            item = button(row, phrase, pick, height=46, width=50, style="quiet", size=15)
            item.configure(anchor="w", image=icon(symbol, ACCENT if symbol == "bookmark" else MUTED, 20),
                           font=self._phrase_font, border_spacing=9)
            item.grid(row=0, column=0, sticky="ew", pady=4)
            tk.Misc.bind(item, "<FocusIn>", lambda _, r=row: self._reveal(r), add="+")
            if symbol == "bookmark":
                self._custom.append((item, phrase))
                remove = button(row, "Удалить", lambda p=phrase: self._remove_favorite(p),
                                style="quiet", width=84, size=13)
                remove.configure(text_color=MUTED)
                remove.grid(row=0, column=1)
                tk.Misc.bind(remove, "<FocusIn>", lambda _, r=row: self._reveal(r), add="+")
                tk.Misc.bind(item, "<Delete>", lambda _, p=phrase: self._remove_favorite(p))
            insert = button(row, "Вставить", pick, style="quiet", width=105, size=13)
            insert.configure(text_color=MUTED)
            insert.grid(row=0, column=2, padx=(8, 0))
            # The full phrase is already a keyboard-accessible action.
            tk.Frame.configure(insert, takefocus=False)
        self.rows._parent_canvas.yview_moveto(0)
        self._fit_rows(None)

    def _reveal(self, row):
        canvas = self.rows._parent_canvas
        top, bottom = row.winfo_y(), row.winfo_y() + row.winfo_height()
        start, end = canvas.canvasy(0), canvas.canvasy(canvas.winfo_height())
        if top < start or bottom > end:
            offset = top if top < start else bottom - canvas.winfo_height()
            canvas.yview_moveto(offset/max(1, self.rows.winfo_height()))

    def _save_favorite(self, _event=None):
        phrase = self.command_entry.get().strip()
        phrases = self._saved_phrases()
        if not phrase:
            self._feedback_label.configure(text="Введите фразу для сохранения.", text_color=MUTED)
            self.command_entry.focus_set()
        elif phrase in phrases:
            self._feedback_label.configure(text="Эта команда уже сохранена.", text_color=MUTED)
        elif self._write_favorites([phrase, *phrases]):
            self.command_entry.delete(0, "end")
            self._feedback_label.configure(text="Команда сохранена.", text_color=SECONDARY)
        return "break"

    def _remove_favorite(self, phrase):
        if self._write_favorites([p for p in self._saved_phrases() if p != phrase]):
            self._feedback_label.configure(text="Команда удалена.", text_color=SECONDARY)
            self.command_entry.focus_set()
        return "break"

    def _write_favorites(self, phrases):
        try:
            self._store.set(FAVORITES_KEY, phrases)
        except OSError:
            self._feedback_label.configure(text="Не удалось сохранить список команд.", text_color=ERROR)
            return False
        self._render_commands()
        return True
