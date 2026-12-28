"""Значки Jarvis. Каждый размер рисуется отдельно по целым пикселям, поэтому полоски не размываются на панели задач.

    python desktop/make_icon.py     → Jarvis.ico, Jarvis-off.ico (микрофон выключен) и ../jarvis.ico"""
import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
# панель задач, рабочий стол и меню «Пуск» при 100–200 %: чужой размер Windows растягивает, и значок мутнеет
SIZES = (16, 20, 24, 28, 30, 32, 36, 40, 42, 44, 48, 52, 56, 60, 64, 72, 80, 96, 120, 128, 144, 192, 256)
BARS = ((.375, .655), (.187, .843), (.093, .75), (.28, .5625))  # верх и низ полосок логотипа
BLACK, WHITE, GREY = (10, 12, 15), (243, 245, 248), (118, 126, 140)


def _mask(size, box, radius):
    k = 8
    big = Image.new("L", (size * k, size * k))
    ImageDraw.Draw(big).rounded_rectangle([v * k for v in box[:2]] + [v * k - 1 for v in box[2:]], radius * k, fill=255)
    return big.resize((size, size), Image.Resampling.BOX)


def draw(size, off=False):
    """Белые полоски на чёрной плитке."""
    image = Image.new("RGBA", (size, size))
    image.paste(BLACK, mask=_mask(size, (0, 0, size, size), size * .215))
    edge = max(1, round(size / 42))  # чёрный ободок вокруг красной точки
    width = max(2, round(size * .125))
    gap = max(1, round(size * .0625))
    left = round((size - 4 * width - 3 * gap) / 2)
    for i, (top, bottom) in enumerate(BARS):
        x = left + i * (width + gap)
        image.paste(GREY if off else WHITE, mask=_mask(size, (x, round(top * size), x + width, round(bottom * size)), width / 2))
    if off:  # красная точка с чертой в углу
        r = max(4, round(size * .25))
        box = (size - 2 * r, size - 2 * r, size, size)
        image.paste(BLACK, mask=_mask(size, (box[0] - edge, box[1] - edge, size, size), r + edge))
        image.paste((239, 68, 68), mask=_mask(size, box, r))
        thick = max(1, round(r * .34))
        middle = size - r
        image.paste((255, 255, 255), mask=_mask(size, (size - 2 * r + round(r * .45), middle - thick / 2, size - round(r * .45), middle + thick / 2), 0))
    return image


def save(path, off=False):
    """Свой сборщик ICO: Pillow уменьшает одну картинку, а здесь у каждого размера свой рисунок."""
    frames = []
    for size in SIZES:
        buffer = io.BytesIO()
        draw(size, off).save(buffer, "PNG")
        frames.append(buffer.getvalue())
    offset = 6 + 16 * len(SIZES)
    head = struct.pack("<HHH", 0, 1, len(SIZES))
    for size, data in zip(SIZES, frames):
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.write_bytes(head + b"".join(frames))


if __name__ == "__main__":
    save(HERE / "Jarvis.ico")
    save(HERE / "Jarvis-off.ico", off=True)
    (HERE.parent / "jarvis.ico").write_bytes((HERE / "Jarvis.ico").read_bytes())
