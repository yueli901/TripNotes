"""The trace of a build: for each photograph, what every step decided about it, where it stands in the
book, and which key of the story file changes each decision.

At the end of each step the watch keeps the fields that the step declares for the photographs, as the
step left them. A render or a reflow takes the work of the earlier steps from the work folder, and the
trace shows that work as the photograph holds it. Held against the trace of the last edition, the trace
says what changed for each photograph and which photographs are gone.
"""
from datetime import datetime
import json

from .record import device
from .steps import FIELDS

# The keys of the story file that set each kind of decision about a photograph. None: no key sets it yet.
KEYS = {
    "time": ("times",),
    "rotation": ("rotate",),
    "scene": ("split", "join"),
    "duplicate": ("repeats", "keep", "omit", "apart", "beside"),
    "printed": ("keep", "omit", "reserve", "clippings", "feature", "cover", "beside"),
    "stop": None,
    "stop name": ("places", "said"),
    "chapter": ("chapters", "beside"),
    "page": ("beside",),
    "frame": None,
    "crop": ("crop",),
    "development": ("develop", "clippings"),
    "members": ("faces",),
}
PLACE = ("printed", "page", "kind", "chapter", "scene", "stop", "frame", "crop")


def carrier(spans, when):
    """Who carried a device at a moment, from the spans of the story file."""
    if not spans or not when:
        return None
    t = datetime.fromisoformat(when)
    return next((s["who"] for s in spans if (not s["from"] or datetime.fromisoformat(s["from"]) <= t)
                 and (not s["to"] or t < datetime.fromisoformat(s["to"]))), None)


def said(story, n):
    """What the story file says about photograph n, key by key."""
    found = {}
    for key in ("keep", "reserve", "clippings", "feature", "split", "join", "apart", "lead"):
        if n in story.get(key, []):
            found[key] = True
    for key in ("omit", "rotate", "develop", "times", "crop", "beside", "faces", "food"):
        if str(n) in story.get(key, {}):
            found[key] = story[key][str(n)]
    if story.get("cover") == n:
        found["cover"] = True
    if str(n) in story.get("repeats", {}):
        found["repeats"] = story["repeats"][str(n)]
    starts = [i for i, ch in enumerate(story.get("chapters", []), 1) if ch.get("from") == n]
    if starts:
        found["chapters"] = starts[0]
    return found


def outcome(row, printed):
    if printed:
        return "printed"
    for key in ("error", "omitted", "duplicate", "backup"):
        if row.get(key):
            return {"error": "unreadable", "backup": "backup"}.get(key, key)
    return "not chosen"


def trace(photos, pages, stops, story, states, carriers, revision, last=None, shown=None):
    """The trace of one build. states holds, step by step, the fields each step left on each photograph,
    by its identifier. carriers are the devices' carriers as the record holds them. last is the trace of
    the last edition, or None. shown holds the posts that show each photograph, by its identifier."""
    where = {}
    for i, page in enumerate(pages, 1):
        for r in page.get("photos", []):
            where.setdefault(r["number"], (i, page))
    before = {p["id"]: p for p in (last or {}).get("photographs", [])}
    entries = []
    for r in photos:
        page_number, page = where.get(r["number"], (None, {}))
        stop = r.get("stop")
        place = dict(printed=page_number is not None, page=page_number, kind=page.get("kind"), chapter=page.get("chapter"),
                     scene=r.get("scene"), stop=stop, frame=r.get("placement"), crop=r.get("crop"))
        if stop is not None and stop < len(stops):
            place.update(stop_name=stops[stop].get("name"), stop_by="position" if r["number"] in stops[stop].get("located", []) else "time")
        entry = dict(number=r["number"], id=r["sha256"], name=r["name"],
                     sources=[dict(device=device(s), name=s["name"], carrier=carrier(carriers.get(device(s)), r.get("time")))
                              for s in r.get("sources", [r])],
                     outcome=outcome(r, place["printed"]), place=place, story=said(story, r["number"]),
                     steps={name: kept for name, fields in FIELDS.items() if fields
                            for kept in [states[name].get(r["sha256"], {}) if name in states else {k: r[k] for k in fields if k in r}] if kept})
        if (shown or {}).get(r["sha256"]):
            entry["posts"] = shown[r["sha256"]]
        # Held against a trace read from its file, a value must have the form that the file gives it.
        entry = json.loads(json.dumps(entry, default=str))
        old = before.get(r["sha256"])
        if old is None:
            entry["changed"] = "new" if last else None
        else:
            changed = [k for k in PLACE if old["place"].get(k) != entry["place"].get(k)]
            changed += [k for k in ("outcome", "story", "posts") if old.get(k) != entry.get(k)]
            changed += [f"steps.{s}" for s in sorted(set(old["steps"]) | set(entry["steps"])) if old["steps"].get(s) != entry["steps"].get(s)]
            entry["changed"] = changed
        entries.append(entry)
    now = {e["id"] for e in entries}
    return dict(revision=revision, last=(last or {}).get("revision"), keys=KEYS, photographs=entries,
                gone=[dict(id=p["id"], name=p["name"], number=p["number"]) for p in before.values() if p["id"] not in now])


def counts(found):
    """The numbers of the review: photographs that changed since the last edition, new ones and gone ones."""
    entries = found["photographs"]
    return dict(photographs=len(entries), changed=sum(bool(e["changed"]) and e["changed"] != "new" for e in entries),
                new=sum(e["changed"] == "new" for e in entries), gone=len(found["gone"]))
