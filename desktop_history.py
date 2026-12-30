"""Selectable desktop conversation, with in-place search and Markdown export."""

from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox

import customtkinter as ctk
from desktop_theme import (
    ACCENT, BORDER, CONTROL, FIELD, FONT, INK, LINE, MEDIUM, MUTED, SECONDARY, SURFACE,
    button, enable_button, font, icon,
)


class HistoryView(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self._entries = []
        self._pending_text = []
        self._write_job = None
        self._scroll_job = None
        self._follow = True
        self._follow_job = None
        self._search_job = None
        self._search_open = False
        self._last_query = ""
        self._matches = []
        self._active_match = -1
        self._focus_before_search = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        self._build_toolbar()
        self._build_search()
        self._build_transcript()
        self._build_empty_state()
        self._query_trace = self._query.trace_add("write", self._schedule_search)
        self._font_job = None
        if sys.platform == "win32" and tk.TkVersion == 8.6:
            self._font_job = self.after(1500, self._defer_font, None)

    def _defer_font(self, families):
        self._font_job = self.after_idle(self._prepare_fonts, families)

    def _prepare_fonts(self, families):
        # On Windows, Tk 8.6 searches every family synchronously on the first emoji.
        # Spread this one-time work over idle turns, well after the window has opened.
        self._font_job = None
        if families is None:
            families = iter(dict.fromkeys(tkfont.families(self)))
        family = next(families, None)
        if family is None:
            return
        try:
            self.tk.call("font", "actual", (family, -16), "-family")
        except tk.TclError:
            pass
        self._font_job = self.after(40, self._defer_font, families)

    def _build_toolbar(self):
        toolbar = ctk.CTkFrame(self, fg_color=SURFACE)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ctk.CTkLabel(toolbar, text="История диалога", text_color=INK,
                     font=font(24, True), height=44).pack(side="left")
        self._export_button = button(toolbar, "Сохранить", self._export_markdown, width=120,
                                     glyph="save", style="quiet")
        self._export_button.pack(side="right")
        enable_button(self._export_button, False)
        button(toolbar, "Поиск", self.open_search, glyph="search", width=96,
               style="quiet").pack(side="right", padx=(0, 8))
        tk.Frame(self, height=1, bg=LINE).grid(row=0, column=0, sticky="sew")

    def _build_search(self):
        self._search_bar = ctk.CTkFrame(self, fg_color=CONTROL, corner_radius=9,
                                       border_width=1, border_color=BORDER)
        self._search_bar.grid(row=1, column=0, sticky="ew", pady=(10, 6))
        self._search_bar.grid_columnconfigure(0, weight=1)
        self._query = tk.StringVar(self)
        self._search_entry = ctk.CTkEntry(
            self._search_bar, textvariable=self._query, width=90, height=36, fg_color=FIELD,
            border_color=BORDER, text_color=INK, font=ctk.CTkFont(FONT, size=13),
        )
        self._search_entry.grid(row=0, column=0, sticky="ew", padx=(5, 3), pady=5)
        self._search_entry.bind("<Return>", lambda _event: self._advance(1))
        self._search_entry.bind("<Shift-Return>", lambda _event: self._advance(-1))
        self._search_entry.bind("<FocusIn>", lambda _event: self._search_entry.configure(border_color=ACCENT))
        self._search_entry.bind("<FocusOut>", lambda _event: self._search_entry.configure(border_color=BORDER))
        self._counter = ctk.CTkLabel(self._search_bar, text="", width=59, text_color=SECONDARY,
                                     font=ctk.CTkFont(FONT, size=13))
        self._counter.grid(row=0, column=1, padx=(0, 2))
        for column, (glyph, action) in enumerate(
            (("↑", lambda: self._advance(-1)), ("↓", lambda: self._advance(1)), ("×", self.close_search)), 2,
        ):
            button(self._search_bar, glyph, action, width=36, height=34, size=17).grid(row=0, column=column, padx=(0, 4))
        self._search_bar.grid_remove()

    def _build_transcript(self):
        self._transcript = ctk.CTkFrame(self, fg_color="transparent")
        self._transcript.grid(row=2, column=0, sticky="nsew")
        self._transcript.grid_rowconfigure(0, weight=1)
        self._transcript.grid_columnconfigure(0, weight=1)
        rail = ctk.CTkFrame(self._transcript, width=10, fg_color="transparent")
        rail.grid(row=0, column=1, sticky="ns")
        rail.pack_propagate(False)

        self._body_font = tkfont.Font(self, family=FONT)
        self._role_font = tkfont.Font(self, family=MEDIUM)
        self._meta_font = tkfont.Font(self, family=FONT)
        self.text = tk.Text(
            self._transcript, bg=SURFACE, fg=INK, bd=0, highlightthickness=0, wrap="word",
            width=1, height=1, state="disabled", font=self._body_font, cursor="xterm",
            selectbackground="#344E72", selectforeground=INK,
        )
        self.text.grid(row=0, column=0, sticky="nsew")
        self._scrollbar = ctk.CTkScrollbar(rail, width=10, command=self.text.yview,
                                           button_color=BORDER, button_hover_color=MUTED)
        self.text.configure(yscrollcommand=self._update_scrollbar)
        self.text.bind("<Configure>", self._schedule_follow)
        self.text.bind("<Map>", self._schedule_follow)
        self.text.tag_configure("role_user", foreground=INK, font=self._role_font)
        self.text.tag_configure("role_jarvis", foreground=ACCENT, font=self._role_font)
        self.text.tag_configure("role_notice", foreground="#F5BE87", font=self._role_font)
        self.text.tag_configure("meta", foreground=MUTED, font=self._meta_font)
        self.text.tag_configure("meta_user", foreground=MUTED, font=self._meta_font)
        self.text.tag_configure("message_user", foreground=SECONDARY)
        # Ваши реплики лежат на светлой полосе: видно, где кончается ответ и начинается новый вопрос.
        for tag in ("role_user", "meta_user", "message_user"):
            self.text.tag_configure(tag, background=FIELD, lmargincolor=FIELD, rmargincolor=FIELD)
        self.text.tag_configure("match", foreground="#BBDFFF", underline=True)
        self.text.tag_configure("active_match", foreground="#FFE0A5", underline=True)
        self.text.tag_raise("sel")
        self._scale_transcript()
        self._transcript.grid_remove()

    def _build_empty_state(self):
        self._empty = ctk.CTkFrame(self, fg_color="transparent")
        self._empty.grid(row=2, column=0, padx=10)
        ctk.CTkLabel(self._empty, text="", image=icon("history", MUTED, 32)).pack(pady=(0, 8))
        ctk.CTkLabel(self._empty, text="Пока нет сообщений", text_color=SECONDARY,
                     font=font(17, True)).pack()
        ctk.CTkLabel(self._empty, text="Здесь появятся ваши команды и ответы Jarvis.",
                     text_color=MUTED, font=font(14)).pack()

    def _set_scaling(self, new_widget_scaling, new_window_scaling):
        super()._set_scaling(new_widget_scaling, new_window_scaling)
        if hasattr(self, "text"):
            self._scale_transcript()

    def _scale_transcript(self):
        scale = self._get_widget_scaling()
        self._body_font.configure(size=-round(16 * scale))
        self._role_font.configure(size=-round(14 * scale))
        self._meta_font.configure(size=-round(12 * scale))
        self.text.configure(padx=round(2 * scale), pady=round(6 * scale), spacing2=round(3 * scale))
        side = round(16 * scale)
        for tag in ("role_user", "role_jarvis", "role_notice"):
            self.text.tag_configure(tag, spacing1=round(12 * scale), lmargin1=side)
        for tag in ("message", "message_user"):
            self.text.tag_configure(tag, spacing1=round(5 * scale), spacing3=round(13 * scale), lmargin1=side, lmargin2=side, rmargin=side)

    def append_message(self, who, label, channel, timestamp, text, *, pin=False):
        metadata = " · ".join(part for part in (channel, timestamp) if part)
        self._append(label, metadata, text, "user" if who == "user" else "jarvis", pin)

    def append_notice(self, text):
        self._append("Система", "", text, "notice", False)

    def _append(self, label, metadata, text, role, pin):
        if not self._entries:
            self._empty.grid_remove()
            self._transcript.grid()
            enable_button(self._export_button, True)
        self._entries.append((label, metadata, text))
        if pin:
            self._follow = True
        # A reconnect can deliver the whole session in one batch. Update Tk once per batch.
        self._pending_text.extend((
            label, (f"role_{role}",),
            f"    {metadata}\n" if metadata else "\n", ("meta_user" if role == "user" else "meta",),
            f"{text}\n", ("message_user" if role == "user" else "message",),
        ))
        if self._write_job is None:
            self._write_job = self.after_idle(self._flush_text)
        if self._search_open:
            self._schedule_search()

    def _flush_text(self):
        self._write_job = None
        self.text.configure(state="normal")
        try:
            self.text.insert("end", *self._pending_text)
            self._pending_text.clear()
        finally:
            self.text.configure(state="disabled")
        self._schedule_follow()

    def _update_scrollbar(self, first, last):
        at_end = float(last) >= 0.999
        if self._follow_job is None and self.text.winfo_ismapped():
            self._follow = at_end
        # CTkScrollbar.set flushes the entire Tk idle queue. Let wrapping and scrolling
        # settle before drawing it, instead of recursively redrawing from yscrollcommand.
        self._scroll_range = float(first), float(last)
        if self._scroll_job is None:
            self._scroll_job = self.after(16, self._paint_scrollbar)

    def _paint_scrollbar(self):
        self._scroll_job = None
        first, last = self._scroll_range
        shown = self._scrollbar.winfo_manager()
        if first > 0 or last < .999:
            if not shown:
                self._scrollbar.pack(fill="y", expand=True, pady=6)
            if self._scrollbar.get() != (first, last):
                self._scrollbar.set(first, last)
        elif shown:
            self._scrollbar.pack_forget()

    def _schedule_follow(self, _event=None):
        if self._follow and self._follow_job is None:
            self._follow_job = self.after_idle(self._go_to_end)

    def _go_to_end(self):
        if self._follow and self.text.winfo_ismapped():
            # Anchor the last line directly. Measuring every wrapped line here stalls
            # Tk on long transcripts and on each resize.
            self.text.yview("end")
        self._follow_job = None

    def open_search(self, _event=None):
        if not self._search_open:
            self._focus_before_search = self.focus_get()
            self._search_open = True
            self._search_bar.grid()
        self._search_entry.focus_set()
        self._search_entry.select_range(0, "end")
        return "break"

    def close_search(self, _event=None):
        if not self._search_open:
            return False
        self._search_open = False
        self._search_bar.grid_remove()
        self._query.set("")
        self._collect_matches()
        focus = self._focus_before_search
        self._focus_before_search = None
        if focus is not None and focus.winfo_exists() and focus.winfo_viewable():
            focus.focus_set()
        return True

    def _schedule_search(self, *trace):
        if not self._search_open:
            return
        if trace:
            if self._search_job is not None:
                self.after_cancel(self._search_job)
            self._search_job = self.after(75, self._collect_matches)
        elif self._search_job is None:
            self._search_job = self.after_idle(self._collect_matches)

    def _collect_matches(self):
        if self._search_job is not None:
            self.after_cancel(self._search_job)
            self._search_job = None
        if self._write_job is not None:
            self.after_cancel(self._write_job)
            self._flush_text()
        query = self._query.get()
        changed = query != self._last_query
        previous = 0 if changed else max(0, self._active_match)
        self._last_query = query
        self.text.tag_remove("match", "1.0", "end")
        self._matches.clear()
        if query.strip():
            # Tk's native search can return every non-overlapping match in one pass.
            found = self.text.tk.call(self.text._w, "search", "-all", "-exact", "-nocase",
                                      "--", query, "1.0", "end-1c")
            length = len(query)
            ranges = []
            for pos in self.text.tk.splitlist(found):
                start = str(pos)
                end = f"{start}+{length}c"
                self._matches.append((start, end))
                ranges.extend((start, end))
                if len(ranges) == 1024:
                    self.text.tag_add("match", *ranges)
                    ranges.clear()
            if ranges:
                self.text.tag_add("match", *ranges)
        self._active_match = min(previous, len(self._matches) - 1)
        self._highlight_match(reveal=changed)

    def _advance(self, step):
        if self._search_job is not None:
            self._collect_matches()
        if self._matches:
            self._active_match = (self._active_match + step) % len(self._matches)
            self._highlight_match(reveal=True)
        return "break"

    def _highlight_match(self, *, reveal):
        self.text.tag_remove("active_match", "1.0", "end")
        if self._active_match < 0:
            self._counter.configure(text="0 из 0" if self._last_query.strip() else "")
            return
        start, end = self._matches[self._active_match]
        self.text.tag_add("active_match", start, end)
        self._counter.configure(text=f"{self._active_match + 1} из {len(self._matches)}")
        if reveal:
            if self._follow_job is not None:
                self.after_cancel(self._follow_job)
                self._follow_job = None
            self.text.see(start)

    def _export_markdown(self):
        if not self._entries:
            return
        dialog = self.winfo_toplevel()
        filename = filedialog.asksaveasfilename(
            parent=dialog, title="Сохранить диалог Jarvis", initialfile="jarvis-dialog.md",
            defaultextension=".md", filetypes=[("Markdown", "*.md")],
        )
        if filename:
            messages = (f"### {label}{' · ' + metadata if metadata else ''}\n\n{text}"
                        for label, metadata, text in self._entries)
            try:
                Path(filename).write_text("\n\n".join(("# Диалог Jarvis", *messages)) + "\n", encoding="utf-8")
            except OSError as error:
                messagebox.showerror("Не удалось сохранить диалог", str(error), parent=dialog)

    def destroy(self):
        self._query.trace_remove("write", self._query_trace)
        for job in (self._font_job, self._write_job, self._scroll_job, self._follow_job, self._search_job):
            if job is not None:
                self.after_cancel(job)
        super().destroy()
