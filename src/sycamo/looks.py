"""Looks of the carousel: the day's pictures to share drawn again in one frame each, with the same ground,
type and page number on every page, as a series posted to 小红书 keeps them.

A look is a JSON file in `looks/` in the vocabulary of the poster templates: its `id`, `version`, `name`,
`rank`, `ground`, `grain` and `elements`. Its one `photo` element takes the page's photograph, cut to its
box when that loses little and nobody, else set whole on its `mat`, which may be `blur`, the photograph
itself enlarged, blurred and darkened, and its tone and the date a film camera prints stay within the
photograph. A landscape photograph takes the element's `wide` box instead when one is given, and a key of
the other elements that puts `wide_` before another key's name, such as `wide_box` or `wide_from`, then
stands in for that key. An element shown only on the first page, the pages after it or the last says so
with `on`, and one marked `own` is left out of a page without a photograph of its own. `angles` turns the
photograph of page k by the k-th angle, round again. `neighbours` fills the strip above and below a
landscape with the frames before and after it, as on a roll of film. A page without a photograph of its
own, the route card or the food page, is set in the photo element as it stands."""
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .poster import LOSS, SIZE, badge, colour, cut, dots, fields, grained, guarded, impression, place, rule, shade, tape, window, write

LOOKS = Path(__file__).with_name("looks")
# The pictures that screens show while a person chooses: a third of the side of the pictures to share.
PREVIEW = 3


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


def framed(path, width, height, size, mat, design):
    """The whole of a picture of width by height inside size, on its mat, and the box of the mat it fills."""
    scale = min(size[0] / width, size[1] / height)
    whole = cut(path, [0, 0, 1, 1], (max(1, round(width * scale)), max(1, round(height * scale))))
    tile = blurred(path, size) if mat == "blur" else Image.new("RGB", size, colour(mat, design))
    left, top = (size[0] - whole.width) // 2, (size[1] - whole.height) // 2
    tile.paste(whole, (left, top))
    return tile, (left, top, left + whole.width, top + whole.height)


def fits(pick, size):
    """The cut of a photograph to size when it loses little and nobody and a person did not crop it, or None."""
    found = window(pick["width"], pick["height"], guarded(pick), size[0] / size[1])
    return found if found and found["lost"] <= LOSS and not pick.get("development", {}).get("crop") else None


def middle(pick, aspect):
    """The box of a photograph's middle in the shape of aspect, as fractions of its sides."""
    share = aspect * pick["height"] / pick["width"]
    return [(1 - share) / 2, 0, (1 + share) / 2, 1] if share < 1 else [0, (1 - 1 / share) / 2, 1, (1 + 1 / share) / 2]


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
        found = fits(pick, (w, h))
        image = cut(prints / pick["print"], found["box"] if found else middle(pick, w / h), (w, h))
        above = top < y
        part = image.crop((0, h - (bottom - top), w, h) if above else (0, 0, w, bottom - top))
        slot = {key: value for key, value in e.items() if key not in ("within", "neighbours", "shadow") and (above or key != "stamp")}
        place(canvas, part, dict(slot, box=[x, top, w, bottom - top]), design, seed, values)
        area = (x, top, x + w, bottom)
        canvas.paste(Image.fromarray((np.asarray(canvas.crop(area), dtype=np.float32) * spec.get("dim", 1)).astype(np.uint8)), area[:2])


def page(look, day, prints, design, entry, pick, k, total, ground, beside=(None, None)):
    """One page of the carousel, picture k of total, in a look, beside the picks of the pages before and after it."""
    photo = next(e for e in look["elements"] if e["kind"] == "photo" and shown_on(e, k, total))
    own = bool(pick) and (prints / pick["print"]).is_file()
    path = prints / pick["print"] if own else prints / entry["file"]
    wide = own and bool(photo.get("wide")) and pick["width"] > pick["height"] and not fits(pick, tuple(photo["box"][2:]))
    canvas = ground.copy()
    values = dict(fields(day, dict(pick=pick, index=k - 1)) if pick else fields(day), n=k, total=total, page=f"{k:02} / {total:02}")
    seed = int(hashlib.sha256(f"{day['date']}{look['id']}{k}".encode()).hexdigest()[:8], 16)
    used = []
    for e in look["elements"]:
        if not shown_on(e, k, total) or (e.get("own") and not own):
            continue
        e = dict(e, box=e["wide"] if e["kind"] == "photo" and wide else e.get("box"))
        if wide:
            e.update({key[5:]: value for key, value in e.items() if key.startswith("wide_")})
        kind = e["kind"]
        if kind == "photo":
            if wide and e.get("neighbours"):
                strip(canvas, e, beside, prints, design, seed, values)
            target = tuple(e["box"][2:])
            if own:
                found = fits(pick, target)
                if found:
                    image = cut(path, found["box"], target)
                else:
                    image, e["within"] = framed(path, pick["width"], pick["height"], target, e.get("mat", "paper"), design)
            else:
                with Image.open(path) as shown:
                    width, height = shown.size
                image, _ = framed(path, width, height, target, e.get("mat", "paper"), design)
                e = {key: value for key, value in e.items() if key not in ("film", "stamp", "mono", "grade")}
            if "angles" in e:
                e["angle"] = e["angles"][(k - 1) % len(e["angles"])]
            place(canvas, image, e, design, seed, values)
        elif kind == "text":
            written = write(canvas, e, values, design, used)
            used += [written] if written else []
        elif kind == "rule":
            rule(canvas, e, design)
        elif kind == "tape":
            tape(canvas, e, design)
        elif kind == "shade":
            shade(canvas, e)
        elif kind == "stamp":
            impression(canvas, e, values, design, seed)
        elif kind == "holes":
            holes(canvas, e, design)
        elif kind == "badge":
            badge(canvas, e, values, design)
        elif kind == "dots":
            dots(canvas, e, design)
        else:
            raise ValueError(f"Unknown element {kind} in the look {look['id']}")
    return canvas


def dress(look, day, prints, design, carousel):
    """Every picture of the carousel in one look, written as looks/<id>/NN.jpg beside the carousel, in its order."""
    by_number = {p["number"]: p for p in day["picks"]}
    folder = prints / "looks" / look["id"]
    folder.mkdir(parents=True, exist_ok=True)
    seed = int(hashlib.sha256(f"{day['date']}{look['id']}".encode()).hexdigest()[:8], 16)
    ground = Image.new("RGB", SIZE, colour(look.get("ground", "paper"), design))
    if look.get("grain"):
        ground = grained(ground, look["grain"], seed)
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
