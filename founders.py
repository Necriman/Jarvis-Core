"""Подпись авторов: два сцепленных кольца с инициалами. Рисуется кодом, чтобы была чёткой в любом размере."""
from PIL import Image, ImageDraw, ImageFont

PEOPLE = (("T", "@tonnelbusiness", "Founder", (120, 190, 255), (58, 92, 235)),
          ("I", "@ibodullosafarovv", "Co-founder", (190, 160, 255), (112, 70, 225)))
BACK = (10, 12, 15)


def _coin(size, letter, light, dark, back):
    k = 6
    n = size * k
    ring = Image.linear_gradient("L").resize((n, n)).rotate(35, resample=Image.Resampling.BICUBIC, fillcolor=128)
    color = Image.composite(Image.new("RGB", (n, n), dark), Image.new("RGB", (n, n), light), ring).convert("RGBA")
    mask = Image.new("L", (n, n))
    ImageDraw.Draw(mask).ellipse((0, 0, n - 1, n - 1), fill=255)
    coin = Image.new("RGBA", (n, n))
    coin.paste(color, mask=mask)
    edge = max(k, round(n * .06))
    draw = ImageDraw.Draw(coin)
    draw.ellipse((edge, edge, n - 1 - edge, n - 1 - edge), fill=(*(round(b * .72 + d * .28) for b, d in zip(back, dark)), 255))
    draw.text((n / 2, n / 2), letter, font=ImageFont.truetype("seguisb.ttf", round(n * .5)), anchor="mm", fill=(244, 248, 255, 255))
    return coin.resize((size, size), Image.Resampling.LANCZOS)


def coin(index, size, back=BACK):
    letter, _, _, light, dark = PEOPLE[index]
    return _coin(size, letter, light, dark, back)


def pair(size, back=BACK):
    """Кольца внахлёст: второе прикрывает край первого, между ними тонкий просвет цвета фона."""
    step, gap = round(size * .72), max(1, round(size * .07))
    image = Image.new("RGBA", (size + step, size))
    image.paste(coin(0, size, back), (0, 0))
    k = 6
    hole = Image.new("L", (image.width * k, size * k))
    ImageDraw.Draw(hole).ellipse(((step - gap) * k, -gap * k, (step + size + gap) * k, (size + gap) * k), fill=255)
    image.paste((0, 0, 0, 0), mask=hole.resize(image.size, Image.Resampling.LANCZOS))
    second = coin(1, size, back)
    image.alpha_composite(second, (step, 0))
    return image
