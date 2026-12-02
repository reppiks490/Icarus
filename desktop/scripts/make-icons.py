"""Render the ICARUS app icon and the mobile Expo assets.

Requires Pillow only for asset generation; it is not a runtime dependency.
Run from the repository root:

    .venv/bin/python desktop/scripts/make-icons.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
DESKTOP = ROOT / "desktop" / "assets"
MOBILE = ROOT / "mobile" / "assets"
SIZE = 1024
SCALE = 2


def _gradient(size: int) -> Image.Image:
    image = Image.new("RGB", (size, size))
    pixels = image.load()
    top = (7, 9, 16)
    bottom = (16, 25, 45)
    for y in range(size):
        t = y / max(1, size - 1)
        row = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(size):
            pixels[x, y] = row
    return image


def _mark(size: int) -> Image.Image:
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    unit = size / 1024

    def box(values):
        return tuple(round(value * unit) for value in values)

    # A gold orbital ring, open at the lower left so the monogram reads through it.
    ring = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    rd.arc(box((244, 244, 780, 780)), start=205, end=520, fill=(216, 180, 94, 235), width=round(19 * unit))
    rd.arc(box((244, 244, 780, 780)), start=548, end=620, fill=(216, 180, 94, 160), width=round(19 * unit))
    layer.alpha_composite(ring)

    # Monogram: a serif I, drawn as clean geometry rather than a font.
    monogram = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    md = ImageDraw.Draw(monogram)
    ivory = (243, 246, 255, 255)
    md.rounded_rectangle(box((338, 292, 686, 354)), radius=round(28 * unit), fill=ivory)
    md.rounded_rectangle(box((476, 322, 548, 704)), radius=round(18 * unit), fill=ivory)
    md.rounded_rectangle(box((338, 674, 686, 736)), radius=round(28 * unit), fill=ivory)
    layer.alpha_composite(monogram)

    # A small ascent marker: the point above the horizon.
    marker = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cd = ImageDraw.Draw(marker)
    cd.ellipse(box((748, 224, 796, 272)), fill=(216, 180, 94, 255))
    layer.alpha_composite(marker)
    return layer


def _glow(mark: Image.Image) -> Image.Image:
    glow = mark.filter(ImageFilter.GaussianBlur(radius=22))
    return glow


def render(background: bool, rounded: bool = False) -> Image.Image:
    working = SIZE * SCALE
    if background:
        canvas = _gradient(working).convert("RGBA")
        # Soft blue lift behind the monogram.
        glow_layer = Image.new("RGBA", (working, working), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow_layer)
        gd.ellipse((round(working * 0.18), round(working * 0.12), round(working * 0.82), round(working * 0.8)),
                   fill=(42, 72, 132, 150))
        canvas.alpha_composite(glow_layer.filter(ImageFilter.GaussianBlur(radius=140)))
    else:
        canvas = Image.new("RGBA", (working, working), (0, 0, 0, 0))

    mark = _mark(working)
    if background:
        canvas.alpha_composite(_glow(mark).point(lambda a: int(a * 0.45)))
    canvas.alpha_composite(mark)
    final = canvas.resize((SIZE, SIZE), Image.Resampling.LANCZOS)

    if rounded:
        mask = Image.new("L", (SIZE, SIZE), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, SIZE - 1, SIZE - 1), radius=216, fill=255)
        final.putalpha(mask)
    return final


def main() -> None:
    DESKTOP.mkdir(parents=True, exist_ok=True)
    MOBILE.mkdir(parents=True, exist_ok=True)

    icon = render(background=True, rounded=False).convert("RGB")
    icon.save(DESKTOP / "icon.png", optimize=True)
    icon.save(MOBILE / "icon.png", optimize=True)

    adaptive = render(background=False).resize((1024, 1024), Image.Resampling.LANCZOS)
    adaptive.save(MOBILE / "adaptive-icon.png", optimize=True)
    print("rendered desktop and mobile icons")


if __name__ == "__main__":
    main()
