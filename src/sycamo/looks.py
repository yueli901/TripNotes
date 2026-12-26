"""Looks of the carousel: the day's pictures to share drawn again in one frame each, with the same ground,
type and page number on every page, as a series posted to 小红书 keeps them.

A look is a JSON file in `looks/` in the vocabulary of the poster templates: its `id`, `version`, `name`,
`rank`, `ground`, `grain` and `elements`. Its one `photo` element takes the page's photograph, cut to its
box when that loses nobody and little, at most a share `loss` of it (0.18 unless the element says), else set
whole on its `mat`, which may be `blur`, the photograph
itself enlarged, blurred and darkened, and its tone and the date a film camera prints stay within the
photograph. Marked `hug`, a photograph that its box would cut too much is set whole in the box's middle at the
photograph's own shape, with no mat, so that its corners and shadow are its own. A landscape photograph takes the element's `wide` box instead when one is given, and a key of
the other elements that puts `wide_` before another key's name, such as `wide_box` or `wide_from`, then
stands in for that key. An element shown only on the first page, the pages after it or the last says so
with `on`, and one marked `own` is left out of a page without a photograph of its own. `angles` turns the
photograph of page k by the k-th angle, round again. `neighbours` fills the strip above and below a
landscape with the frames before and after it, as on a roll of film. A page without a photograph of its
own, the route card or the food page, is set in the photo element as it stands.

The ground may be each page's own: `tone`, the colour its picture holds most, darkened until white words
read on it, or `blur`, its picture enlarged over the page, blurred and darkened. Its picture's colours are
then named for the elements to paint: `tone`, and `swatch1` on, the colours a median cut finds in it, the
most of it first. `swatches` sets them out side by side with their codes, `progress` shows how far into the
day the page's photograph was taken, as a player shows how far into a song, and `icon` draws a sign of a
player.

`sycamo live` makes the share in one look a set of Live Photos, on demand, as the carousel's own are: each
page whose picture moves is drawn again for every frame of its movie, as its photograph moves or plays."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import date
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import re
import shutil
import sys
from uuid import uuid4

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .poster import BASE, LOSS, SIZE, badge, colour, cut, disc, dots, fields, grained, guarded, impression, place, rule, shade, tape, window, write
from .themes import luminance

LOOKS = Path(__file__).with_name("looks")
# The pictures that screens show while a person chooses: a third of the side of the pictures to share.
PREVIEW = 3
# A ground that each page takes from its own picture, by the colour that stands in for it where the pages
# share one, as in the bands of a movie taller than a page.
OWN = {"tone": "dark", "blur": "black"}
# White words read on a tone at the contrast a theme asks of ink on paper (themes.resolve).
READ = 4.5
# The colours of a colour card, as 小红书 posts show them under a photograph.
SWATCHES = 5


def looks(only=None):
    """The looks by rank, all of them or those only names."""
    found = sorted((json.loads(p.read_text(encoding="utf8")) for p in LOOKS.glob("*.json")), key=lambda t: (t["rank"], t["id"]))
    unknown = sorted(set(only or ()) - {t["id"] for t in found})
    if unknown:
        raise ValueError(f"No look {', '.join(unknown)}. There are {', '.join(t['id'] for t in found)}")
    return [t for t in found if not only or t["id"] in only]


def shown_on(e, k, total):
    return {"first": k == 1, "rest": k > 1, "last": k == total}.get(e.get("on"), True)


def holes(canvas, e, design):
    """The sprocket holes of a strip of film, a column of rounded windows down each x."""
    pen = ImageDraw.Draw(canvas)
    w, h, pitch = e["width"], e["height"], e["pitch"]
    for x in e["x"]:
        for y in range(e["from"], e["to"] - h + 1, pitch):
            pen.rounded_rectangle((x, y, x + w, y + h), e.get("radius", 8), fill=colour(e.get("colour", "paper"), design))


def blurred(path, size):
    """The photograph enlarged to cover size, blurred and darkened, to set the whole photograph on."""
    with Image.open(path) as image:
        w, h = image.size
    scale = max(size[0] / w, size[1] / h)
    box = [(1 - size[0] / (w * scale)) / 2, (1 - size[1] / (h * scale)) / 2]
    ground = cut(path, [box[0], box[1], 1 - box[0], 1 - box[1]], size).filter(ImageFilter.GaussianBlur(size[0] / 28))
    return Image.fromarray((np.asarray(ground, dtype=np.float32) * .62).astype(np.uint8))


def hugged(box, width, height):
    """The box of a picture of width by height set whole in box, as large as box holds it, in its middle."""
    x, y, w, h = box
    scale = min(w / width, h / height)
    inner = max(1, round(width * scale)), max(1, round(height * scale))
    return [x + (w - inner[0]) // 2, y + (h - inner[1]) // 2, *inner]


def framed(path, width, height, size, mat, design):
    """The mat of size on which a picture of width by height is set whole, and the box of it the picture fills."""
    left, top, w, h = hugged([0, 0, *size], width, height)
    tile = blurred(path, size) if mat == "blur" else Image.new("RGB", size, colour(mat, design))
    return tile, (left, top, left + w, top + h)


def hexed(rgb):
    return "#" + "".join(f"{round(c):02x}" for c in rgb)


def darkened(code):
    """A colour as dark as it must be for white words to read on it: scaled towards black a level at a time,
    keeping its hue, until the two meet the contrast that a theme asks of ink on paper."""
    rgb = np.array([int(code[i:i + 2], 16) for i in (1, 3, 5)], dtype=float)
    lit = luminance(BASE["white"]) + .05
    top = int(rgb.max())
    for level in range(top, -1, -1):
        shown = hexed(rgb * level / max(top, 1))
        if lit / (luminance(shown) + .05) >= READ:
            return shown
    return hexed((0, 0, 0))


def tints(path, count=SWATCHES):
    """The colours of a picture, named for a page to paint with: swatch1 to swatch<count>, the colours a median
    cut finds in it at the size at which the day's palette reads a photograph, the most of it first, and tone,
    the first of them darkened until white words read on it. A picture of fewer colours repeats its last."""
    with Image.open(path) as image:
        image.draft("RGB", (90, 90))
        small = image.convert("RGB")
    small.thumbnail((90, 90))
    found = small.quantize(count, method=Image.Quantize.MEDIANCUT)
    palette = found.getpalette()
    codes = [hexed(palette[3 * i:3 * i + 3]) for _, i in sorted(found.getcolors(), reverse=True)]
    codes += codes[-1:] * (count - len(codes))
    return dict(tone=darkened(codes[0]), **{f"swatch{k}": code for k, code in enumerate(codes, 1)})


def swatches(canvas, e, values, design):
    """The colours of the page's picture side by side across the box, the most of it first, count of them, each
    `height` tall in a `ring` of another colour when the look asks, so that a colour as dark as the ground still
    shows, with its code written under it in the style `label` gives."""
    x, y, w, h = e["box"]
    count, gap = e.get("count", SWATCHES), e.get("gap", 0)
    side, tall = (w - gap * (count - 1)) / count, e.get("height", h)
    for i in range(count):
        left, code = round(x + i * (side + gap)), design[f"swatch{i + 1}"]
        if e.get("ring"):
            k = e.get("ring_width", 6)
            rule(canvas, dict(box=[left - k, y - k, round(side) + 2 * k, tall + 2 * k], radius=e.get("radius", 0) + k, colour=e["ring"]), design)
        rule(canvas, dict(box=[left, y, round(side), tall], radius=e.get("radius", 0), colour=code), design)
        if e.get("label"):
            write(canvas, dict(e["label"], text=code.upper(), box=[left, y + tall, round(side), h - tall]), values, design)


def progress(canvas, e, values, design):
    """A bar of how far into the day the page's photograph was taken, as a player shows how far into a song it
    is, from the time that start names to the one that end names, filled up to the time that at names, with a
    knob there `knob` across. A page without the three times has no bar, and a day past midnight counts on."""
    minutes = []
    for key in ("at", "start", "end"):
        t = values.get(e[key]) or ""
        if not re.fullmatch(r"\d\d:\d\d", t):
            return
        minutes.append(int(t[:2]) * 60 + int(t[3:]))
    at, start, end = minutes
    end += 24 * 60 if end < start else 0
    at += 24 * 60 if at < start else 0
    share = min(1, (at - start) / (end - start)) if end > start else 1
    x, y, w, h = e["box"]
    rule(canvas, dict(box=[x, y, w, h], radius=h // 2, colour=e.get("rest", "paper")), design)
    rule(canvas, dict(box=[x, y, max(h, round(w * share)), h], radius=h // 2, colour=e.get("colour", "ink")), design)
    if e.get("knob"):
        d = e["knob"]
        disc(canvas, (x + w * share - d / 2, y + h / 2 - d / 2, d, d), "circle", colour(e.get("colour", "ink"), design))


def icon(canvas, e, design):
    """A sign of a player filling its box, drawn large and made small so that its edges are smooth: previous,
    play, pause, next or heart."""
    x, y, w, h = e["box"]
    big = Image.new("L", (w * 4, h * 4), 0)
    pen, W, H = ImageDraw.Draw(big), w * 4, h * 4
    name = e["name"]
    if name == "play":
        pen.polygon([(0, 0), (0, H), (W, H / 2)], fill=255)
    elif name == "pause":
        pen.rounded_rectangle((0, 0, W * .36, H), W * .08, fill=255)
        pen.rounded_rectangle((W * .64, 0, W, H), W * .08, fill=255)
    elif name in ("previous", "next"):
        for left in (0, W / 2):
            pen.polygon([(left, 0), (left, H), (left + W / 2, H / 2)], fill=255)
        big = ImageOps.mirror(big) if name == "previous" else big
    elif name == "heart":
        t = np.linspace(0, 2 * np.pi, 720)
        px, py = 16 * np.sin(t) ** 3, -(13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t))
        scale = min(W / np.ptp(px), H / np.ptp(py))
        px, py = (px - px.min()) * scale + (W - np.ptp(px) * scale) / 2, (py - py.min()) * scale + (H - np.ptp(py) * scale) / 2
        pen.polygon(list(zip(px, py)), fill=255)
    else:
        raise ValueError(f"No icon {name}. There are heart, next, pause, play and previous")
    canvas.paste(colour(e.get("colour", "ink"), design), (x, y), big.resize((w, h), Image.Resampling.LANCZOS))


def fits(pick, size, loss=LOSS):
    """The cut of a photograph to size when it loses nobody and at most a share loss of it, and a person did not
    crop it, or None."""
    found = window(pick["width"], pick["height"], guarded(pick), size[0] / size[1])
    return found if found and found["lost"] <= loss and not pick.get("development", {}).get("crop") else None


def middle(pick, aspect):
    """The box of a photograph's middle in the shape of aspect, as fractions of its sides."""
    share = aspect * pick["height"] / pick["width"]
    return [(1 - share) / 2, 0, share, 1] if share < 1 else [0, (1 - 1 / share) / 2, 1, 1 / share]


def strip(canvas, e, beside, prints, design, seed, values):
    """The frames before and after a landscape on a roll of film, each cut to the landscape's box, the end of
    the one before above it and the start of the one after below it, `gap` pixels away, between `from` and
    `to`, darkened by `dim`. Only the one before shows the date in its corner. A frame that is no
    photograph of the day is left out."""
    spec = e["neighbours"]
    x, y, w, h = e["box"]
    for pick, top, bottom in ((beside[0], spec["from"], y - spec["gap"]), (beside[1], y + h + spec["gap"], spec["to"])):
        if not pick or bottom <= top or not (prints / pick["print"]).is_file():
            continue
        found = fits(pick, (w, h), e.get("loss", LOSS))
        image = cut(prints / pick["print"], found["box"] if found else middle(pick, w / h), (w, h))
        above = top < y
        part = image.crop((0, h - (bottom - top), w, h) if above else (0, 0, w, bottom - top))
        slot = {key: value for key, value in e.items() if key not in ("within", "neighbours", "shadow") and (above or key != "stamp")}
        place(canvas, part, dict(slot, box=[x, top, w, bottom - top]), design, seed, values)
        area = (x, top, x + w, bottom)
        canvas.paste(Image.fromarray((np.asarray(canvas.crop(area), dtype=np.float32) * spec.get("dim", 1)).astype(np.uint8)), area[:2])


class Page:
    """One page of the carousel, picture k of total, in a look, beside the picks of the pages before and after
    it. What lies under its photograph is drawn once, so that each frame of a Live Photo draws only the
    photograph and what lies over it."""

    def __init__(self, look, day, prints, design, entry, pick, k, total, ground, beside=(None, None)):
        photo = next(e for e in look["elements"] if e["kind"] == "photo" and shown_on(e, k, total))
        self.own = bool(pick) and (prints / pick["print"]).is_file()
        self.path = prints / pick["print"] if self.own else prints / entry["file"]
        loss = photo.get("loss", LOSS)
        wide = self.own and bool(photo.get("wide")) and pick["width"] > pick["height"] and not fits(pick, tuple(photo["box"][2:]), loss)
        cards = [e.get("count", SWATCHES) for e in look["elements"] if e["kind"] == "swatches"]
        if look.get("ground") == "tone" or cards:
            design = {**design, **tints(self.path, max(cards, default=SWATCHES))}
        self.look, self.design = look, design
        self.values = dict(fields(day, dict(pick=pick, index=k - 1)) if pick else fields(day), n=k, total=total, page=f"{k:02} / {total:02}")
        self.seed = int(hashlib.sha256(f"{day['date']}{look['id']}{k}".encode()).hexdigest()[:8], 16)
        if look.get("ground") in OWN:
            own = blurred(self.path, SIZE) if look["ground"] == "blur" else Image.new("RGB", SIZE, colour("tone", design))
            ground = grained(own, look["grain"], self.seed) if look.get("grain") else own
        elements = []
        for e in look["elements"]:
            if not shown_on(e, k, total) or (e.get("own") and not self.own):
                continue
            e = dict(e, box=e["wide"] if e["kind"] == "photo" and wide else e.get("box"))
            if wide:
                e.update({key[5:]: value for key, value in e.items() if key.startswith("wide_")})
            elements.append(e)
        at = next(i for i, e in enumerate(elements) if e["kind"] == "photo")
        self.under, self.used = ground.copy(), []
        for e in elements[:at]:
            self.paint(self.under, e, self.used)
        e = elements[at]
        if wide and e.get("neighbours"):
            strip(self.under, e, beside, prints, design, self.seed, self.values)
        self.size, self.share, self.tile = tuple(e["box"][2:]), None, None
        if self.own:
            found = fits(pick, self.size, loss)
            if found:
                self.share = found["box"]
            elif e.get("hug"):
                e["box"] = hugged(e["box"], pick["width"], pick["height"])
                self.size, self.share = tuple(e["box"][2:]), [0, 0, 1, 1]
            else:
                self.tile, e["within"] = framed(self.path, pick["width"], pick["height"], self.size, e.get("mat", "paper"), design)
        else:
            with Image.open(self.path) as shown:
                width, height = shown.size
            if e.get("hug"):
                e["box"] = hugged(e["box"], width, height)
                self.size, self.share = tuple(e["box"][2:]), [0, 0, 1, 1]
            else:
                self.tile, (left, top, right, bottom) = framed(self.path, width, height, self.size, e.get("mat", "paper"), design)
                self.tile.paste(cut(self.path, [0, 0, 1, 1], (right - left, bottom - top)), (left, top))
            e = {key: value for key, value in e.items() if key not in ("film", "stamp", "mono", "grade")}
        if "angles" in e:
            e["angle"] = e["angles"][(k - 1) % len(e["angles"])]
        self.photo, self.over = e, elements[at + 1:]

    def draw(self, moving=None, frame=None):
        """The page. moving draws its own photograph in place of its print, as the part of it given as shares
        of its left, top, width and height at a size, for a frame of a Live Photo, which frame numbers when it
        is not the key photo, so that its grain is its own."""
        canvas, used = self.under.copy(), list(self.used)
        shown = moving or (lambda share, size: cut(self.path, share, size))
        if self.share:
            image = shown(self.share, self.size)
        else:
            image = self.tile.copy()
            if self.own:
                left, top, right, bottom = self.photo["within"]
                image.paste(shown([0, 0, 1, 1], (right - left, bottom - top)), (left, top))
        place(canvas, image, self.photo, self.design, self.seed, self.values, None if frame is None else self.seed + 1 + frame)
        for e in self.over:
            self.paint(canvas, e, used)
        return canvas

    def paint(self, canvas, e, used):
        """One element of the page other than its photograph."""
        kind, values, design = e["kind"], self.values, self.design
        if kind == "text":
            written = write(canvas, e, values, design, used)
            used += [written] if written else []
        elif kind == "rule":
            rule(canvas, e, design)
        elif kind == "tape":
            tape(canvas, e, design)
        elif kind == "shade":
            shade(canvas, e)
        elif kind == "stamp":
            impression(canvas, e, values, design, self.seed)
        elif kind == "holes":
            holes(canvas, e, design)
        elif kind == "badge":
            badge(canvas, e, values, design)
        elif kind == "dots":
            dots(canvas, e, design)
        elif kind == "swatches":
            swatches(canvas, e, values, design)
        elif kind == "progress":
            progress(canvas, e, values, design)
        elif kind == "icon":
            icon(canvas, e, design)
        elif kind == "photo":
            raise ValueError(f"A page of the look {self.look['id']} shows two photographs")
        else:
            raise ValueError(f"Unknown element {kind} in the look {self.look['id']}")


def page(look, day, prints, design, entry, pick, k, total, ground, beside=(None, None), moving=None, frame=None):
    """One page of the carousel, picture k of total, in a look, as Page draws it."""
    return Page(look, day, prints, design, entry, pick, k, total, ground, beside).draw(moving, frame)


def paper(look, day, design):
    """The ground of every page of a look, with its grain. A ground that each page takes from its own picture
    is the colour that stands in for it where the pages share one."""
    seed = int(hashlib.sha256(f"{day['date']}{look['id']}".encode()).hexdigest()[:8], 16)
    name = look.get("ground", "paper")
    ground = Image.new("RGB", SIZE, colour(OWN.get(name, name), design))
    return grained(ground, look["grain"], seed) if look.get("grain") else ground


def dress(look, day, prints, design, carousel):
    """Every picture of the carousel in one look, written as looks/<id>/NN.jpg beside the carousel, in its order."""
    by_number = {p["number"]: p for p in day["picks"]}
    folder = prints / "looks" / look["id"]
    folder.mkdir(parents=True, exist_ok=True)
    ground = paper(look, day, design)
    files = []
    picks = [None, *(by_number.get(entry.get("number")) for entry in carousel), None]
    for k, entry in enumerate(carousel, 1):
        name = f"looks/{look['id']}/{Path(entry['file']).name}"
        page(look, day, prints, design, entry, picks[k], k, len(carousel), ground, (picks[k - 1], picks[k + 1])).save(prints / name, quality=92, subsampling=0)
        files.append(name)
    return files


def previews(prints, files):
    """A small copy of each picture under small/, for the screens on which a person chooses."""
    for name in files:
        target = prints / "small" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(prints / name) as image:
            image.convert("RGB").reduce(PREVIEW).save(target, quality=76)


def passed_over(prints, folder, passed, rows):
    """A small copy of each photograph the day passed over, made from its working copy in folder, as long on its
    longer side as a small copy of a picture is tall, under small/passed/ by its number, so that a person can
    choose one for a page. Each entry of passed names its copy as small."""
    edge = SIZE[1] // PREVIEW
    for entry in passed:
        entry["small"] = f"small/passed/{entry['number']}.jpg"
        (prints / entry["small"]).parent.mkdir(parents=True, exist_ok=True)
        with Image.open(folder / rows[entry["number"]]["file"]) as image:
            image.draft("RGB", (edge, edge))
            shown = image.convert("RGB")
            shown.thumbnail((edge, edge))
            shown.save(prints / entry["small"], quality=76)


def drifted(path, motion, whole, count):
    """What page takes as moving for each of count frames of a still photograph's slow move: the part of the
    print at path asked for, carried where the move takes it. The carousel's picture shows the part whole of
    the print, which goes from motion's first part to its last, and every other part goes with it."""
    from . import video
    first, last = motion["first"], motion["last"]
    read = []

    def at(t):
        x, y, w, h = video.framed(first, last, t)
        sx, sy = w / whole[2], h / whole[3]

        def view(share, size):
            if not read:
                # Read once, at the size the smallest part of the move needs.
                least = (min(first[2], last[2]) / whole[2] * share[2], min(first[3], last[3]) / whole[3] * share[3])
                read.append(video.loaded(path, size, least))
            part = [x + (share[0] - whole[0]) * sx, y + (share[1] - whole[1]) * sy, share[2] * sx, share[3] * sy]
            return Image.fromarray(video.warped(read[0], part, size))
        return view
    return [at(i / max(count - 1, 1)) for i in range(count)]


def moved(task):
    """One page of a look as a Live Photo, written to target: the page drawn again for each frame of its
    picture's movie in the carousel, its photograph moving or playing there as it does in the carousel, and
    the page as it stands for any frame a movie stops short of. Says what was made, as video.lives does."""
    from . import video
    look, day, prints, photos, design, entry, pick, k, total, beside, target = task
    made = entry["live"]
    count, key = round(made["seconds"] * video.RATE), round(made["key"] * video.RATE)
    beat, track, rate, layout = dict(frames=count), None, 0, "mono"
    if "movie" in made:
        movie = beat["movie"] = made["movie"]
        found = video.voiced(photos / movie["file"])
        if found:
            rate, layout = found
            track = video.heard(photos / movie["file"], movie["start"], movie["end"], rate, layout)[:, :round(count / video.RATE * rate)]
        views = ((lambda share, size, p=p: video.cropped(p, share, size)) for p in video.played(beat, photos, pick.get("development", {})))
    else:
        views = drifted(prints / pick["print"], made["motion"], entry.get("box", (0, 0, 1, 1)), count)
    drawn = Page(look, day, prints, design, entry, pick, k, total, paper(look, day, design), beside)
    with video.Writer(target, track if track is not None and track.size else None, rate, layout) as out:
        for picture in acted(drawn, views, count, key):
            out.put(picture)
    return dict(seconds=made["seconds"], key=made["key"], sound=out.audio is not None, **({"broken": beat["broken"]} if "broken" in beat else {}))


def acted(drawn, views, count, key=None, skip=0):
    """count pictures of a page drawn again for each of views, from frame skip on: each frame with a grain of
    its own but the key frame, which has the page's, and the page as it stands for any frame the views stop
    short of."""
    done, still = 0, None
    for view in views:
        if done >= skip:
            yield np.asarray(drawn.draw(view, None if done == key else done))
        done += 1
    for k in range(max(done, skip), count):
        if still is None:
            still = np.asarray(drawn.draw())
        yield still


def side_by_side(work, tasks, cores=None):
    """What work gives for each of tasks, in their order, the tasks side by side on the cores at hand in
    fresh processes, one for each task where Python can give one (3.11 on): a fork of one whose OpenCV or
    encoder has started its threads can wait forever on their locks, and a process that drew pages before
    holds the memory they took. One task, or one core, works here."""
    cores = cores or (len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count())
    if len(tasks) > 1 and cores > 1:
        fresh = {"max_tasks_per_child": 1} if sys.version_info >= (3, 11) else {}
        with ProcessPoolExecutor(min(len(tasks), cores), mp_context=multiprocessing.get_context("spawn"), **fresh) as pool:
            return list(pool.map(work, tasks))
    return [work(task) for task in tasks]


def live(look, day, prints, photos, design, carousel, cores=None):
    """Each page of a look whose picture in the carousel is a Live Photo made one too, into the look's
    folder as live/NN.mov, the pages side by side on the cores at hand, and what was made for each page by
    its file, as video.lives says it, or why it stays still."""
    pages = {f"looks/{look['id']}/{Path(e['file']).name}": (k, e) for k, e in enumerate(carousel, 1) if "number" in e}
    try:
        import av  # noqa: F401
    except ImportError:
        return {name: dict(skipped="needs the optional PyAV package (extra: video)") for name in pages}
    by_number = {p["number"]: p for p in day["picks"]}
    picks = [None, *(by_number.get(entry.get("number")) for entry in carousel), None]
    folder = prints / "looks" / look["id"]
    temp = folder / f".live-{uuid4().hex[:10]}"
    temp.mkdir(parents=True)
    made, tasks = {}, {}
    try:
        for name, (k, entry) in pages.items():
            shown = entry.get("live") or dict(skipped="its picture in the carousel is no Live Photo")
            if "file" not in shown:
                made[name] = dict(skipped=shown["skipped"])
            elif not {"movie", "motion"} & set(shown) or not picks[k]:
                made[name] = dict(skipped="its Live Photo was made before a look could play it: make the day again")
            else:
                tasks[name] = (look, day, prints, photos, design, entry, picks[k], k, len(carousel), (picks[k - 1], picks[k + 1]),
                               temp / Path(shown["file"]).name)
        results = dict(zip(tasks, side_by_side(moved, list(tasks.values()), cores)))
        for name, task in tasks.items():
            made[name] = dict(file=f"looks/{look['id']}/live/{task[-1].name}", **results[name])
        old = folder / f".live-old-{uuid4().hex[:10]}"
        if (folder / "live").exists():
            (folder / "live").rename(old)
        temp.rename(folder / "live")
        shutil.rmtree(old, ignore_errors=True)
    finally:
        if temp.exists():
            shutil.rmtree(temp)
    return {name: made[name] for name in pages}


def animate(root, when, name, folder=None, cores=None):
    """The share of a made day in the look name made a set of Live Photos, and what was made kept in the
    day's record under the look. The pages it moves are those the day drew, so a look the day was made
    without, or with in another version, needs the day made again."""
    from .lodging import public
    from .poster import BASE
    from .project import locked, settings
    root = root.resolve()
    folder = folder.resolve() if folder else root / "days" / when.isoformat()
    record = folder / "day.private.json"
    if not record.is_file():
        raise ValueError(f"Make the day {when.isoformat()} first")
    look = looks([name])[0]
    with locked(root):
        day = json.loads(record.read_text(encoding="utf8"))
        entry = next((t for t in day["looks"] if t["id"] == name), None)
        if not entry or entry.get("version") != look["version"]:
            raise ValueError(f"The day was made {'before this version of' if entry else 'without'} the look {name}: make the day again")
        shown = public(day, {h["stop"]: h["reason"] for h in day["hidden"]})
        entry["live"] = live(look, shown, folder, settings(root)["photos"], {**BASE, **day["design"]}, day["carousel"], cores)
        temp = record.with_name(f".{record.name}-{uuid4().hex[:10]}")
        temp.write_text(json.dumps(day, ensure_ascii=False, indent=2, default=str), encoding="utf8")
        temp.replace(record)
    return folder / "looks" / name / "live"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sycamo live", description=(
        "Make the share of a made day in one look a set of Live Photos, as the carousel's own pictures are, into the day's "
        "looks/LOOK/live (extra: video)."))
    parser.add_argument("project", type=Path, help="project folder, after sycamo day")
    parser.add_argument("date", type=date.fromisoformat, help="the day, such as 2025-12-03")
    parser.add_argument("look", help="the look, such as film")
    parser.add_argument("--day", type=Path, help="the day's folder, where sycamo day --out put it (default: PROJECT/days/DATE)")
    args = parser.parse_args(argv)
    print("Ready", animate(args.project, args.date, args.look, args.day), flush=True)
