"""What a build is unsure of, and the few questions a person is asked about it.

A doubt says what it concerns, what the build found, and the key of the story file that settles it.
Each day asks at most three questions, the doubts that show most in print first: a night that a
camera's clock only guessed, a stop printed without a name, a printed photograph that the model would
turn but is not sure enough to, a visit whose photographs agree with more than one place, a proposed
name with another landmark as close, a stop that prints the name of the town around it, a visit that
prints the name of its district or of its street, any other proposed name, and a visit that prints
the one place its photographs show. A night in the wrong place moves a whole
evening to another day, so it comes first. Among doubts of one kind, the one with more photographs in
print comes first, and so does a photograph the model was less sure of. A question can be skipped. The
next build asks it again until a person settles it. A name settles a stop at the next build, a rotation
in the story file settles a photograph at once, though the photograph turns only when it is made again,
and times on both sides settle a night at the next make. A name given on the board reaches half the way
to the nearest other stop, so it names no other stop.
"""
from collections import Counter, defaultdict
from datetime import datetime, time

from .curate import metres
from .days import day
from .places import OWN, SPOT

PER_DAY = 3
ORDER = ("night", "unnamed", "upright", "choice", "rival", "town", "district", "street", "proposed", "shown")
GUESS = ("spread", "aligned")


def reach(stop, halts):
    """How far a person's name for a stop may reach: half the way to the nearest other stop, at most OWN metres."""
    return max(1, int(min([2 * OWN] + [metres(stop["centre"], t["centre"]) for t in halts if t is not stop]) / 2))


def nights(photos, printed):
    """Each night that falls between two frames of one device of which one was laid by likeness without
    a match of its own: the clock only guessed where that night falls on the card. With each, the frames
    of the device from noon before the night to noon after it, where a person finds the last frame of the
    evening and the first of the morning."""
    groups = defaultdict(list)
    for r in photos:
        if r.get("time") and str(r.get("device") or "").strip():
            groups[r.get("roll"), str(r["device"]).strip()].append(r)
    found = []
    for group in groups.values():
        group.sort(key=lambda r: (r["time"], r["number"]))
        for i, (a, b) in enumerate(zip(group, group[1:])):
            evening, morning = (day(datetime.fromisoformat(r["time"])) for r in (a, b))
            if evening == morning or not {a.get("clock"), b.get("clock")} & set(GUESS):
                continue
            lo, hi = (datetime.combine(d, time(12)).isoformat() for d in (evening, morning))
            around = [r["number"] for r in group if lo <= r["time"] < hi]
            found.append(dict(kind="night", day=evening.isoformat(), evening=a["number"], morning=b["number"],
                              times=[a["time"], b["time"]], photographs=[r["number"] for r in group[max(0, i - 1):i + 3]],
                              around=around, printed=sum(printed[n] for n in around), settle="times"))
    return found


def collect(photos, halts, pages, story=None):
    """The doubts of a build: every night a camera's clock only guessed, every stop whose printed name is
    not a person's, and every printed photograph that the model would turn another way, unless the story
    already turns it."""
    printed = Counter(r["number"] for p in pages for r in p["photos"])
    rows = {r["number"]: r for r in photos}
    shown = {}
    for n in sorted(printed):
        if rows[n].get("stop") is not None:
            shown.setdefault(rows[n]["stop"], []).append(n)
    found = nights(photos, printed)
    for i, s in enumerate(halts):
        if s["named"] == "person" or s.get("chapter") is None:
            continue
        first, *others = s["proposals"] or [None]
        kind = ("choice" if s.get("choices") else
                "unnamed" if s["named"] == "unnamed" else
                s["named"] if s["named"] in ("shown", "street", "district") else
                "rival" if any(p["kind"] == "landmark" and p["metres"] <= SPOT for p in others) else
                "town" if first["kind"] == "settlement" else "proposed")
        found.append(dict(kind=kind, day=s["day"], order=s.get("order"), name=s["name"], start=s["start"],
                          end=s["end"], centre=s["centre"], reach=reach(s, halts), proposals=s["proposals"],
                          printed=len(shown.get(i, [])),
                          photographs=shown.get(i, [])[:3], settle="places"))
        if "evidence" in s:
            found[-1].update(choices="、".join(f"「{n}」" for n in s.get("choices", [])),
                             label=f"「{s['name']}」" if s["name"] else "时间")
    turned = {int(n) for n in (story or {}).get("rotate", {})}
    for n in sorted(printed):
        turn = rows[n].get("rotation", {})
        if turn.get("review") and turn["suggested"] != turn["ccw"] and n not in turned:
            found.append(dict(kind="upright", day=rows[n]["day"], photograph=n, angle=turn["ccw"],
                              suggested=turn["suggested"], confidence=turn["confidence"], printed=printed[n],
                              settle="rotate"))
    return found


def questions(photos, halts, pages, story=None, per_day=PER_DAY):
    """All doubts in the order they are asked, day by day. The first per_day of each day are asked."""
    def rank(d):
        return d["day"], ORDER.index(d["kind"]), -d["printed"], d.get("confidence", 0)
    found = sorted(collect(photos, halts, pages, story), key=rank)
    seen = Counter()
    for d in found:
        seen[d["day"]] += 1
        d["asked"] = seen[d["day"]] <= per_day
    return found


def counts(found):
    return dict(found=len(found), asked=sum(d["asked"] for d in found), kinds=dict(Counter(d["kind"] for d in found)))
