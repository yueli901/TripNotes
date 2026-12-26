"""The opening of the trip and of each day: where the days went, what happened, and diagrams of the stops.

A diagram sets every stop at its true position and joins the stops in order of time with a broken
line. It claims no route along streets. A day with fewer than two places to draw gets no opening,
and the trip gets one when its stops fall on two days or more. Photo pages carry the name of their
stop in the foot.
"""
from datetime import datetime
from math import cos, radians

from reportlab.lib.colors import HexColor

from .diary import chapter_days
from .press import H, INK, PAPER, RUST, W, length
from .places import folder, load, name
from .stops import FAR, attach, find, merge, regions, visited

FRAME = (58, 150, W - 116, H - 300)
APART = 17
TRIP = 400000
STEPS = (50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 200000)
NOTE = "各点位置取自带定位的照片。虚线按时间先后连接各点，不代表实际路线。"
ELSEWHERE = "另有 {} 处在别的城市，见左页。"
BEYOND = "另有 {} 处相距太远，未画出。"
MORE = "另有 {} 处停留未列出，见右页。"
LATER = "另有 {} 天未列出。"
PLACES, EVENTS = " 等 {} 处", " 等 {} 项"
WORDS = "路 线行 程全张照片·—–"


def clock(stop):
    a, b = stop["start"][11:16], stop["end"][11:16]
    brief = (datetime.fromisoformat(stop["end"]) - datetime.fromisoformat(stop["start"])).total_seconds() < 600
    return a if brief else a + " – " + b


def taken(stop):
    return len(stop["located"]) + len(stop["timed"])


def areas(marks):
    """The name of each mark on the diagram of the whole trip.

    One mark can hold a whole city there. A mark with several places takes the city a person gave to
    more than half of its days. A city names one mark only, the one where most of its days stopped.
    Every other mark takes the name of its busiest stop.
    """
    def names(mark):
        return {s["name"] for s in mark["stops"] if s["name"]}

    def days(mark, city=None):
        return len({s["day"] for s in mark["stops"] if city in (None, s.get("city"))})

    out = [max((s for s in m["stops"] if s["name"]), key=taken, default=dict(name=""))["name"] for m in marks]
    for city in sorted({s.get("city") for m in marks for s in m["stops"]} - {"", None}):
        found = [k for k, m in enumerate(marks) if len(names(m)) > 1 and days(m, city) * 2 > days(m)]
        if found:
            out[max(found, key=lambda k: (days(marks[k], city), len(names(marks[k]))))] = city
    return out


def project(points):
    """Positions in metres east and south of their middle, on a flat sheet."""
    lat = sum(p[0] for p in points) / len(points)
    lon = sum(p[1] for p in points) / len(points)
    return [((p[1] - lon) * 111320 * cos(radians(lat)), (lat - p[0]) * 110540) for p in points]


def plan(stops, frame=FRAME):
    """Where each stop of one region sits in the frame. Stops too close to tell apart share a mark."""
    x, y, w, h = frame
    flat = project([s["centre"] for s in stops])
    east, south = [a for a, _ in flat], [b for _, b in flat]
    scale = min(w / max(max(east) - min(east), 400), h / max(max(south) - min(south), 400))
    cx, cy = (max(east) + min(east)) / 2, (max(south) + min(south)) / 2
    marks = []
    for s, (a, b) in zip(stops, flat):
        px, py = x + w / 2 + (a - cx) * scale, y + h / 2 + (b - cy) * scale
        near = next((m for m in marks if abs(m["x"] - px) < APART and abs(m["y"] - py) < APART), None)
        if near:
            near["stops"].append(s)
        else:
            marks.append(dict(x=px, y=py, stops=[s]))
    return marks, scale


def drawable(stops, far=FAR):
    """The part of some stops worth a diagram: their busiest region, if that shows more than one mark."""
    best = max(regions(stops, far), key=lambda g: sum(map(taken, g))) if stops else []
    return best if len(best) > 1 and len(plan(best)[0]) > 1 else []


def journey(stops, halt=5):
    """The stops for the diagram of a whole trip.

    A halt of a few photographs at either end, such as an airport on the way, and whatever lies beyond
    a hop of more than 400 km would shrink the trip itself to a corner, so they stay off.
    """
    groups = regions(stops)
    while groups and sum(map(taken, groups[0])) < halt:
        groups.pop(0)
    while groups and sum(map(taken, groups[-1])) < halt:
        groups.pop()
    return drawable([s for g in groups for s in g], TRIP)


def survey(photos, story, models=None, originals=None, off=()):
    """The stops of the trip with their names, and how each name came about. Marks every photograph with its stop.
    With an OpenStreetMap extract in the places folder, each stop is cut into its visits, unless "visits" is off."""
    from .visits import cut
    stops = visited(photos, attach(photos, find(photos)))
    if "visits" not in off:
        stops = attach(photos, cut(photos, stops, folder(models), originals))
    counts = name(stops, story.get("places", []), load(folder(models), [s["centre"] for s in stops]))
    merged = merge(photos, stops)
    for kind in counts:
        counts[kind] = sum(s["named"] == kind for s in merged)
    return merged, counts


def insert(pages, halts, story):
    """Pages with the trip's opening after the cover and a day page and a route page before each day
    that has stops to draw, and those days."""
    chapters = chapter_days(pages)
    by_day = {}
    for s in halts:
        by_day.setdefault(s["day"], []).append(s)
        earlier = [c for c, d in chapters.items() if d <= s["day"]]
        s["chapter"] = max(earlier) if earlier else min(chapters, default=None)
    for stops in by_day.values():
        for k, s in enumerate(stops, 1):
            s["order"] = k
    events = {d: v.get("events", []) for d, v in story.get("days", {}).items()}
    for s in halts:
        s["city"] = story.get("days", {}).get(s["day"], {}).get("city") or ""
    out, opened = [], {}
    for p in pages:
        d = chapters.get(p.get("chapter"))
        shown = drawable(by_day.get(d, []))
        if p.get("opener") and d not in opened and shown:
            stops = by_day[d]
            common = {k: p.get(k) for k in ("chapter", "title", "latin", "theme", "city")}
            out.append(dict(common, kind="day", day=d, photos=[], quotes=[], opener=True, stops=stops,
                            events=events.get(d, [])))
            out.append(dict(common, kind="route", day=d, photos=[], quotes=[], opener=False, stops=shown,
                            elsewhere=len(stops) - len(shown)))
            p["opener"] = False
            opened[d] = len(stops)
        if p["kind"] == "photos":
            names = []
            for r in p["photos"]:
                label = halts[r["stop"]]["name"] if r.get("stop") is not None else ""
                if label and label not in names:
                    names.append(label)
            if names:
                p["place"] = "  ·  ".join(names[:2])
        out.append(p)
    whole = journey([s for s in halts if s["chapter"]])
    if len({s["day"] for s in whole}) > 1:
        first = {p["chapter"]: p for p in reversed(out) if p.get("chapter")}
        rows = [dict(chapter=c, day=d, title=first[c].get("title") or "", latin=first[c].get("latin") or "",
                     names=list(dict.fromkeys(s["name"] for s in halts if s["chapter"] == c and s["name"])),
                     events=events.get(d, [])) for c, d in chapters.items()]
        out[1:1] = [dict(kind="itinerary", photos=[], quotes=[], opener=False, rows=rows),
                    dict(kind="overview", photos=[], quotes=[], opener=False, stops=whole,
                         elsewhere=sum(bool(s["chapter"]) for s in halts) - len(whole))]
    if halts and out:
        # The body face is cut down to the characters in use, so every page learns these through the first.
        text = "".join(s["name"] + s["city"] for s in halts) + "".join(e for v in events.values() for e in v)
        out[0]["glyphs"] = out[0].get("glyphs", "") + text + NOTE + ELSEWHERE + BEYOND + MORE + LATER + PLACES + EVENTS + WORDS
    return out, opened


def style(self):
    """Colours and the two display faces of the renderer in use."""
    if hasattr(self, "palette"):
        return self.palette, "B", "J"
    return dict(paper=PAPER, ink=INK, accent=RUST), "D", "I"


def face(text, script):
    return "S" if any(ord(ch) >= 0x2E80 for ch in text) else script


def figure(self, chapter):
    """A chapter's number as its opening prints it."""
    if hasattr(self, "palette"):
        from .museum import roman
        return roman(chapter)
    return f"{chapter:02}"


def runs(numbers, show=str):
    """Numbers in a row with neighbours joined, such as I–III · V."""
    spans = []
    for n in numbers:
        if spans and spans[-1][1] == n - 1:
            spans[-1][1] = n
        else:
            spans.append([n, n])
    return " · ".join(show(a) if a == b else show(a) + "–" + show(b) for a, b in spans)


def brief(names, tail, width, size, script):
    """As many of the names as fit in one row, then how many there are in all."""
    for k in range(len(names), 0, -1):
        row = " · ".join(names[:k]) + (tail.format(len(names)) if k < len(names) else "")
        if length(row, face(row, script), size) <= width:
            return row
    return names[0] if names else ""


def sheet(self, p, i, heading, beside):
    """An empty page of the opening with its heading, and the colours and faces to draw on it."""
    t, numeral, script = style(self)
    self.box(0, 0, W, H, t["paper"])
    self.folio(p, i)
    self.txt(39, 48, heading, "S", 13, t["ink"])
    self.txt(W - 39, 47, beside, script, 13, t["accent"], "right", W - 200)
    self.line(39, 63, W - 39, 63, t["accent"], .6)
    return t, numeral, script


def foot(self, p, ink):
    """The stop of a photo page, set small in its foot."""
    if p.get("place"):
        script = style(self)[2]
        self.txt(W / 2, H - 23, p["place"], face(p["place"], script), 10.5, ink, "center", W - 170)


def draw_day(self, p, i):
    t, numeral, script = style(self)
    self.box(0, 0, W, H, t["paper"])
    self.folio(p, i)
    if hasattr(self, "heading"):
        top = self.heading(p, t["ink"], t["accent"]) + 26
    else:
        self.chapter(p, False, t["accent"])
        top = 160
    row = ""
    for e in p["events"] + [None]:
        longer = row + " · " + e if row and e else e
        if e is None or (row and length(longer, "S", 12.5) > W - 124):
            self.txt(62, top, row, "S", 12.5, t["ink"])
            top += 23
            longer = e
        row = longer
    top += 22 if p["events"] else 0
    stops = p["stops"]
    room = int((H - 96 - top) // 30)
    if len(stops) > room:
        # A day with more stops than lines keeps the ones with the most photographs.
        stops = sorted(sorted(stops, key=taken, reverse=True)[:room - 1], key=lambda s: s["order"])
        self.txt(208, H - 62, MORE.format(len(p["stops"]) - len(stops)), "S", 8.4, t["accent"])
    step = max(30, min(84, (H - 96 - top) / len(stops)))
    top += max(0, (H - 96 - top - step * len(stops)) * .3)
    self.line(168, top + 4, 168, top + step * (len(stops) - 1) + 4, t["accent"], .6)
    for k, s in enumerate(stops):
        y = top + k * step + 8
        self.c.setFillColor(HexColor(t["accent"]))
        self.c.circle(168, H - y + 4, 3.4, stroke=0, fill=1)
        self.txt(152, y, clock(s), numeral, 12, t["ink"], "right")
        self.txt(186, y, str(s["order"]), numeral, 12, t["accent"])
        label = s["name"] or "—"
        font = face(label, script)
        self.txt(208, y + 1, label, font, 14 if font == "S" else 17, t["ink"], width=W - 208 - 62)
        if step >= 36:
            self.txt(208, y + 17, f"{taken(s)} 张照片", "S", 8.4, t["accent"])


def hit(box, others):
    return any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in others)


def spot(self, mark, solid, lines, t, script):
    """One mark with its names beside it: clear of everything if it can be, else over a broken line on a clear patch."""
    x, y = mark["x"], mark["y"]
    r = mark["r"]
    self.c.setFillColor(HexColor(t["accent"]))
    self.c.circle(x, H - y, r, stroke=0, fill=1)
    rows = mark["rows"]
    size = 12.5
    wide = max(length(row, face(row, script), size) for row in rows)
    tall = len(rows) * size * 1.25
    middle = min(max(x - wide / 2, 34), W - 34 - wide)
    places = []
    for lx, ly in ((x + r + 7, y - tall / 2), (x - r - 7 - wide, y - tall / 2), (middle, y + r + 6),
                   (middle, y - r - 6 - tall), (x + r + 4, y + r + 2), (x + r + 4, y - r - 2 - tall),
                   (x - r - 4 - wide, y + r + 2), (x - r - 4 - wide, y - r - 2 - tall)):
        box = (lx - 3, ly - 3, lx + wide + 3, ly + tall + 3)
        if box[0] >= 30 and box[2] <= W - 30 and box[1] >= 76 and box[3] <= H - 112 and not hit(box, solid):
            places.append((hit(box, lines), len(places), lx, ly, box))
    if places:
        crossed, _, lx, ly, box = min(places)
        solid.append(box)
        if crossed:
            self.box(box[0] + 1, box[1] + 1, box[2] - box[0] - 2, box[3] - box[1] - 2, t["paper"])
        for k, row in enumerate(rows):
            self.txt(lx, ly + size * (1 + k * 1.25) - 2.5, row, face(row, script), size, t["ink"])
        return
    self.txt(x, y + 2.6, mark["short"], "Helvetica-Bold", 6.4, t["paper"], "center")


def chart(self, stops, label, t, numeral, script):
    """Marks at the true positions of some stops, a broken line in order of time, names, a scale bar and north."""
    marks, scale = plan(stops)
    where = {id(s): m for m in marks for s in m["stops"]}
    hops = [(where[id(a)], where[id(b)]) for a, b in zip(stops, stops[1:]) if where[id(a)] is not where[id(b)]]
    c = self.c
    c.saveState()
    c.setStrokeColor(HexColor(t["ink"]))
    c.setLineWidth(.7)
    c.setDash(2.2, 3.4)
    for a, b in hops:
        c.line(a["x"], H - a["y"], b["x"], H - b["y"])
    c.restoreState()
    most = max(sum(map(taken, m["stops"])) for m in marks)
    for m in marks:
        m["r"] = 4.2 + 5.3 * (sum(map(taken, m["stops"])) / most) ** .5
        m["rows"], m["short"] = label(m)
    solid = [(m["x"] - m["r"] - 2, m["y"] - m["r"] - 2, m["x"] + m["r"] + 2, m["y"] + m["r"] + 2) for m in marks]
    lines = []
    # A label prefers a place clear of the broken lines: each line leaves a chain of small boxes.
    for a, b in hops:
        n = int(max(abs(a["x"] - b["x"]), abs(a["y"] - b["y"])) // 6)
        for k in range(1, n):
            px, py = a["x"] + (b["x"] - a["x"]) * k / n, a["y"] + (b["y"] - a["y"]) * k / n
            lines.append((px - 3, py - 3, px + 3, py + 3))
    for m in sorted(marks, key=lambda m: (-len(m["rows"]), -m["r"])):
        spot(self, m, solid, lines, t, script)
    bar = max([s for s in STEPS if s * scale <= FRAME[2] * .3] or STEPS[:1])
    y = H - 100
    self.line(58, y, 58 + bar * scale, y, t["ink"], .8)
    for x in (58, 58 + bar * scale):
        self.line(x, y - 3, x, y + 3, t["ink"], .8)
    self.txt(58, y - 8, f"{bar // 1000} km" if bar >= 1000 else f"{bar} m", numeral, 9.5, t["ink"])
    self.txt(W - 58, 92, "N", numeral, 11, t["ink"], "center")
    self.line(W - 58, 97, W - 58, 122, t["ink"], .8)
    self.line(W - 58, 97, W - 61.5, 105, t["ink"], .8)
    self.line(W - 58, 97, W - 54.5, 105, t["ink"], .8)


def draw_route(self, p, i):
    t, numeral, script = sheet(self, p, i, "路 线", p.get("latin") or self.city)
    chart(self, p["stops"], lambda m: ([f'{s["order"]}  {s["name"] or clock(s)}' for s in m["stops"]],
                                       "·".join(str(s["order"]) for s in m["stops"])), t, numeral, script)
    note = NOTE + (ELSEWHERE.format(p["elsewhere"]) if p["elsewhere"] else "")
    self.txt(58, H - 72, note, "S", 8.4, t["accent"], width=W - 116)


def draw_overview(self, p, i):
    """The whole trip on one page: each mark says which days stopped there, and where that is."""
    t, numeral, script = sheet(self, p, i, "全 程", self.city)
    marks = plan(p["stops"])[0]
    name = {id(m["stops"][0]): n for m, n in zip(marks, areas(marks))}

    def label(mark):
        days = sorted({s["chapter"] for s in mark["stops"]})
        return [(runs(days, lambda n: figure(self, n)) + "  " + name[id(mark["stops"][0])]).strip()], runs(days)

    chart(self, p["stops"], label, t, numeral, script)
    note = NOTE + (BEYOND.format(p["elsewhere"]) if p["elsewhere"] else "")
    self.txt(58, H - 72, note, "S", 8.4, t["accent"], width=W - 116)


def draw_trip(self, p, i):
    """The days of the trip in a list: number, date, titles, the places of the day and its page."""
    t, numeral, script = sheet(self, p, i, "行 程", self.city)
    rows, room = p["rows"], H - 96 - 104
    if len(rows) * 21 > room:
        rows = rows[:int(room // 21) - 1]
        self.txt(160, H - 62, LATER.format(len(p["rows"]) - len(rows)), "S", 8.4, t["accent"])
    step = min(74, room / len(rows))
    tall = step >= 46
    top = 104 + (room - step * len(rows)) * .3
    wide = W - 58 - 40 - 160
    for k, row in enumerate(rows):
        y = top + k * step
        base = y + (27 if tall else step * .5 + 5)
        self.line(58, y, W - 58, y, t["accent"], .3)
        self.txt(58, base, figure(self, row["chapter"]), numeral, 14 if tall else 11, t["accent"])
        if row["day"] != "undated":
            self.txt(112, base, row["day"][8:] + "." + row["day"][5:7], numeral, 11, t["ink"])
        number = next((j for j, r in enumerate(self.pages, 1) if r.get("opener") and r.get("chapter") == row["chapter"]), "")
        self.txt(W - 58, base, number, numeral, 13 if tall else 11, t["ink"], "right")
        x = 160
        if row["title"]:
            size = 14.5 if tall else 12
            self.txt(x, base, row["title"], "S", size, t["ink"], width=190)
            x += min(190, length(row["title"], "S", size)) + 14
        if row["latin"]:
            self.txt(x, base, row["latin"], script, 16 if tall else 12.5, t["accent"], width=W - 98 - x)
        titled = bool(row["title"] or row["latin"])
        size = 9.6 if titled else 13 if tall else 11.5
        places = (brief(row["names"], PLACES, wide, size, script) if row["names"]
                  else brief(row["events"], EVENTS, wide, size, script))
        if places and (tall or not titled):
            self.txt(160, base + (19 if titled else 0), places, face(places, script), size,
                     t["accent"] if titled else t["ink"], width=wide)
    self.line(58, top + len(rows) * step, W - 58, top + len(rows) * step, t["accent"], .3)
