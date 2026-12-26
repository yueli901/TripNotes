"""The share of a made day as one movie, as it is posted: its cover, then each page in the order chosen
and in its look, each moving or playing as its Live Photo does and dissolving into the next, with the
sound of the movies. A movie is 3:4, as a post is, or 9:16, as a story is, with the ground of the
share's look above and below its pictures.

`sycamo reel PROJECT DATE [PICTURE ...]` makes it from the share's pictures in their order, a cover and
pages of looks as the day's record names them, or from the share as the day makes it, into the day's
`video/reel-3x4-HASH.mp4` or `video/reel-9x16-HASH.mp4`, where HASH stands for the pictures, and keeps
under `reels` in the record what the movie of each shape shows, the last one made. The movie is drawn
in stretches side by side on the cores at hand, which are then joined as they were encoded."""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import shutil
from uuid import uuid4

import cv2
import numpy as np
from PIL import Image

from . import video
from .looks import Page, acted, drifted, looks, paper, side_by_side
from .poster import SIZE, colour

SHAPES = {"3:4": SIZE, "9:16": (1080, 1920)}


def shared(day, pictures=None):
    """The beats of the share the pictures make, in their order: a cover stays still, and a page of a look
    moves or plays as its picture's Live Photo in the carousel does, or stays still with the reason. With
    no pictures, the share as the day makes it: its first cover, then the carousel."""
    covers = [p["file"] for p in day["posters"] if "file" in p]
    carousel = day["carousel"]
    pages = {f: (t["id"], k) for t in day["looks"] for k, f in enumerate(t["files"])}
    beats = []
    for picture in pictures or covers[:1] + [e["file"] for e in carousel]:
        b = dict(picture=picture, frames=round(video.BEAT * video.RATE))
        if picture in covers:
            b["still"] = "it is the cover"
        elif picture in pages:
            look, k = pages[picture]
            entry, made = carousel[k], carousel[k].get("live") or {}
            b.update(look=look, page=k + 1)
            if "number" not in entry:
                b["still"] = "it shows no photograph of its own"
            elif "file" not in made:
                b["still"] = made.get("skipped", "its picture in the carousel is no Live Photo")
            elif not {"movie", "motion"} & set(made):
                b["still"] = "its Live Photo was made before a share could play it: make the day again"
            else:
                b.update(number=entry["number"], frames=round(made["seconds"] * video.RATE),
                         **({"movie": dict(made["movie"])} if "movie" in made else {"motion": dict(made["motion"])}))
        else:
            raise ValueError(f"The day has no picture {picture}")
        beats.append(b)
    if not beats:
        raise ValueError("The day has no picture to show")
    return beats


def framer(shape, ground):
    """What sets a picture of the share in a movie of shape: as it is in 3:4, and in 9:16 at the movie's
    width in its middle, between bands of ground as large as the picture would show it."""
    width, height = SHAPES[shape]
    if (width, height) == SIZE:
        return lambda picture: picture
    inner = round(SIZE[1] * width / SIZE[0])
    top = (height - inner) // 2
    small = np.asarray(ground.resize((width, inner), Image.Resampling.LANCZOS))
    above, below = small[:top], small[inner - (height - inner - top):]
    return lambda picture: np.vstack([above, cv2.resize(picture, (width, inner), interpolation=cv2.INTER_AREA), below])


def pictured(b, day, prints, photos, design, current, ground, skip):
    """The pictures of a beat of the share from its frame skip on: a still one as it is, a page of the
    carousel as the day's video shows it, and a page of a look drawn again for each frame of its picture's
    movie or move."""
    if "number" not in b:
        with Image.open(prints / b["picture"]) as image:
            still = np.asarray(image.convert("RGB"))
        return (still for _ in range(skip, b["frames"]))
    if b["look"] == "original":
        return later(video.pictures(b, day, prints, photos), skip)
    carousel, k = day["carousel"], b["page"]
    entry, look = carousel[k - 1], current[b["look"]]
    by_number = {p["number"]: p for p in day["picks"]}
    picks = [None, *(by_number.get(e.get("number")) for e in carousel), None]
    drawn = Page(look, day, prints, design, entry, picks[k], k, len(carousel), ground(b["look"]), (picks[k - 1], picks[k + 1]))
    if "movie" in b:
        views = (lambda share, size, p=p: video.cropped(p, share, size) for p in video.played(b, photos, picks[k].get("development", {})))
    else:
        views = drifted(prints / picks[k]["print"], b["motion"], entry.get("box", (0, 0, 1, 1)), b["frames"])
    return acted(drawn, views, b["frames"], skip=skip)


def later(pictures, skip):
    """The pictures from the one at skip on."""
    try:
        for k, picture in enumerate(pictures):
            if k >= skip:
                yield picture
    finally:
        pictures.close()


def stretch(task):
    """Frames a to b of the share's movie, written to target as pictures alone in the movie's shape, and
    why the movie of a beat stopped early there, by the beat's place."""
    day, prints, photos, design, beats, starts, overlaps, a, b, shape, banded, target = task
    current, grounds = {t["id"]: t for t in looks()}, {}

    def ground(look):
        if look not in grounds:
            grounds[look] = paper(current[look], day, design) if look in current else Image.new("RGB", SIZE, colour("paper", design))
        return grounds[look]

    framing = framer(shape, ground(banded))
    with video.Writer(target, size=SHAPES[shape]) as out:
        for picture in video.cut(beats, starts, overlaps, lambda beat, skip: pictured(beat, day, prints, photos, design, current, ground, skip), a, b):
            out.put(framing(picture))
    return {k: beat["broken"] for k, beat in enumerate(beats) if "broken" in beat}


def reel(day, prints, photos, design, beats, shape, cores=None):
    """The share's movie of beats in shape written into prints, and what it shows, as video.told says, with
    its file and its pictures, drawn in stretches side by side. Each stretch runs from the end of one
    dissolve to the end of the next, so that it starts on one beat alone."""
    try:
        import av  # noqa: F401
    except ImportError:
        raise ValueError("A movie of the share needs the optional PyAV package (extra: video)") from None
    for b in beats:
        heard = "movie" in b and video.voiced(photos / b["movie"]["file"])
        if heard:
            b["voice"] = (heard[0], 2 if heard[1] == "stereo" else 1)
    moving = "motion" not in day.get("off", [])
    starts, overlaps, total = video.timeline(beats, moving)
    edges = [0, *(starts[k] + overlaps[k - 1] for k in range(1, len(beats))), total]
    pictures = [b["picture"] for b in beats]
    name = f"video/reel-{shape.replace(':', 'x')}-{hashlib.sha256(json.dumps(pictures).encode()).hexdigest()[:8]}.mp4"
    banded = next((b["look"] for b in beats if "look" in b), "original")
    (prints / "video").mkdir(exist_ok=True)
    temp = prints / "video" / f".reel-{uuid4().hex[:10]}"
    temp.mkdir()
    try:
        tasks = [(day, prints, photos, design, beats, starts, overlaps, a, b, shape, banded, temp / f"{k:02}.mp4")
                 for k, (a, b) in enumerate(zip(edges, edges[1:]))]
        for broken in side_by_side(stretch, tasks, cores):
            for k, why in broken.items():
                beats[k]["broken"] = why
        track, rate, layout = video.soundtrack(beats, starts, overlaps, total, photos)
        video.joined([(t[-1], t[8] - t[7]) for t in tasks], temp / "reel.mp4", track, rate, layout)
        (temp / "reel.mp4").replace(prints / name)
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return dict(file=name, pictures=pictures, **video.told(beats, starts, total, track is not None, moving))


def made(root, when, pictures=None, shape="3:4", folder=None, cores=None):
    """The share of a made day as one movie in shape, and what it shows kept in the day's record under
    `reels`, in place of the movie of that shape made before. A page of a look the day was made with in
    another version needs the day made again."""
    from .lodging import public
    from .poster import BASE
    from .project import locked, settings
    if shape not in SHAPES:
        raise ValueError(f"A movie of the share is {' or '.join(SHAPES)}")
    root = root.resolve()
    folder = folder.resolve() if folder else root / "days" / when.isoformat()
    record = folder / "day.private.json"
    if not record.is_file():
        raise ValueError(f"Make the day {when.isoformat()} first")
    current = {t["id"]: t for t in looks()}
    with locked(root):
        day = json.loads(record.read_text(encoding="utf8"))
        beats = shared(day, pictures)
        for name in sorted({b["look"] for b in beats if b.get("look", "original") != "original"}):
            entry = next(t for t in day["looks"] if t["id"] == name)
            if name not in current or entry.get("version") != current[name]["version"]:
                raise ValueError(f"The day was made before this version of the look {name}: make the day again")
        shown = public(day, {h["stop"]: h["reason"] for h in day["hidden"]})
        movie = reel(shown, folder, settings(root)["photos"], {**BASE, **day["design"]}, beats, shape, cores)
        before = day.setdefault("reels", {}).get(shape, {}).get("file")
        day["reels"][shape] = movie
        temp = record.with_name(f".{record.name}-{uuid4().hex[:10]}")
        temp.write_text(json.dumps(day, ensure_ascii=False, indent=2, default=str), encoding="utf8")
        temp.replace(record)
        if before and before != movie["file"]:
            (folder / before).unlink(missing_ok=True)
    return folder / movie["file"]


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sycamo reel", description=(
        "Make the share of a made day one movie, its cover and pages in their order and look, each moving as its Live Photo "
        "does, into the day's video/reel-SHAPE-HASH.mp4 (extra: video)."))
    parser.add_argument("project", type=Path, help="project folder, after sycamo day")
    parser.add_argument("date", type=date.fromisoformat, help="the day, such as 2025-12-03")
    parser.add_argument("pictures", nargs="*", help="the share's pictures in their order, as the day's record names them, such as "
                                                    "posters/film.jpg looks/film/01.jpg (default: the share as the day makes it)")
    parser.add_argument("--shape", choices=list(SHAPES), default="3:4", help="3:4 for a post or 9:16 for a story (default: 3:4)")
    parser.add_argument("--day", type=Path, help="the day's folder, where sycamo day --out put it (default: PROJECT/days/DATE)")
    args = parser.parse_intermixed_args(argv)
    print("Ready", made(args.project, args.date, args.pictures, args.shape, args.day), flush=True)
