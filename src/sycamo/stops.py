"""Stops of a day, read from the positions that photographs carry.

A stop is a run of located photographs taken close to one another. A photograph without a position
joins the stop nearest in time, within a limit. The rest of the app reads only what this module
returns, so a recorded trail can later supply the stops in its place.
"""
from datetime import datetime, timedelta
from statistics import median

from .clock import ESTIMATED
from .curate import metres
from .days import day

RADIUS = 300
NEAR = timedelta(minutes=20)
FAR = 60000


def centre(points):
    return [round(median(p[0] for p in points), 6), round(median(p[1] for p in points), 6)]


def measured(row):
    return bool(row.get("time")) and row.get("clock") not in ESTIMATED


def find(photos, radius=RADIUS):
    """Stops in time order, each with its day, first and last measured time, centre and reach in metres."""
    located = sorted((r for r in photos if r.get("gps") and measured(r)), key=lambda r: (r["time"], r["number"]))
    runs = []
    for r in located:
        d = day(datetime.fromisoformat(r["time"])).isoformat()
        last = runs[-1] if runs else None
        if last and last["day"] == d and metres(r["gps"], centre(last["points"])) <= radius:
            last["points"].append(r["gps"])
            last["located"].append(r["number"])
            last["end"] = r["time"]
        else:
            runs.append(dict(day=d, start=r["time"], end=r["time"], points=[r["gps"]], located=[r["number"]]))
    return [dict(day=s["day"], start=s["start"], end=s["end"], centre=centre(s["points"]),
                 reach=max(metres(p, centre(s["points"])) for p in s["points"]), located=s["located"], timed=[])
            for s in runs]


def attach(photos, stops, near=NEAR):
    """Mark each photograph with the index of its stop: by its own position, else by its measured time."""
    spans = [(datetime.fromisoformat(s["start"]), datetime.fromisoformat(s["end"])) for s in stops]
    owner = {n: i for i, s in enumerate(stops) for n in s["located"]}
    for s in stops:
        s["timed"] = []
    for r in photos:
        r.pop("stop", None)
        if r["number"] in owner:
            r["stop"] = owner[r["number"]]
        elif spans and measured(r) and not r.get("gps"):
            t = datetime.fromisoformat(r["time"])
            gap, i = min((max(a - t, t - b, timedelta(0)), i) for i, (a, b) in enumerate(spans))
            if gap <= near:
                r["stop"] = i
                stops[i]["timed"].append(r["number"])
    return stops


def visited(photos, stops, least=2):
    """Stops with at least two photographs. One frame alone is as likely shot in passing."""
    kept = [s for s in stops if len(s["located"]) + len(s["timed"]) >= least]
    return attach(photos, kept)


def merge(photos, stops):
    """Neighbouring stops of one day that carry the same name become one stop, unless the name is only
    that of the district around them."""
    out = []
    for s in stops:
        last = out[-1] if out else None
        if (last and s.get("name") and last.get("name") == s["name"] and last["day"] == s["day"]
                and "district" not in (last.get("named"), s.get("named"))):
            bigger = last if len(last["located"]) >= len(s["located"]) else s
            reach = max(metres(bigger["centre"], other["centre"]) + other["reach"] for other in (last, s))
            last.update(end=s["end"], centre=bigger["centre"], reach=reach, located=last["located"] + s["located"])
            if "evidence" in last and "evidence" in s:
                last["evidence"] = dict(last["evidence"], photographs=last["evidence"]["photographs"] + s["evidence"]["photographs"])
        else:
            out.append(s)
    return attach(photos, out)


def regions(stops, far=FAR):
    """One day's stops cut where the travellers moved to another town, so a drawing can keep one scale."""
    groups = []
    for s in stops:
        if groups and metres(groups[-1][-1]["centre"], s["centre"]) <= far:
            groups[-1].append(s)
        else:
            groups.append([s])
    return groups
