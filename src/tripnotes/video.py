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
    tags[271], tags[272], tags[305], tags[270] = maker[0], (maker[1] + " video").strip(), "Tripnotes", source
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
    """The movie a chosen photograph plays in the day's video, as its kind, its path and the seconds it
    plays from and to, None for its end, or None when it has none. The moving half of a Live Photo lies
    beside its still under the same name and plays whole. A frame of a clip is named in the report of its
    folder and plays a beat around its moment, inside its view."""
    still = photos / row["name"]
    report = still.parent / "frames.private.json"
    if report.is_file():
        for entry in json.loads(report.read_text(encoding="utf8")):
            if still.name in entry.get("frames", []):
                view = [v for v in entry["views"] if v.get("kept", True)][entry["frames"].index(still.name)]
                return ("clip", photos / entry["roll"] / entry["name"],
                        max(view["start"], view["chosen"] - BEAT / 2), min(view["end"], view["chosen"] + BEAT / 2))
    for path in sorted(still.parent.iterdir()):
        if path.suffix.lower() in MOVIES and path.stem.lower() == still.stem.lower() and path.is_file() and not path.is_symlink():
            return "live", path, 0., None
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


def placed(picture, entry, page):
    """A developed picture where the carousel's picture entry shows its photograph: cut to the posters'
    shape by the entry's box, or set on the paper of page in place of the photograph."""
    from .poster import SIZE
    image = Image.fromarray(np.ascontiguousarray(picture))
    if entry.get("mat"):
        left, top, width, height = entry["rect"]
        made = page.copy()
        made.paste(image.resize((width, height), Image.Resampling.LANCZOS), (left, top))
        return made
    x, y, w, h = entry["box"]
    part = image.crop((round(x * image.width), round(y * image.height), round((x + w) * image.width), round((y + h) * image.height)))
    return part.resize(SIZE, Image.Resampling.LANCZOS)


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
        kind, path, start, end = found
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
                               **(dict(turn=turn) if turn else {})),
                    voice=voice)
    return beats


def film(day, prints, photos, rows):
    """Write the day's video into prints as video/day.mp4 and say what it shows: each beat's picture, when
    it starts and how long it lasts, and the movie it plays or why it stays still. H.264 at the posters'
    size, with the sound of the movies, AAC at the highest rate among them and in stereo when one of them
    is, and silence between them."""
    try:
        import av
        from av.error import FFmpegError
    except ImportError:
        return dict(skipped="needs the optional PyAV package (extra: video)")
    from .poster import SIZE
    beats = plan(day, photos, rows)
    if not beats:
        return dict(skipped="the day has no picture to show")
    total = sum(b["frames"] for b in beats)
    voiced = [b for b in beats if b.get("voice")]
    rate = max((b["voice"][0] for b in voiced), default=0)
    layout = "stereo" if any(b["voice"][1] > 1 for b in voiced) else "mono"
    track = np.zeros((2 if layout == "stereo" else 1, round(total / RATE * rate)), np.float32)
    at = 0
    for b in beats:
        b["start"], b["seconds"] = round(at / RATE, 3), round(b["frames"] / RATE, 3)
        if b.get("voice"):
            movie = b["movie"]
            samples = heard(photos / movie["file"], movie["start"], movie["end"], rate, layout)[:, :round(b["frames"] / RATE * rate)]
            begin = round(at / RATE * rate)
            track[:, begin:begin + samples.shape[1]] = samples[:, :track.shape[1] - begin]
            movie["sound"] = bool(samples.size)
        elif "movie" in b:
            b["movie"]["sound"] = False
        at += b["frames"]
    picks = {p["number"]: p for p in day["picks"]}
    shown = {e["file"]: e for e in day["carousel"]}
    target = prints / "video" / "day.mp4"
    target.parent.mkdir(exist_ok=True)
    with av.open(str(target), "w", options={"movflags": "+faststart"}) as box:
        out = box.add_stream("libx264", rate=RATE)
        ctx = out.codec_context
        ctx.width, ctx.height, ctx.pix_fmt = SIZE[0], SIZE[1], "yuv420p"
        ctx.colorspace = ctx.color_primaries = ctx.color_trc = ctx.color_range = 1
        audio = None
        if voiced:
            audio = box.add_stream("aac", rate=rate)
            audio.codec_context.layout = layout
            audio.codec_context.open()
        sent, written = 0, 0

        def put(picture):
            nonlocal sent, written
            frame = av.VideoFrame.from_ndarray(np.asarray(picture), format="rgb24").reformat(format="yuv420p", dst_colorspace="itu709")
            frame.pts = sent
            box.mux(out.encode(frame))
            sent += 1
            while audio and written < min(track.shape[1], round(sent / RATE * rate)):
                part = av.AudioFrame.from_ndarray(np.ascontiguousarray(track[:, written:written + audio.codec_context.frame_size]),
                                                  format="fltp", layout=layout)
                part.sample_rate, part.pts = rate, written
                box.mux(audio.encode(part))
                written += part.samples

        for b in beats:
            with Image.open(prints / b["picture"]) as im:
                page = im.convert("RGB")
            done = 0
            if "movie" in b:
                movie, entry = b["movie"], shown[b["picture"]]
                development = picks[b["number"]].get("development", {})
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
                                    cached = placed(developed(upright(current, depth, tags, movie.get("turn", 0)), development), entry, page)
                                put(cached)
                                done += 1
                            if done >= b["frames"]:
                                break
                            current, cached = frame, None
                        while current is not None and done < b["frames"]:
                            if cached is None:
                                cached = placed(developed(upright(current, depth, tags, movie.get("turn", 0)), development), entry, page)
                            put(cached)
                            done += 1
                except (ValueError, OSError, FFmpegError) as error:
                    b["broken"] = f"its movie stopped after {done} of {b['frames']} frames: {said(error)}"
                if done < b["frames"] and "broken" not in b:
                    b["broken"] = f"its movie gave {done} of {b['frames']} frames"
            for _ in range(done, b["frames"]):
                put(page)
        box.mux(out.encode())
        if audio:
            box.mux(audio.encode())
    for b in beats:
        b.pop("frames")
        b.pop("voice", None)
    return dict(file="video/day.mp4", seconds=round(total / RATE, 3), rate=RATE, sound=bool(voiced), beats=beats)


def main(argv=None):
    from .paths import model_dir
    parser = argparse.ArgumentParser(prog="tripnotes frames", description=(
        "Save the sharpest frame of each scene of the video clips in one or more rolls, as photographs in a roll of their own."))
    parser.add_argument("photos", type=Path, help="folder that holds the rolls")
    parser.add_argument("--roll", action="append", required=True, help="sub-folder with video clips; repeat for each device")
    parser.add_argument("--out", type=Path, help="folder for the frames (default: PHOTOS/frames)")
    parser.add_argument("--models", type=Path, default=model_dir(),
                        help="model folder (default: $TRIPNOTES_MODELS or ~/.cache/tripnotes/models)")
    parser.add_argument("--lite", dest="models", action="store_const", const=None,
                        help="no likeness model: every view that lasts gives a frame")
    args = parser.parse_args(argv)
    report = extract(args.photos, args.roll, args.out or args.photos / "frames", args.models)
    print(sum(len(e["frames"]) for e in report), "frames from", sum("skipped" not in e for e in report), "clips,",
          sum("skipped" in e for e in report), "skipped")


if __name__ == "__main__":
    main()
