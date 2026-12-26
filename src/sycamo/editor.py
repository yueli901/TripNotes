"""Browse the roll, search timecoded source lines and save a replayable editorial selection."""
import argparse
from datetime import timedelta
import json
from pathlib import Path
import re

from PIL import Image, ImageDraw
from .passages import load_tracks, text_for, stamp


def detail(source, dest, ids, size=420):
    rows = json.loads((source/"photos.private.json").read_text(encoding="utf8"))
    cols = min(3, len(ids))
    sheet = Image.new("RGB", (cols * size, (size+20)*((len(ids)+cols-1)//cols)), "#fffaf2")
    for pos, num in enumerate(ids):
        row = rows[num-1]
        x, y = (pos%cols)*size, (pos//cols)*(size+20)
        with Image.open(source/row["file"]) as im:
            im.thumbnail((size-5, size))
            sheet.paste(im, (x+(size-im.width)//2, y+(size-im.height)//2))
        ImageDraw.Draw(sheet).text((x+6, y+size), f"{num:03}    {row['time']}", fill="black")
    sheet.save(dest, quality=89)


def excerpt(tracks, selection):
    tid, first, last = map(int, re.fullmatch(r"(\d+)\.(\d+)-(\d+)", selection).groups())
    if not (1 <= tid <= len(tracks) and 1 <= first <= last <= len(tracks[tid-1]["rows"])):
        raise ValueError("Invalid range " + selection)
    track = tracks[tid-1]
    rows = track["rows"][first-1:last]
    if not track["start"]:
        raise ValueError("No recording time " + selection)
    text = text_for(rows)
    if not text or len(text) > 300:
        raise ValueError("Use a passage of 1–300 characters " + selection)
    return dict(track=tid, first=first-1, stop=last, start=rows[0]["start"], end=rows[-1]["end"],
                time=track["start"]+timedelta(seconds=rows[0]["start"]), text=text)


def search(tracks, num, start, stop, pattern, step):
    track = tracks[num-1]
    rows = track["rows"]
    for i in range(start-1, min(stop, len(rows)), step):
        block = rows[i:min(i+step,stop)]
        line = "".join(f"{j+1}{r['text'].strip()} " for j,r in enumerate(block,i))
        if not re.search(pattern, line, flags=re.I):
            continue
        t = track["start"]
        moment = (t+timedelta(seconds=block[0]["start"])).strftime("%H:%M") if t else stamp(block[0]["start"])
        print(moment, line)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    photo = sub.add_parser("detail", description="Contact sheet of chosen photo numbers.")
    photo.add_argument("stills", type=Path, help="stills folder of a build or project")
    photo.add_argument("out", type=Path, help="output JPEG")
    photo.add_argument("ids", type=int, nargs="+", help="photo numbers")
    lines = sub.add_parser("lines", description="Search transcript lines and print their range ids.")
    lines.add_argument("audio", type=Path, help="folder of recordings")
    lines.add_argument("cache", type=Path, help="transcript cache folder")
    lines.add_argument("track", type=int, help="recording number, in time order from 1")
    lines.add_argument("--step", type=int, default=6, help="segments per printed line (default: 6)")
    lines.add_argument("--start", type=int, default=1, help="first segment (default: 1)")
    lines.add_argument("--stop", type=int, default=99999, help="last segment")
    lines.add_argument("--pattern", default="", help="only lines matching this regular expression")
    args = parser.parse_args(argv)
    if args.mode == "detail":
        detail(args.stills, args.out, args.ids)
    else:
        search(load_tracks(args.audio,args.cache), args.track, args.start, args.stop, args.pattern, args.step)


if __name__ == "__main__":
    main()
