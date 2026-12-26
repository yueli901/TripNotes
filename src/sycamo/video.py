"""Still frames from video clips, saved as photographs in a roll of their own, and the day's video.

A clip is cut into views: a new view begins when the picture has changed enough from the frame that
opened the view. Each view that lasts gives its sharpest frame. A hand-held close-up changes with
every move, so one subject can fill many views. With the likeness model at hand, views of a clip that
look alike count as one scene, and the scene gives its sharpest frame. The frames are written as JPEG
files that carry the moment and the position of the clip, so they enter the photo pool like any
photograph and the usual selection decides which of them are printed.

Phone clips are often HDR (HLG signal, BT.2020 colours). A decoder's ready-made RGB of such a clip
differs from build to build, so the frames are converted to sRGB here, from the decoder's own planes.
An HLG signal is read the way a standard screen shows it, which is the picture HLG promises such a
screen. Decoding needs the optional PyAV package.

The day's video is the share in motion: the cover, then the carousel in its order, each picture one beat.
A chosen photograph that is a Live Photo plays its moving half in its place, developed and cut as the
photograph was, and a frame of a clip plays the part of its view around its moment, each with its sound.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

import cv2
import numpy as np
from PIL import Image

MOVIES = {".mov", ".mp4", ".m4v"}
STEP, CHANGE, LEAST, EDGE, MOST = .1, .1, .7, .4, 12
ALIKE = .6
MATRIX = {1: (.2126, .0722), 5: (.299, .114), 6: (.299, .114), 9: (.2627, .0593)}
WIDE = np.array([[1.6605, -.5876, -.0728], [-.1246, 1.1329, -.0083], [-.0182, -.1006, 1.1187]])
LUMA = np.array([.2126, .7152, .0722])
SCREEN = 2.4
# A picture of the day's video holds the screen as long as a Live Photo lasts: the camera records 1.5 s
# before and 1.5 s after the moment taken (Apple Support, "Take and edit Live Photos").
BEAT = 3.
# Frames a second, the rate at which an iPhone records video by default (Apple, iPhone User Guide).
RATE = 30
# A still photograph moves through its beat as far as the widest photograph on a mat of the carousel stands
# from the posters' edge (poster.MARGIN, 72 of their 1440), from that width to their whole, a zoom of
# 1440 / 1296. It is a small zoom, like the default Ken Burns effect of Final Cut Pro, whose default start and
# end settings "result in a small zoom to the center of the image" (Final Cut Pro User Guide, "Pan and zoom
# clips in Final Cut Pro for Mac").
ZOOM = 1440 / 1296
# Each picture dissolves into the next over a sixth of a beat, so that a picture of a whole beat is seen alone
# for two thirds of it, and a shorter one for a third at least.
DISSOLVE = BEAT / 6


def encode(light):
    light = np.clip(light, 0, 1)
    return np.where(light <= .0031308, light * 12.92, 1.055 * light ** (1 / 2.4) - .055)


def still(y, u, v, depth=8, limited=True, matrix=1, transfer=1, primaries=1):
    """An sRGB picture, 8 bits a channel, from the planes of one frame and the numbers that describe them."""
    y, u, v = (np.asarray(p, dtype=np.float32) for p in (y, u, v))
    if u.shape != y.shape:
        u, v = (cv2.resize(c, (y.shape[1], y.shape[0]), interpolation=cv2.INTER_LINEAR) for c in (u, v))
    unit = 2 ** (depth - 8)
    if limited:
        y, u, v = (y - 16 * unit) / (219 * unit), (u - 128 * unit) / (224 * unit), (v - 128 * unit) / (224 * unit)
    else:
        y, u, v = y / (256 * unit - 1), (u - 128 * unit) / (256 * unit - 1), (v - 128 * unit) / (256 * unit - 1)
    kr, kb = MATRIX.get(matrix, MATRIX[1])
    r = y + 2 * (1 - kr) * v
    b = y + 2 * (1 - kb) * u
    rgb = np.clip(np.stack([r, (y - kr * r - kb * b) / (1 - kr - kb), b], axis=-1), 0, 1)
    if transfer != 18:
        return (rgb * 255 + .5).astype(np.uint8)
    light = rgb ** SCREEN
    if primaries == 9:
        light = light @ WIDE.T.astype(np.float32)
    # A colour that sRGB cannot hold moves towards the grey of its own lightness until it fits.
    grey = np.clip(light @ LUMA.astype(np.float32), 0, 1)[..., None]
    low, high = light.min(axis=-1, keepdims=True), light.max(axis=-1, keepdims=True)
    keep = np.minimum(grey / np.maximum(grey - low, 1e-6), (1 - grey) / np.maximum(high - grey, 1e-6))
    return (encode(grey + (light - grey) * np.clip(keep, 0, 1)) * 255 + .5).astype(np.uint8)


def glance(y, depth):
    """A small picture of a luma plane for telling frames apart, and how sharp the frame is."""
    y = np.asarray(y, dtype=np.float32) / (2 ** depth - 1)
    # Sharpness is read at half size: a quarter-size picture hides the blur of a moving or zooming camera.
    edges = cv2.Laplacian(cv2.resize(y, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), cv2.CV_32F)
    return cv2.resize(y, (32, 18), interpolation=cv2.INTER_AREA), float(edges.var())


def views(glances, change=CHANGE, least=LEAST):
    """Cut a clip into views and name the sharpest frame of each view that lasts.

    `glances` holds (seconds, small picture, sharpness) in order. Returns (start, end, chosen index).
    A clip in which no view lasts gives its longest view.
    """
    groups, anchor = [], None
    for k, (_, small, _) in enumerate(glances):
        if anchor is None or float(np.abs(small - anchor).mean()) > change:
            groups.append([])
            anchor = small
        groups[-1].append(k)
    found = [(glances[g[0]][0], glances[g[-1]][0], max(g, key=lambda k: glances[k][2])) for g in groups]
    return [v for v in found if v[1] - v[0] >= least] or sorted(found, key=lambda v: v[0] - v[1])[:1]


def planes(frame, depth):
    kind = np.uint16 if depth > 8 else np.uint8
    return [np.frombuffer(p, dtype=kind).reshape(p.height, p.line_size // kind().itemsize)[:, :p.width] for p in frame.planes]


def position(text):
    """Latitude and longitude from an ISO 6709 string such as +10.5000+020.2500+012.000/."""
    found = re.match(r"([+-]\d{2}(?:\.\d+)?)([+-]\d{3}(?:\.\d+)?)", text or "")
    return [float(found.group(1)), float(found.group(2))] if found else None


def started(meta):
    """When a clip began, with its own offset from UTC when the file gives one."""
    for key in ("com.apple.quicktime.creationdate", "creation_time"):
        try:
            when = datetime.fromisoformat(re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", meta.get(key, "").replace("Z", "+00:00")))
        except ValueError:
            continue
        return when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    return None


def scenes(vectors, alike=ALIKE):
    """Views in scenes, as lists of positions. A view joins the first scene whose views it resembles on
    average, else it opens a scene."""
    found = []
    for k, v in enumerate(vectors):
        home = next((g for g in found if sum(float(v @ vectors[j]) for j in g) >= alike * len(g)), None)
        if home is None:
            found.append([k])
        else:
            home.append(k)
    return found


def reading(box):
    """The video stream of an open clip, the bit depth of its pictures, the numbers that describe them, and
    the clip's length and first moment in seconds."""
    import av
    stream = box.streams.video[0]
    ctx = stream.codec_context
    ctx.thread_type = "AUTO"
    if not re.fullmatch(r"yuvj?4[124][0124]p(1[0246]le)?", ctx.pix_fmt or ""):
        raise ValueError("Unsupported pixel format " + str(ctx.pix_fmt))
    if int(ctx.color_trc) == 16:
        raise ValueError("Unsupported HDR signal (PQ)")
    depth = av.VideoFormat(ctx.pix_fmt).components[0].bits
    tags = dict(depth=depth, limited=int(ctx.color_range) != 2 and not ctx.pix_fmt.startswith("yuvj"),
                matrix=int(ctx.colorspace), transfer=int(ctx.color_trc), primaries=int(ctx.color_primaries))
    length = float(stream.duration * stream.time_base) if stream.duration else float(box.duration or 0) / 1e6
    return stream, depth, tags, length, float((stream.start_time or 0) * stream.time_base)


def upright(frame, depth, tags, turn=0):
    """A decoded frame as an upright sRGB picture, turned turn degrees more counterclockwise, as a photograph
    is turned by its row."""
    return np.rot90(still(*planes(frame, depth), **tags), (int(frame.rotation or 0) + turn) // 90 % 4)


def sample(path, step=STEP, change=CHANGE, least=LEAST, most=MOST, net=None):
    """The chosen frames of one clip as (seconds, sRGB picture), the file's own notes, and what was decided."""
    import av
    with av.open(str(path)) as box:
        stream, depth, tags, length, first = reading(box)

        def moments():
            for frame in box.decode(stream):
                yield round(float(frame.time or 0) - first, 4), frame

        glances, last = [], None
        for t, frame in moments():
            if (last is None or t - last >= step) and (length <= 3 * EDGE or EDGE <= t <= length - EDGE):
                last = t
                glances.append((t, *glance(planes(frame, depth)[0], depth)))
        cut = sorted(sorted(views(glances, change, least), key=lambda v: v[0] - v[1])[:most])
        wanted = {glances[k][0] for _, _, k in cut}
        box.seek(0)
        frames = []
        for t, frame in moments():
            if t in wanted:
                frames.append((t, upright(frame, depth, tags)))
                if len(frames) == len(wanted):
                    break
        meta = dict(box.metadata)
    groups = [[k] for k in range(len(frames))]
    if net is not None:
        from .vision import scene_vector
        groups = scenes([scene_vector(net, Image.fromarray(np.ascontiguousarray(p))) for _, p in frames])
    sharp = {glances[k][0]: glances[k][2] for _, _, k in cut}
    scene = {frames[k][0]: n for n, g in enumerate(groups) for k in g}
    kept = {max((frames[k][0] for k in g), key=sharp.get) for g in groups}
    evidence = dict(seconds=round(length, 2), glances=len(glances), tags=tags,
                    views=[dict(start=round(a, 2), end=round(b, 2), chosen=round(glances[k][0], 2),
                                sharpness=round(glances[k][2] * 1e6, 1), scene=scene.get(glances[k][0]),
                                kept=glances[k][0] in kept) for a, b, k in cut])
    return [f for f in frames if f[0] in kept], meta, evidence


def degrees(value):
    whole = int(abs(value))
    minutes = int((abs(value) - whole) * 60)
    return whole, minutes, round(((abs(value) - whole) * 60 - minutes) * 60, 4)


def save(picture, target, when, where, source, maker=("", "")):
    tags = Image.Exif()
    tags[271], tags[272], tags[305], tags[270] = maker[0], (maker[1] + " video").strip(), "Sycamo", source
    detail = tags.get_ifd(34665)
    detail[36867] = when.strftime("%Y:%m:%d %H:%M:%S")
    offset = when.strftime("%z")
    detail[36881] = offset[:3] + ":" + offset[3:]
    if where:
        tags[34853] = {1: "N" if where[0] >= 0 else "S", 2: degrees(where[0]), 3: "E" if where[1] >= 0 else "W", 4: degrees(where[1])}
    Image.fromarray(np.ascontiguousarray(picture)).save(target, quality=95, subsampling=0, exif=tags)


def extract(root, rolls, out, models=None):
    """Write the frames of every clip in the rolls to `out`, and say what was done with each clip. An edit
    made in Photos is read in place of the clip it edits. A clip that has not changed since an earlier run
    into out keeps its frames, and the frames of a clip gone from the rolls, or read no more, are removed.
    The clips of other rolls keep theirs."""
    from av.error import FFmpegError

    from .edits import replaced
    from .stills import FORMATS
    net = None
    out.mkdir(parents=True, exist_ok=True)
    known = out / "frames.private.json"
    before = json.loads(known.read_text(encoding="utf8")) if known.is_file() else []
    report = [e for e in before if e["roll"] not in rolls]
    earlier = {(e["roll"], e["name"]): e for e in before if e["roll"] in rolls and "skipped" not in e}
    for roll in rolls:
        folder = root / roll
        stills = {p.stem.lower() for p in folder.iterdir() if p.suffix.lower() in FORMATS}
        movies = sorted(p for p in folder.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.lower() in MOVIES)
        edited = replaced([p.name for p in movies])
        for path in movies:
            found = path.stat()
            entry = dict(roll=roll, name=path.name, size=found.st_size, changed=found.st_mtime_ns, grouped=bool(models), frames=[])
            report.append(entry)
            if path.stem.lower() in stills:
                entry["skipped"] = "the moving half of a live photograph"
                continue
            if path.name in edited:
                entry["skipped"] = f"its edit {edited[path.name]} is read in its place"
                continue
            old = earlier.get((roll, path.name), {})
            if all(old.get(k) == entry[k] for k in ("size", "changed", "grouped")) and all((out / f).is_file() for f in old["frames"]):
                entry.update(old)
                continue
            if models and net is None:
                from .vision import session, weights
                net = session(str(weights(models, "scene")))
            try:
                frames, meta, evidence = sample(path, net=net)
            except (ValueError, OSError, IndexError, FFmpegError) as error:
                entry["skipped"] = str(error) or type(error).__name__
                continue
            entry.update(evidence)
            when = started(meta)
            if not when:
                entry["skipped"] = "no recording time"
                continue
            where = position(meta.get("com.apple.quicktime.location.ISO6709"))
            maker = meta.get("com.apple.quicktime.make", ""), meta.get("com.apple.quicktime.model", "")
            for seconds, picture in frames:
                target = out / f"{roll}-{path.stem}-{round(seconds * 10):05d}.jpg"
                save(picture, target, when + timedelta(seconds=seconds), where, f"{path.name} at {seconds:.1f} s", maker)
                entry["frames"].append(target.name)
    kept = {f for e in report for f in e["frames"]}
    for e in before:
        for f in e["frames"]:
            if f not in kept and Path(f).name == f and f.endswith(".jpg") and (out / f).is_file():
                (out / f).unlink()
    known.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf8")
    return [e for e in report if e["roll"] in rolls]


def said(error):
    """What went wrong, in the error's own words, without the path an FFmpeg error adds."""
    return getattr(error, "strerror", None) or str(error) or type(error).__name__


def moving(photos, row):
    """The movie a chosen photograph plays in the day's video, as its kind, its path, the seconds it plays
    from and to, None for its end, and the second the photograph was taken at, None when the movie does not
    say, or None when it has none. The moving half of a Live Photo lies beside its still under the same name
    and plays whole. A frame of a clip is named in the report of its folder and plays a beat around its
    moment, inside its view."""
    still = photos / row["name"]
    report = still.parent / "frames.private.json"
    if report.is_file():
        for entry in json.loads(report.read_text(encoding="utf8")):
            if still.name in entry.get("frames", []):
                view = [v for v in entry["views"] if v.get("kept", True)][entry["frames"].index(still.name)]
                return ("clip", photos / entry["roll"] / entry["name"],
                        max(view["start"], view["chosen"] - BEAT / 2), min(view["end"], view["chosen"] + BEAT / 2), view["chosen"])
    for path in sorted(still.parent.iterdir()):
        if path.suffix.lower() in MOVIES and path.stem.lower() == still.stem.lower() and path.is_file() and not path.is_symlink():
            return "live", path, 0., None, None
    return None


def developed(picture, development):
    """A movie's picture developed as its photograph was: the part a person kept, the framing and the light
    of the photograph's own development."""
    from . import framing, tone
    if development.get("crop"):
        x0, y0, x1, y1 = development["crop"]
        h, w = picture.shape[:2]
        picture = picture[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)]
    picture = np.ascontiguousarray(picture)
    if development.get("framing"):
        picture = framing.apply(picture, development["framing"])
    if development.get("curve"):
        # The development keeps every fifteenth step of its tone curve, the steps between lie on the line.
        curve = np.interp(np.arange(256), np.arange(0, 256, 15), development["curve"])
        picture = tone.render(picture, dict(development, curve=curve))
    return picture


def cropped(picture, share, size):
    """The part of a picture given as shares of its left, top, width and height, at size."""
    image = Image.fromarray(np.ascontiguousarray(picture))
    x, y, w, h = share
    part = image.crop((round(x * image.width), round(y * image.height), round((x + w) * image.width), round((y + h) * image.height)))
    return part.resize(size, Image.Resampling.LANCZOS)


def placed(picture, entry, page):
    """A developed picture where the carousel's picture entry shows its photograph: cut to the posters'
    shape by the entry's box, or set on the paper of page in place of the photograph."""
    from .poster import SIZE
    if entry.get("mat"):
        left, top, width, height = entry["rect"]
        made = page.copy()
        made.paste(Image.fromarray(np.ascontiguousarray(picture)).resize((width, height), Image.Resampling.LANCZOS), (left, top))
        return made
    return cropped(picture, entry["box"], SIZE)


def voiced(path):
    """The rate and the layout of a movie's sound, or None when it has none or cannot be read."""
    import av
    from av.error import FFmpegError
    try:
        with av.open(str(path)) as box:
            if not box.streams.audio:
                return None
            ctx = box.streams.audio[0].codec_context
            return ctx.rate, "stereo" if ctx.channels > 1 else "mono"
    except (ValueError, OSError, FFmpegError):
        return None


def heard(path, start, end, rate, layout):
    """The sound of a movie from start seconds to end, or to its end, at rate in layout, as channels by
    samples whose first is the movie's first moment."""
    import av
    with av.open(str(path)) as box:
        sound, pictures = box.streams.audio[0], box.streams.video[0]
        offset = float((sound.start_time or 0) * sound.time_base) - float((pictures.start_time or 0) * pictures.time_base)
        resampler = av.AudioResampler(format="fltp", layout=layout, rate=rate)
        parts = [part.to_ndarray() for frame in box.decode(sound) for part in resampler.resample(frame)]
        parts += [part.to_ndarray() for part in resampler.resample(None)]
    samples = np.concatenate(parts, axis=1) if parts else np.zeros((1 if layout == "mono" else 2, 0), np.float32)
    shift = round(offset * rate)
    samples = np.pad(samples, ((0, 0), (shift, 0))) if shift > 0 else samples[:, -shift:]
    return samples[:, round(start * rate):None if end is None else round(end * rate)]


def plan(day, photos, rows):
    """The beats of the day's video: the cover the share opens with, then the carousel in its order, each
    with the movie it plays or the reason it stays still."""
    import av
    from av.error import FFmpegError
    cover = next((p for p in day["posters"] if "file" in p), None)
    picks = {p["number"]: p for p in day["picks"]}
    beats = []
    for entry in ([dict(file=cover["file"])] if cover else []) + day["carousel"]:
        beat = dict(picture=entry["file"], frames=round(BEAT * RATE))
        beats.append(beat)
        if "number" not in entry:
            continue
        beat["number"] = entry["number"]
        found = moving(photos, rows[entry["number"]])
        if not found:
            beat["still"] = "it has no movie"
            continue
        kind, path, start, end, moment = found
        p = picks[entry["number"]]
        turn = rows[entry["number"]].get("rotation", {}).get("ccw", 0)
        crop = p.get("development", {}).get("crop") or [0, 0, 1, 1]
        shape = p["width"] / p["height"] * (crop[3] - crop[1]) / (crop[2] - crop[0])
        try:
            with av.open(str(path)) as box:
                stream, depth, tags, length, first = reading(box)
                frame = next(box.decode(stream))
                turned = (int(frame.rotation or 0) + turn) // 90 % 2
                sound = box.streams.audio[0] if box.streams.audio else None
                voice = (sound.codec_context.rate, sound.codec_context.channels) if sound else None
        except (ValueError, OSError, StopIteration, FFmpegError) as error:
            beat["still"] = f"its movie cannot be read: {said(error)}"
            continue
        width, height = (frame.height, frame.width) if turned else (frame.width, frame.height)
        # As close as develop asks the decoded original to come to the shape it measured.
        if abs(width / height - shape) >= .005:
            beat["still"] = "its movie has another shape than the photograph"
            continue
        end = length if end is None else end
        beat.update(frames=max(1, round((end - start) * RATE)),
                    movie=dict(kind=kind, file=path.relative_to(photos).as_posix(), start=round(start, 3), end=round(end, 3),
                               **(dict(moment=round(moment, 3)) if moment is not None else {}), **(dict(turn=turn) if turn else {})),
                    voice=voice)
    return beats


def motion(entry, pick):
    """How a still photograph moves in its beat: a push towards the travellers it shows, the faces that come
    back across the trip and the head and chest of the figures they lie in, which stay whole with the margin
    a cut keeps around them, or a pull back from its middle when it shows none. A stranger may leave the
    picture as it closes in. Gives the part of its print shown first and last, as shares of its left, top,
    width and height, and why, or why it stays still."""
    from .poster import guarded
    # A picture on the paper shows its whole print and has no box.
    x, y, w, h = entry.get("box", (0., 0., 1., 1.))
    known = [pick["faces"][i] for i in pick.get("recurring", [])]
    centres = [((f[0] + f[2]) / 2, (f[1] + f[3]) / 2) for f in known]
    held = [p for p in pick.get("people", []) if any(p[0] <= u <= p[2] and p[1] <= v <= p[3] for u, v in centres)]
    boxes = [b for b in guarded(dict(faces=known, people=held)) if b[2] > x and b[0] < x + w and b[3] > y and b[1] < y + h]
    if not boxes:
        inner = [x + w * (1 - 1 / ZOOM) / 2, y + h * (1 - 1 / ZOOM) / 2, w / ZOOM, h / ZOOM]
        return dict(kind="pull", first=[round(v, 4) for v in inner], last=[x, y, w, h], why="it shows no traveller")
    # The margin poster.window keeps around the people of a cut.
    left, right = max(x, min(b[0] for b in boxes) - .02 * w), min(x + w, max(b[2] for b in boxes) + .02 * w)
    top, bottom = max(y, min(b[1] for b in boxes) - .02 * h), min(y + h, max(b[3] for b in boxes) + .02 * h)
    zoom = min(ZOOM, w / (right - left), h / (bottom - top))
    if zoom <= 1:
        return dict(kind="still", why="its travellers fill the picture")
    weight = [(b[2] - b[0]) * (b[3] - b[1]) for b in boxes]
    middle = [sum(a * (b[k] + b[k + 2]) / 2 for a, b in zip(weight, boxes)) / sum(weight) for k in (0, 1)]
    inner = [w / zoom, h / zoom]
    # As near the middle of the travellers as keeps them inside, and inside the part shown first.
    corner = [min(max(m - s / 2, start, far - s), near, start + span - s)
              for m, s, start, span, near, far in zip(middle, inner, (x, y), (w, h), (left, top), (right, bottom))]
    return dict(kind="push", first=[x, y, w, h], last=[round(v, 4) for v in corner + inner], why="towards the travellers it shows")


def framed(first, last, t):
    """The part of a print shown at t, from 0 to 1, of a move from first to last that scales at a steady
    rate about the one point the two share, or slides when they are of one size. Each side scales by its
    own ratio, so that the move ends on last as it was rounded."""
    edges, sizes = [], []
    for start, end, size, final in zip(first[:2], last[:2], first[2:], last[2:]):
        s = final / size
        if abs(s - 1) < 1e-9:
            edges.append(start + (end - start) * t)
            sizes.append(size + (final - size) * t)
        else:
            fixed = (end - s * start) / (1 - s)
            edges.append(fixed + (start - fixed) * s ** t)
            sizes.append(size * s ** t)
    return edges + sizes


def loaded(source, size, least):
    """A print read at the size at which its smallest part to be shown, least, as shares of its width and
    height, fills size, so that no picture is enlarged from it."""
    with Image.open(source) as im:
        im.draft("RGB", (int(size[0] / least[0]) + 1, int(size[1] / least[1]) + 1))
        im = im.convert("RGB")
        scale = max(size[0] / (least[0] * im.width), size[1] / (least[1] * im.height))
        if scale < 1:
            im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.Resampling.LANCZOS)
        return np.asarray(im)


def warped(picture, part, size):
    """The part of a picture given as shares of its left, top, width and height, at size, placed to a
    fraction of a pixel, so that a slow move does not step."""
    tall, wide = picture.shape[:2]
    x, y, w, h = part
    sx, sy = size[0] / (w * wide), size[1] / (h * tall)
    matrix = np.array([[sx, 0, sx * (.5 - x * wide) - .5], [0, sy, sy * (.5 - y * tall) - .5]])
    return cv2.warpAffine(picture, matrix, tuple(size), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def drifting(page, entry, source, first, last, count):
    """count pictures of a still photograph moving from the part first of its print at source to last, each
    cut to where the picture shows the photograph: the whole picture, or its place on the paper. The print
    is read once, at the size its smallest part needs."""
    left, top, width, height = entry["rect"] if entry.get("mat") else (0, 0, page.width, page.height)
    picture = loaded(source, (width, height), (min(first[2], last[2]), min(first[3], last[3])))
    base = np.asarray(page)
    for i in range(count):
        part = warped(picture, framed(first, last, i / max(count - 1, 1)), (width, height))
        if entry.get("mat"):
            made = base.copy()
            made[top:top + height, left:left + width] = part
            yield made
        else:
            yield part


def staged(day, prints, photos, rows, moving):
    """The beats of the day's video as plan gives them, and when moving how each still photograph moves, as
    motion says."""
    beats = plan(day, photos, rows)
    picks = {p["number"]: p for p in day["picks"]}
    shown = {e["file"]: e for e in day["carousel"]}
    for b in beats if moving else []:
        if "number" in b and "movie" not in b:
            pick = picks[b["number"]]
            found = pick.get("print") and (prints / pick["print"]).is_file()
            b["motion"] = motion(shown[b["picture"]], pick) if found else dict(kind="still", why="its print is missing")
    return beats


def pictures(b, day, prints, photos):
    """The pictures of a beat, one for each of its frames: its still photograph as it moves, its movie where
    the picture shows the photograph, or the picture itself. A movie that stops early leaves the picture for
    the rest of the beat, and the beat says why."""
    picks = {p["number"]: p for p in day["picks"]}
    shown = {e["file"]: e for e in day["carousel"]}
    with Image.open(prints / b["picture"]) as im:
        page = im.convert("RGB")
    if b.get("motion", {}).get("kind") in ("push", "pull"):
        yield from drifting(page, shown[b["picture"]], prints / picks[b["number"]]["print"], b["motion"]["first"], b["motion"]["last"], b["frames"])
        return
    done = 0
    if "movie" in b:
        last = cached = None
        for picture in played(b, photos, picks[b["number"]].get("development", {})):
            if picture is not last:
                last, cached = picture, np.asarray(placed(picture, shown[b["picture"]], page))
            yield cached
            done += 1
    still = np.asarray(page)
    for _ in range(done, b["frames"]):
        yield still


def played(b, photos, development):
    """The pictures of a beat's movie, developed as its photograph was, one for each frame of the beat, the
    same picture again until the movie's next is due, for as long as the movie gives them. A movie that
    stops early says why in the beat."""
    import av
    from av.error import FFmpegError
    movie, done = b["movie"], 0
    try:
        with av.open(str(photos / movie["file"])) as clip:
            stream, depth, tags, _, first = reading(clip)
            current, cached = None, None
            for frame in clip.decode(stream):
                t = float(frame.time or 0) - first
                if t < movie["start"] - 1e-6:
                    continue
                while current is not None and done < b["frames"] and movie["start"] + done / RATE < t - 1e-6:
                    if cached is None:
                        cached = developed(upright(current, depth, tags, movie.get("turn", 0)), development)
                    yield cached
                    done += 1
                if done >= b["frames"]:
                    break
                current, cached = frame, None
            while current is not None and done < b["frames"]:
                if cached is None:
                    cached = developed(upright(current, depth, tags, movie.get("turn", 0)), development)
                yield cached
                done += 1
    except (ValueError, OSError, FFmpegError) as error:
        b["broken"] = f"its movie stopped after {done} of {b['frames']} frames: {said(error)}"
    if done < b["frames"] and "broken" not in b:
        b["broken"] = f"its movie gave {done} of {b['frames']} frames"


class Voice:
    """The sound of track in the movie box, AAC at rate in layout, laid down as far as a time asks."""

    def __init__(self, box, track, rate, layout):
        import av
        self.av, self.box, self.track, self.rate, self.layout = av, box, track, rate, layout
        self.stream = box.add_stream("aac", rate=rate)
        self.stream.codec_context.layout = layout
        self.stream.codec_context.open()
        self.written = 0

    def to(self, seconds):
        while self.written < min(self.track.shape[1], round(seconds * self.rate)):
            part = self.av.AudioFrame.from_ndarray(np.ascontiguousarray(self.track[:, self.written:self.written + self.stream.codec_context.frame_size]),
                                                   format="fltp", layout=self.layout)
            part.sample_rate, part.pts = self.rate, self.written
            self.box.mux(self.stream.encode(part))
            self.written += part.samples

    def end(self):
        self.box.mux(self.stream.encode())


class Writer:
    """A movie of size, the posters' unless given, RATE frames a second in H.264, with the sound of track, AAC
    at rate in layout, when it has one, laid down as far as the pictures put so far."""

    def __init__(self, target, track=None, rate=0, layout="mono", size=None):
        import av
        from .poster import SIZE
        self.av = av
        self.box = av.open(str(target), "w", options={"movflags": "+faststart"})
        self.video = self.box.add_stream("libx264", rate=RATE)
        ctx = self.video.codec_context
        (ctx.width, ctx.height), ctx.pix_fmt = size or SIZE, "yuv420p"
        ctx.colorspace = ctx.color_primaries = ctx.color_trc = ctx.color_range = 1
        self.audio = Voice(self.box, track, rate, layout) if track is not None else None
        self.sent = 0

    def __enter__(self):
        return self

    def put(self, picture):
        frame = self.av.VideoFrame.from_ndarray(picture, format="rgb24").reformat(format="yuv420p", dst_colorspace="itu709")
        frame.pts = self.sent
        self.box.mux(self.video.encode(frame))
        self.sent += 1
        if self.audio:
            self.audio.to(self.sent / RATE)

    def __exit__(self, kind, error, trace):
        try:
            if kind is None:
                self.box.mux(self.video.encode())
                if self.audio:
                    self.audio.end()
        finally:
            self.box.close()


def joined(parts, target, track=None, rate=0, layout="mono"):
    """Stretches of one movie written apart, each a file and its count of frames, joined into target by
    copying their pictures as they were encoded, with the sound of track laid along them as Writer lays it."""
    import av
    with av.open(str(parts[0][0])) as first, av.open(str(target), "w", options={"movflags": "+faststart"}) as box:
        pictures = box.add_stream_from_template(first.streams.video[0])
        audio = Voice(box, track, rate, layout) if track is not None else None
        done = 0
        for path, count in parts:
            with av.open(str(path)) as part:
                stream = part.streams.video[0]
                shift = round(done / RATE / stream.time_base)
                for packet in part.demux(stream):
                    if packet.dts is None:
                        continue
                    packet.pts += shift
                    packet.dts += shift
                    # Timed before the muxer takes the packet into the time of its own stream.
                    if audio:
                        audio.to(float(packet.dts * stream.time_base))
                    packet.stream = pictures
                    box.mux(packet)
            done += count
        if audio:
            audio.to(done / RATE)
            audio.end()


def film(day, prints, photos, rows, moving=True):
    """Write the day's video into prints as video/day.mp4 and say what it shows, as told says: the cover and
    the carousel at the posters' size with the sound of their movies, each beat's movie or why it stays
    still. Moving, a still photograph moves through its beat, as motion says, and each picture dissolves
    into the next, its sound with it."""
    try:
        import av  # noqa: F401
    except ImportError:
        return dict(skipped="needs the optional PyAV package (extra: video)")
    beats = staged(day, prints, photos, rows, moving)
    if not beats:
        return dict(skipped="the day has no picture to show")
    starts, overlaps, total = timeline(beats, moving)
    track, rate, layout = soundtrack(beats, starts, overlaps, total, photos)
    target = prints / "video" / "day.mp4"
    target.parent.mkdir(exist_ok=True)
    with Writer(target, track, rate, layout) as out:
        for picture in cut(beats, starts, overlaps, lambda b, skip: pictures(b, day, prints, photos), 0, total):
            out.put(picture)
    return dict(file="video/day.mp4", **told(beats, starts, total, track is not None, moving))


def timeline(beats, moving=True):
    """Where each beat starts in a movie of them one after the other, in frames, how many frames each beat
    and the next overlap for, which moving they dissolve through, and the length of the movie."""
    fade = round(DISSOLVE * RATE) if moving else 0
    overlaps = [min(fade, a["frames"] // 3, c["frames"] // 3) for a, c in zip(beats, beats[1:])]
    starts = [0]
    for b, overlap in zip(beats, overlaps):
        starts.append(starts[-1] + b["frames"] - overlap)
    return starts, overlaps, starts[-1] + beats[-1]["frames"]


def soundtrack(beats, starts, overlaps, total, photos):
    """The sound of the beats' movies laid along the movie, AAC's rate the highest among them, in stereo
    when one of them is, with silence between them, rising and falling with each picture at an even power
    through a dissolve: the samples, their rate and their layout, or None when no beat has sound. Each beat
    with a movie says whether its sound was heard."""
    voiced = [b for b in beats if b.get("voice")]
    rate = max((b["voice"][0] for b in voiced), default=0)
    layout = "stereo" if any(b["voice"][1] > 1 for b in voiced) else "mono"
    track = np.zeros((2 if layout == "stereo" else 1, round(total / RATE * rate)), np.float32)
    for k, b in enumerate(beats):
        if b.get("voice"):
            movie = b["movie"]
            length = round(b["frames"] / RATE * rate)
            samples = heard(photos / movie["file"], movie["start"], movie["end"], rate, layout)[:, :length]
            gain = np.ones(length, np.float32)
            rise = round(overlaps[k - 1] / RATE * rate) if k else 0
            fall = round(overlaps[k] / RATE * rate) if k < len(overlaps) else 0
            gain[:rise] = np.sin(np.pi / 2 * (np.arange(rise) + .5) / max(rise, 1))
            gain[length - fall:] = np.cos(np.pi / 2 * (np.arange(fall) + .5) / max(fall, 1))
            begin = round(starts[k] / RATE * rate)
            part = (samples * gain[:samples.shape[1]])[:, :track.shape[1] - begin]
            track[:, begin:begin + part.shape[1]] += part
            movie["sound"] = bool(samples.size)
        elif "movie" in b:
            b["movie"]["sound"] = False
    return (track if voiced else None), rate, layout


def cut(beats, starts, overlaps, frames, a, b):
    """The pictures of frames a to b of a movie of the beats, each beat's as frames(beat, skip) gives them
    from its frame skip on, the two beats of a dissolve blended."""
    streams = {}
    try:
        for n in range(a, b):
            playing = [k for k, s in enumerate(starts) if s <= n < s + beats[k]["frames"]]
            for k in [k for k in streams if k not in playing]:
                streams.pop(k).close()
            for k in playing:
                if k not in streams:
                    streams[k] = frames(beats[k], n - starts[k])
            now = [next(streams[k]) for k in playing]
            if len(now) == 1:
                yield now[0]
            else:
                share = (n - starts[playing[1]] + .5) / overlaps[playing[1] - 1]
                yield cv2.addWeighted(now[0], 1 - share, now[1], share, 0)
    finally:
        for stream in streams.values():
            stream.close()


def told(beats, starts, total, sound, moving=True):
    """What a movie of the beats shows: its length, its rate, whether it has sound and each beat with when
    it starts and how long it lasts, and how long each dissolve lasts when moving."""
    for k, b in enumerate(beats):
        b["start"], b["seconds"] = round(starts[k] / RATE, 3), round(b.pop("frames") / RATE, 3)
        b.pop("voice", None)
    return dict(seconds=round(total / RATE, 3), rate=RATE, sound=sound, beats=beats, **(dict(dissolve=round(round(DISSOLVE * RATE) / RATE, 3)) if moving else {}))


def lives(day, prints, photos, rows, moving=True):
    """Write the movie of a Live Photo for each picture of the carousel that shows a photograph, into prints
    as live/ under the picture's own number, and say for each such picture what was made: the movie's file,
    its length in seconds, the time of its key photo, which is the frame the picture shows, and whether it
    has sound, or why there is none. The movie plays as the picture's beat of the day's video does, without
    the dissolves: the photograph's own movie with its sound, or its slow move."""
    try:
        import av  # noqa: F401
    except ImportError:
        return {e["file"]: dict(skipped="needs the optional PyAV package (extra: video)") for e in day["carousel"] if "number" in e}
    made = {}
    for b in staged(day, prints, photos, rows, moving):
        if "number" not in b:
            continue
        kind, movie = b.get("motion", {}).get("kind"), b.get("movie", {})
        if not movie and kind not in ("push", "pull"):
            made[b["picture"]] = dict(skipped=b["motion"]["why"] if "motion" in b else "its photograph stands still with motion off")
            continue
        track, rate, layout = None, 0, "mono"
        if b.get("voice"):
            rate, layout = b["voice"][0], "stereo" if b["voice"][1] > 1 else "mono"
            track = heard(photos / movie["file"], movie["start"], movie["end"], rate, layout)[:, :round(b["frames"] / RATE * rate)]
        target = prints / "live" / (Path(b["picture"]).stem + ".mov")
        target.parent.mkdir(exist_ok=True)
        with Writer(target, track if track is not None and track.size else None, rate, layout) as out:
            for picture in pictures(b, day, prints, photos):
                out.put(picture)
        # The picture shows the first frame of a push, the last of a pull, and of a movie the moment its photograph
        # was taken. A Live Photo's moment is taken as the middle of its movie, as its camera records as long before
        # the moment as after it (Apple Support, "Take and edit Live Photos").
        key = {"push": 0, "pull": (b["frames"] - 1) / RATE}.get(kind, movie["moment"] - movie["start"] if "moment" in movie else b["frames"] / 2 / RATE)
        # A photograph taken at the very end of its view keeps the last frame.
        key = min(key, (b["frames"] - 1) / RATE)
        # What the movie plays, so that a look can draw its page as the picture moves.
        made[b["picture"]] = dict(file=target.relative_to(prints).as_posix(), seconds=round(b["frames"] / RATE, 3), key=round(key, 3),
                                  sound=out.audio is not None, **({"broken": b["broken"]} if "broken" in b else {}),
                                  **(dict(movie=dict(movie)) if movie else dict(motion={k: b["motion"][k] for k in ("kind", "first", "last")})))
    return made


def main(argv=None):
    from .paths import model_dir
    parser = argparse.ArgumentParser(prog="sycamo frames", description=(
        "Save the sharpest frame of each scene of the video clips in one or more rolls, as photographs in a roll of their own."))
    parser.add_argument("photos", type=Path, help="folder that holds the rolls")
    parser.add_argument("--roll", action="append", required=True, help="sub-folder with video clips; repeat for each device")
    parser.add_argument("--out", type=Path, help="folder for the frames (default: PHOTOS/frames)")
    parser.add_argument("--models", type=Path, default=model_dir(),
                        help="model folder (default: $SYCAMO_MODELS or ~/.cache/sycamo/models)")
    parser.add_argument("--lite", dest="models", action="store_const", const=None,
                        help="no likeness model: every view that lasts gives a frame")
    args = parser.parse_args(argv)
    report = extract(args.photos, args.roll, args.out or args.photos / "frames", args.models)
    print(sum(len(e["frames"]) for e in report), "frames from", sum("skipped" not in e for e in report), "clips,",
          sum("skipped" in e for e in report), "skipped")


if __name__ == "__main__":
    main()
