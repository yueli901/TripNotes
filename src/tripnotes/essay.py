"""The order of a day's carousel as a photo essay, after Gordon Cullen's serial vision: a town seen as a
sequence of views, each of which changes from the one before.

The pick that leads the day opens the essay, and a closing view or dusk ends it: the last pick taken,
other than the lead, that shows scenery or has the topic of a sunset or the night. Between them the
other picks stand in the order that changes most from one picture to the next. A change adds four terms,
each from 0 to 1 and weighed alike: the difference in shot scale (the share of the frame that the
largest person fills), a change of kind, a change of topic, and how little the two pictures look alike
by the likeness vectors of the scan, when it has them. Every order is tried, since a day holds at most
nine picks. Of the orders that change as much, the one nearest the order taken is kept, the one with
the fewest pairs of picks swapped. A day with no pick to lead it keeps the order taken, and a day without
an ending leaves it out. The essay orders the picks and nothing else: it never brings in a photograph
the picks passed over. The story's lead sets the pick that opens it, and no story key sets the order yet.
"""
from itertools import permutations
from math import isclose

# The topics of the photo review that show the evening.
DUSK = ("sunset", "night")


def scale(p):
    """The share of the frame that the largest person of a pick fills, 0 with nobody."""
    return max(((b[2] - b[0]) * (b[3] - b[1]) for b in p.get("people") or []), default=0.0)


def closing(p):
    return p.get("kind") == "scenery" or p.get("topic") in DUSK


def change(a, b, vectors):
    """How much a picture changes from a to b: in shot scale, kind, topic and likeness."""
    step = abs(scale(a) - scale(b)) + (a.get("kind") != b.get("kind")) + (a.get("topic") != b.get("topic"))
    va, vb = vectors.get(a["number"]), vectors.get(b["number"])
    if va is not None and vb is not None:
        step += min(1.0, max(0.0, 1 - float(va @ vb)))
    return step


def swapped(line):
    """The pairs of an order that stand the other way round from the order taken."""
    return sum(a > b for i, a in enumerate(line) for b in line[i + 1:])


def order(picks, vectors=None):
    """The picks in the order of the essay, and the trace of the order: its rule, the numbers in order, the
    lead and the ending, and the change of each step, of the whole and of the order taken."""
    vectors = vectors or {}
    taken = sorted(picks, key=lambda p: (p.get("time") or "", p["number"]))
    lead = next((k for k, p in enumerate(taken) if p.get("lead")), None)
    if lead is None:
        return taken, dict(rule="time", reason="no pick leads the day", order=[p["number"] for p in taken])
    end = next((k for k in reversed(range(len(taken))) if k != lead and closing(taken[k])), None)
    steps = [[change(a, b, vectors) for b in taken] for a in taken]
    lines = [[lead, *found, *([] if end is None else [end])]
             for found in permutations(k for k in range(len(taken)) if k not in (lead, end))]
    totals = [sum(steps[a][b] for a, b in zip(line, line[1:])) for line in lines]
    top = max(totals)
    best = min((line for line, t in zip(lines, totals) if isclose(t, top)), key=swapped)
    ordered = [taken[k] for k in best]
    return ordered, dict(rule="essay", order=[p["number"] for p in ordered], lead=taken[lead]["number"],
                         ending=None if end is None else taken[end]["number"],
                         changes=[round(steps[a][b], 3) for a, b in zip(best, best[1:])], change=round(top, 3),
                         taken=round(sum(steps[k][k + 1] for k in range(len(taken) - 1)), 3))
