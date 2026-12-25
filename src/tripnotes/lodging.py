"""Where the travellers sleep, which no picture to share names or draws.

A stop is hidden when its name is a place to stay, such as a hotel or a guest house, when a photograph of
it shows a hotel room above all, its first topic, or when the day began or ended there. A day began or
ended at a place to stay when its first or last located photograph lies within a stop's radius of the
first or last of a day of the trip, its own other end included, as the travellers come back to where they
sleep. The trip's first morning and its last evening count as one too, as they may be at home. Every stop
of the day within a stop's radius of one of these is hidden with it, and so is every stop that has the
name of a stop hidden, so that no name a picture prints leads there. The posters, the carousel and the
route card see the day without the names of its hidden stops. No story key hides a stop or shows one yet.
"""
from .curate import metres
from .stops import RADIUS, measured


def ends(photos):
    """The first and the last located photograph of each day of the trip."""
    from .sequence import day
    found = {}
    for r in sorted((r for r in photos if r.get("gps") and measured(r)), key=lambda r: (r["time"], r["number"])):
        found.setdefault(day(r), []).append(r)
    return {d: (rows[0], rows[-1]) for d, rows in found.items()}


def stays(when, photos):
    """The ends of the day when at a place to stay, each as the photograph taken there and the reason."""
    found = ends(photos)
    if when not in found:
        return []
    days = sorted(found)
    others = [(d, k, found[d][k]) for d in days for k in (0, 1)]
    out = []
    for k, end in enumerate(("began", "ended")):
        r = found[when][k]
        if when == (days[0], days[-1])[k]:
            out.append(dict(number=r["number"], gps=r["gps"], reason=f"where the trip {end}, which may be the home"))
            continue
        back = sorted({q["number"] for d, j, q in others
                       if (d, j) != (when, k) and q is not r and metres(r["gps"], q["gps"]) <= RADIUS})
        if back:
            out.append(dict(number=r["number"], gps=r["gps"], back=back, reason=f"where the day {end} at a place to stay"))
    return out


def hidden(halts, rows, photos, when):
    """The stops of the day that no picture to share may name or draw, by their place in halts from 0, each
    with the reason."""
    from .curate import subject
    from .poster import shown
    by_number = {r["number"]: r for r in rows}
    staying = stays(when, photos)
    why = {}
    for i, s in enumerate(halts):
        end = next((e for e in staying if e["number"] in s["located"]), None)
        if s.get("name") and not shown(s["name"]):
            why[i] = "its name is a place to stay"
        elif any(subject(by_number[n]) == "hotel" for n in s["located"] + s["timed"] if n in by_number):
            why[i] = "a photograph of it shows a hotel room"
        elif end:
            why[i] = end["reason"]
    places = [halts[i]["centre"] for i in why] + [e["gps"] for e in staying]
    for i, s in enumerate(halts):
        if i not in why and any(metres(s["centre"], p) <= RADIUS for p in places):
            why[i] = "within a stop's radius of a place to stay"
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
