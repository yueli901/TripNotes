"""What a build is unsure of, and the few questions a person is asked about it.

A doubt says what it concerns, what the build found, and the key of the story file that settles it.
Each day asks at most three questions, the doubts that show most in print first: a stop printed
without a name, a printed photograph that the model would turn but is not sure enough to, a proposed
name with another landmark as close, a stop that prints the name of the town around it, and any other
proposed name. Among doubts of one kind, a stop with more photographs in print comes first, and so
does a photograph the model was less sure of. A question can be skipped. The next build asks it again
until a person settles it. A name settles a stop at the next build, and a rotation in the story file
settles a photograph at once, though the photograph turns only when it is made again. A name given on
the board reaches half the way to the nearest other stop, so it names no other stop.
"""
from collections import Counter

from .curate import metres
from .places import OWN, SPOT

PER_DAY = 3
ORDER = ("unnamed", "upright", "rival", "town", "proposed")


def reach(stop, halts):
    """How far a person's name for a stop may reach: half the way to the nearest other stop, at most OWN metres."""
    return max(1, int(min([2 * OWN] + [metres(stop["centre"], t["centre"]) for t in halts if t is not stop]) / 2))


def collect(photos, halts, pages, story=None):
    """The doubts of a build: every stop whose printed name is not a person's, and every printed
    photograph that the model would turn another way, unless the story already turns it."""
    printed = Counter(r["number"] for p in pages for r in p["photos"])
    rows = {r["number"]: r for r in photos}
    shown = {}
    for n in sorted(printed):
        if rows[n].get("stop") is not None:
            shown.setdefault(rows[n]["stop"], []).append(n)
    found = []
    for i, s in enumerate(halts):
        if s["named"] == "person" or s.get("chapter") is None:
            continue
        first, *others = s["proposals"] or [None]
        kind = ("unnamed" if s["named"] == "unnamed" else
                "rival" if any(p["kind"] == "landmark" and p["metres"] <= SPOT for p in others) else
                "town" if first["kind"] == "settlement" else "proposed")
        found.append(dict(kind=kind, day=s["day"], order=s.get("order"), name=s["name"], start=s["start"],
                          end=s["end"], centre=s["centre"], reach=reach(s, halts), proposals=s["proposals"],
                          printed=len(shown.get(i, [])),
                          photographs=shown.get(i, [])[:3], settle="places"))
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
