"""The studio's demo: one made day of a trip as a running household service gives it, saved as static files. The
answers the studio asks for keep only the fields it reads, and the day's record is named `day.json`. Every picture is
written again at a smaller size without metadata, and the share's movies again at 720 x 960 without sound. Run on the
service's computer, with a device's token on standard input:

    python tools/site/snapshot.py SERVICE_FOLDER TRIP DATE OUT [COVER LOOK]

COVER and LOOK, a poster's file and a look's id, are the choice the demo opens on."""
import io
import json
import sys
import urllib.request
from pathlib import Path

import av
from PIL import Image

FULL, SMALL = (720, 960), (360, 480)
TRIP = ("trip", "title", "city", "zone", "country", "created", "photos", "devices", "prepared", "prepare_makes_days")
CARD = ("picks", "food", "title", "off", "on", "made", "photos_since", "scan_since", "story_since", "previews", "posters", "carousel")
PICK = ("number", "sha256", "time", "rule", "lead", "caption")

folder, trip, date, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4])
cover, look = (sys.argv[5], sys.argv[6]) if len(sys.argv) > 6 else (None, None)
token = sys.stdin.readline().strip()
settings = json.loads((folder / "settings.private.json").read_text())
base = f"http://{settings['host']}:{settings.get('port', 8765)}/v1/"
day = f"trips/{trip}/days/{date}/"


def get(path):
    request = urllib.request.Request(base + path, headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(request, timeout=120) as r:
        return r.read()


def write(path, data):
    target = out / "v1" / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False, indent=1).encode())
    return target


def picture(path, size):
    image = Image.open(io.BytesIO(get(path))).convert("RGB")
    image.thumbnail(size, Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=80, optimize=True, progressive=True)
    write(path, buffer.getvalue())


def movie(path):
    target = write(path, b"")
    with av.open(io.BytesIO(get(path))) as box, av.open(str(target), "w", options={"movflags": "+faststart"}) as made:
        stream = box.streams.video[0]
        video = made.add_stream("libx264", rate=stream.average_rate)
        video.width, video.height, video.pix_fmt = *FULL, "yuv420p"
        video.options = {"crf": "26", "preset": "slow", "profile": "main"}
        for frame in box.decode(stream):
            for packet in video.encode(frame.reformat(width=FULL[0], height=FULL[1], format="yuv420p")):
                made.mux(packet)
        for packet in video.encode():
            made.mux(packet)


found = json.loads(get(f"trips/{trip}"))
record = json.loads(get(day + "day.private.json"))
choice = {"cover": cover, "look": look} if cover else json.loads(get(day + "choice"))
card = {k: found["days"][date][k] for k in CARD if k in found["days"][date]}
card["chosen"] = choice.get("cover")
write("me.json", {"device": "演示"})
write("trips.json", [{k: found[k] for k in TRIP if k in found}])
write(f"trips/{trip}.json", {**{k: found[k] for k in TRIP if k in found}, "dates": [date], "days": {date: card},
                             "making": {}, "preparing": None, "book": [], "jobs": []})
write(day + "choice.json", choice)
write(day + "day.json", {
    **{k: record[k] for k in ("title", "latin", "city", "date", "previews") if k in record},
    "made": {"finished": record["made"]["finished"]},
    "posters": [{k: p[k] for k in ("file", "name", "skipped") if k in p} for p in record["posters"]],
    "carousel": [{**{k: c[k] for k in ("id", "number", "file", "rect", "route", "food") if k in c},
                  **({"live": {"file": c["live"]["file"]}} if c.get("live", {}).get("file") else {})} for c in record["carousel"]],
    "looks": [{k: v[k] for k in ("id", "name", "files")} for v in record.get("looks") or []],
    "passed": [{k: p[k] for k in ("number", "sha256", "time", "reason", "small") if k in p} for p in record["passed"]],
    "picks": [{k: p[k] for k in PICK if k in p} for p in record["picks"]],
    "food": {"photos": (record.get("food") or {}).get("photos", [])},
    "video": {k: record["video"][k] for k in ("file", "seconds", "sound")} if record.get("video") else None,
    "reels": {shape: {k: r[k] for k in ("file", "pictures", "seconds", "sound")} for shape, r in (record.get("reels") or {}).items()},
})
files = {p["file"] for p in record["posters"] if p.get("file")} | {c["file"] for c in record["carousel"]}
files |= {f for v in record.get("looks") or [] for f in v["files"]}
for f in sorted(files):
    picture(day + f, FULL)
    if record.get("previews"):
        picture(day + "small/" + f, SMALL)
for p in record["passed"]:
    if p.get("small"):
        picture(day + p["small"], SMALL)
movies = [record["video"]["file"]] if record.get("video") else []
for f in sorted(set(movies) | {r["file"] for r in (record.get("reels") or {}).values()}):
    movie(day + f)
written = [p for p in out.rglob("*") if p.is_file()]
print(len(written), "files,", sum(p.stat().st_size for p in written), "bytes")
