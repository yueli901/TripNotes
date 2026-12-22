"""The trip record: every photograph and recording under a permanent identifier, with a person's
choices tied to it.

The identifier of a photograph or a recording is the SHA-256 of its original file. It stays the same
when other files arrive, leave or change the order. A file found twice, in one roll or in two, is one
photograph with two sources. A story file names photographs by number and recordings by their place in
the list, and both are places in the order of one inventory, which the story keeps as identifiers under
`sources`. Before a build the choices are carried over to the present inventory by identifier. A choice
whose photograph or recording is gone goes to the list `lost`. It never moves to another one. An excerpt
is named by the pieces a recogniser cut its recording into, so it goes there too when the recording is
cut into other pieces.
"""
import hashlib
import json
import re
from copy import deepcopy
from datetime import date, datetime, timedelta

from .days import day, opening

LISTS = ("keep", "feature", "clippings", "reserve")
TABLES = ("omit", "rotate", "develop", "repeats")
RANGE = re.compile(r"(\d+)\.(\d+-\d+)")


def source(row):
    return {k: row[k] for k in ("roll", "name") if k in row}


def merge(rows):
    """One row for each distinct file, in the order given. A file found again adds a source to the first."""
    first = {}
    for row in rows:
        seen = first.setdefault(row["sha256"], row)
        if seen is not row:
            seen.setdefault("sources", [source(seen)]).append(source(row))
    return list(first.values())


def pieces(rows):
    """How a recogniser cut a recording into segments, as a fingerprint of their bounds."""
    return hashlib.sha256(json.dumps([[r["start"], r["end"]] for r in rows]).encode()).hexdigest()[:16]


def place(key, n, known):
    n = int(n)
    if not 1 <= n <= len(known):
        raise ValueError(f"The story names photograph {n} under {key}, and its sources hold {len(known)}")
    return n


def turns(story, rows):
    """The rotations a person chose, by the identifier of the photograph."""
    known = story.get("sources", {}).get("photos") or [r["sha256"] for r in rows]
    return {known[place("rotate", n, known) - 1]: angle for n, angle in story.get("rotate", {}).items()}


def cut(begin, mapping, rows):
    """Where a chapter starts now, given the first of its photographs in the old numbering.

    The photographs before and after the start keep their sides. New ones that fall between them go
    with the later day, or else to the side of the longest pause of more than 25 minutes.
    """
    hi = max((m for n, m in mapping.items() if n < begin), default=0)
    lo = min((m for n, m in mapping.items() if n >= begin), default=len(rows) + 1)
    if hi > lo:
        raise ValueError("Photographs have changed their order across the start of a chapter. Review the chapter starts.")
    previous = rows[hi - 1].get("time") if hi else None
    current = rows[lo - 1].get("time") if lo <= len(rows) else None
    if not (previous and current):
        return lo
    a, b = map(datetime.fromisoformat, (previous, current))
    between = [r for r in rows[hi:lo] if r.get("time")]
    if day(b) > day(a):
        cutoff = opening(day(b)).isoformat()
        return next(r["number"] for r in between if r["time"] >= cutoff)
    start, gap, known = lo, timedelta(minutes=25), a
    for r in between:
        t = datetime.fromisoformat(r["time"])
        if t - known > gap:
            gap, start = t - known, r["number"]
        known = t
    return start


def carry(story, rows, tracks=None):
    """The story in the numbering of rows and tracks.

    rows are the photographs in order, each with its number and sha256, and tracks the recordings with
    id, sha and cut. Without tracks the recordings are left as the story has them. A story that holds no
    sources yet counts as rows and tracks do.
    """
    tied = story.get("sources", {})
    sources = dict(tied, photos=[r["sha256"] for r in rows])
    if tracks is not None:
        sources.update(audio=[t["sha"] for t in tracks], transcripts=[t["cut"] for t in tracks])
    old, heard, cuts = (tied.get(k, sources.get(k)) for k in ("photos", "audio", "transcripts"))
    if [old, heard, cuts] == [sources.get(k) for k in ("photos", "audio", "transcripts")]:
        return story if tied == sources else dict(story, sources=sources)
    cuts = tied.get("transcripts")
    story = deepcopy(story)
    lost = []
    now = {r["sha256"]: r["number"] for r in rows}
    mapping = {n: now[h] for n, h in enumerate(old, 1) if h in now}
    track = {n: t for n, h in enumerate(heard or [], 1) for t in tracks or [] if t["sha"] == h}

    def move(key, n, value=None):
        n = place(key, n, old)
        if n not in mapping:
            lost.append(dict(choice=key, photograph=n, sha256=old[n - 1], **({} if value is None else dict(value=value))))
        return mapping.get(n)

    def spoken(key, value, text=None):
        if tracks is None:
            return value
        found = RANGE.fullmatch(value)
        if not found or not 1 <= int(found[1]) <= len(heard):
            raise ValueError("Invalid range " + value)
        n = int(found[1])
        if n in track and (cuts is None or cuts[n - 1] == track[n]["cut"]):
            return f'{track[n]["id"]}.{found[2]}'
        lost.append(dict(choice=key, range=value, sha256=heard[n - 1], **({} if text is None else dict(value=text)),
                         why="the recording was cut into other pieces" if n in track else "the recording is gone"))

    for key in LISTS:
        if key in story:
            story[key] = list(dict.fromkeys(m for m in [move(key, n) for n in story[key]] if m))
    if "cover" in story:
        cover = move("cover", story.pop("cover"))
        if cover:
            story["cover"] = cover
    for key in TABLES:
        if key in story:
            moved = {}
            for k, v in story[key].items():
                target = move(key, k, v)
                if key == "repeats":
                    v = move(key, v)
                if target and not (key == "repeats" and v in (None, target)):
                    moved[str(target)] = v
            story[key] = moved
    if "punctuation" in story:
        marks = [(spoken("punctuation", k, v), v) for k, v in story["punctuation"].items()]
        story["punctuation"] = {k: v for k, v in marks if k}
    last = max(mapping.values(), default=0)
    starts = []
    for i, ch in enumerate(story.get("chapters", [])):
        if i == 0:
            start = 1
        elif ch["from"] <= len(old):
            start = cut(ch["from"], mapping, rows)
        else:
            cutoff = opening(date.fromisoformat(ch["day"])).isoformat()
            start = next((r["number"] for r in rows if r["number"] > last and r.get("time") and r["time"] >= cutoff),
                         len(rows) + 1)
            if starts and len(rows) < start <= starts[-1]:
                start = starts[-1] + 1
        if starts and start <= starts[-1]:
            raise ValueError(f"Chapter {i + 1} no longer starts after chapter {i}. Review the chapter starts.")
        starts.append(start)
        ch["from"] = start
        if "quotes" in ch:
            kept = []
            for q in ch["quotes"]:
                entry = dict(q) if isinstance(q, dict) else dict(range=q)
                if "with" in entry:
                    beside = move("quotes", entry.pop("with"), entry["range"])
                    if beside:
                        entry["with"] = beside
                entry["range"] = spoken("quotes", entry["range"])
                if entry["range"]:
                    kept.append(entry if isinstance(q, dict) else entry["range"])
            ch["quotes"] = kept
    story["sources"] = sources
    if lost:
        story["lost"] = story.get("lost", []) + lost
    return story
