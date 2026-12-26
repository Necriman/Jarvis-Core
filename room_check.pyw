"""Пошаговая проверка установленной службы. Не сохраняет аудио или текст диалога."""
import json
import queue
import re
import threading
import time
import winsound

import customtkinter as ctk
import numpy as np

import config
from desktop_session import _call
from desktop_theme import ACCENT, CONTROL, INK, MUTED, SECONDARY, SURFACE, button, enable_button, font

STATUS = config.BASE_DIR / "room_check.json"
LINES = (
    "Сегодня утром я хочу узнать погоду и планы на день.",
    "Поставь любимую музыку и сделай звук немного тише.",
    "Завтра после обеда напомни мне забрать заказ.",
)
TEST = "Джарвис, который час?"


def match(events):
    asked = False
    for e in events:
        if e["channel"] != "voice":
            continue
        if e["who"] == "user":
            asked = bool(re.search(r"который (?:сейчас )?час|сколько (?:сейчас )?времени", e["text"].lower()))
        elif asked and re.search(r"\b\d{1,2}:\d\d\b", e["text"]):
            return True
    return False


def levels(chunks):
    if len(chunks) < 12:
        return {}
    audio = np.frombuffer(b"".join(chunks), dtype=np.int16).astype("f")
    frames = audio[:len(audio)//800*800].reshape(-1, 800)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    quiet, high = np.percentile(rms, [20, 95])
    data = {"noise":round(float(quiet)), "level":round(float(high)),
            "contrast_db":round(float(20*np.log10(max(high, 1)/max(quiet, 1))))}
    return data


class RoomCheck(ctk.CTk):
    def __init__(self):
        ctk.set_appearance_mode("dark")
        super().__init__(fg_color=SURFACE)
        self.title("Jarvis  ·  Проверка голоса")
        scale = self._get_window_scaling()
        self.geometry(f"690x460+{max(0, int((self.winfo_screenwidth()-690*scale)/2))}"
                      f"+{max(0, int((self.winfo_screenheight()-460*scale)/2))}")
        self.minsize(620, 430)
        self.attributes("-topmost", True)
        self.after(2500, lambda: self.attributes("-topmost", False))
        self.messages = queue.SimpleQueue()
        self.cancel = threading.Event()
        self.protocol("WM_DELETE_WINDOW",self.close)
        self.step = 3 if config.SPEAKER_PROFILE.exists() else 0
        self.info = {"profile": self.step == 3}
        self.running = False
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        self.label = self.line(0, 15, ACCENT, True, (30,10))
        self.bar = ctk.CTkProgressBar(self, height=4, fg_color=CONTROL, progress_color=ACCENT)
        self.bar.grid(row=1, column=0, padx=34, sticky="ew")
        self.title_line = self.line(2, 34, INK, True)
        self.explain = self.line(3, 17, SECONDARY, False, (0, 16))
        self.foot = self.line(4, 13, MUTED, False, (0,20))
        row = ctk.CTkFrame(self, fg_color=SURFACE)
        row.grid(row=5,column=0,sticky="ew",padx=34,pady=(0,28))
        self.exit_btn = button(row, "Закрыть", self.close, style="quiet", width=105)
        self.exit_btn.pack(side="left")
        self.start = button(row, "", self.go, style="primary", width=230, height=46, size=16)
        self.start.pack(side="right")
        self.ready()
        self.after(60, self.poll)

    def line(self, row, size, color, strong=False, pad=0):
        obj = ctk.CTkLabel(self, text="", font=font(size,strong), text_color=color, justify="left",
                           wraplength=550, anchor="w")
        obj.grid(row=row,column=0,sticky="ew",padx=34,pady=pad)
        return obj

    def progress(self, phase, **changes):
        self.info.update(phase=phase, step=self.step, **changes)
        tmp = STATUS.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(self.info, ensure_ascii=False),encoding="utf-8")
            tmp.replace(STATUS)
        except OSError:
            pass

    def close(self):
        self.cancel.set()
        self.progress("closed")
        self.destroy()

    def show(self, label, title, detail, foot, fraction):
        self.label.configure(text=label)
        self.title_line.configure(text=title)
        self.explain.configure(text=detail)
        self.foot.configure(text=foot)
        self.bar.set(fraction)

    def ready(self, error=""):
        self.running=False
        if self.step < 3:
            self.show(f"МОЙ ГОЛОС     /     ОБРАЗЕЦ {self.step+1} ИЗ 3", LINES[self.step],
                      error or "В тишине нажмите кнопку. После сигнала прочтите фразу обычным голосом за 4,5 секунды.",
                      "Три образца включат фильтр. На ПК сохранится числовой профиль без аудиозаписей.",self.step/3)
            self.start.configure(text=f"Записать  {self.step+1} / 3")
        else:
            self.show("ПРОФИЛЬ ВКЛЮЧЁН     /     ПРОВЕРКА ДАЛЬНОСТИ",TEST,
                      error or "Скажите фразу после сигнала рядом с ПК. Затем отойдите за 15 секунд и повторите её после следующего сигнала.",
                      "Два замера до 6 секунд. Включена обычная запись команд Jarvis в debug_audio." if config.DEBUG_AUDIO
                      else "Два замера до 6 секунд. Команду обрабатывает Jarvis в обычном режиме.",0)
            self.start.configure(text="Начать проверку")
        enable_button(self.start,True)
        self.progress("ready",profile=self.step==3,error=error)

    def go(self):
        if self.running:
            return
        self.running=True
        enable_button(self.start,False)
        self.start.configure(text="Подготовка…")
        self.progress("starting",error="")
        threading.Thread(target=self.run,daemon=True).start()

    def send(self,*args):
        self.messages.put(args)

    def poll(self):
        while not self.messages.empty():
            event, *args = self.messages.get()
            if event == "show":
                self.show(*args)
            elif event == "button":
                self.start.configure(text=args[0])
            elif event == "ready":
                self.step=args[0]
                self.ready(args[1])
            elif event == "report":
                self.running=False
                rows = []
                for title, result in zip(("Рядом","Издалека"),args):
                    message = "получен ответ" if result["ok"] else "нет ответа на фразу"
                    if "contrast_db" in result:
                        message += f"  ·  перепад {result['contrast_db']} дБ"
                    rows.append(f"{title} — {message}")
                passed = sum(int(r["ok"]) for r in args)
                self.show("ПРОВЕРКА ЗАВЕРШЕНА",f"Ответов получено  {passed} / 2","\n".join(rows),
                          "Перепад — разница между тихими и громкими отрезками. Чем больше, тем заметнее речь на фоне.",passed/2)
                self.start.configure(text="Повторить проверку")
                enable_button(self.start,True)
                self.progress("done",near=args[0],far=args[1])
        self.after(60,self.poll)

    def countdown(self, seconds, name, title, detail):
        for sec in range(seconds,0,-1):
            self.send("show", name, title, detail, f"До сигнала  ·  {sec} с", 1-sec/seconds)
            self.send("button", f"Через {sec} с")
            if self.cancel.wait(1):
                raise InterruptedError
        try:
            winsound.Beep(880,130)
        except RuntimeError:
            pass
        if self.cancel.wait(0.15):
            raise InterruptedError

    def run(self):
        try:
            status=_call("/state?since=2147483647",timeout=3)
            if not status["microphone"] or status["state"] != "idle":
                self.send("ready",self.step,"Микрофон пока занят. Повторите через несколько секунд.")
                return
            if self.step < 3:
                label = f"ОБРАЗЕЦ {self.step+1} ИЗ 3"
                self.countdown(2,label,LINES[self.step],"Прочтите фразу после сигнала.")
                self.send("button","Идёт запись…")
                self.send("show",label,LINES[self.step],"Говорите сейчас","Запись длится 4,5 секунды.",1)
                result=_call("/speaker",{"step":self.step},timeout=12)
                if result.get("ok"):
                    self.send("ready",self.step+1,"")
                else:
                    self.send("ready",0 if result.get("reset") else self.step,result.get("error","Повторите фразу."))
            else:
                near=self.trial(False)
                far=self.trial(True)
                self.send("report",near,far)
        except InterruptedError:
            return
        except Exception:
            self.send("ready",self.step,"Нет связи со службой. Проверьте, что Jarvis запущен, и повторите.")

    def trial(self,far):
        label="ИЗДАЛЕКА     /     2 ИЗ 2" if far else "РЯДОМ     /     1 ИЗ 2"
        self.progress("far" if far else "near")
        self.countdown(15 if far else 3,label,TEST,"Отойдите в другой конец комнаты. Дождитесь сигнала." if far
                       else "Оставайтесь у компьютера. Дождитесь сигнала.")
        events = _call("/state?since=0", timeout=2)["events"]
        cursor = max((e["id"] for e in events),default=0)
        del events
        self.send("show",label,TEST,"Говорите сейчас","Обычная громкость, одна фраза.",1)
        self.send("button","Слушаю…")
        stream=None
        chunks=[]
        try:
            import sounddevice as sd
            mic=config.MIC_DEVICE
            device=int(mic) if mic.isdigit() else mic or None
            stream=sd.RawInputStream(samplerate=16000,channels=1,blocksize=1600,dtype="int16",device=device,
                                     callback=lambda data,*_:chunks.append(bytes(data)))
            stream.start()
        except Exception:
            if stream is not None:
                stream.close()
            stream=None
        result={"ok":False,"wake":False}
        try:
            until=time.monotonic()+6
            while time.monotonic() < until:
                if self.cancel.wait(0.12):
                    raise InterruptedError
                state=_call(f"/state?since={cursor}", timeout=2)
                if state["state"]=="listening":
                    result["wake"]=True
                if match(state["events"]):
                    result.update(ok=True,wake=True)
                    break
        finally:
            if stream is not None:
                stream.close()
        result.update(levels(chunks))
        return result


if __name__=="__main__":
    RoomCheck().mainloop()
