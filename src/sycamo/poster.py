"""Posters of one day, laid out by the template files in posters/, and the chosen photographs of the
day as pictures of the same shape, since a social post holds pictures of one shape.

A template names its canvas, its ground, its rank among the templates and its elements in the order they
are drawn: photographs, shades, rules, texts, legends, tapes, badges, dotted paths, stamps and the route
of the day. An element that lists the names of texts under with is drawn only when those texts printed
words. A photograph slot takes a chosen photograph of the day, cut to the slot without cutting a face or
a person above the waist. A text takes the words of the story, the date, the names of the stops and what
the camera says of a photograph, never the words of a post and never the name of a place to stay, and
never the same words twice. A template the day cannot fill is skipped, with the reason, and so is one
whose needed words the day lacks.
"""
from collections import Counter
from datetime import date
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import string

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

HERE = Path(__file__).parent
FONTS = HERE / "fonts"
TEMPLATES = HERE / "posters"
FACES = {"serif": "NotoSerifSC.ttf", "bodoni": "BodoniModa.ttf", "bodoni-italic": "BodoniModa-Italic.ttf",
         "display": "DMSerifDisplay-Regular.ttf", "display-italic": "DMSerifDisplay-Italic.ttf", "script": "Allura-Regular.ttf",
         "brush": "MaShanZheng-Regular.ttf", "sans": "NotoSansSC.ttf", "geometric": "DMSans.ttf", "monospace": "DMMono-Regular.ttf"}
NEAREST = {"geometric": "sans", "monospace": "sans"}
"""The face that draws the words a face has no letter for, nearest to it in style. serif draws the rest."""
BASE = {"white": "#fffdf8", "black": "#141210", "frame": "#fbfaf6"}
NUMERALS = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")
WEEKDAYS = "一二三四五六日"
SIZE = (1440, 1920)
# The margin of the widest photograph on a mat of the carousel, (1440 - 1296) / 2, and the gap between
# the entries of a legend.
MARGIN, GAP = 72, 24
FEED = 187
"""The width in points of a poster where it is first seen, in a feed of two columns on a phone 390
points wide, less the margins of the feed."""
LOSS = .18
SEGMENTS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc",
            "7": "abc", "8": "abcdefg", "9": "abcdfg"}
CLOSING = "，。、；：！？）」』"
LODGING = re.compile(r"宾馆|酒店|饭店|旅馆|旅店|旅舍|客栈|民宿|招待所|公寓|度假村|山庄|hotel|hostel|hostal|motel|resort|lodge|"
                     r"pousada|pens[aã]o|pension|albergue|guest ?house|b ?& ?b|\binn\b|residencial|hospedaria|apartament",
                     re.IGNORECASE)
THINGS = {"food", "fish", "coffee", "dessert", "wine", "dining", "paper", "screen", "package", "hotel", "camera", "road", "store"}
EXPOSURE = ("camera", "focal", "aperture", "shutter", "iso")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")


@lru_cache(maxsize=None)
def drawn(face):
    from fontTools.ttLib import TTFont
    return frozenset(TTFont(FONTS / FACES[face], lazy=True).getBestCmap())


def face_for(face, text):
    """The face that draws every letter of text: face, else the nearest face that does, else serif."""
    letters = set(map(ord, text.replace("\n", "")))
    while face != "serif" and not letters <= drawn(face):
        face = NEAREST.get(face, "serif")
    return face


@lru_cache(maxsize=128)
def font(face, size, weight=None):
    f = ImageFont.truetype(str(FONTS / ("DMMono-Medium.ttf" if face == "monospace" and (weight or 400) >= 500 else FACES[face])), size)
    # The optical size is the size in points at which the feed shows the words. At a larger optical size
    # a hairline is thinner than a pixel there, and the crossbar of the italic H is not drawn.
    seen = size * FEED / SIZE[0]
    if face == "serif":
        f.set_variation_by_axes([weight or 430])
    elif face == "sans":
        f.set_variation_by_axes([weight or 400])
    elif face == "geometric":
        f.set_variation_by_axes([min(40, max(9, seen)), weight or 400])
    elif face.startswith("bodoni"):
        f.set_variation_by_axes([weight or 500, min(96, max(6, seen))])
    return f


def colour(value, design):
    value = design.get(value, BASE.get(value, value))
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def guarded(pick):
    """The boxes of a photograph that a cut keeps whole: every face, and the head and chest of every
    figure of some size. A cut may pass below the waist, as a photographer's may."""
    return ([[a, b, c, b + .45 * (d - b), s] for a, b, c, d, s, *_ in pick.get("people", [])
             if s >= .67 or (s >= .5 and d - b >= .08)] + [list(f[:4]) + [1] for f in pick.get("faces", [])])


def strangers(pick):
    """The faces of some size in a photograph that do not come back across the trip: most likely not
    the travellers'."""
    known = set(pick.get("recurring", []))
    return sum(i not in known and f[3] - f[1] >= .05 for i, f in enumerate(pick.get("faces", [])))


def shown(name):
    """A stop's name, unless it names a place to stay, which a public picture should not tell."""
    return name if name and not LODGING.search(name) else ""


def busy(path, share, clear):
    """How busy the parts of a cut under the words are: the mean edge strength there, about 0 for a
    clear sky and 1 for a wall of posters."""
    with Image.open(path) as im:
        im.draft("L", (640, 640))
        grey = im.convert("L")
    x, y, w, h = share
    grey = grey.crop((round(x * grey.width), round(y * grey.height), round((x + w) * grey.width), round((y + h) * grey.height)))
    a = np.asarray(grey.resize((192, 256), Image.Resampling.BILINEAR), dtype=np.float32)
    edges = np.abs(np.diff(a, axis=1))[:-1] + np.abs(np.diff(a, axis=0))[:, :-1]
    parts = [edges[int(cy * 255):max(int(cy * 255) + 1, int((cy + ch) * 255)), int(cx * 191):max(int(cx * 191) + 1, int((cx + cw) * 191))]
             for cx, cy, cw, ch in clear]
    return round(float(np.mean([p.mean() for p in parts])) / 30, 3) if parts else 0.


def window(width, height, boxes, aspect, clear=()):
    """The cut of a photograph to aspect that keeps every box whole, as shares of its width and height,
    with the share of its area lost, or None when the people do not fit. clear are the parts of the
    slot that words cover, as shares of it, which the people should keep out of."""
    across = width / height > aspect
    size = width if across else height
    crop = height * aspect if across else width / aspect
    k = 0 if across else 1
    spans = [(b[k] * size, b[k + 2] * size) for b in boxes]
    lo, hi = 0., size - crop
    prefer = (size - crop) / 2
    if spans:
        low, high = min(a for a, _ in spans), max(b for _, b in spans)
        margin = .02 * crop
        lo, hi = max(0., high + margin - crop), min(size - crop, low - margin)
        if lo > hi:
            lo, hi = max(0., high - crop), min(size - crop, low)
            if lo > hi + 1e-6:
                return None
            hi = max(lo, hi)
        weight = [(b[2] - b[0]) * (b[3] - b[1]) for b in boxes]
        prefer = sum(w * (a + b) / 2 for w, (a, b) in zip(weight, spans)) / max(sum(weight), 1e-9) - crop / 2
    best = None
    for start in np.linspace(lo, hi, 17) if hi > lo else [lo]:
        covered = 0.
        for b in boxes:
            a0, a1 = (b[k] * size - start) / crop, (b[k + 2] * size - start) / crop
            box = (a0, b[1], a1, b[3]) if across else (b[0], a0, b[2], a1)
            for x, y, w, h in clear:
                covered += max(0, min(box[2], x + w) - max(box[0], x)) * max(0, min(box[3], y + h) - max(box[1], y))
        key = (round(covered, 4), abs(start - min(max(prefer, lo), hi)))
        if best is None or key < best[0]:
            best = (key, float(start))
    start = best[1]
    box = (start / width, 0., crop / width, 1.) if across else (0., start / height, 1., crop / height)
    return dict(box=[round(v, 4) for v in box], lost=round(1 - crop / size, 3), covered=best[0][0])


def cut(path, share, target):
    """The part of a print given as shares, decoded at about the size the slot needs."""
    with Image.open(path) as im:
        x, y, w, h = share
        im.draft("RGB", (int(target[0] / w * 1.15) + 1, int(target[1] / h * 1.15) + 1))
        im = im.convert("RGB")
        part = im.crop((round(x * im.width), round(y * im.height), round((x + w) * im.width), round((y + h) * im.height)))
    return part.resize(target, Image.Resampling.LANCZOS)


def roman(k):
    return NUMERALS[k] if k < len(NUMERALS) else str(k + 1)


def fields(day, slot=None):
    when = date.fromisoformat(day["date"])
    from .itinerary import taken
    named = list(dict.fromkeys(shown(s.get("name")) for s in day["stops"] if shown(s.get("name"))))
    sizes = Counter()
    for s in day["stops"]:
        if shown(s.get("name")):
            sizes[s["name"]] += taken(s)
    route = [name for _, name, _, _ in stops(day)]
    starts = [m["start"] for m in day.get("moments", []) if m.get("start")]
    ends = [m["end"] for m in day.get("moments", []) if m.get("end")]
    found = dict(title=day.get("title") or "", latin=day.get("latin") or "", city=day.get("city") or "",
                 place=max(named, key=lambda n: sizes[n]) if named else "", stops="  ·  ".join(named[:3]), date=when, month=when.month,
                 dayn=when.day, weekday="周" + WEEKDAYS[when.weekday()], weekday_en=when.strftime("%A").upper(),
                 month_en=when.strftime("%b").upper(), issue=day.get("issue") or 1, year=when.year, film=when.strftime("'%y %m %d"),
                 stopcount=len(named) or "",
                 first_time=min(starts)[11:16] if starts else "", last_time=max(ends)[11:16] if ends else "")
    if len(set(route)) >= 2 and route[0] != route[-1]:
        found.update({"from": route[0], "to": route[-1]})
    if len(route) >= 2:
        found["itinerary"] = "\n".join(f"{clock}  {name}" for clock, name, _, _ in stops(day)[:4])
    if slot:
        pick = slot["pick"]
        found.update(time=(pick.get("time") or "")[11:16], spot=pick.get("caption") or shown(pick.get("place")), numeral=roman(slot["index"]),
                     n=slot["index"] + 1, **{k: pick.get("exif", {}).get(k, "") for k in EXPOSURE})
    return found


def words(spec, values, used=()):
    """The first of the texts that has a value for every field it names and is not among used, the words
    already on the poster, or None."""
    for text in [spec] if isinstance(spec, str) else spec:
        names = [f for _, f, _, _ in string.Formatter().parse(text) if f]
        if all(values.get(n) not in (None, "") for n in names) and text.format(**values) not in used:
            return text.format(**values)
    return None


def wrap(text, f, width, tracking=0):
    def length(s):
        return f.getlength(s) + tracking * max(0, len(s) - 1)
    lines = []
    for para in text.split("\n"):
        tokens, word = [], ""
        for ch in para:
            if ch == " " or ord(ch) > 0x2e80:
                if word:
                    tokens.append(word)
                    word = ""
                tokens.append(ch)
            else:
                word += ch
        if word:
            tokens.append(word)
        line = ""
        for t in tokens:
            if line.strip() and length(line + t) > width and t != " " and t not in CLOSING:
                lines.append(line.rstrip())
                line = t
            else:
                line += t
        lines.append(line.rstrip())
    return lines


def balanced(text, f, width, tracking=0):
    """The lines of text in width, each paragraph made as even as its number of lines allows, so that no
    line ends on a word or a character alone."""
    lines = []
    for para in text.split("\n"):
        found = wrap(para, f, width, tracking)
        if len(found) > 1:
            lo, hi = width / len(found), width
            for _ in range(12):
                middle = (lo + hi) / 2
                if len(wrap(para, f, middle, tracking)) > len(found):
                    lo = middle
                else:
                    hi = middle
            found = wrap(para, f, hi, tracking)
        lines += found
    return lines


def halo(canvas, draw, size, strength, light, design):
    """A soft halo of the other tone behind words drawn by draw, so that they read on a photograph."""
    mask = Image.new("L", canvas.size, 0)
    draw(ImageDraw.Draw(mask), 255)
    mask = mask.filter(ImageFilter.GaussianBlur(max(2, size * .05))).point(lambda v: int(v * strength))
    canvas.paste((0, 0, 0) if light else colour("white", design), (0, 0), mask)


def upright(canvas, e, values, design, used=()):
    """Chinese words set upright, from the top down in columns from the right, as on a scroll. Words with
    any other letter are passed over, since Latin letters do not stand one above another, and so are
    words too many to stand in the box at the least size."""
    x, y, w, h = e["box"]
    leading, least = e.get("leading", 1.05), e.get("least", 18)

    def columns(text, size):
        return -(-len(text) // max(1, int(h // (size * leading))))

    def fits(text, size):
        return columns(text, size) <= e.get("lines", 1) and columns(text, size) * size * 1.2 <= w

    text = next((t for spec in ([e["text"]] if isinstance(e["text"], str) else e["text"]) for t in [words(spec, values, used)]
                 if t and HAN.fullmatch(t) and fits(t, least)), None)
    if not text:
        return None
    face = face_for(e.get("font", "brush"), text)
    size = e["size"]
    while size > least and not fits(text, size):
        size = max(least, size * .94)
    f = font(face, int(size), e.get("weight"))
    per = -(-len(text) // columns(text, size))
    cells = [text[i:i + per] for i in range(0, len(text), per)]
    top = y + {"top": 0, "center": (h - per * size * leading) / 2, "bottom": h - per * size * leading}[e.get("valign", "top")]

    def draw(pen, fill):
        for c, column in enumerate(cells):
            for j, ch in enumerate(column):
                pen.text((x + w - (c + .5) * size * 1.2, top + (j + .5) * size * leading), ch, font=f, fill=fill, anchor="mm")

    paint = e.get("colour", "ink")
    if e.get("glow"):
        halo(canvas, draw, size, e["glow"], paint == e.get("light", "white"), design)
    draw(ImageDraw.Draw(canvas), colour(paint, design))
    return text


def write(canvas, e, values, design, used=()):
    """Words into a box: wrapped, made smaller until they fit, in a colour that reads on what is beneath,
    with a soft halo of the other tone when the box asks for one."""
    if e.get("vertical"):
        return upright(canvas, e, values, design, used)
    text = words(e["text"], values, used)
    if not text:
        return None
    x, y, w, h = e["box"]
    face = face_for(e.get("font", "serif"), text)
    size, tracking, leading = e["size"], e.get("tracking", 0), e.get("leading", 1.22)
    while True:
        f = font(face, int(size), e.get("weight"))
        lines = balanced(text, f, w, tracking)
        tall = (len(lines) - 1) * size * leading + size * 1.05
        wide = max(f.getlength(t) + tracking * max(0, len(t) - 1) for t in lines)
        if (len(lines) <= e.get("lines", 3) and tall <= h and wide <= w) or size <= e.get("least", 18):
            break
        size *= .94
    paint = e.get("colour", "ink")
    if paint == "auto":
        tone = np.asarray(canvas.crop((x, y, x + w, y + h)).convert("L"), dtype=np.float32).mean() / 255
        paint = e.get("dark", "ink") if tone > .58 else e.get("light", "white")
        if paint == e.get("light", "white") and e.get("shade"):
            shade(canvas, e["shade"])
    top = y + {"top": 0, "center": (h - tall) / 2, "bottom": h - tall}[e.get("valign", "top")]

    def draw(pen, fill):
        for i, line in enumerate(lines):
            span = f.getlength(line) + tracking * max(0, len(line) - 1)
            left = x + {"left": 0, "center": (w - span) / 2, "right": w - span}[e.get("align", "left")]
            base = top + i * size * leading + size * .9
            if tracking:
                for ch in line:
                    pen.text((left, base), ch, font=f, fill=fill, anchor="ls")
                    left += f.getlength(ch) + tracking
            else:
                pen.text((left, base), line, font=f, fill=fill, anchor="ls")

    if e.get("plate"):
        boxes = []
        for i, line in enumerate(lines):
            span = f.getlength(line) + tracking * max(0, len(line) - 1)
            left = x + {"left": 0, "center": (w - span) / 2, "right": w - span}[e.get("align", "left")]
            base = top + i * size * leading + size * .9
            a, b, c, d = f.getbbox(line, anchor="ls")
            boxes.append((left + a, base + b, left + span, base + d))
        pad = size * .28
        ImageDraw.Draw(canvas).rounded_rectangle((min(b[0] for b in boxes) - pad, min(b[1] for b in boxes) - pad,
                                                  max(b[2] for b in boxes) + pad, max(b[3] for b in boxes) + pad),
                                                 pad, fill=colour(e["plate"], design))
    if e.get("glow"):
        halo(canvas, draw, size, e["glow"], paint == e.get("light", "white"), design)
    draw(ImageDraw.Draw(canvas), colour(paint, design))
    return text


def shade(canvas, spec):
    """A dark veil that fades from one edge, so that light words read over a bright photograph."""
    start, end, alpha = spec["from"], spec["to"], spec["alpha"]
    lo, hi = sorted((start, end))
    ramp = np.linspace(alpha, 0, hi - lo) if start < end else np.linspace(0, alpha, hi - lo)
    mask = Image.fromarray(np.repeat((ramp * 255).astype(np.uint8)[:, None], canvas.width, axis=1), "L")
    canvas.paste((0, 0, 0), (0, lo, canvas.width, hi), mask)


def grained(image, amount, seed):
    noise = np.random.default_rng(seed).normal(0, 255 * amount, (image.height, image.width, 1))
    return Image.fromarray(np.clip(np.asarray(image, dtype=np.float32) + noise, 0, 255).astype(np.uint8))


def film(image, seed):
    """The look of a print from film: lifted, warmer shadows and a fine grain."""
    a = np.asarray(image, dtype=np.float32) * .9 + np.array([26, 20, 12], dtype=np.float32)
    return grained(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)), .02, seed)


def graded(image, grade, seed):
    """A photograph in a grade. ccd is the bright, cool colour of an early digital camera, its light
    blooming. cinema is the still of a film, teal in the shadows and warm in the light over lifted blacks.
    mono is a black and white of full contrast, in which a blue sky darkens as under a yellow filter. video
    is the frame of a home video camera, soft, saturated and warm over lifted blacks, its red bleeding to
    the right."""
    a = np.asarray(image.convert("RGB"), dtype=np.float32) / 255
    y = (a @ np.array([.299, .587, .114], dtype=np.float32))[..., None]
    if grade == "ccd":
        a = .5 + (y + (a - y) * 1.2 - .5) * 1.06 + y * np.array([-.012, 0, .03], dtype=np.float32)
        light = Image.fromarray((np.clip((y[..., 0] - .72) / .28, 0, 1) * 255).astype(np.uint8))
        a = a + np.asarray(light.filter(ImageFilter.GaussianBlur(image.width / 70)), dtype=np.float32)[..., None] / 255 * .22
        grain = .014
    elif grade == "cinema":
        a = y + (a - y) * .82
        a = a + (1 - y) ** 2 * np.array([-.03, .015, .05], dtype=np.float32) + y ** 1.6 * np.array([.06, .02, -.05], dtype=np.float32)
        a = .02 + (.5 + (a - .5) * 1.1) * .96
        grain = .012
    elif grade == "mono":
        g = np.clip(.5 + (a @ np.array([.36, .54, .10], dtype=np.float32) - .5) * 1.12, 0, 1)
        a = np.repeat((g * .55 + g * g * (3 - 2 * g) * .45)[..., None], 3, axis=2)
        grain = .02
    elif grade == "video":
        a = np.asarray(image.convert("RGB").filter(ImageFilter.GaussianBlur(image.width / 900)), dtype=np.float32) / 255
        y = (a @ np.array([.299, .587, .114], dtype=np.float32))[..., None]
        a = .05 + (y + (a - y) * 1.28 + np.array([.02, 0, -.015], dtype=np.float32)) * .97
        k = max(1, image.width // 600)
        a[:, k:, 0] = a[:, :-k, 0].copy()
        grain = .018
    else:
        raise ValueError(f"No grade {grade}. There are ccd, cinema, mono and video")
    return grained(Image.fromarray((np.clip(a, 0, 1) * 255).round().astype(np.uint8)), grain, seed)


def stamp(image, text, height):
    """The date a film camera prints in the corner: orange segments, a little slanted, with a glow."""
    w, t = height * .56, height * .13
    layer = Image.new("L", (int(len(text) * (w + 2 * t) + 2 * height), int(height * 1.5)), 0)
    pen = ImageDraw.Draw(layer)
    x0, top, half = height * .3, height * .2, height / 2
    bars = dict(a=(0, 0, w, t), d=(0, height - t, w, height), g=(0, half - t / 2, w, half + t / 2), f=(0, 0, t, half),
                e=(0, half, t, height), b=(w - t, 0, w, half), c=(w - t, half, w, height))
    for ch in text:
        if ch == "'":
            pen.polygon([(x0, top), (x0 + t * 1.2, top), (x0 + t * .5, top + t * 3)], fill=255)
            x0 += t * 2.4
        elif ch == " ":
            x0 += w * .6
        else:
            for s in SEGMENTS.get(ch, ""):
                a, b, c, d = bars[s]
                pen.rectangle((x0 + a, top + b, x0 + c, top + d), fill=255)
            x0 += w + 2 * t
    layer = layer.transform(layer.size, Image.Transform.AFFINE, (1, .16, -height * .2, 0, 1, 0), Image.Resampling.BICUBIC)
    pad = int(height * .4)
    a, b, c, d = layer.getbbox()
    layer = layer.crop((a - pad, b - pad, c + pad, d + pad))
    glow = layer.filter(ImageFilter.GaussianBlur(height * .14)).point(lambda v: int(v * .6))
    x, y = image.width - layer.width - int(height * .2), image.height - layer.height - int(height * .1)
    image.paste((255, 110, 30), (x, y), glow)
    image.paste((255, 156, 72), (x, y), layer)


def drop(canvas, alpha, origin, offset, strength):
    """The soft shadow of a shape set at origin, cast down and to the right by offset. A print held at
    an angle casts a deeper one than a card that lies on the page."""
    pad = 40
    dark = Image.new("L", (alpha.width + 2 * pad, alpha.height + 2 * pad), 0)
    dark.paste(alpha, (pad, pad))
    canvas.paste((40, 30, 20), (origin[0] - pad + offset[0], origin[1] - pad + offset[1]),
                 dark.filter(ImageFilter.GaussianBlur(16)).point(lambda v: int(v * strength)))


def rule(canvas, e, design):
    """A bar or a card, with square or round corners, solid or seen through, with a soft shadow when the
    template asks."""
    x, y, w, h = e["box"]
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), e.get("radius", 0), fill=round(255 * e.get("alpha", 1)))
    if e.get("shadow"):
        drop(canvas, mask, (x, y), (6, 10), .22)
    canvas.paste(colour(e.get("colour", "ink"), design), (x, y), mask)


def tape(canvas, e, design):
    """A strip of paper tape with torn ends."""
    x, y, w, h = e["box"]
    teeth = 8
    left = [(5 if i % 2 else 0, h * i / teeth) for i in range(teeth + 1)]
    right = [(w - (5 if i % 2 else 0), h * i / teeth) for i in range(teeth, -1, -1)]
    tile = Image.new("L", (w, h), 0)
    ImageDraw.Draw(tile).polygon(left + right, fill=int(255 * e.get("alpha", .6)))
    tile = tile.rotate(e.get("angle", 0), resample=Image.Resampling.BICUBIC, expand=True)
    canvas.paste(colour(e.get("colour", "foil"), design), (int(x + w / 2 - tile.width / 2), int(y + h / 2 - tile.height / 2)), tile)


def disc(canvas, box, shape, fill):
    """A disc or a square with round corners, drawn large and made small so that its edge is smooth."""
    x, y, w, h = (round(v) for v in box)
    big = Image.new("L", (w * 4, h * 4), 0)
    if shape == "circle":
        ImageDraw.Draw(big).ellipse((0, 0, w * 4 - 1, h * 4 - 1), fill=255)
    else:
        ImageDraw.Draw(big).rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), min(w, h) * 4 // 5, fill=255)
    canvas.paste(fill, (x, y), big.resize((w, h), Image.Resampling.LANCZOS))


def badge(canvas, e, values, design):
    """A disc or a square of colour with words in its middle, such as the number of a stop, and a ring
    of another colour round it when the template asks."""
    x, y, w, h = e["box"]
    if e.get("ring"):
        k = e.get("ring_width", 6)
        disc(canvas, (x - k, y - k, w + 2 * k, h + 2 * k), e.get("shape", "circle"), colour(e["ring"], design))
    disc(canvas, (x, y, w, h), e.get("shape", "circle"), colour(e.get("colour", "accent"), design))
    if e.get("text"):
        write(canvas, dict(e, align="center", valign="center", lines=1, colour=e.get("ink", "white")), values, design)


def dots(canvas, e, design):
    """Dots from one point to another along a line, bent to one side when the template asks, such as the
    way between two stops."""
    (x0, y0), (x1, y1) = e["from"], e["to"]
    length = max(1., float(np.hypot(x1 - x0, y1 - y0)))
    bend = e.get("bend", 0) * length
    cx, cy = (x0 + x1) / 2 - (y1 - y0) / length * bend, (y0 + y1) / 2 + (x1 - x0) / length * bend
    t = np.linspace(0, 1, 512)
    px = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t ** 2 * x1
    py = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t ** 2 * y1
    along = np.concatenate([[0], np.cumsum(np.hypot(np.diff(px), np.diff(py)))])
    r = e.get("dot", 6) / 2
    left, top = int(px.min() - r - 2), int(py.min() - r - 2)
    w, h = int(px.max() + r + 2) - left + 1, int(py.max() + r + 2) - top + 1
    big = Image.new("L", (w * 3, h * 3), 0)
    pen = ImageDraw.Draw(big)
    for at in np.linspace(0, along[-1], max(1, int(along[-1] // e.get("pitch", 20))) + 1):
        i = min(int(np.searchsorted(along, at)), len(px) - 1)
        X, Y = (px[i] - left) * 3, (py[i] - top) * 3
        pen.ellipse((X - r * 3, Y - r * 3, X + r * 3, Y + r * 3), fill=255)
    canvas.paste(colour(e.get("colour", "accent"), design), (left, top), big.resize((w, h), Image.Resampling.LANCZOS))


def arc(mask, text, face, size, centre, radius, top, span):
    """Words set round a circle into mask: along its top reading clockwise, or along its bottom reading
    from left to right, made smaller until they take no more of the circle than span, in radians."""
    while True:
        f = font(face, int(size), 600)
        widths = [f.getlength(ch) for ch in text]
        if sum(widths) / radius <= span or size <= 8:
            break
        size *= .92
    side = int(size * 2)
    angle = -sum(widths) / radius / 2
    for ch, width in zip(text, widths):
        a = angle + width / 2 / radius
        angle += width / radius
        glyph = Image.new("L", (side, side), 0)
        ImageDraw.Draw(glyph).text((side / 2, side / 2), ch, font=f, fill=255, anchor="mm")
        glyph = glyph.rotate(-np.degrees(a) if top else np.degrees(a), resample=Image.Resampling.BICUBIC)
        x = centre + radius * np.sin(a)
        y = centre - radius * np.cos(a) if top else centre + radius * np.cos(a)
        mask.paste(255, (int(x - side / 2), int(y - side / 2)), glyph)


def impression(canvas, e, values, design, seed):
    """A rubber stamp pressed on the page: a double ring with words round its top and its bottom and in its
    middle, or a seal of solid ink with its words left blank, in ink that the paper took unevenly."""
    x, y, w, h = e["box"]
    k, side = 3, max(w, h)
    size = side * k
    mask = Image.new("L", (size, size), 0)
    pen = ImageDraw.Draw(mask)
    centre_words = words(e.get("centre", ""), values) if e.get("centre") else None
    face = e.get("font", "serif")
    if e.get("shape") == "seal":
        pen.rounded_rectangle((0, 0, size - 1, size - 1), size // 14, fill=255)
        if centre_words:
            f = font(face_for(face, centre_words), int(size * .78 / len(centre_words)), 800)
            for j, ch in enumerate(centre_words):
                pen.text((size / 2, size * (j + .5) / len(centre_words)), ch, font=f, fill=0, anchor="mm")
    else:
        line = max(3, round(side * .035)) * k
        outer = size / 2 - line / 2
        inner = outer - side * .2 * k
        pen.ellipse((size / 2 - outer, size / 2 - outer, size / 2 + outer, size / 2 + outer), outline=255, width=line)
        pen.ellipse((size / 2 - inner, size / 2 - inner, size / 2 + inner, size / 2 + inner), outline=255, width=max(2, line * 6 // 10))
        middle, band = (outer - line / 2 + inner) / 2, outer - line / 2 - inner
        for key, top in (("top", True), ("bottom", False)):
            said = words(e[key], values) if e.get(key) else None
            if said:
                arc(mask, said, face_for(face, said), band * .62, size / 2, middle, top, np.radians(150))
        for sign in (-1, 1):
            cx, cy, r = size / 2 + sign * middle, size / 2, band * .26
            pen.polygon([(cx + (r if i % 2 == 0 else r * .42) * np.sin(i * np.pi / 5), cy - (r if i % 2 == 0 else r * .42) * np.cos(i * np.pi / 5))
                         for i in range(10)], fill=255)
        if centre_words:
            face = "bodoni" if set(map(ord, centre_words)) <= drawn("bodoni") else "serif"
            height = side * .2 * k
            while font(face, int(height), 600).getlength(centre_words) > inner * 1.6 and height > 12:
                height *= .92
            pen.text((size / 2, size / 2), centre_words, font=font(face, int(height), 600), fill=255, anchor="mm")
    rng = np.random.default_rng(seed)
    blot = rng.random((size // 40 + 2, size // 40 + 2))
    blot = np.asarray(Image.fromarray((blot * 255).astype(np.uint8)).resize((size, size), Image.Resampling.BICUBIC), dtype=np.float32) / 255
    wear = e.get("wear", .12)
    density = np.clip((blot - wear) / .5, 0, 1) if wear else np.ones_like(blot)
    ink = np.asarray(mask, dtype=np.float32) * density * (rng.random((size, size)) >= wear * 2 / 3)
    mask = Image.fromarray(ink.astype(np.uint8)).resize((w, h), Image.Resampling.LANCZOS)
    mask = mask.point(lambda v: int(v * e.get("alpha", .85)))
    if e.get("angle"):
        mask = mask.rotate(e["angle"], resample=Image.Resampling.BICUBIC, expand=True)
    canvas.paste(colour(e.get("colour", "accent"), design), (int(x + w / 2 - mask.width / 2), int(y + h / 2 - mask.height / 2)), mask)


def torn(image, mask, spec, seed, design):
    """A photograph torn from its print along the sides that spec names (t, b, l and r): a ragged edge
    with a narrow fringe of the white paper it was printed on."""
    w, h = image.size
    depth, sides = spec.get("depth", 14), spec.get("sides", "tblr")
    rng = np.random.default_rng(seed)

    def ragged(n, side):
        if side not in sides:
            return np.zeros(n), np.zeros(n)
        coarse = np.interp(np.arange(n), np.linspace(0, n - 1, max(2, n // 28)), rng.random(max(2, n // 28)))
        fine = np.interp(np.arange(n), np.linspace(0, n - 1, max(2, n // 3)), rng.random(max(2, n // 3)))
        edge = depth * (.65 * coarse + .35 * fine)
        return edge, edge + 3 + 6 * np.interp(np.arange(n), np.linspace(0, n - 1, max(2, n // 9)), rng.random(max(2, n // 9)))

    (t0, t1), (b0, b1), (l0, l1), (r0, r1) = ragged(w, "t"), ragged(w, "b"), ragged(h, "l"), ragged(h, "r")

    def outline(top, bottom, left, right):
        return ([(i * 2, top[i] * 2) for i in range(w)] + [((w - right[j]) * 2, j * 2) for j in range(h)]
                + [(i * 2, (h - bottom[i]) * 2) for i in range(w - 1, -1, -1)] + [(left[j] * 2, j * 2) for j in range(h - 1, -1, -1)])

    edges = []
    for line in (outline(t0, b0, l0, r0), outline(t1, b1, l1, r1)):
        big = Image.new("L", (w * 2, h * 2), 0)
        ImageDraw.Draw(big).polygon(line, fill=255)
        edges.append(big.resize((w, h), Image.Resampling.LANCZOS))
    paper = Image.new("RGB", (w, h), colour("white", design))
    return Image.composite(image, paper, edges[1]), ImageChops.multiply(mask, edges[0])


def perforated(alpha, spec):
    """The edge of a postage stamp: round bites at an even pitch along each side."""
    w, h = alpha.size
    r, pitch = spec.get("radius", 9), spec.get("pitch", 30)
    big = Image.new("L", (w * 2, h * 2), 255)
    pen = ImageDraw.Draw(big)
    for length, place in ((w, lambda a: [(a, 0), (a, h)]), (h, lambda a: [(0, a), (w, a)])):
        n = max(1, round(length / pitch))
        for i in range(n):
            for cx, cy in place((i + .5) * length / n):
                pen.ellipse(((cx - r) * 2, (cy - r) * 2, (cx + r) * 2, (cy + r) * 2), fill=0)
    return ImageChops.multiply(alpha, big.resize((w, h), Image.Resampling.LANCZOS))


def place(canvas, image, e, design, seed, values=None, noise=None):
    """A photograph into its slot, with the shape, the frame and its caption, the turn and the shadow
    that the slot asks for. A photograph set whole on a mat fills the part of the slot named `within`.
    On a mat of one colour it takes its tone there and leaves the mat as it is, and on any mat the date
    a film camera prints goes in its own corner. noise seeds the photograph's grain in place of seed, as
    each frame of a Live Photo but its key photo does."""
    x, y, w, h = e["box"]
    within = e.get("within")
    flat = within if within and e.get("mat") != "blur" else None
    toned = image.crop(flat) if flat else image
    if e.get("mono"):
        toned = ImageOps.grayscale(toned).convert("RGB")
    grain = seed if noise is None else noise
    if e.get("film"):
        toned = film(toned, grain)
    if e.get("grade"):
        toned = graded(toned, e["grade"], grain)
    if flat:
        image = image.copy()
        image.paste(toned, flat[:2])
    else:
        image = toned
    if e.get("stamp") and values:
        # A stamp of true is a fifteenth of the photograph's height, a number its height in pixels.
        dated = image.crop(within) if within else image
        stamp(dated, values["film"], max(26, (within[3] - within[1] if within else h) // 15) if e["stamp"] is True else int(e["stamp"]))
        if within:
            image.paste(dated, within[:2])
    mask = Image.new("L", (w, h), 255)
    shape = e.get("shape", "rect")
    if shape != "rect" or e.get("radius"):
        big = Image.new("L", (w * 2, h * 2), 0)
        pen = ImageDraw.Draw(big)
        if shape == "arch":
            pen.rectangle((0, w, w * 2, h * 2), fill=255)
            pen.ellipse((0, 0, w * 2, w * 2), fill=255)
        elif shape == "circle":
            pen.ellipse((0, 0, w * 2, h * 2), fill=255)
        else:
            pen.rounded_rectangle((0, 0, w * 2, h * 2), e["radius"] * 2, fill=255)
        mask = big.resize((w, h), Image.Resampling.LANCZOS)
    edge = e.get("edge") or {}
    if edge.get("torn"):
        image, mask = torn(image, mask, edge["torn"], seed, design)
    frame = e.get("frame")
    if frame:
        side = frame.get("side", 28)
        top, bottom = frame.get("top", side), frame.get("bottom", side)
        tile = Image.new("RGB", (w + 2 * side, h + top + bottom), colour(frame.get("colour", "frame"), design))
        tile.paste(image, (side, top), mask)
        if e.get("caption") and values:
            write(tile, dict(e["caption"], box=[side + 10, top + h + 6, w - 20, bottom - 12], valign="center"), values, design)
        alpha = Image.new("L", tile.size, 255)
        origin = (x - side, y - top)
    else:
        tile, alpha, origin = image, mask, (x, y)
    if edge.get("perforated"):
        alpha = perforated(alpha, edge["perforated"])
    if e.get("angle"):
        centre = (origin[0] + tile.width / 2, origin[1] + tile.height / 2)
        tile = tile.convert("RGBA")
        tile.putalpha(alpha)
        tile = tile.rotate(e["angle"], resample=Image.Resampling.BICUBIC, expand=True)
        alpha = tile.getchannel("A")
        tile = tile.convert("RGB")
        origin = (int(centre[0] - tile.width / 2), int(centre[1] - tile.height / 2))
    if e.get("shadow"):
        drop(canvas, alpha, origin, (10, 16), .34)
    canvas.paste(tile, origin, alpha)


def legend(canvas, e, slots, day, design):
    """One entry for each photograph of the poster, in a row or in columns."""
    x, y, w, h = e["box"]
    columns, gap = e.get("columns", len(slots)), e.get("gap", 24)
    width = (w - (columns - 1) * gap) / columns
    rows = -(-len(slots) // columns)
    for i, s in enumerate(slots):
        r, c = divmod(i, columns)
        cell = [x + c * (width + gap), y + r * h / rows, width, h / rows]
        write(canvas, dict(e["entry"], box=[int(v) for v in cell]), fields(day, s), design)


def stops(day):
    """The named stops of the day in order of time, each with its chosen photograph when it has one and
    else the photograph its moment shows. A place to stay is left out."""
    by_number = {p["number"]: p for p in day.get("picks", [])}
    rows = []
    for m in day.get("moments", []):
        name = shown(m.get("place"))
        if not name or not m.get("start"):
            continue
        pick = next((by_number[n] for n in m["picks"] if n in by_number), None)
        if rows and rows[-1][1] == name:
            if pick and not rows[-1][2]:
                rows[-1] = (rows[-1][0], name, pick, rows[-1][3])
            continue
        rows.append((m["start"][11:16], name, pick, m.get("representative")))
    return rows


def route(canvas, e, day, prints, design, stills=None, rows=None):
    """The named stops of the day down a broken line, each at its time and with a photograph of it."""
    x, y, w, h = e["box"]
    listed = stops(day)[:e.get("most", 6)]
    pitch = min(e.get("pitch", 250), h / max(1, len(listed)))
    node = x + e.get("node", 210)
    pen = ImageDraw.Draw(canvas)
    accent = colour(e.get("accent", "accent"), design)
    centres = [y + pitch * (i + .5) for i in range(len(listed))]
    for a, b in zip(centres, centres[1:]):
        for t in np.arange(a + 30, b - 24, 20):
            pen.ellipse((node - 3, t - 3, node + 3, t + 3), fill=accent)
    thumb = int(min(e.get("thumb", 210), pitch - 24))
    for (clock, name, pick, lead), cy in zip(listed, centres):
        pen.ellipse((node - 15, cy - 15, node + 15, cy + 15), outline=accent, width=5, fill=colour("paper", design))
        write(canvas, dict(text=clock, box=[x, int(cy - 40), node - x - 44, 80], font="bodoni", weight=500, size=46,
                           align="right", valign="center", colour=e.get("colour", "ink")), {}, design)
        source = (prints / pick["print"], pick) if pick else (stills / rows[lead]["file"], rows[lead]) if (
            lead is not None and stills and rows and rows.get(lead, {}).get("file")) else None
        right = x + w - (thumb + 36 if source else 0)
        write(canvas, dict(text=name, box=[node + 44, int(cy - pitch / 2 + 12), int(right - node - 44), int(pitch - 24)],
                           font="serif", weight=600, size=e.get("size", 52), lines=2, valign="center",
                           colour=e.get("colour", "ink")), {}, design)
        if source:
            path, photo = source
            with Image.open(path) as im:
                size = im.size
            square = window(*size, guarded(photo), 1) or dict(box=[0, 0, 1, 1])
            image = cut(path, square["box"], (thumb, thumb))
            place(canvas, image, dict(box=[x + w - thumb, int(cy - thumb / 2), thumb, thumb], radius=e.get("radius", 28)), design, 0)
    return [f"{a} {b}" for a, b, _, _ in listed]


def assign(template, picks, prints):
    """The photographs of the slots: the best that fits the first, the next best for the others, and
    among slots of one shape the order they were taken. The first slot leads the poster and takes the
    pick that leads the day when it fits there. Otherwise a scene goes before a dish, a document or a
    screen there, the travellers before a stranger, a calm part under its words before a busy one, and a
    cut that loses much counts less against it. A template in the order of time that prints the times of
    its photographs takes a set that stands in the order they were taken: of those that fit, one from as
    many moments as the day allows, and of these the best. None, with the reason, when the day cannot fill
    the slots."""
    slots = [e for e in template["elements"] if e["kind"] == "photo"]
    if len(picks) < len(slots):
        return None, f"needs {len(slots)} photographs, the day has {len(picks)}"

    def fit(p, e):
        bx, by, bw, bh = e["box"]
        clear = [[(a - bx) / bw, (b - by) / bh, c / bw, d / bh] for a, b, c, d in e.get("clear", [])]
        found = window(p["width"], p["height"], guarded(p), bw / bh, clear)
        if found and clear:
            found["busy"] = busy(prints / p["print"], found["box"], clear)
        return found

    def score(p, found, first):
        if first:
            return (p["score"] - 1.5 * found["lost"] - 4 * found["covered"] - 2 * (p.get("topic") in THINGS)
                    - strangers(p) - 2 * found.get("busy", 0))
        return p["score"] - 2.5 * found["lost"] - 4 * found["covered"] - .5 * strangers(p)

    if template.get("order") == "time" and any("{time}" in json.dumps(e) for e in template["elements"]):
        from itertools import combinations
        fits = {(p["number"], k): fit(p, e) for p in picks for k, e in enumerate(slots)}
        best = None
        for group in combinations(sorted(picks, key=lambda p: (p.get("time") or "", p["number"])), len(slots)):
            spots = [shown(p.get("place")) for p in group]
            if template.get("distinct") == "spot" and (not all(spots) or len(set(spots)) < len(spots)):
                continue
            cuts = [fits[p["number"], k] for k, p in enumerate(group)]
            if all(cuts):
                total = (len({p.get("moment", -p["number"]) for p in group}), sum(score(p, c, k == 0) for k, (p, c) in enumerate(zip(group, cuts))))
                if best is None or total > best[0]:
                    best = (total, group, cuts)
        if not best:
            return None, ("no photographs of different named stops fit the slots in the order they were taken"
                          if template.get("distinct") == "spot" else "no photographs fit the slots in the order they were taken")
        return [dict(pick=p, crop=c, element=e, index=i) for i, (p, c, e) in enumerate(zip(best[1], best[2], slots))], None
    chosen, free = [], list(picks)
    for e in slots:
        pool = [p for p in free if p.get("exif")] if e.get("exif") else free
        if not pool:
            return None, f"no photograph for slot {len(chosen) + 1} gives its camera's settings"
        options = [(score(p, found, not chosen), -p["number"], p, found) for p in pool for found in [fit(p, e)] if found]
        if not chosen:
            options = [o for o in options if o[2].get("lead")] or options
        if not options:
            return None, f"no photograph fits slot {len(chosen) + 1} without cutting a person"
        _, _, p, found = max(options, key=lambda o: o[:2])
        chosen.append(dict(pick=p, crop=found, element=e))
        free.remove(p)
    if template.get("order") == "time" and len(chosen) <= 6:
        from itertools import permutations
        photos = [s["pick"] for s in chosen]

        def total(order):
            cuts = [fit(p, e) for p, e in zip(order, slots)]
            if not all(cuts):
                return None
            late = sum((a.get("time") or "") > (b.get("time") or "") for i, a in enumerate(order) for b in order[i + 1:])
            return sum(score(p, c, i == 0) for i, (p, c) in enumerate(zip(order, cuts))) - .4 * late, cuts

        tried = [(found, order) for order in permutations(photos) for found in [total(order)] if found]
        (_, cuts), order = max(tried, key=lambda t: t[0][0])
        chosen = [dict(pick=p, crop=c, element=e, index=i) for i, (p, c, e) in enumerate(zip(order, cuts, slots))]
        return chosen, None
    shapes = {}
    for s in chosen[1:]:
        shapes.setdefault(tuple(s["element"]["box"][2:]), []).append(s)
    for group in shapes.values():
        timed = sorted((s["pick"] for s in group), key=lambda p: (p.get("time") or "", p["number"]))
        cuts = [fit(p, s["element"]) for p, s in zip(timed, group)]
        if all(cuts):
            for s, p, found in zip(group, timed, cuts):
                s.update(pick=p, crop=found)
    for i, s in enumerate(chosen):
        s["index"] = i
    return chosen, None


def poster(template, day, prints, design, stills=None, rows=None):
    """One poster of the day: what it shows and how each photograph was cut, or why it was skipped."""
    record = dict(template=template["id"], version=template["version"], name=template["name"])
    needs = template.get("needs", {}).get("stops", 0)
    if len(stops(day)) < needs:
        return dict(record, skipped=f"needs {needs} named stops, the day has {len(stops(day))}")
    slots, why = assign(template, day["picks"], prints)
    if why:
        return dict(record, skipped=why)
    seed = int(hashlib.sha256((day["date"] + template["id"]).encode()).hexdigest()[:8], 16)
    canvas = Image.new("RGB", tuple(template["canvas"]), colour(template.get("ground", "paper"), design))
    if template.get("grain"):
        canvas = grained(canvas, template["grain"], seed)
    by_element = {id(s["element"]): s for s in slots}
    values, texts, named = fields(day), [], set()
    route_rows = stops(day)
    for number, e in enumerate(template["elements"]):
        kind = e["kind"]
        if not set(e.get("with", ())) <= named:
            continue
        if kind == "photo":
            s = by_element[id(e)]
            image = cut(prints / s["pick"]["print"], s["crop"]["box"], tuple(e["box"][2:]))
            place(canvas, image, e, design, seed + s["index"], fields(day, s))
        elif kind == "text":
            written = write(canvas, e, fields(day, slots[e["slot"]]) if "slot" in e else values, design, texts)
            if not written and e.get("need"):
                return dict(record, skipped=f"the day has no words for {e.get('name') or e['text']}")
            texts += [written] if written else []
            named |= {e["name"]} if written and e.get("name") else set()
        elif kind == "shade":
            shade(canvas, e)
        elif kind == "rule":
            rule(canvas, e, design)
        elif kind == "tape":
            tape(canvas, e, design)
        elif kind == "legend":
            legend(canvas, e, slots, day, design)
        elif kind == "route":
            texts += route(canvas, e, day, prints, design, stills, rows)
        elif kind == "badge":
            badge(canvas, e, fields(day, slots[e["slot"]]) if "slot" in e else values, design)
        elif kind == "dots":
            dots(canvas, e, design)
        elif kind == "stamp":
            if "stop" not in e:
                impression(canvas, e, values, design, seed + number)
            elif e["stop"] < len(route_rows):
                impression(canvas, e, dict(values, stop=route_rows[e["stop"]][1], at=route_rows[e["stop"]][0]), design, seed + number)
        else:
            raise ValueError(f"Unknown element {kind} in the poster template {template['id']}")
    name = f"posters/{template['id']}.jpg"
    (prints / "posters").mkdir(exist_ok=True)
    canvas.save(prints / name, quality=92, subsampling=0)
    return dict(record, file=name, words=texts,
                photos=[dict(slot=s["index"] + 1, number=s["pick"]["number"], strangers=strangers(s["pick"]), **s["crop"])
                        for s in slots])


def grid(n, aspect, width, height):
    """The columns and rows of a grid of n cells in a box of width by height whose cells come closest
    in shape to aspect, so that a cut loses least, and of two as close the one with fewer columns."""
    def off(c):
        r = -(-n // c)
        return abs(float(np.log((width - (c - 1) * GAP) / c / ((height - (r - 1) * GAP) / r) / aspect)))
    columns = min(range(1, n + 1), key=lambda c: (round(off(c), 6), c))
    return columns, -(-n // columns)


def food(day, prints, design, k, total):
    """The day's food page, picture k of the carousel's total: its photographs on the paper of the day in
    reading order, best first, the last row centred, each cut to its cell without cutting a face or a
    person, or set whole in it when no cut keeps them."""
    plates = day["food"]["photos"]
    picture = Image.new("RGB", SIZE, colour("paper", design))
    values = fields(day)
    write(picture, dict(text="{date:%Y.%m.%d}  {weekday}", box=[MARGIN, MARGIN, 900, 70], font="serif", weight=430, size=38,
                        tracking=2, colour="ink"), values, design)
    write(picture, dict(text=f"{k:02} / {total:02}", box=[SIZE[0] - MARGIN - 300, MARGIN, 300, 70], font="bodoni", weight=500,
                        size=34, tracking=3, align="right", colour="accent"), values, design)
    top = MARGIN + 70 + GAP
    width, height = SIZE[0] - 2 * MARGIN, SIZE[1] - MARGIN - top
    columns, rows = grid(len(plates), float(np.median([p["width"] / p["height"] for p in plates])), width, height)
    w, h = (width - (columns - 1) * GAP) // columns, (height - (rows - 1) * GAP) // rows
    cells = []
    for i, p in enumerate(plates):
        r, c = divmod(i, columns)
        across = min(columns, len(plates) - r * columns)
        x, y = MARGIN + (width - across * w - (across - 1) * GAP) // 2 + c * (w + GAP), top + r * (h + GAP)
        found = window(p["width"], p["height"], guarded(p), w / h)
        if found:
            picture.paste(cut(prints / p["print"], found["box"], (w, h)), (x, y))
            cells.append(dict(number=p["number"], **found))
        else:
            scale = min(w / p["width"], h / p["height"])
            whole = cut(prints / p["print"], [0, 0, 1, 1], (round(p["width"] * scale), round(p["height"] * scale)))
            picture.paste(whole, (x + (w - whole.width) // 2, y + (h - whole.height) // 2))
            cells.append(dict(number=p["number"], whole=True))
    name = f"carousel/{k:02}.jpg"
    picture.save(prints / name, quality=92, subsampling=0)
    return dict(id="food", file=name, food=cells, columns=columns, rows=rows)


def still(day, p, prints, design, k, total):
    """A chosen photograph as picture k of the carousel's total, of the posters' shape: cut to the shape
    when that loses little and nobody, else set on the paper of the day with its time and place. A
    photograph a person cropped is set on the paper as they cropped it."""
    name = f"carousel/{k:02}.jpg"
    found = window(p["width"], p["height"], guarded(p), SIZE[0] / SIZE[1])
    if found and found["lost"] <= LOSS and not p.get("development", {}).get("crop"):
        picture = cut(prints / p["print"], found["box"], SIZE)
        made = dict(id=p["sha256"], number=p["number"], file=name, **found)
    else:
        scale = min(1296 / p["width"], 1540 / p["height"])
        shown = cut(prints / p["print"], [0, 0, 1, 1], (round(p["width"] * scale), round(p["height"] * scale)))
        picture = Image.new("RGB", SIZE, colour("paper", design))
        top = (SIZE[1] - shown.height - 140) // 2
        picture.paste(shown, ((SIZE[0] - shown.width) // 2, top))
        values, below = fields(day, dict(pick=p, index=k - 1)), top + shown.height + 40
        left = (SIZE[0] - shown.width) // 2
        caption = write(picture, dict(text=["{time}    {spot}", "{time}", "{date:%Y.%m.%d}"], box=[left, below, 900, 70],
                                      font="serif", weight=430, size=38, tracking=2, colour="ink"), values, design)
        write(picture, dict(text=f"{k:02} / {total:02}", box=[SIZE[0] - left - 300, below, 300, 70],
                            font="bodoni", weight=500, size=34, tracking=3, align="right", colour="accent"), values, design)
        made = dict(id=p["sha256"], number=p["number"], file=name, mat=True, rect=[left, top, shown.width, shown.height], words=[caption])
    picture.save(prints / name, quality=92, subsampling=0)
    return made


def carousel(day, prints, design):
    """The day's pictures to share, in order: each chosen photograph as a picture of the posters' shape,
    the route card after the first picture when the day has one, and the food page when it has one. The
    essay of the day, when it has one, orders the photographs and its ending comes last, after the food
    page. Without it they stand in the order taken and the food page comes last. Each picture names its
    page by an id that a day made again keeps, wherever the page stands: the SHA-256 of its photograph,
    route for the route card and food for the food page."""
    from .routecard import card
    (prints / "carousel").mkdir(exist_ok=True)
    by_number = {p["number"]: p for p in day["picks"]}
    essay = day.get("essay") or {}
    ending = by_number.get(essay.get("ending"))
    order = [p for p in ([by_number[n] for n in essay.get("order", [])] or day["picks"]) if p is not ending]
    if (day.get("route") or {}).get("marks"):
        order.insert(min(1, len(order)), "route")
    if (day.get("food") or {}).get("photos"):
        order.append("food")
    if ending:
        order.append(ending)
    total = len(order)
    return [food(day, prints, design, k, total) if p == "food" else card(day, prints, design, k, total) if p == "route"
            else still(day, p, prints, design, k, total) for k, p in enumerate(order, 1)]


def templates(only=None):
    """The poster templates by rank, all of them or those only names."""
    found = sorted((json.loads(p.read_text(encoding="utf8")) for p in TEMPLATES.glob("*.json")), key=lambda t: (t["rank"], t["id"]))
    unknown = sorted(set(only or ()) - {t["id"] for t in found})
    if unknown:
        raise ValueError(f"No poster template {', '.join(unknown)}. There are {', '.join(t['id'] for t in found)}")
    return [t for t in found if not only or t["id"] in only]


def render(day, prints, design, stills=None, rows=None, only=None):
    """The posters of the day, all of them or those only names, and its carousel, written beside the
    prints of the picks. stills and rows give the photograph a moment shows when none of it was chosen."""
    design = {**BASE, **design}
    return [poster(t, day, prints, design, stills, rows) for t in templates(only)], carousel(day, prints, design)
