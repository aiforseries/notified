"""Generates assets/notified.ico and assets/notified.png (run once; outputs are committed)."""
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent.parent / "notified" / "assets"
S = 1024  # draw large, downsample for smooth edges


COVER, INK = (255, 154, 107, 255), (42, 18, 8, 255)   # the Ink theme's mark, as in web/index.html


def make() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d, u = ImageDraw.Draw(img), S / 34   # drawn on a grid of 34, as the page's svg is
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=9 * u, fill=COVER)
    x, y, w = 10 * u, 24 * u, 2.8 * u
    for r in (7 * u, 13.5 * u):
        out = r + w / 2
        d.arc([x - out, y - out, x + out, y + out], start=-90, end=0, fill=INK, width=round(w))
        for px, py in ((x, y - r), (x + r, y)):   # rounded ends
            d.ellipse([px - w / 2, py - w / 2, px + w / 2, py + w / 2], fill=INK)
    d.ellipse([8.7 * u, 20.7 * u, 13.3 * u, 25.3 * u], fill=INK)
    return img


if __name__ == "__main__":
    big = make()
    big.resize((256, 256), Image.LANCZOS).save(HERE / "notified.png")
    big.resize((256, 256), Image.LANCZOS).save(
        HERE / "notified.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("ok")
