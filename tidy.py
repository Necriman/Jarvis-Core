"""Порядок в Загрузках: файлы раскладываются по папкам внутри самих Загрузок. Ничего не удаляется, всё можно вернуть."""
import logging
import re
import shutil
import sys
import time
from pathlib import Path

import common
import config

log = logging.getLogger("jarvis.tidy")
DONE = config.BASE_DIR / "tidy.json"
FOLDERS = {
    "Картинки": "jpg jpeg png gif webp bmp svg heic tif tiff ico avif",
    "Видео": "mp4 mov mkv avi webm wmv m4v",
    "Музыка": "mp3 wav flac ogg m4a aac opus",
    "Документы": "pdf doc docx odt rtf txt md xls xlsx csv ods ppt pptx key pages numbers epub fb2 djvu",
    "Архивы": "zip rar 7z tar gz tgz bz2 xz",
    "Программы": "exe msi dmg pkg apk appx msix iso deb",
}
KIND = {ext: folder for folder, names in FOLDERS.items() for ext in names.split()}
ASK = re.compile(r"(?:разбери|разложи|рассортируй|отсортируй|приберись|прибери|наведи порядок|порядок|убери|убирайся)(?: файлы)?(?: (?:в|из))?(?: папк[еу])? (?:загрузк\w+|скачанн\w+(?: файл\w+)?|downloads)"
                 r"(?: по папкам)?")
BACK = re.compile(r"(?:верни|положи|отмени)(?: (?:все|мои))?(?: файлы| загрузки| уборку| сортировку| разбор)+(?: загрузок)?(?: обратно| назад| как было| на место)*")
FRESH = 600  # только что скачанное или ещё пишущееся не трогаем


def folder() -> Path:
    if sys.platform == "win32":
        import winreg

        try:  # папку могли перенести на другой диск
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                import os

                return Path(os.path.expandvars(winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")[0]))
        except OSError:
            pass
    return Path.home() / "Downloads"


def plan(where: Path) -> dict[str, list[Path]]:
    """Что куда ляжет. Папки, скрытые, недокачанные, свежие и незнакомые файлы остаются на месте."""
    found = {}
    for path in where.iterdir():
        try:
            if path.is_file() and not path.is_symlink() and not path.name.startswith((".", "~$")) and time.time() - path.stat().st_mtime > FRESH and (
                    name := KIND.get(path.suffix[1:].lower())):
                found.setdefault(name, []).append(path)
        except OSError:
            continue
    return found


def move(where: Path) -> str:
    moved, stuck = [], 0
    for name, files in plan(where).items():
        target = where / name
        if target.exists() and not target.is_dir():
            stuck += len(files)
            continue
        target.mkdir(exist_ok=True)
        for path in files:
            new = _free(target / path.name)
            try:
                shutil.move(path, new)
                moved.append([str(path), str(new)])
            except OSError:
                stuck += 1  # файл открыт в программе
    if moved:
        common.save_json(DONE, moved)
    log.info("Загрузки: разложено %d, осталось %d", len(moved), stuck)
    return (f"Готово, {common.plural(len(moved), 'файл', 'файла', 'файлов')} по папкам." if moved else "Ничего не переложил.") + (
        f" {common.plural(stuck, 'файл занят', 'файла заняты', 'файлов заняты')} другой программой." if stuck else "") + (
        " Если что, скажите «верни файлы обратно»." if moved else "")


def _free(path: Path) -> Path:
    """Занятое имя не перезаписываем: «отчёт (2).pdf»."""
    new, n = path, 2
    while new.exists():
        new, n = path.with_name(f"{path.stem} ({n}){path.suffix}"), n + 1
    return new


def back() -> str:
    done, returned, left = common.load_json(DONE, []), 0, []
    for old, new in reversed(done):
        try:
            if Path(new).is_file():
                shutil.move(new, _free(Path(old)))
                returned += 1
        except OSError:
            left.append([old, new])
    common.save_json(DONE, left)
    for name in FOLDERS:  # пустые папки, которые остались после возврата
        for parent in {Path(old).parent for old, _ in done}:
            try:
                (parent / name).rmdir()
            except OSError:
                pass
    return f"Вернул {common.plural(returned, 'файл', 'файла', 'файлов')}." if returned else "Возвращать нечего."


class Tidy:
    def __init__(self):
        self.waiting = {}

    def cancel(self, channel):
        self.waiting.pop(channel, None)

    def handle(self, channel: str, said: str) -> str | None:
        """said — уже приведённая фраза (quick.clean)."""
        until = self.waiting.pop(channel, 0)
        if until > time.monotonic():
            if re.fullmatch(r"(?:да|давай|ага|конечно|раскладывай|разложи|можно|да,? (?:давай|разложи))", said):
                return move(folder())
            if re.fullmatch(r"(?:нет|не надо|отмена|стоп|отбой)", said):
                return "Хорошо, не трогаю."
        if BACK.fullmatch(said):
            return back()
        if not ASK.fullmatch(said):
            return None
        where = folder()
        try:
            found = plan(where)
        except OSError:
            return "Нет доступа к папке загрузок."
        if not found:
            return "В загрузках раскладывать нечего."
        self.waiting[channel] = time.monotonic() + 60
        total = sum(map(len, found.values()))
        what = ", ".join(f"{name.lower()} {len(files)}" for name, files in sorted(found.items(), key=lambda p: -len(p[1])))
        return f"В загрузках {common.plural(total, 'файл', 'файла', 'файлов')}: {what}. Ничего не удалю, только разложу по папкам. Разложить?"
