"""Значки Jarvis. Каждый размер рисуется отдельно по целым пикселям, поэтому полоски не размываются на панели задач.

    python desktop/make_icon.py     → Jarvis.ico, Jarvis-off.ico (микрофон выключен) и ../jarvis.ico"""
import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
# панель задач, рабочий стол и меню «Пуск» при 100–200 %: чужой размер Windows растягивает, и значок мутнеет
SIZES = (16, 20, 24, 28, 30, 32, 36, 40, 42, 44, 48, 52, 56, 60, 64, 72, 80, 96, 120, 128, 144, 192, 256)
BARS = ((.42, .70), (.22, .86), (.14, .78), (.34, .62))  # верх и низ полосок логотипа


def _gradient(size, top, bottom):
    strip = Image.new("RGB", (1, size))
    for y in range(size):
        k = y / max(1, size - 1)
        strip.putpixel((0, y), tuple(round(a + (b - a) * k) for a, b in zip(top, bottom)))
    return strip.resize((size, size))


def _glow(size, center, radius, color, strength):
    """Мягкое пятно света."""
    k = min(size, 64)
    spot = Image.new("L", (k, k))
    for y in range(k):
        for x in range(k):
            d = (((x + .5) / k - center[0]) ** 2 + ((y + .5) / k - center[1]) ** 2) ** .5 / radius
            spot.putpixel((x, y), round(255 * strength * max(0, 1 - d) ** 2))
    layer = Image.new("RGBA", (size, size), (*color, 0))
    layer.putalpha(spot.resize((size, size), Image.Resampling.BICUBIC))
    return layer


def _mask(size, box, radius):
    k = 8
    big = Image.new("L", (size * k, size * k))
    ImageDraw.Draw(big).rounded_rectangle([v * k for v in box[:2]] + [v * k - 1 for v in box[2:]], radius * k, fill=255)
    return big.resize((size, size), Image.Resampling.BOX)


def draw(size, off=False):
    image = Image.new("RGBA", (size, size))
    corner = size * .27
    image.paste(_gradient(size, (126, 190, 255), (112, 78, 235)), mask=_mask(size, (0, 0, size, size), corner))  # кант
    edge = max(1, round(size / 42))
    tile = _gradient(size, (30, 44, 88), (13, 14, 32)).convert("RGBA")
    tile.alpha_composite(_glow(size, (.5, .52), .62, (70, 130, 255), 0 if off else .62))  # свет за полосками
    tile.alpha_composite(_glow(size, (.95, 1), .75, (132, 84, 255), 0 if off else .5))
    image.paste(tile, mask=_mask(size, (edge, edge, size - edge, size - edge), corner - edge))
    width = max(2, round(size * .115))
    gap = max(1, round(size * .075))
    left = size - 4 * width - 3 * gap
    left = left // 2 if left % 2 == 0 else left / 2  # половина пикселя лучше, чем сдвиг логотипа вбок
    left = round(left)
    colors = ((150, 160, 178), (104, 113, 130)) if off else ((255, 255, 255), (188, 214, 255))
    paint = _gradient(size, *colors)
    for i, (top, bottom) in enumerate(BARS):
        x = left + i * (width + gap)
        image.paste(paint, mask=_mask(size, (x, round(top * size), x + width, round(bottom * size)), width / 2))
    if off:  # красная точка с чертой в углу
        r = max(4, round(size * .25))
        box = (size - 2 * r, size - 2 * r, size, size)
        image.paste((8, 11, 20), mask=_mask(size, (box[0] - edge, box[1] - edge, size, size), r + edge))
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
