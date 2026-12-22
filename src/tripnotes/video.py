"""Still frames from video clips, saved as photographs in a roll of their own.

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


def sample(path, step=STEP, change=CHANGE, least=LEAST, most=MOST, net=None):
    """The chosen frames of one clip as (seconds, sRGB picture), the file's own notes, and what was decided."""
    import av
    with av.open(str(path)) as box:
        stream = box.streams.video[0]
        stream.thread_type = "AUTO"
        ctx = stream.codec_context
        if not re.fullmatch(r"yuvj?4[124][0124]p(1[0246]le)?", ctx.pix_fmt or ""):
            raise ValueError("Unsupported pixel format " + str(ctx.pix_fmt))
        if int(ctx.color_trc) == 16:
            raise ValueError("Unsupported HDR signal (PQ)")
        depth = av.VideoFormat(ctx.pix_fmt).components[0].bits
        tags = dict(depth=depth, limited=int(ctx.color_range) != 2 and not ctx.pix_fmt.startswith("yuvj"),
                    matrix=int(ctx.colorspace), transfer=int(ctx.color_trc), primaries=int(ctx.color_primaries))
        length = float(stream.duration * stream.time_base) if stream.duration else float(box.duration or 0) / 1e6
        first = float((stream.start_time or 0) * stream.time_base)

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
                turn = int(frame.rotation or 0) // 90 % 4
                frames.append((t, np.rot90(still(*planes(frame, depth), **tags), turn)))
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
    """Write the frames of every clip in the rolls to `out`, and say what was done with each clip."""
    from av.error import FFmpegError

    from .stills import FORMATS
    net = None
    if models:
        from .vision import session, weights
        net = session(str(weights(models, "scene")))
    out.mkdir(parents=True, exist_ok=True)
    report = []
    for roll in rolls:
        folder = root / roll
        stills = {p.stem.lower() for p in folder.iterdir() if p.suffix.lower() in FORMATS}
        for path in sorted(p for p in folder.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.lower() in MOVIES):
            entry = dict(roll=roll, name=path.name, frames=[])
            report.append(entry)
            if path.stem.lower() in stills:
                entry["skipped"] = "the moving half of a live photograph"
                continue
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
    (out / "frames.private.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf8")
    return report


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
