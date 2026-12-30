"""Рабочее окно голосового ассистента Jarvis."""

import ctypes
import os
import sys
import tkinter as tk
from pathlib import Path

# CustomTkinter может писать предупреждения даже при запуске через pythonw.
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
if sys.stdout is None:
    sys.stdout = sys.stderr

import customtkinter as ctk
from PIL import Image
from desktop_commands import CommandsView, DesktopPreferences
from desktop_core_view import MODE_ACCENTS, CoreView
from desktop_history import HistoryView
from desktop_overlay import DesktopOverlay
from desktop_session import DesktopSession
from desktop_settings import SettingsView, russian_clipboard
from desktop_theme import (
    ACCENT, BORDER, ERROR, FIELD, INK, MUTED, SECONDARY, SURFACE,
    button, enable_button, font, icon,
)


BASE = Path(__file__).resolve().parent
NORMAL_MINIMUM = (690, 540)
COMPACT_MINIMUM = (280, 325)

STATES = {
    "starting": ("Подключение…", ""),
    "offline": ("Jarvis отключён", "Запустите службу, чтобы отправлять команды."),
    "idle": ("Скажите «Джарвис»", ""),
    "off": ("Микрофон выключен", "Jarvis не слушает. Команды можно писать."),
    "listening": ("Слушаю", ""),
    "thinking": ("Готовлю ответ…", ""),
    "speaking": ("Отвечаю", ""),
    "error": ("Ошибка Jarvis", "Подробности в журнале Jarvis."),
}
CHANNELS = {"app": "Текст", "voice": "Микрофон", "telegram": "Telegram", "dictation": "Диктовка"}
OVERLAY_ROLES = {"ВЫ": "listening", "JARVIS": "speaking",
                 "ДИКТОВКА": "listening", "МИКРОФОН": "listening"}


class JarvisApp(ctk.CTk, DesktopSession):
    def __init__(self, autostart=False):
        if sys.platform == "win32":
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Jarvis.Desktop")
        ctk.set_appearance_mode("dark")
        super().__init__(fg_color=SURFACE)
        self.title("Jarvis")
        self.minsize(*NORMAL_MINIMUM)
        scale = self._get_window_scaling()
        screen_width, screen_height = self.winfo_screenwidth(), self.winfo_screenheight()
        width = min(960, max(NORMAL_MINIMUM[0], int((screen_width - 82) / scale)))
        height = min(680, max(NORMAL_MINIMUM[1], int((screen_height - 110) / scale)))
        left = max(0, round((screen_width - width * scale) / 2))
        top = max(0, round((screen_height - height * scale - 60) / 2))
        self.geometry(f"{width}x{height}+{left}+{top}")
        app_icon = BASE / "desktop" / "Jarvis.ico"
        if not app_icon.is_file():
            app_icon = BASE / "jarvis.ico"
        self.app_icon = app_icon

        self.mode = "starting"
        self.microphone_ready = False
        self.mic_off = False
        self.dictating = False
        self.dictation_text = None
        self.page = "home"
        self.setup_offered = False
        self.compact = False
        self.inspecting = False
        self._normal_geometry = None
        self._normal_zoomed = False
        self.awaiting_reply = False
        self.last_text_command = ""
        self.voice_choices = {}
        self.voice_id = None
        self.voice_changed = False
        self.notice_timer = None
        self._composer_status = None
        self._enabled_actions = None
        self.overlay_timer = None
        self.overlay_role = None
        self.overlay = DesktopOverlay(self)
        self.preferences = DesktopPreferences()
        self.speak_var = tk.BooleanVar(self, value=self.preferences.get("speak_text", False) is True)
        self.island_var = tk.BooleanVar(self, value=self.preferences.get("island", True) is not False)
        self.overlay_var = tk.BooleanVar(self, value=self.preferences.get("overlay", True) is not False)
        self.motion_var = tk.BooleanVar(self, value=self.preferences.get("reduce_motion", False) is True)

        self._gutter = None
        self._active_nav = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_header()
        self._build_workspace()
        self._build_composer()
        self._layout()
        self._render_status()
        self.bind("<Configure>", self._reflow, add="+")
        self.bind("<F2>", self._listen)
        self.bind("<F8>", self._toggle_compact)
        self.bind("<F11>", self._toggle_inspection)
        self.bind("<Control-f>", self._find_dialog)
        self.bind("<Control-l>", self._focus_composer)
        if sys.platform == "win32":
            self.bind("<Control-KeyPress>", self._windows_shortcut, add="+")
        russian_clipboard(self)
        self.bind("<Escape>", self._escape)
        for index, page in enumerate(self.pages, 1):
            self.bind(f"<Control-Key-{index}>", lambda _, p=page: self._select_page(p))
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after_idle(self._dark_title_bar)
        self.after(300, self._window_icon, app_icon)  # раньше CustomTkinter поставит свой значок
        self.start_session(autostart=autostart)

    @staticmethod
    def _label(parent, text, size=14, color=INK, medium=False, **kwargs):
        return ctk.CTkLabel(parent, text=text, font=font(size, medium), text_color=color, **kwargs)

    def _build_header(self):
        self.header = ctk.CTkFrame(self, fg_color=SURFACE, corner_radius=0)
        self.header.grid(row=0, column=0, sticky="ew", padx=28, pady=(15, 6))
        self.header.grid_columnconfigure((0, 2), weight=1, uniform="edge")
        brand = ctk.CTkFrame(self.header, fg_color=SURFACE, corner_radius=0)
        brand.grid(row=0, column=0, sticky="w")
        self._label(brand, "  Jarvis", 21, INK, True, image=self._tile(30), compound="left").grid(row=0, column=0)
        self.navigation = ctk.CTkFrame(self.header, fg_color=SURFACE, corner_radius=0)
        self.navigation.grid(row=0, column=1)
        self.nav_buttons, self._markers = {}, {}
        for i, (page, label, width) in enumerate((
            ("home", "Ассистент", 96), ("dialog", "Диалог", 76),
            ("commands", "Команды", 90), ("settings", "Настройки", 102),
        )):
            tab = button(self.navigation, label, lambda p=page: self._select_page(p),
                         width=width, height=40, style="quiet")
            tab.grid(row=0, column=i, padx=3)
            self.nav_buttons[page] = tab
            marker = tk.Frame(self.navigation, height=2, bg=SURFACE)
            marker.grid(row=1, column=i, sticky="ew", padx=round(16*self.header._get_widget_scaling()))
            self._markers[page] = marker
        self.compact_icons = (icon("compact", SECONDARY, 19), icon("expand", SECONDARY, 19))
        tools = ctk.CTkFrame(self.header, fg_color=SURFACE, corner_radius=0)
        tools.grid(row=0, column=2, sticky="e")
        self.mic_icons = (icon("mic", SECONDARY, 19), icon("mic-off", ERROR, 19))
        self.mic_switch = button(tools, "", self._toggle_microphone, width=40, style="quiet")
        self.mic_switch.configure(image=self.mic_icons[0])
        self.mic_switch.grid(row=0, column=0, padx=(0, 4))
        self.compact_button = button(tools, "Мини", self._toggle_compact, width=80, style="quiet")
        self.compact_button.configure(image=self.compact_icons[0])
        self.compact_button.grid(row=0, column=1)

    def _build_workspace(self):
        self.stage = ctk.CTkFrame(self, fg_color=SURFACE, corner_radius=0)
        self.stage.grid_columnconfigure(0, weight=1)
        self.stage.grid_rowconfigure(0, weight=1)
        self.core = CoreView(self.stage, self._toggle_inspection, self._camera_changed)
        self.core.grid(row=0, column=0, sticky="nsew")
        self._build_view_controls()
        self.core.set_reduced_motion(self.motion_var.get())
        self.stage_title = self._label(self.stage, "", 25, INK, True, height=40)
        self.stage_title.grid(row=1, column=0, pady=(2, 0))
        self.stage_hint = self._label(self.stage, "", 14, MUTED, height=26, justify="center")
        self.stage_hint.grid(row=2, column=0, sticky="ew", padx=20)
        self.stage.bind("<Configure>", self._wrap_stage)

        self.history = HistoryView(self)
        self.commands = self.settings = None
        self.pages = {"home": self.stage, "dialog": self.history}
        for name in ("commands", "settings"):
            page = self.pages[name] = ctk.CTkFrame(self, fg_color=SURFACE, corner_radius=0)
            page.grid_columnconfigure(0, weight=1)
            page.grid_rowconfigure(0, weight=1)
        for name, page in self.pages.items():
            page.grid(row=1, column=0, sticky="nsew", pady=(8, 10) if name == "home" else (16, 14))
            page.grid_remove()

    def _build_view_controls(self):
        self.reset_camera = button(self.stage, "Сбросить", self.core.reset_view, style="field",
                                   width=92, height=34, size=13)
        bar = self.view_controls = ctk.CTkFrame(self.stage, fg_color=SURFACE, corner_radius=0)
        bar.grid_columnconfigure(0, weight=1)
        self.view_hint = self._label(bar, "", 14, MUTED)
        self.view_hint.grid(row=0, column=0, sticky="w")
        for col, symbol, step in ((1, "−", -1), (3, "+", 1)):
            button(bar, symbol, lambda n=step: self.core.change_zoom(n),
                   width=36, height=36, size=20, style="quiet").grid(row=0, column=col)
        self.zoom_label = self._label(bar, "100%", 14, SECONDARY, True, width=52)
        self.zoom_label.grid(row=0, column=2)
        button(bar, "Сбросить", self.core.reset_view, width=82, height=36, size=13,
               style="quiet").grid(row=0, column=4, padx=(2, 4))
        self.done_button = button(bar, "Готово", self._toggle_inspection, width=80, height=36, size=13)
        self.done_button.grid(row=0, column=5)

    def _camera_changed(self):
        if self.core.adjusted and not self.inspecting:
            self.reset_camera.place(relx=.98, y=2, anchor="ne")
        else:
            self.reset_camera.place_forget()
        self.zoom_label.configure(text=f"{self.core.zoom:.0%}")
        self.view_hint.configure(text="Shift и мышь для сдвига" if self.core.zoom > 1 else "Потяните мышью для вращения")

    def _toggle_inspection(self, _event=None):
        if not self.compact and self.page != "home":
            self._select_page("home")
        self.inspecting = not self.inspecting
        self.core.set_inspecting(self.inspecting)
        if self.inspecting:
            self.header.grid_remove()
            self.footer.grid_remove()
            self.stage_title.grid_remove()
            self.stage_hint.grid_remove()
            if self.compact:
                self.view_hint.grid_remove()
            else:
                self.view_hint.grid()
            self.done_button.configure(width=62 if self.compact else 88)
            self.view_controls.grid(row=3, column=0, sticky="ew", padx=4 if self.compact else 24, pady=(4, 6))
            self.core.focus_set()
        else:
            self.view_controls.grid_remove()
            self.header.grid()
            self.stage_title.grid()
            self._layout()
            self._render_status()
            self.focus_set()
        self._camera_changed()
        return "break"

    def _wrap(self, label, physical_width, margin=0):
        width = max(100, int(physical_width / label._get_widget_scaling()) - margin)
        if label.cget("wraplength") != width:
            label.configure(wraplength=width)

    def _wrap_stage(self, event):
        for label in (self.stage_title, self.stage_hint):
            self._wrap(label, event.width, margin=48)

    def _build_composer(self):
        self.footer = ctk.CTkFrame(self, fg_color=SURFACE, corner_radius=0)
        self.footer.grid(row=2, column=0, sticky="ew", pady=(16, 28))
        self.footer.grid_columnconfigure(0, weight=1)
        self.composer_notice = self._label(self.footer, "", 13, MUTED, height=22, justify="center")
        self.composer_notice.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.footer.bind("<Configure>", lambda e: self._wrap(self.composer_notice, e.width, margin=12))

        composer = self.composer = ctk.CTkFrame(
            self.footer, fg_color=FIELD, border_color=BORDER, border_width=1, corner_radius=16,
        )
        composer.grid(row=1, column=0, sticky="ew")
        composer.grid_columnconfigure(1, weight=1)
        self._keyboard = self._label(composer, "", image=icon("keyboard", MUTED, 22), width=24)
        self._keyboard.grid(row=0, column=0, padx=(19, 10))
        self._keyboard.bind("<Button-1>", self._focus_composer)

        self.draft = tk.StringVar(self)
        self.entry = ctk.CTkEntry(
            composer, height=44, width=64, textvariable=self.draft, font=font(16),
            text_color=INK, border_width=0, fg_color=FIELD, corner_radius=0,
        )
        self.entry.grid(row=0, column=1, sticky="ew", padx=(0, 10), pady=9)
        self.placeholder = self._label(composer, "Введите команду", 16, MUTED, anchor="w", fg_color=FIELD)
        self.placeholder.grid(row=0, column=1, sticky="w", padx=6)
        self.placeholder.bind("<Button-1>", self._focus_composer)
        self.entry.bind("<Return>", self._send)
        self.entry.bind("<Up>", self._recall_command)
        self.entry.bind("<FocusIn>", lambda _: self._entry_focus(True))
        self.entry.bind("<FocusOut>", lambda _: self._entry_focus(False))

        self.mic_button = button(composer, "F2", self._listen, glyph="mic", style="primary",
                                 width=78, height=44, icon_size=20, radius=10)
        self.start_button = button(composer, "Запустить", self.start_service, glyph="play",
                                   style="primary", width=126, height=44, radius=10)
        self.send_button = button(composer, "Отправить", self._send, glyph="send",
                                  style="primary", width=127, height=44, radius=10)
        self.stop_button = button(composer, "Стоп", self._stop, glyph="stop", style="neutral",
                                  width=98, height=44, icon_size=14, radius=10)
        for action in (self.start_button, self.mic_button, self.send_button, self.stop_button):
            action.grid(row=0, column=2, padx=9, pady=9)
            action.grid_remove()
        self._entry_active = False
        self._action = None
        self.draft.trace_add("write", self._draft_changed)

    def _busy(self):
        """Есть что останавливать: команда выполняется или Jarvis говорит."""
        return self.mode == "speaking" or self.mode == "thinking" and (self.microphone_ready or self.awaiting_reply)

    def _stop(self):
        self._session_request("/stop", {}, lambda _: None, timeout=5)

    def _entry_focus(self, active):
        self._entry_active = active
        self.composer.configure(border_color=ACCENT if active else BORDER)
        self._draft_changed()

    def _draft_changed(self, *_args):
        draft = self.draft.get()
        show = not draft and not self._entry_active
        if show != bool(self.placeholder.winfo_manager()):
            if show:
                self.placeholder.grid()
            else:
                self.placeholder.grid_remove()
        if self.mode == "offline":
            action = self.start_button
        elif draft.strip():
            action = self.send_button
        elif self._busy():
            action = self.stop_button
        else:
            action = self.mic_button
        if self._action is not action:
            if self._action is not None:
                self._action.grid_remove()
            self._action = action
            action.grid()

    def _open(self, page):
        """Команды и настройки собираем при первом открытии: так окно появляется быстрее."""
        if page == "commands" and self.commands is None:
            self.commands = CommandsView(self.pages["commands"], self.preferences, self._pick_command)
            self.commands.grid(row=0, column=0, sticky="nsew")
        elif page == "settings" and self.settings is None:
            self.settings = SettingsView(self.pages["settings"], self)
            self.settings.grid(row=0, column=0, sticky="nsew")

    def show_settings(self, tab):
        """Раздел настроек: по вкладке, из меню у часов или по просьбе «настрой Джарвиса»."""
        self._select_page("settings")
        self.settings.open(tab)

    def on_open(self, tab):
        self.show_settings(tab)
        self.deiconify()
        self.attributes("-topmost", True)
        self.lift()
        self.focus_force()
        self.after(400, lambda: self.attributes("-topmost", self.compact))

    def _tile(self, side):
        """Значок Jarvis ровно в пикселях экрана: без растягивания он остаётся чётким."""
        pixels = round(side*self._get_window_scaling())
        with Image.open(self.app_icon) as picture:
            size = min((s for s in picture.info["sizes"] if s[0] >= pixels), default=(256, 256))
            picture.size = size
            image = picture.convert("RGBA")
        return ctk.CTkImage(image, size=(side, side))

    def _window_icon(self, path):
        """Tk отдаёт Windows значок под Alt+Tab, а панель задач его ужимает. Даём ей рисунок в её размере."""
        if not path.is_file():
            return
        self.iconbitmap(str(path))
        if sys.platform != "win32":
            return
        user32 = ctypes.windll.user32
        user32.LoadImageW.restype = ctypes.c_void_p
        user32.LoadImageW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint)
        user32.SendMessageW.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p)
        side = round(24*self._get_window_scaling())
        picture = user32.LoadImageW(None, str(path), 1, side, side, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        if picture:
            self.update_idletasks()
            user32.SendMessageW(user32.GetParent(self.winfo_id()), 0x80, 1, picture)  # WM_SETICON, ICON_BIG

    def _speaker_dialog(self):
        if not self._session_ready():
            return
        from tkinter import messagebox

        dialog = ctk.CTkToplevel(self, fg_color=SURFACE)
        dialog.title("Мой голос")
        dialog.transient(self)
        dialog.geometry(f"490x326+{max(0, self.winfo_rootx()+70)}+{max(0, self.winfo_rooty()+70)}")
        dialog.resizable(False, False)
        dialog.grab_set()
        active = (BASE / "speaker_profile.npy").exists()
        phrases = (
            "Сегодня утром я хочу узнать погоду и планы на день.",
            "Поставь любимую музыку и сделай звук немного тише.",
            "Завтра после обеда напомни мне забрать заказ.",
        )
        step = 0
        heading = self._label(dialog, "Фильтр голоса " + ("включён" if active else "выключен"), 21, INK, True)
        heading.pack(anchor="w", padx=24, pady=(22, 10))
        self._label(dialog, "Запишите три фразы в тишине. На ПК сохранится только голосовой профиль. "
                    "Фильтр может ошибаться и пропускать записи вашего голоса.",
                    14, SECONDARY, justify="left", wraplength=436).pack(anchor="w", padx=24)
        prompt = self._label(dialog, phrases[0], 17, INK, True, height=68, justify="left", wraplength=435)
        prompt.pack(anchor="w", padx=24, pady=(6, 0))
        status = self._label(dialog, "Нажмите «Записать» и прочтите фразу за 4,5 секунды.", 13, ACCENT,
                             height=39, wraplength=435, justify="left")
        status.pack(anchor="w", padx=24)
        actions = ctk.CTkFrame(dialog, fg_color=SURFACE)
        actions.pack(side="bottom", fill="x", padx=24, pady=20)

        def done(result):
            nonlocal step
            if not dialog.winfo_exists():
                return
            dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
            enable_button(record, True)
            enable_button(remove, active)
            if not result or not result.get("ok"):
                if (result or {}).get("reset"):
                    step = 0
                status.configure(text=(result or {}).get("error", "Нет связи со службой."), text_color=ERROR)
            elif step in (2, -1):
                self.on_notice("Фильтр голоса включён." if step == 2 else "Голосовой профиль удалён.")
                dialog.destroy()
                return
            else:
                step += 1
                status.configure(text="Образец принят. Запишите следующую фразу.", text_color=ACCENT)
            step = max(0, step)
            prompt.configure(text=phrases[step])
            record.configure(text=f"Записать  {step + 1} / 3")

        def submit(forget=False):
            nonlocal step
            if forget:
                if not messagebox.askyesno("Мой голос", "Удалить профиль и отключить фильтр?", parent=dialog):
                    return
                step = -1
            enable_button(record, False)
            enable_button(remove, False)
            dialog.protocol("WM_DELETE_WINDOW", lambda: None)
            # Если служба перезапустится, DesktopSession отбросит ответ старой сессии.
            dialog.after(13500, lambda: dialog.protocol("WM_DELETE_WINDOW", dialog.destroy))
            status.configure(text="Удаляю профиль…" if forget else "Идёт запись. Говорите сейчас…", text_color=ACCENT)
            self._session_request("/speaker", {"step": step}, done, timeout=12)

        record = button(actions, "Записать  1 / 3", submit, style="primary", width=158)
        record.pack(side="right")
        remove = button(actions, "Удалить профиль", lambda: submit(True), style="quiet", width=150)
        if active:
            remove.pack(side="left")

    def _reflow(self, event):
        if event.widget is self:
            self._fit_content(event.width)

    def _fit_content(self, physical_width):
        if self.inspecting:
            return
        width = round(physical_width / self.header._get_widget_scaling())
        gutter = 14 if self.compact else max(28, (width-900)//2) if self.page == "settings" else max(30, (width-680)//2)
        if self._gutter == gutter:
            return
        self._gutter = gutter
        if self.page != "home" and not self.compact:
            self.pages[self.page].grid(padx=gutter)
        if self.compact or self.page in ("home", "dialog"):
            inset = 0 if self.compact or self.page == "dialog" else min(40, max(0, (width-680)//2))
            self.footer.grid(padx=gutter+inset)

    def _layout(self):
        visible = "home" if self.compact else self.page
        for name, view in self.pages.items():
            if name == visible:
                view.grid()
            else:
                view.grid_remove()
            if self._active_nav is None or (name == self.page) != (name == self._active_nav):
                self.nav_buttons[name].configure(text_color=INK if name == self.page else MUTED)
                self._markers[name].configure(bg=ACCENT if name == self.page else SURFACE)
        self._active_nav = self.page
        if visible in ("home", "dialog"):
            self.footer.grid()
        else:
            self.footer.grid_remove()
        self._gutter = None
        self._fit_content(self.winfo_width())
        self._draft_changed()
        self._render_composer_status()

    def _select_page(self, page):
        self._open(page)
        if self.inspecting:
            self._toggle_inspection()
        if self.compact:
            self._toggle_compact()
        if self.page != page:
            self.page = page
            self._layout()
            self.focus_set()
            if page == "settings":
                self.settings.open(self.settings.tab)
        return "break"

    def _escape(self, _event=None):
        if self.inspecting:
            return self._toggle_inspection()
        if self.compact:
            return self._toggle_compact()
        if self.page == "dialog" and self.history.close_search():
            self.entry.focus_set()
        elif self.page != "home":
            self._select_page("home")
        else:
            self.focus_set()
        return "break"

    def _toggle_compact(self, _event=None):
        if self.inspecting:
            self._toggle_inspection()
        self.compact = not self.compact
        self.attributes("-topmost", self.compact)
        self.placeholder.configure(text="Команда" if self.compact else "Введите команду")
        self.start_button.configure(text="Пуск" if self.compact else "Запустить", width=78 if self.compact else 126)
        self.send_button.configure(text="Ввод" if self.compact else "Отправить", width=82 if self.compact else 127)
        if self.compact:
            self._normal_zoomed = self.state() == "zoomed"
            if self._normal_zoomed:
                self.state("normal")
                self.update_idletasks()
            self._normal_geometry = self.geometry()
            self.minsize(*COMPACT_MINIMUM)
            self.navigation.grid_remove()
            self.header.grid(padx=16, pady=(6, 0))
            self.compact_button.configure(text="Открыть", width=108, image=self.compact_icons[1])
            self.stage_title.configure(font=font(18, True), height=28)
            self._keyboard.grid_remove()
            self.entry.grid(padx=(14, 0))
            self.placeholder.grid(padx=20)
            self.footer.grid(pady=(0, 14))
            self.geometry("344x402")
        else:
            self.minsize(*NORMAL_MINIMUM)
            self.navigation.grid()
            self.header.grid(padx=28, pady=(15, 6))
            self.compact_button.configure(text="Мини", width=80, image=self.compact_icons[0])
            self.stage_title.configure(font=font(25, True), height=40)
            self._keyboard.grid()
            self.entry.grid(padx=(0, 10))
            self.placeholder.grid(padx=6)
            self.footer.grid(pady=(16, 28))
            self.update_idletasks()
            self.geometry(self._normal_geometry)
            if self._normal_zoomed:
                self.state("zoomed")
        self._layout()
        self._render_status()
        self.focus_set()
        return "break"

    def _focus_composer(self, _event=None):
        if self.inspecting:
            self._toggle_inspection()
        if not self.compact and self.page not in ("home", "dialog"):
            self._select_page("home")
        self.entry.focus_set()
        return "break"

    def _windows_shortcut(self, event):
        # Tk may return an unknown keysym with the Russian layout on Windows.
        if event.state & 0x20001:  # leave Shift, Alt and AltGr combinations alone; 8 is just Num Lock
            return
        if event.keycode == ord("F"):
            return self._find_dialog()
        if event.keycode == ord("L"):
            return self._focus_composer()

    def _find_dialog(self, _event=None):
        self._select_page("dialog")
        return self.history.open_search()

    def _pick_command(self, text):
        self._focus_composer()
        if self.entry.get().strip() and self.entry.get() != text:
            self._flash_composer("Черновик сохранён. Очистите поле, чтобы подставить команду.", MUTED)
            return
        self.entry.delete(0, "end")
        self.entry.insert(0, text)
        self.entry.icursor("end")

    def _recall_command(self, _event=None):
        if not self.entry.get() and self.last_text_command:
            self.entry.insert(0, self.last_text_command)
            self.entry.icursor("end")
            return "break"

    def _listen(self, _event=None):
        if self.microphone_ready and self.mode not in ("listening", "offline", "starting") and not self.dictating:
            self.listen_command()
        return "break"

    def _send(self, _event=None):
        text = self.entry.get().strip()
        if text and self.mode not in ("offline", "starting") and self.send_command(text, self.speak_var.get()):
            self.last_text_command = text
            self.entry.delete(0, "end")
            if not self.compact:
                self._select_page("dialog")
                self.entry.focus_set()
        return "break"

    def _preview_selected(self):
        voice_id = self.voice_choices.get(self.voice_menu.get())
        if voice_id and self.mode not in ("offline", "starting"):
            self.preview_voice(voice_id)

    def _apply_selected(self):
        voice_id = self.voice_choices.get(self.voice_menu.get())
        if voice_id and voice_id != self.voice_id and self.mode not in ("offline", "starting"):
            self.apply_voice(voice_id)

    def _cycle_voice(self, direction):
        if self.voice_menu.cget("state") == "normal":
            labels = list(self.voice_choices)
            index = labels.index(self.voice_menu.get())
            self.voice_menu.set(labels[(index + direction) % len(labels)])
            self._voice_selection_changed()
        return "break"

    @property
    def voice_menu(self):
        return self.settings.voice_menu if self.settings else None

    def _voice_selection_changed(self, _label=None):
        if self.voice_menu is None:
            return
        selected = self.voice_choices.get(self.voice_menu.get())
        available = bool(selected) and self.mode not in ("offline", "starting")
        self.voice_menu.configure(state="normal" if available else "disabled")
        tk.Frame.configure(self.voice_menu, takefocus=available)
        enable_button(self.settings.preview_button, available)
        enable_button(self.settings.apply_button, available and selected != self.voice_id)

    def _render_status(self):
        mode = "listening" if self.dictating else self.mode
        title, hint = STATES[mode]
        if self.dictating:
            title, hint = "Диктовка", "Текст появится в активном окне."
        elif mode == "thinking" and not self.microphone_ready and not self.awaiting_reply:
            mode, title, hint = "starting", "Подключаюсь…", "Текстовые команды уже доступны."
        elif mode == "idle" and not self.microphone_ready:
            title = "Доступен текстовый ввод"
        pilot_status = getattr(self, "_pilot_status", "")
        if pilot_status and mode in ("idle", "thinking", "listening"):
            title = "Пилот · " + pilot_status
            hint = "Скажите «Стоп» или нажмите Esc" if mode == "thinking" else "Управление голосом · Qwen"
        if self.stage_title.cget("text") != title:
            self.stage_title.configure(text=title)
        if self.stage_hint.cget("text") != hint:
            self.stage_hint.configure(text=hint)
        show_hint = bool(hint) and not self.inspecting
        if show_hint != bool(self.stage_hint.winfo_manager()):
            if show_hint:
                self.stage_hint.grid()
            else:
                self.stage_hint.grid_remove()
        self.core.set_mode(mode)

        connected = self.mode not in ("offline", "starting")
        mic = connected and self.microphone_ready
        enabled = (mic, mic and mode != "listening", connected)
        for i, control in enumerate((self.mic_switch, self.mic_button, self.send_button)):
            if self._enabled_actions is None or self._enabled_actions[i] != enabled[i]:
                enable_button(control, enabled[i])
        self._enabled_actions = enabled
        self._voice_selection_changed()
        self._draft_changed()
        self._render_composer_status()

    def on_status(self, mode):
        if mode not in STATES:
            return
        self.mode = mode
        if mode in ("offline", "error"):
            self.awaiting_reply = False
        if mode != "listening" and self.overlay_role == "МИКРОФОН":
            self._hide_overlay()
        self._render_status()

    def on_level(self, level):
        self.core.set_level(level)

    def on_microphone(self, available):
        self.microphone_ready = available
        self._render_status()
        if self.settings and self.page == "settings":
            self.settings.refresh()
        if available and not self.setup_offered:  # решает служба: настройка открывается сама только один раз
            self.setup_offered = True
            self._session_request("/hub", {"first": True}, lambda _: None, timeout=15)

    def _toggle_microphone(self):
        self.switch_microphone(self.mic_off)

    def on_mic_off(self, off):
        """Перечёркнутый микрофон в окне и на панели задач."""
        self.mic_off = off
        self.mic_switch.configure(image=self.mic_icons[off])
        self._window_icon(self.app_icon.with_name("Jarvis-off.ico") if off else self.app_icon)
        self._render_status()

    def on_dictation(self, active):
        self.dictating = active
        if active:
            self.dictation_text = None
            self.awaiting_reply = False
            self._show_overlay("ДИКТОВКА", "Слушаю…", 9500)
        elif self.overlay_role == "ДИКТОВКА":
            self._hide_overlay()
        self._render_status()

    def on_voices(self, voices, voice_id):
        self.voice_changed = self.voice_id != voice_id
        self.voice_id = voice_id
        selection = self.voice_choices.get(self.voice_menu.get()) if self.voice_menu else None
        self.voice_choices = {}
        for voice in voices:
            label = voice["label"]
            if label in self.voice_choices:
                label = f"{label} · {voice['id']}"
            self.voice_choices[label] = voice["id"]
        self.show_voices(selection)

    def show_voices(self, selection=None):
        """Список голосов в разделе «Голос и окно», если он уже открыт."""
        if self.voice_menu is None:
            return
        voice_id = self.voice_id
        self.voice_menu.configure(values=list(self.voice_choices) or ["Голоса недоступны"])
        saved = next((label for label, vid in self.voice_choices.items() if vid == voice_id), None)
        chosen = next((label for label, vid in self.voice_choices.items() if vid == selection), None)
        if self.voice_changed:
            chosen, self.voice_changed = saved, False
        self.voice_menu.set(chosen or saved or next(iter(self.voice_choices), "Голоса недоступны"))
        self._voice_selection_changed()

    def on_event(self, event):
        who = event.get("who")
        text = event.get("text", "").strip()
        if not text or who not in ("user", "jarvis"):
            return
        source = event.get("channel")
        history = event.get("history")
        self.history.append_message(who, "Вы" if who == "user" else "Jarvis", CHANNELS.get(source),
                                    event.get("time"), text, pin=source == "app" and who == "user" and not history)

        if who == "user":
            self.awaiting_reply = not history and source != "dictation"
            if source == "dictation":
                self.dictation_text = text
            elif source == "app":
                self.last_text_command = text
        else:
            self.awaiting_reply = False
        self._render_composer_status()
        # Субтитры речи (под сферой и поверх других окон) выключены: на экране только сфера.
        # Текст диктовки по-прежнему показывается — по нему видно, что печатается.
        if not history and source == "dictation" and who == "user":
            duration = min(14000, 3400 + len(text.split()) * 340)
            self._show_overlay("ДИКТОВКА", text, duration)

    def on_notice(self, text):
        self.awaiting_reply = False
        if self.page == "settings" and not self.compact:
            self.settings.say(text)
        else:
            self._flash_composer(text, ERROR)
            self.history.append_notice(text)

    def _flash_composer(self, text, color):
        self._composer_status = None
        self.composer_notice.configure(text=text, text_color=color)
        self.composer_notice.grid()
        if self.notice_timer is not None:
            self.after_cancel(self.notice_timer)
        self.notice_timer = self.after(6500, self._clear_notice)

    def _clear_notice(self):
        self.notice_timer = None
        self._render_composer_status()

    def _render_composer_status(self):
        if self.notice_timer is not None:
            return
        text = ""
        if self.page == "dialog" and not self.compact:
            if self.awaiting_reply:
                text = "Готовлю ответ…"
            elif self.dictating:
                text = "Диктовка"
            elif self.mode == "thinking" and not self.microphone_ready:
                text = "Подключаю микрофон…"
            elif self.mode not in ("idle", "off"):
                text = STATES[self.mode][0]
        if text == self._composer_status:
            return
        self._composer_status = text
        if text:
            self.composer_notice.configure(text=text, text_color=ACCENT)
            self.composer_notice.grid()
        else:
            self.composer_notice.grid_remove()

    def _save_preference(self, name, variable):
        try:
            self.preferences.set(name, variable.get())
        except OSError:
            self.on_notice("Настройка действует до перезапуска окна. Сохранить её не удалось.")

    def _toggle_motion(self):
        self.core.set_reduced_motion(self.motion_var.get())
        self._save_preference("reduce_motion", self.motion_var)

    def _toggle_overlay(self):
        self._save_preference("overlay", self.overlay_var)
        if not self.overlay_var.get():
            self._hide_overlay()
        elif self.dictating:
            self._show_overlay("ДИКТОВКА", self.dictation_text or "Слушаю…", 9500)

    def _show_overlay(self, role, text, duration):
        if not self.overlay_var.get():
            return
        # Subtitles belong over other apps. This window already shows the same speech.
        if not self.inspecting and (self.compact or self.page in ("home", "dialog")) and self.focus_displayof() is not None:
            self._hide_overlay()
            return
        if self.overlay_timer is not None:
            self.after_cancel(self.overlay_timer)
        self.overlay.show(role, text, MODE_ACCENTS[OVERLAY_ROLES[role]])
        self.overlay_role = role
        self.overlay_timer = self.after(duration, self._hide_overlay)

    def _hide_overlay(self):
        if self.overlay_timer is not None:
            self.after_cancel(self.overlay_timer)
            self.overlay_timer = None
        self.overlay_role = None
        self.overlay.hide()

    def _dark_title_bar(self):
        if sys.platform == "win32":
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            dark = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))

    def _close(self):
        self.close_session()
        self._hide_overlay()
        self.overlay.close()
        self.destroy()


if __name__ == "__main__":
    window = JarvisApp(autostart="--autostart-service" in sys.argv[1:])
    for argument in sys.argv[1:]:
        if argument.startswith("--settings="):
            window.after(200, window.show_settings, argument.partition("=")[2])
    window.mainloop()
