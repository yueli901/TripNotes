"""The website's pictures, from two made days of the example trip: the posters of one as the covers, and of the
other the first page in each look, the original among them, its pages in the magazine look, its share in that look as one
movie and the card a link shows, three of its looks fanned on paper. The phone's screens come from the simulator
and the icons from the app's icon. Every picture is written again without metadata, and the movie at 720 x 960
without sound:

    python tools/site/pictures.py PROJECT COVERS_DATE LOOKS_DATE ICON RECORD TODAY [SITE]

PROJECT is the trip's project folder, ICON the app's icon at 1024 pixels, RECORD and TODAY the screens of the
app's Record and Today tabs, and SITE the repository's `site/` when it is not given. The movie is the share made
first with `sycamo reel PROJECT LOOKS_DATE posters/magazine.jpg looks/magazine/01.jpg ... --shape 3:4`."""
import json
import sys
from pathlib import Path

import av
from PIL import Image

project, covers, looks = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
icon, record_screen, today_screen = (Path(a) for a in sys.argv[4:7])
site = Path(sys.argv[7]) if len(sys.argv) > 7 else Path(__file__).resolve().parents[2] / "site"
assets = site / "assets"
written = []


def page(source, target, width, quality=80):
    with Image.open(source) as image:
        image = image.convert("RGB")
        image = image.resize((width, round(width * image.height / image.width)), Image.Resampling.LANCZOS)
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target, "WEBP", quality=quality, method=6)
    written.append(target)


def movie(source, target, size=(720, 960)):
    with av.open(str(source)) as box, av.open(str(target), "w", options={"movflags": "+faststart"}) as made:
        stream = box.streams.video[0]
        video = made.add_stream("libx264", rate=stream.average_rate)
        video.width, video.height, video.pix_fmt = *size, "yuv420p"
        video.options = {"crf": "26", "preset": "slow", "profile": "main"}
        for frame in box.decode(stream):
            for packet in video.encode(frame.reformat(width=size[0], height=size[1], format="yuv420p")):
                made.mux(packet)
        for packet in video.encode():
            made.mux(packet)
    written.append(target)


first, second = (project / "days" / d for d in (covers, looks))
for poster in json.loads((first / "day.private.json").read_text(encoding="utf8"))["posters"]:
    if poster.get("file"):
        page(first / poster["file"], assets / "covers" / f"{Path(poster['file']).stem}.webp", 540)
day = json.loads((second / "day.private.json").read_text(encoding="utf8"))
drawn = {look["id"]: look["files"] for look in day["looks"]}
for name, files in drawn.items():
    page(second / files[0], assets / "looks" / f"{name}.webp", 540)
for k, f in enumerate(drawn["magazine"], 1):
    page(second / f, assets / "pages" / f"{k:02}.webp", 300)
page(second / "posters/magazine.jpg", assets / "hero-poster.webp", 720, quality=82)
reel = (day.get("reels") or {}).get("3:4", {})
if reel.get("pictures") != ["posters/magazine.jpg", *drawn["magazine"]]:
    sys.exit(f"Make the share of {looks} in the magazine look one movie first, as this script's description says")
movie(second / reel["file"], assets / "hero.mp4")
with Image.open(icon) as image:
    image = image.convert("RGB")
    image.resize((180, 180), Image.Resampling.LANCZOS).save(assets / "apple-touch-icon.png", optimize=True)
    image.resize((64, 64), Image.Resampling.LANCZOS).save(assets / "icon-64.png", optimize=True)
for screen, name in ((record_screen, "phone-record"), (today_screen, "phone-today")):
    page(screen, assets / f"{name}.webp", 560)
card = Image.new("RGB", (1200, 630), (245, 241, 234))
for name, angle, x in (("polaroid", 7, 640), ("player", -7, 200), ("magazine", 0, 420)):
    with Image.open(second / drawn[name][0]) as image:
        image = image.convert("RGB").resize((330, 440), Image.Resampling.LANCZOS)
    mask = Image.new("L", image.size, 255)
    image, mask = (m.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC) for m in (image, mask))
    card.paste(Image.new("RGB", image.size, (205, 196, 184)), (x + 10, 109), mask)
    card.paste(image, (x, 95), mask)
card.save(assets / "og.jpg", quality=86, optimize=True)
print(len(written) + 3, "files written,", sum(p.stat().st_size for p in written), "bytes besides the icons and the card")
