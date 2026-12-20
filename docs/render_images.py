"""Render the README images from a finished example book.

    tripnotes example --out output/lisboa-porto
    python docs/render_images.py output/lisboa-porto

Every picture comes from the book's own spreads.pdf and developed photos.
"""
import json
import sys
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw

PAPER = (236, 233, 226)
RULE = (208, 201, 189)
OUT = Path(__file__).with_name("images")


def spread(pdf, index, width):
    page = pdf[index]
    return page.render(scale=width / page.get_width()).to_pil().convert("RGB")


def table(images, positions, size):
    canvas = Image.new("RGB", size, PAPER)
    draw = ImageDraw.Draw(canvas)
    for image, (x, y) in zip(images, positions):
        draw.rectangle((x - 1, y - 1, x + image.width, y + image.height), outline=RULE)
        canvas.paste(image, (x, y))
    return canvas


def save(image, name):
    image.save(OUT / name, quality=84, optimize=True, progressive=True)
    print(OUT / name)


def main(book):
    book = Path(book)
    OUT.mkdir(exist_ok=True)
    pdf = pdfium.PdfDocument(str(book / "spreads.pdf"))
    hero = spread(pdf, 1, 1800)
    save(table([hero], [(100, 70)], (2000, hero.height + 140)), "hero.jpg")
    row = [spread(pdf, i, 620) for i in (0, 2, 6)]
    save(table(row, [(40 + i * 660, 40) for i in range(3)], (2000, row[0].height + 80)), "spreads.jpg")

    data = json.loads((book / "book.private.json").read_text(encoding="utf8"))
    photos = Path(json.loads((book / "rebuild.private.json").read_text(encoding="utf8"))["photos"])
    first = next(r for r in data["photos"] if r["number"] == 1)
    pair = [Image.open(photos / first["name"]).convert("RGB"), Image.open(book / first["file"]).convert("RGB")]
    pair = [im.resize((940, round(im.height * 940 / im.width)), Image.Resampling.LANCZOS) for im in pair]
    save(table(pair, [(40, 40), (1020, 40)], (2000, max(im.height for im in pair) + 80)), "before-after.jpg")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "output/lisboa-porto")
