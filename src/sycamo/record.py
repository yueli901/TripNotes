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

Each build also writes the record as plain files into its own output: the devices with the people who
carried them, the photographs and recordings with every source and with how each time was found, the
trails, and the revision, a fingerprint of all that the build read. A later build reads it only for the
names of files that are gone, so nothing a person or a device supplies is kept there. Its layout is
described in docs/trip-record.md.
"""
import hashlib
import json
import re
from collections import Counter
from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path

from .days import day, inside, opening
from .edits import edit

LAYOUT = 1
LISTS = ("keep", "feature", "clippings", "reserve", "split", "join", "apart", "lead")
TABLES = ("omit", "rotate", "develop", "repeats", "times", "crop", "beside", "faces", "food")
# The tables whose values name a photograph as well, so the values move to the new numbering too.
NAMED = ("repeats", "beside")
# The choices that name a part of the picture or a turn of it, which an edit made in Photos may have changed.
DRAWN = ("rotate", "crop", "faces")
RANGE = re.compile(r"(\d+)\.(\d+-\d+)")
CLOCK = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d)?")


def source(row):
    return {k: row[k] for k in ("roll", "name") if k in row}


def merge(rows):
    """One row for each distinct file, in the order given. A file found again adds a source to the first,
    and the files it stands in for as an edit made in Photos."""
    first = {}
    for row in rows:
        seen = first.setdefault(row["sha256"], row)
        if seen is not row:
            seen.setdefault("sources", [source(seen)]).append(source(row))
            if row.get("replaces"):
                seen.setdefault("replaces", []).extend(row["replaces"])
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


def times(story, rows=()):
    """The times a person gave photographs, by the identifier of the photograph, in the time of the trip.

    Without sources the numbers name places in rows. Rolls are numbered by time, so before they are
    numbered a time can only name a photograph through the sources of an earlier build.
    """
    known = story.get("sources", {}).get("photos") or [r["sha256"] for r in rows]
    found = {}
    for n, value in story.get("times", {}).items():
        try:
            moment = datetime.fromisoformat(value) if CLOCK.fullmatch(str(value)) else None
        except ValueError:
            moment = None
        if moment is None:
            raise ValueError(f"Give the time of photograph {n} in the time of the trip, as in 2026-03-12T21:30")
        if story.get("window") and not inside(moment, story["window"]):
            raise ValueError(f"The story gives photograph {n} a time outside the trip")
        found[known[place("times", n, known) - 1]] = moment.isoformat()
    return found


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
    # An edit made in Photos takes the choices tied to the files it stands in for.
    edited = {s["sha256"]: r["number"] for r in rows for s in r.get("replaces", []) if s["sha256"] not in now}
    mapping = {n: now.get(h, edited.get(h)) for n, h in enumerate(old, 1) if h in now or h in edited}
    track = {n: t for n, h in enumerate(heard or [], 1) for t in tracks or [] if t["sha"] == h}

    def move(key, n, value=None, day=None):
        n = place(key, n, old)
        redrawn = key in DRAWN and old[n - 1] in edited
        if n not in mapping or redrawn:
            lost.append(dict(choice=key, **({} if day is None else dict(day=day)), photograph=n, sha256=old[n - 1],
                             **({} if value is None else dict(value=value)),
                             **(dict(why="the photograph was edited in Photos since") if redrawn else {})))
            return None
        return mapping[n]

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
                if key in NAMED:
                    v = move(key, v)
                if target and not (key in NAMED and v in (None, target)):
                    moved[str(target)] = v
            story[key] = moved
    for when, own in story.get("days", {}).items():
        if "picks" in own:
            own["picks"] = list(dict.fromkeys(m for m in [move("picks", n, day=when) for n in own["picks"]] if m))
        if "captions" in own:
            own["captions"] = {str(t): v for t, v in ((move("captions", k, v, day=when), v) for k, v in own["captions"].items()) if t}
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


def device(row):
    return row.get("roll") or "photos"


def fingerprint(photos, tracks, story, settings, posts=()):
    """A fingerprint of what a build read: the photographs and recordings by identifier with the words of
    each recording, the story in their numbering, the settings and the posts of the travellers. Code and
    models are not part of it, nor the time a post arrived."""
    read = dict(photos=[r["sha256"] for r in photos], recordings=[[t["sha"], [r["text"] for r in t["rows"]]] for t in tracks],
                story={k: v for k, v in story.items() if k != "sources"}, settings=settings)
    if posts:
        read["posts"] = [{k: v for k, v in p.items() if k != "received"} for p in posts]
    return hashlib.sha256(json.dumps(read, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def carriers(said, devices, members=None):
    """Who carried each device, as the story says it: one name for the whole trip, or spans of time in the
    trip's zone, each with a name. A span without a start or an end runs to the edge of the trip. A trip
    with members names a member."""
    unknown = sorted(set(said) - set(devices))
    if unknown:
        raise ValueError("The story names who carried " + ", ".join(unknown) + ", and the trip has no such device")
    found = {}
    for key, value in said.items():
        spans, last = [], None
        for given in [dict(who=value)] if isinstance(value, str) else value if isinstance(value, list) else [None]:
            if not isinstance(given, dict) or not given.get("who"):
                raise ValueError(f"Say who carried {key} by a name, or by a list of spans that each have one")
            if members and given["who"] not in members:
                raise ValueError(f"The story says {given['who']} carried {key}, and the trip has no such member")
            start, end = (datetime.fromisoformat(given[k]) if given.get(k) else None for k in ("from", "to"))
            if any(t and t.tzinfo for t in (start, end)):
                raise ValueError(f"Give the spans of {key} in the time of the trip, without a zone")
            if (start and end and start >= end) or (spans and (last is None or start is None or start < last)):
                raise ValueError(f"The spans that say who carried {key} overlap or run backwards")
            spans.append({"who": given["who"], "from": given.get("from"), "to": given.get("to")})
            last = end
        found[key] = spans
    return found


def survey(photos, tracks, window=None, zone=None, said=None, revision=None, members=None):
    """The record of a trip as it stands: its devices, its photographs and recordings, and its trails.

    A device is a roll, or the one folder of a trip without rolls. Who carried it is what a person says
    under `carriers` in the story, else null. The trails are those a phone records, and photographs alone
    bring none.
    """
    devices = {}
    for r in photos:
        for s in [*r.get("sources", [r]), *r.get("replaces", [])]:
            d = devices.setdefault(device(s), dict(id=device(s), carrier=None, models={}, files=0, photographs=0, times={}, clock_errors=[]))
            d["files"] += 1
        d = devices[device(r)]
        d["photographs"] += 1
        model = str(r.get("device") or "").strip()
        if model:
            d["models"][model] = d["models"].get(model, 0) + 1
    for key, spans in carriers(said or {}, devices, members).items():
        devices[key]["carrier"] = spans
    for d in devices.values():
        mine = [r for r in photos if device(r) == d["id"]]
        d["times"] = dict(Counter(r.get("clock") or "unreadable" for r in mine))
        # A clock that was set again starts a new stretch with an error of its own.
        errors = Counter(int((datetime.fromisoformat(r["time"]) - datetime.fromisoformat(r["local_time"])).total_seconds())
                         for r in mine if r.get("clock") == "offset")
        d["clock_errors"] = [dict(seconds=s, photographs=n, found="photographs that match those of another device")
                             for s, n in errors.items()]
    assets = [dict(id=r["sha256"], kind="photograph", sources=[dict(device=device(s), name=s["name"]) for s in r.get("sources", [r])],
                   variants=[dict(role="earlier edit" if edit(Path(s["name"]).stem) else "original", id=s["sha256"], device=device(s),
                                  name=s["name"]) for s in r.get("replaces", [])], time=dict(used=r.get("time"), found=r.get("clock"), device=r.get("local_time", r.get("time")),
                                          offset=r.get("offset") or None, range=r.get("span")),
                   position=r.get("gps"), pixels=r.get("pixels")) for r in photos]
    assets += [dict(id=t["sha"], kind="recording", sources=[dict(name=p.name) for p in [t["path"], *t.get("copies", [])]],
                    variants=[], time=dict(used=t["start"].isoformat() if t["start"] else None, found=t.get("timed")),
                    seconds=t["duration"]) for t in tracks]
    return dict(trip=dict(layout=LAYOUT, revision=revision, window=window, zone=zone, photographs=len(photos), recordings=len(tracks)),
                devices=list(devices.values()), assets=assets, trails=[])


def names(folder):
    """The file name each photograph and recording had when the record in a folder was written."""
    path = folder / "assets.private.json"
    return {a["id"]: a["sources"][0]["name"] for a in json.loads(path.read_text(encoding="utf8"))} if path.is_file() else {}


def save(folder, record):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for part, value in record.items():
        (folder / f"{part}.private.json").write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf8")
