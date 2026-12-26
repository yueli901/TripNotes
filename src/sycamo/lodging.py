"""Where the travellers sleep, which no picture to share names or draws.

The travellers slept where the last located photograph of a day lies within a stop's radius of the first
of the next day, and came back to where the first or last located photograph of a day lies within a
stop's radius of the first or last of another day. A stop is hidden when its name is a place to stay, such
as a hotel or a guest house, when a photograph of it shows a hotel room above all, its first topic, or
when the day began or ended there at what may be a place to stay: where the travellers slept the night
before or that night, where another day began or ended, where the day began and ended, and on the trip's
first morning and its last evening, which may be at home. Every stop of the day within a stop's radius of
one of these is hidden with it, and so is every stop within a stop's radius of where the travellers
slept or came back to on any day of the trip, or of a place of the story whose name is a place to stay,
and every stop that has the name of a stop hidden, so that no name a picture prints leads there. A day
that only began and ended at one place, and the trip's first morning and last evening, hide stops of that
day alone, as they may be a station, a square or the home. The posters, the carousel and the route card
see the day without the names of its hidden stops. No story key hides a stop or shows one yet.
"""
from datetime import date, timedelta

from .curate import metres
from .stops import RADIUS, measured


def ends(photos):
    """The first and the last located photograph of each day of the trip."""
    from .sequence import day
    found = {}
    for r in sorted((r for r in photos if r.get("gps") and measured(r)), key=lambda r: (r["time"], r["number"])):
        found.setdefault(day(r), []).append(r)
    return {d: (rows[0], rows[-1]) for d, rows in found.items()}


def nights(photos):
    """The nights the travellers slept where a day ended and the next began, each as the date of its evening
    and the two photographs."""
    found = ends(photos)
    out = []
    for d in sorted(found):
        morning = found.get((date.fromisoformat(d) + timedelta(days=1)).isoformat())
        if morning and metres(found[d][1]["gps"], morning[0]["gps"]) <= RADIUS:
            out.append(dict(night=d, evening=found[d][1], morning=morning[0]))
    return out


def staying(photos):
    """The ends of each day of the trip at what may be a place to stay, by day, each as the photograph taken
    there, its kind, the reason and the photographs of the other ends that lie near it under back. A night
    is the kind where the travellers slept, a return where another day began or ended, a loop where only the
    day itself began and ended, and the trip the trip's first morning and last evening."""
    found = ends(photos)
    days = sorted(found)
    slept = {n["night"] for n in nights(photos)}
    others = [(d, k, found[d][k]) for d in days for k in (0, 1)]
    out = {}
    for when in days:
        eve = (date.fromisoformat(when) - timedelta(days=1)).isoformat()
        for k, end in enumerate(("began", "ended")):
            r = found[when][k]
            if when == (days[0], days[-1])[k]:
                out.setdefault(when, []).append(dict(number=r["number"], gps=r["gps"], kind="trip",
                                                     reason=f"where the trip {end}, which may be the home"))
                continue
            back = [(d, q["number"]) for d, j, q in others
                    if (d, j) != (when, k) and q is not r and metres(r["gps"], q["gps"]) <= RADIUS]
            night = (eve, when)[k]
            if night in slept:
                what = dict(kind="night", night=night,
                            reason=("where the travellers slept the night before", "where the travellers slept that night")[k])
            elif any(d != when for d, _ in back):
                what = dict(kind="return", reason="where another day began or ended")
            elif back:
                what = dict(kind="loop", reason="where the day began and ended")
            else:
                continue
            out.setdefault(when, []).append(dict(number=r["number"], gps=r["gps"], back=sorted({n for _, n in back}), **what))
    return out


def stays(when, photos):
    """The ends of the day when at what may be a place to stay, as staying gives them."""
    return staying(photos).get(when, [])


def hidden(halts, rows, photos, when, places=()):
    """The stops of the day that no picture to share may name or draw, by their place in halts from 0, each
    with the reason. photos are the trip's, and places the story's own, each as a name, a latitude and a
    longitude."""
    from .curate import subject
    from .poster import shown
    by_number = {r["number"]: r for r in rows}
    every = staying(photos)
    own = every.get(when, [])
    why = {}
    for i, s in enumerate(halts):
        end = next((e for e in own if e["number"] in s["located"]), None)
        if s.get("name") and not shown(s["name"]):
            why[i] = "its name is a place to stay"
        elif any(subject(by_number[n]) == "hotel" for n in s["located"] + s["timed"] if n in by_number):
            why[i] = "a photograph of it shows a hotel room"
        elif end:
            why[i] = end["reason"]
    near = [(p, "within a stop's radius of a place to stay") for p in [halts[i]["centre"] for i in why] + [e["gps"] for e in own]]
    near += [([a, b], "within a stop's radius of a place to stay the story names") for label, a, b, *_ in places if label and not shown(label)]
    near += [(e["gps"], f"within a stop's radius of where the travellers slept the night of {e['night']}" if e["kind"] == "night"
              else f"within a stop's radius of where the travellers came back to on {d}")
             for d, found in sorted(every.items()) for e in found if e["kind"] in ("night", "return")]
    for i, s in enumerate(halts):
        reason = None if i in why else next((text for p, text in near if metres(s["centre"], p) <= RADIUS), None)
        if reason:
            why[i] = reason
    names = {halts[i]["name"] for i in why if halts[i].get("name")}
    for i, s in enumerate(halts):
        if i not in why and s.get("name") in names:
            why[i] = "it has the name of a stop hidden"
    return why


def public(day, hide):
    """The day as its pictures to share see it: its hidden stops keep only their times and photographs,
    and no moment or pick keeps the name of one."""
    gone = {day["stops"][i].get("name") for i in hide} - {None, ""}
    return dict(day, stops=[{k: s[k] for k in ("start", "end", "located", "timed") if k in s} if i in hide else s
                            for i, s in enumerate(day["stops"])],
                moments=[dict(m, place="") if m.get("place") in gone else m for m in day["moments"]],
                picks=[dict(p, place="") if p.get("place") in gone else p for p in day["picks"]])
