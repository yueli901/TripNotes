"""The route card: the day's route between its named stops, the picture of the carousel after the first.

Each stop that a public picture may name stands where its photographs were taken, scaled to the card as
the book scales the diagram of a day, and a broken line joins the stops in order of time. It claims no
route along streets. The card draws no map and gives no position, distance or north. A place to stay is
left out, and so is every stop of the day within a stop's radius of one, so that no line leads to where
the travellers sleep: a stop named for a place to stay, a stop with a photograph that shows a hotel room
above all, its first topic, and a stop where the day began or ended at a place to stay. A day began or ended at one when its first or last
located photograph lies within a stop's radius of the first or last of a day of the trip, its own other
end included, as the travellers come back to where they sleep. The trip's first morning and its last
evening count as one too, as they may be at home. A stop without a name a public picture may print is
left out as well, and the line goes on from the stop before it to the stop after it. Consecutive stops
of one name are one mark, at the first of them. Only the busiest region of the day is drawn, as in the
book, and a day with fewer than two marks gets no card. No story key moves a stop on or off the card yet.
"""
from PIL import Image, ImageDraw

from .curate import metres
from .stops import RADIUS, measured, regions

# The card's layout in pixels: the ring of a mark, the dots of the line and their pitch, the type of a
# label, the widest a name runs and its gap from the ring, and the inset of the marks from the margins,
# which leaves a label room on one side of every mark.
RING, DOT, PITCH = 18, 4, 22
NAME, TIME, LABEL, SPACE = 46, 34, 500, 16
INSET, HEAD, FOOT = 100, 150, 150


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


def frame():
    """The box of the card that the marks stand in."""
    from .poster import GAP, MARGIN, SIZE
    top = MARGIN + 70 + GAP + HEAD
    return MARGIN + INSET, top, SIZE[0] - 2 * (MARGIN + INSET), SIZE[1] - top - MARGIN - FOOT


def bounds():
    """The part of the card that the labels stand in, between the heading and the note."""
    from .poster import MARGIN, SIZE
    return MARGIN, MARGIN + 70 + HEAD, SIZE[0] - MARGIN, SIZE[1] - MARGIN - 90


def route(halts, rows, photos, when):
    """The marks of the day's route card in order of first visit, with their names, times and places on the
    card, the line between them, and each stop left out with the reason."""
    from .curate import subject
    from .itinerary import FRAME, plan, taken
    from .poster import shown as printable
    by_number = {r["number"]: r for r in rows}
    staying = stays(when, photos)
    why = {}
    for i, s in enumerate(halts):
        end = next((e for e in staying if e["number"] in s["located"]), None)
        if s.get("name") and not printable(s["name"]):
            why[i] = "its name is a place to stay"
        elif any(subject(by_number[n]) == "hotel" for n in s["located"] + s["timed"] if n in by_number):
            why[i] = "a photograph of it shows a hotel room"
        elif end:
            why[i] = end["reason"]
    places = [halts[i]["centre"] for i in why] + [e["gps"] for e in staying]
    for i, s in enumerate(halts):
        if i in why:
            continue
        if any(metres(s["centre"], p) <= RADIUS for p in places):
            why[i] = "within a stop's radius of a place to stay"
        elif not printable(s.get("name")):
            why[i] = "it has no name to print"
    runs = []
    for i, s in enumerate(halts):
        if i in why:
            continue
        if runs and runs[-1]["name"] == s["name"]:
            last = runs[-1]
            last.update(stops=last["stops"] + [i], located=last["located"] + s["located"], timed=last["timed"] + s["timed"])
        else:
            runs.append(dict(name=s["name"], start=s["start"], centre=s["centre"], located=s["located"], timed=s["timed"], stops=[i]))
    groups = regions(runs)
    best = max(groups, key=lambda g: sum(map(taken, g))) if groups else []
    for g in groups:
        if g is not best:
            for run in g:
                why.update({i: "in another town of the day" for i in run["stops"]})
    left = [dict(stop=i, start=halts[i]["start"], reason=why[i]) for i in sorted(why)]
    x, y, w, h = frame()
    marks = plan(best, (0, 0, FRAME[2], FRAME[2] * h / w))[0] if best else []
    if len(marks) < 2:
        return dict(marks=[], hops=[], left=left, reason="fewer than two places to draw")
    k = w / FRAME[2]
    where = {id(run): n for n, m in enumerate(marks) for run in m["stops"]}
    hops = [[where[id(a)], where[id(b)]] for a, b in zip(best, best[1:]) if where[id(a)] != where[id(b)]]
    return dict(marks=[dict(x=round(x + m["x"] * k), y=round(y + m["y"] * k),
                            names=list(dict.fromkeys(run["name"] for run in m["stops"])),
                            times=[run["start"][11:16] for run in m["stops"]], stops=[i for run in m["stops"] for i in run["stops"]])
                       for m in marks], hops=hops, left=left)


def label(m):
    """The size of a mark's label: its names over its times."""
    from .poster import balanced, font
    lines = balanced(" · ".join(m["names"]), font("serif", NAME, 600), LABEL)[:2]
    wide = max([font("serif", NAME, 600).getlength(t) for t in lines] + [font("bodoni", TIME, 500).getlength(" · ".join(m["times"]))])
    return min(LABEL, round(wide)) + 4, round(len(lines) * NAME * 1.22), round(TIME * 1.4)


def spots(marks, hops, sizes, bounds):
    """Where each label stands: beside its mark, then under or over it, centred or to one side, then beside
    it flush with the top or the foot of its ring, for a mark at the head or the foot of the card whose line
    takes the only room above or below it. Each stands within the bounds, clear of the rings and the labels
    placed before it, and of the line when it can be, the widest label placed first."""
    rings = [(m["x"] - RING - 8, m["y"] - RING - 8, m["x"] + RING + 8, m["y"] + RING + 8) for m in marks]
    line = []
    for a, b in hops:
        (ax, ay), (bx, by) = (marks[a]["x"], marks[a]["y"]), (marks[b]["x"], marks[b]["y"])
        n = int(max(abs(ax - bx), abs(ay - by)) // 12)
        line += [(ax + (bx - ax) * t / n - 4, ay + (by - ay) * t / n - 4, ax + (bx - ax) * t / n + 4, ay + (by - ay) * t / n + 4)
                 for t in range(1, n)]

    def hit(box, others):
        return sum(box[0] < o[2] and o[0] < box[2] and box[1] < o[3] and o[1] < box[3] for o in others)

    placed = {}
    for i in sorted(range(len(marks)), key=lambda i: (-sizes[i][0], i)):
        x, y = marks[i]["x"], marks[i]["y"]
        w, h = sizes[i][0], sizes[i][1] + sizes[i][2]
        options = [("left", x + RING + SPACE, y - h / 2), ("right", x - RING - SPACE - w, y - h / 2)]
        for oy in (y + RING + SPACE, y - RING - SPACE - h):
            options += [("center", x - w / 2, oy), ("left", x - RING, oy), ("right", x + RING - w, oy)]
        for oy in (y - RING, y + RING - h):
            options += [("left", x + RING + SPACE, oy), ("right", x - RING - SPACE - w, oy)]

        def cost(o):
            box = (o[1], o[2], o[1] + w, o[2] + h)
            out = not (bounds[0] <= box[0] and box[2] <= bounds[2] and bounds[1] <= box[1] and box[3] <= bounds[3])
            return out, hit(box, rings + [b for _, b in placed.values()]), hit(box, line)

        align, ax, ay = min(options, key=cost)
        placed[i] = (align, (ax, ay, ax + w, ay + h))
    return placed


def dots(marks, hops, placed):
    """The centres of the line's dots, a pitch apart from ring to ring of each hop. A label that stands across
    the line, as one of its dots meets the words, leaves out every dot within a margin of them, so that no
    dot shows among its words, whole or in part. A label that stands clear leaves the line whole."""
    every = []
    for a, b in hops:
        (ax, ay), (bx, by) = (marks[a]["x"], marks[a]["y"]), (marks[b]["x"], marks[b]["y"])
        far = ((bx - ax) ** 2 + (by - ay) ** 2) ** .5
        at = RING + 2 * DOT
        while at < far - RING - DOT:
            every.append((ax + (bx - ax) * at / far, ay + (by - ay) * at / far))
            at += PITCH

    def meets(box, x, y, wide=0, tall=0):
        return box[0] - wide < x + DOT and x - DOT < box[2] + wide and box[1] - tall < y + DOT and y - DOT < box[3] + tall

    across = [box for _, box in placed.values() if any(meets(box, x, y) for x, y in every)]
    return [(x, y) for x, y in every if not any(meets(box, x, y, 8, 4) for box in across)]


def card(day, prints, design, k, total):
    """The route card, picture k of the carousel's total: the date and the page, the city over the number of
    marks and the times of the first and the last, the marks on the paper of the day joined by a line of
    dots in order of time, the first mark filled, each with its names and times, clear of the line where
    they can stand so and with no dot among them where they stand across it, as the book clears the paper
    behind such words, and the book's note that the line is no route."""
    from .itinerary import NOTE
    from .poster import GAP, MARGIN, SIZE, colour, fields, write
    drawn = day["route"]
    marks = drawn["marks"]
    picture = Image.new("RGB", SIZE, colour("paper", design))
    values = fields(day)
    write(picture, dict(text="{date:%Y.%m.%d}  {weekday}", box=[MARGIN, MARGIN, 900, 70], font="serif", weight=430, size=38,
                        tracking=2, colour="ink"), values, design)
    write(picture, dict(text=f"{k:02} / {total:02}", box=[SIZE[0] - MARGIN - 300, MARGIN, 300, 70], font="bodoni", weight=500,
                        size=34, tracking=3, align="right", colour="accent"), values, design)
    head = MARGIN + 70 + GAP
    write(picture, dict(text="{city}", box=[MARGIN, head, SIZE[0] - 2 * MARGIN, 96], font="serif", weight=600, size=84, lines=1,
                        least=48, colour="ink"), values, design)
    times = [t for m in marks for t in m["times"]]
    write(picture, dict(text=f"{len(marks)} 站  ·  {times[0]} – {max(times)}", box=[MARGIN, head + (100 if values["city"] else 0), 900, 50],
                        font="bodoni", weight=500, size=36, tracking=2, colour="accent"), values, design)
    pen = ImageDraw.Draw(picture)
    accent, paper = colour("accent", design), colour("paper", design)
    sizes = [label(m) for m in marks]
    placed = spots(marks, drawn["hops"], sizes, bounds())
    for px, py in dots(marks, drawn["hops"], placed):
        pen.ellipse((px - DOT, py - DOT, px + DOT, py + DOT), fill=accent)
    for n, m in enumerate(marks):
        pen.ellipse((m["x"] - RING, m["y"] - RING, m["x"] + RING, m["y"] + RING), outline=accent, width=6,
                    fill=accent if n == 0 else paper)
    for i, (align, (ax, ay, bx, by)) in sorted(placed.items()):
        tall = sizes[i][1]
        write(picture, dict(text=" · ".join(marks[i]["names"]), box=[round(ax), round(ay), round(bx - ax), tall], font="serif",
                            weight=600, size=NAME, lines=2, least=30, align=align, colour="ink"), {}, design)
        write(picture, dict(text=" · ".join(marks[i]["times"]), box=[round(ax), round(ay) + tall, round(bx - ax), sizes[i][2]],
                            font="bodoni", weight=500, size=TIME, tracking=2, align=align, colour="accent"), {}, design)
    write(picture, dict(text=NOTE, box=[MARGIN, SIZE[1] - MARGIN - 60, SIZE[0] - 2 * MARGIN, 60], font="serif", weight=430,
                        size=28, lines=2, colour="accent"), {}, design)
    name = f"carousel/{k:02}.jpg"
    picture.save(prints / name, quality=92, subsampling=0)
    return dict(file=name, route=[" · ".join(m["names"]) for m in marks])
