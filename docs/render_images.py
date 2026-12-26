"""Render the README images, and optionally the website demo, from finished example books.

    sycamo example --out output/lisboa-porto
    python docs/render_images.py output/lisboa-porto

The website demo also shows the same book in every theme. Build a project once, then reflow it
with a story whose "theme" is auto, catalogue, lisboa, porto or sevilla, copying each
book/spreads.pdf to THEMES/<theme>.pdf:

    python docs/render_images.py output/lisboa-porto --themes THEMES --site SITE

Every picture comes from the books' own PDFs, analysis stills and developed photos.
"""
import argparse
import json
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter

PAPER = (236, 233, 226)
SITE_PAPER = (245, 242, 235)
RULE = (208, 201, 189)
INK = (28, 27, 25)
ACCENT = (22, 74, 106)
MUTED = (74, 70, 63)
FONTS = Path(__file__).parents[1] / "src" / "sycamo" / "fonts"
OUT = Path(__file__).with_name("images")
HIGHLIGHTS = (0, 1, 2, 6, 8)
PAGES = (0, 7, 8)
STILLS = (7, 16, 17, 19, 20, 26, 27)
THEMES = ("auto", "catalogue", "lisboa", "porto", "sevilla")


def spread(pdf, index, width):
    page = pdf[index]
    return page.render(scale=width / page.get_width()).to_pil().convert("RGB")


def table(images, positions, size, paper=PAPER):
    canvas = Image.new("RGB", size, paper)
    draw = ImageDraw.Draw(canvas)
    for image, (x, y) in zip(images, positions):
        draw.rectangle((x - 1, y - 1, x + image.width, y + image.height), outline=RULE)
        canvas.paste(image, (x, y))
    return canvas


def save(image, name):
    image.save(OUT / name, quality=84, optimize=True, progressive=True)
    print(OUT / name)


def webp(image, path, width):
    if image.width > width:
        image = image.resize((width, round(image.height * width / image.width)), Image.Resampling.LANCZOS)
    image.save(path, "WEBP", quality=80, method=6)
    print(path)


def bodoni(size, italic=False, opsz=96):
    font = ImageFont.truetype(str(FONTS / ("BodoniModa-Italic.ttf" if italic else "BodoniModa.ttf")), size)
    font.set_variation_by_axes([460, opsz])
    return font


def first_photo(book):
    data = json.loads((book / "book.private.json").read_text(encoding="utf8"))
    photos = Path(json.loads((book / "rebuild.private.json").read_text(encoding="utf8"))["photos"])
    first = next(r for r in data["photos"] if r["number"] == 1)
    return Image.open(photos / first["name"]).convert("RGB"), Image.open(book / first["file"]).convert("RGB")


def readme(book):
    OUT.mkdir(exist_ok=True)
    pdf = pdfium.PdfDocument(str(book / "spreads.pdf"))
    hero = spread(pdf, 1, 1800)
    save(table([hero], [(100, 70)], (2000, hero.height + 140)), "hero.jpg")
    row = [spread(pdf, i, 620) for i in (0, 2, 6)]
    save(table(row, [(40 + i * 660, 40) for i in range(3)], (2000, row[0].height + 80)), "spreads.jpg")
    pair = [im.resize((940, round(im.height * 940 / im.width)), Image.Resampling.LANCZOS) for im in first_photo(book)]
    save(table(pair, [(40, 40), (1020, 40)], (2000, max(im.height for im in pair) + 80)), "before-after.jpg")


def card(spreads, out):
    image = table([spread(spreads, 0, 540)], [(612, 132)], (1200, 630), SITE_PAPER)
    draw = ImageDraw.Draw(image)
    draw.text((72, 92), "YUE LI  ·  LABS", font=bodoni(21, opsz=11), fill=ACCENT)
    draw.text((66, 120), "Sycamo", font=bodoni(118), fill=INK)
    lines = ("Take photos as you travel.", "Say a few words along the way.",
             "Come home to a travel book", "that feels handmade.")
    for k, line in enumerate(lines):
        draw.text((72, 292 + 46 * k), line, font=bodoni(34, italic=True, opsz=36), fill=INK)
    draw.text((72, 540), "Source available  ·  github.com/yueli901/Sycamo", font=bodoni(21, opsz=11), fill=MUTED)
    image.save(out / "og.jpg", quality=88, optimize=True, progressive=True)
    print(out / "og.jpg")


def site(book, themes, out):
    img = out / "img"
    img.mkdir(parents=True, exist_ok=True)
    spreads = pdfium.PdfDocument(str(book / "spreads.pdf"))
    for i in HIGHLIGHTS:
        image = spread(spreads, i, 2400)
        for width in (1200, 2400):
            webp(image, img / f"spread-{i:02d}-{width}.webp", width)
    album = pdfium.PdfDocument(str(book / "album.pdf"))
    for i in PAGES:
        page = spread(album, i, 1600)
        for width in (800, 1600):
            webp(page, img / f"page-{i + 1:02d}-{width}.webp", width)
    for n in STILLS:
        still = Image.open(book / "stills" / f"{n:04d}.jpg").convert("RGB")
        for width in (480, 960):
            webp(still, img / f"photo-{n:02d}-{width}.webp", width)
    for name, image in zip(("before", "after"), first_photo(book)):
        for width in (1000, 1600):
            webp(image, img / f"{name}-{width}.webp", width)
    for name in THEMES:
        pdf = pdfium.PdfDocument(str(themes / f"{name}.pdf"))
        for index, part in ((0, "cover"), (6, "opener")):
            webp(spread(pdf, index, 1200), img / f"theme-{name}-{part}.webp", 1200)

    cover = spread(spreads, 0, 860)
    webp(table([cover], [(50, (640 - cover.height) // 2)], (960, 640), SITE_PAPER), out / "cover-960x640.webp", 960)

    card(spreads, out)

    reader, writer = PdfReader(str(book / "spreads.pdf")), PdfWriter()
    for i in HIGHLIGHTS:
        writer.add_page(reader.pages[i])
    writer.add_metadata({k: v for k, v in (reader.metadata or {}).items()})
    with open(out / "sycamo-example-highlights.pdf", "wb") as file:
        writer.write(file)
    print(out / "sycamo-example-highlights.pdf")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("book", type=Path, nargs="?", default=Path("output/lisboa-porto"))
    parser.add_argument("--themes", type=Path, help="folder of <theme>.pdf spreads, for --site")
    parser.add_argument("--site", type=Path, help="also write the website demo assets into this folder")
    parser.add_argument("--card", type=Path, help="write only the website's social card into this folder")
    args = parser.parse_args(argv)
    if args.card:
        args.card.mkdir(parents=True, exist_ok=True)
        card(pdfium.PdfDocument(str(args.book / "spreads.pdf")), args.card)
        return
    readme(args.book)
    if args.site:
        if not args.themes:
            parser.error("--site needs --themes")
        site(args.book, args.themes, args.site)


if __name__ == "__main__":
    main()
