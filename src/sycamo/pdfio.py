"""Read back and impose finished PDFs with permissively licensed libraries (PDFium, pypdf).

Coordinates returned here use the layout convention of the renderers: points, origin at the
top-left corner of the page, y growing downwards.
"""
from hashlib import sha256
import io
import math

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image


def open_pdf(path):
    return pdfium.PdfDocument(str(path))


def text(page):
    tp = page.get_textpage()
    try:
        return tp.get_text_range()
    finally:
        tp.close()


def text_boxes(page):
    _, height = page.get_size()
    tp = page.get_textpage()
    try:
        rects = [tp.get_rect(i) for i in range(tp.count_rects())]
    finally:
        tp.close()
    return [(left, height - top, right, height - bottom) for left, bottom, right, top in rects]


def images(page):
    """Every image placement on a page, with its unclipped box and raw stream bytes."""
    _, height = page.get_size()
    found = []
    for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE]):
        left, bottom, right, top = obj.get_bounds()
        found.append(dict(bbox=(left, height - top, right, height - bottom),
                          data=obj.get_data(decode_simple=False), pixels=tuple(obj.get_px_size())))
    return found


def render(page, scale, crop=None):
    """Rasterise a page. crop=(x0, y0, x1, y1) in top-left page coordinates."""
    width, height = page.get_size()
    margins = (0, 0, 0, 0)
    if crop:
        x0, y0, x1, y1 = crop
        margins = (x0, height - y1, width - x1, y0)
    return page.render(scale=scale, crop=margins).to_pil().convert("RGB")


def intersects(a, b, tolerance=0.5):
    return min(a[2], b[2]) - max(a[0], b[0]) > tolerance and min(a[3], b[3]) - max(a[1], b[1]) > tolerance


def stamp(path, tag, notes):
    """Print a band across the top of every page: the tag, and under it the notes of that page.

    notes maps a page, counted from 0, to its lines. Letters outside Latin-1 are replaced, so the
    band needs no embedded font.
    """
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.colors import Color
    from reportlab.pdfgen.canvas import Canvas

    writer = PdfWriter(clone_from=str(path))
    for index, page in enumerate(writer.pages):
        width, height = float(page.mediabox.width), float(page.mediabox.height)
        lines = [tag] + notes.get(index, [])
        band = 9 + 11 * len(lines)
        buf = io.BytesIO()
        c = Canvas(buf, pagesize=(width, height))
        c.setFillColor(Color(.62, .12, .1, alpha=.94))
        c.rect(0, height - band, width, band, stroke=0, fill=1)
        c.setFillColor(Color(1, 1, 1))
        c.setFont("Helvetica", 8)
        for k, line in enumerate(lines):
            c.drawString(14, height - 13 - 11 * k, line.encode("latin-1", "replace").decode("latin-1"))
        c.save()
        buf.seek(0)
        page.merge_page(PdfReader(buf).pages[0])
    marked = path.with_name(path.name + ".marked")
    with open(marked, "wb") as out:
        writer.write(out)
    marked.replace(path)


def impose(src, dest, pages, width, height, dpi=175, threshold=200, quality=88):
    """Pair single pages into reader spreads, back and front cover first. Photos placed small enough
    to exceed `threshold` dpi are downsampled to `dpi`, and every photo is re-encoded at `quality`
    when that makes it smaller: the spreads are the screen edition, album.pdf stays the print master."""
    from pypdf import PageObject, PdfReader, PdfWriter, Transformation

    needed = {}
    doc = open_pdf(src)
    try:
        for index in range(len(doc)):
            page = doc[index]
            for im in images(page):
                x0, y0, x1, y1 = im["bbox"]
                key = sha256(im["data"]).digest()
                needed[key] = max(needed.get(key, 0), (x1 - x0) / 72 * dpi / im["pixels"][0])
            page.close()
    finally:
        doc.close()
    reader = PdfReader(str(src))
    writer = PdfWriter()
    count = len(reader.pages)
    toc = []
    for i in range(0, count, 2):
        sheet = PageObject.create_blank_page(width=2 * width, height=height)
        for side, idx in enumerate([count - 1, 0] if not i else [i - 1, i]):
            sheet.merge_transformed_page(reader.pages[idx], Transformation().translate(side * width, 0))
            p = pages[idx]
            if p.get("opener"):
                toc.append((p.get("title") or p["day"], i // 2))
        writer.add_page(sheet)
    done = set()
    for page in writer.pages:
        page.compress_content_streams()
        for im in page.images:
            ref = im.indirect_reference
            ident = (ref.idnum, ref.generation) if ref else id(im)
            if ident in done:
                continue
            done.add(ident)
            share = needed.get(sha256(im.data).digest())
            if share is None:
                continue
            with Image.open(io.BytesIO(im.data)) as original:
                if original.format != "JPEG":
                    continue
                smaller = original.convert("RGB")
                if share < dpi / threshold:
                    target = max(1, math.ceil(original.width * share))
                    if target < original.width:
                        smaller = smaller.resize((target, max(1, round(original.height * target / original.width))),
                                                 Image.Resampling.LANCZOS)
            encoded = io.BytesIO()
            smaller.save(encoded, "JPEG", quality=quality, optimize=True)
            if encoded.tell() < len(im.data):
                im.replace(smaller, quality=quality, optimize=True)
    for title, number in toc:
        writer.add_outline_item(title=title, page_number=number)
    if reader.metadata:
        writer.add_metadata({k: v for k, v in reader.metadata.items() if isinstance(v, str)})
    writer.compress_identical_objects()
    with open(dest, "wb") as out:
        writer.write(out)
