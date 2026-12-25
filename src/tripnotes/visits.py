"""Visits within a stop, each named by the place its photographs show.

A stop is a stretch of a day spent in one area, and its photographs may show several places: a church,
a café, the market hall across the street. A visit is a run of the stop's located photographs that
show one place. A photograph shows a place when one of the topics it shows agrees with the place's
category in an OpenStreetMap extract, by the table below, and the place lies within the error that the
camera gave for the photograph's position, or holds the position inside its outline. The places drawn
inside an outline that holds the position give way to it, so a stall gives way to its market hall.
The table is written for no trip in particular. A topic without a place of its own, such as a
portrait, a sunset or a tram in the street, agrees with none, and no place to stay is ever named.

A visit takes the name of its place when its photographs agree on that place alone. Otherwise it takes
the name of the street that each of its photographs stands on, or else of the district around it, or
no name. A located photograph that shows no place joins the visit its time falls in. A visit also takes
in the photographs that show no place on either side of it, those nearer to it in time than to the next
visit, for as long as each may have been taken at its place: the place lies within the error of the
photograph's position or holds it, or the position and that of one of the visit's own photographs lie
within each other's errors, or within the one error known. The other
located photographs make stretches of their own between the visits, named the same way, and the
photographs without a position join the part their time falls in. Each part keeps what was found for
it: each photograph's topics, the error of its position and the places that agreed with it, and the
rule that named it. A position whose camera gave no error, as on a frame of a video, counts only inside
an outline.
"""
from collections import defaultdict
from datetime import datetime
from itertools import takewhile
from math import cos, hypot, radians
from pathlib import Path

from PIL import Image

from .curate import metres
from .places import EARTH, SETTLEMENT, features, rings
from .stops import centre

# A photograph shows a topic that is among its three likeliest and scores at least .20, as a page of the
# book takes a topic for an excerpt (sequence.topic_page).
SHOWN = 3, .20
FOOD = ("amenity=restaurant", "amenity=fast_food", "amenity=food_court", "amenity=cafe", "amenity=pub",
        "amenity=bar", "amenity=biergarten", "shop=deli", "shop=bakery", "shop=pastry", "shop=confectionery")
WORSHIP = ("amenity=place_of_worship", "building=church", "building=cathedral", "building=chapel",
           "building=monastery", "historic=church", "historic=monastery")
HALLS = ("historic=palace", "historic=castle", "building=palace", "tourism=museum")
# What each topic of the photo review may show, in the categories of OpenStreetMap. A value of * takes
# every value of its key. A wider list names fewer visits and names fewer of them wrongly.
TABLE = dict(
    view=("tourism=viewpoint",),
    bridge=("man_made=bridge", "bridge=*"),
    coast=("natural=beach", "natural=cliff", "natural=cape", "natural=bay", "natural=peninsula",
           "leisure=beach_resort"),
    water=("waterway=river", "waterway=canal", "waterway=dock", "natural=water", "man_made=pier",
           "leisure=marina", "amenity=ferry_terminal"),
    flight=("aeroway=aerodrome", "aeroway=terminal"),
    train=("railway=station", "railway=halt", "railway=platform", "public_transport=station"),
    church=WORSHIP,
    interior=WORSHIP + HALLS + ("amenity=theatre",),
    arches=WORSHIP + HALLS + ("historic=fort", "historic=city_gate", "historic=aqueduct"),
    plants=("leisure=park", "leisure=garden"),
    park=("leisure=park", "leisure=garden"),
    square=("place=square",),
    sky=("man_made=tower", "man_made=lighthouse", "historic=tower"),
    food=FOOD,
    dining=FOOD,
    fish=FOOD + ("shop=seafood", "shop=fish"),
    coffee=("amenity=cafe", "shop=coffee", "shop=tea", "shop=pastry", "shop=bakery", "shop=confectionery"),
    dessert=("amenity=ice_cream", "shop=ice_cream", "amenity=cafe", "amenity=restaurant", "shop=pastry",
             "shop=confectionery", "shop=bakery"),
    wine=("amenity=bar", "amenity=pub", "amenity=restaurant", "amenity=biergarten", "shop=wine", "shop=alcohol",
          "tourism=wine_cellar", "craft=winery"),
    art=("tourism=gallery", "tourism=museum", "shop=art", "amenity=arts_centre"),
    store=("shop=*", "amenity=marketplace"),
    market=("amenity=marketplace",),
    books=("shop=books", "amenity=library"))
STAY = {"tourism=hotel", "tourism=hostel", "tourism=guest_house", "tourism=motel", "tourism=apartment",
        "tourism=chalet", "tourism=camp_site", "tourism=caravan_site", "tourism=alpine_hut",
        "tourism=wilderness_hut", "building=hotel"}
# The places of OpenStreetMap that name a district, the smallest first, and the roads that name a street.
DISTRICTS = ("place=neighbourhood", "place=locality", "place=quarter", "place=suburb", "place=borough", "place=hamlet",
             "place=village", "place=town", "place=city")
STREETS = {"highway=" + v for v in ("trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
                                    "living_street", "pedestrian", "footway", "steps", "road")}
EXACT, ANY = defaultdict(set), defaultdict(set)
for _topic, _patterns in TABLE.items():
    for _pattern in _patterns:
        (ANY[_pattern[:-2]] if _pattern.endswith("=*") else EXACT[_pattern]).add(_topic)


def shown(row):
    """The topics a photograph shows."""
    return [k for rank, (k, v) in enumerate((row.get("topics") or {}).items()) if rank < SHOWN[0] and v >= SHOWN[1]]


def agreeing(kinds):
    """The topics that a feature's categories agree with."""
    return set().union(*(EXACT.get(k, set()) | ANY.get(k.split("=")[0], set()) for k in kinds))


def plane(origin):
    """Metres east and north of origin, on the plane that touches the earth there."""
    north = EARTH * radians(1)
    east = north * cos(radians(origin[0]))
    return lambda p: ((p[1] - origin[1]) * east, (p[0] - origin[0]) * north)


def edge(a, b):
    """Metres from the origin of the plane to the segment from a to b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, -(a[0] * dx + a[1] * dy) / (dx * dx + dy * dy))) if dx or dy else 0.0
    return hypot(a[0] + t * dx, a[1] + t * dy)


def holds(ring):
    """Whether a ring on the plane holds the origin, by the crossings of a ray to the east."""
    inside = False
    for a, b in zip(ring, ring[1:] + ring[:1]):
        if (a[1] > 0) != (b[1] > 0) and a[0] - a[1] * (b[0] - a[0]) / (b[1] - a[1]) > 0:
            inside = not inside
    return inside


def distance(point, feature):
    """Metres from a position to a feature: to its point, to its line, or to its outline, which is no
    distance from a position the outline holds."""
    flat = plane(point)
    shape = [[flat(p) for p in ring] for ring in rings(feature)]
    area = feature["shape"] == "area"
    if area and any(holds(r) for r in shape):
        return 0.0
    pairs = [(a, b) for r in shape for a, b in zip(r, r[1:] + (r[:1] if area else []))]
    return min(edge(a, b) for a, b in pairs) if pairs else hypot(*shape[0][0])


def close(feature, point, reach):
    """Whether a feature's bounds come within reach metres of a position."""
    south, north, west, east = feature["bounds"]
    lat = reach / (EARTH * radians(1))
    lon = min(180, lat / cos(radians(point[0])))
    return south - lat <= point[0] <= north + lat and west - lon <= point[1] <= east + lon


def within(feature, outline):
    """Whether a feature lies inside an outline: its point, or the middle of its first ring."""
    ring = rings(feature)[0]
    at = (sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))
    flat = plane(at)
    return any(holds([flat(p) for p in r]) for r in rings(outline))


def street(kinds, shape):
    return shape != "point" and not STREETS.isdisjoint(kinds)


def level(kinds):
    """How small a district is, by the order of DISTRICTS, or None for a feature that names none."""
    return min((DISTRICTS.index(k) for k in kinds if k in DISTRICTS), default=None)


def wanted(kinds, shape):
    """Whether a feature can name a part: by a category of the table, as a street or as a district."""
    return bool(agreeing(kinds)) or street(kinds, shape) or level(kinds) is not None


def usable(found):
    """The features that can name a part, each marked with the topics it agrees with, and whether it is
    a street or a district. No place to stay is kept."""
    kept = []
    for f in found:
        if STAY.isdisjoint(f["kinds"]) and wanted(f["kinds"], f["shape"]):
            f.update(topics=agreeing(f["kinds"]), district=level(f["kinds"]), street=street(f["kinds"], f["shape"]))
            kept.append(f)
    return kept


def evidence(row, error, found):
    """The places a located photograph shows, nearest first, each with its distance and the topics that
    agreed. A place drawn inside an outline that holds the position gives way to the outline."""
    point, topics, reach = row["gps"], shown(row), error or 0
    out = []
    for f in found:
        agreed = [t for t in topics if t in f["topics"]]
        if agreed and close(f, point, reach):
            d = distance(point, f)
            if d <= reach:
                out.append(dict(feature=f, metres=d, topics=agreed, holds=f["shape"] == "area" and d == 0))
    outlines = [c["feature"] for c in out if c["holds"]]
    out = [c for c in out if not any(o is not c["feature"] and within(c["feature"], o) for o in outlines)]
    return sorted(out, key=lambda c: (c["metres"], c["feature"]["name"]))


def accuracy(path):
    """The error in metres that the camera gave for a photograph's position, if it gave one."""
    from . import stills  # noqa: F401, it reads HEIF files
    try:
        with Image.open(path) as im:
            value = im.getexif().get_ifd(34853).get(31)
        value = None if value is None else float(value)
    except (OSError, ValueError, TypeError, ZeroDivisionError, AttributeError):
        return None
    return value if value is not None and value >= 0 else None


def fallback(rows, errors, found, middle):
    """The name of the street that each located photograph stands on, else of the smallest district
    around the middle of the part, the nearest of its size, else none, with the rule that gave it and
    its distance in metres."""
    common = None
    for r in rows:
        reach = errors.get(r["number"]) or 0
        here = {f["name"] for f in found if f["street"] and close(f, r["gps"], reach) and distance(r["gps"], f) <= reach}
        common = here if common is None else common & here
    if common and len(common) == 1:
        return next(iter(common)), "street", 0
    around = sorted((f["district"], distance(middle, f), f["name"]) for f in found
                    if f["district"] is not None and close(f, middle, SETTLEMENT))
    around = [a for a in around if a[1] <= SETTLEMENT]
    return (around[0][2], "district", around[0][1]) if around else ("", "unnamed", 0)


def part(stop, rows, names, seen, errors, found):
    """One visit or stretch of a stop, as a stop of its own with its name, how it was named and what was
    found for each of its photographs."""
    rows = sorted(rows, key=lambda r: (r["time"], r["number"]))
    points = [r["gps"] for r in rows]
    middle = centre(points)
    nearest = {}
    for r in rows:
        for c in seen[r["number"]]:
            name = c["feature"]["name"]
            nearest[name] = min(nearest.get(name, c["metres"]), c["metres"])
    if len(names) == 1:
        name, named, away = next(iter(names)), "shown", nearest[next(iter(names))]
    else:
        name, named, away = fallback(rows, errors, found, middle)
    kind = dict(shown="landmark", street="street", district="settlement").get(named)
    choices = sorted(names) if len(names) > 1 else []
    proposals = [dict(name=name, metres=round(away), close=True, kind=kind, also=[])] if name else []
    proposals += [dict(name=n, metres=round(nearest[n]), close=False, kind="landmark", also=[]) for n in choices if n != name]
    photographs = [dict(number=r["number"], error=errors.get(r["number"]), topics=shown(r),
                        places=[dict(name=c["feature"]["name"], id=c["feature"]["id"], kinds=list(c["feature"]["kinds"]),
                                     metres=round(c["metres"], 1), topics=c["topics"]) for c in seen[r["number"]]])
                   for r in rows]
    return dict(day=stop["day"], start=rows[0]["time"], end=rows[-1]["time"], centre=middle,
                reach=max(metres(p, middle) for p in points), located=[r["number"] for r in rows], timed=[],
                name=name, named=named, choices=choices, proposals=proposals, also=[],
                evidence=dict(rule=named, photographs=photographs))


def beside(r, visit, seen, errors):
    """Whether a located photograph may have been taken at a visit's place: the place lies within the
    error of its position or holds it, or its position and that of one of the photographs that show the
    place lie within each other's errors, or within the one error known."""
    own = errors.get(r["number"])
    shown = [q for q in visit["rows"] if seen[q["number"]]]
    places = {c["feature"]["id"]: c["feature"] for q in shown for c in seen[q["number"]]
              if c["feature"]["name"] in visit["names"]}
    if any(distance(r["gps"], f) <= (own or 0) for f in places.values()):
        return True
    flat = plane(r["gps"])
    for q in shown:
        known = [e for e in (own, errors.get(q["number"])) if e is not None]
        if known and hypot(*flat(q["gps"])) <= min(known):
            return True
    return False


def apart(a, b):
    """Seconds from one time to a later one."""
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()


def split(stop, photos, found, errors):
    """The parts of a stop in time order, each a stop of its own: the visits, each of a run of located
    photographs that agree on a place, and the stretches between them. A located photograph that shows
    no place joins the visit its time falls in. Between two visits, each takes in the photographs nearer
    to it in time, from its own end outwards, for as long as each may have been taken at its place, and
    the rest make a stretch."""
    numbers = set(stop["located"])
    located = sorted((r for r in photos if r["number"] in numbers and r.get("gps")), key=lambda r: (r["time"], r["number"]))
    seen = {r["number"]: evidence(r, errors.get(r["number"]), found) for r in located}
    visits = []
    for r in located:
        names = {c["feature"]["name"] for c in seen[r["number"]]}
        if names and visits and visits[-1]["names"] & names:
            visits[-1]["names"] &= names
            visits[-1]["rows"].append(r)
        elif names:
            visits.append(dict(names=names, rows=[r]))
    spans = [(v["rows"][0]["time"], v["rows"][-1]["time"]) for v in visits]
    gaps = defaultdict(list)
    for r in located:
        if not seen[r["number"]]:
            home = next((i for i, (a, b) in enumerate(spans) if a <= r["time"] <= b), None)
            if home is None:
                gaps[sum(b < r["time"] for _, b in spans)].append(r)
            else:
                visits[home]["rows"].append(r)
    stretches = []
    for k, rows in sorted(gaps.items()):
        before, after = (visits[k - 1] if k else None), (visits[k] if k < len(visits) else None)
        head = [r for r in rows if after is None or before is not None
                and apart(spans[k - 1][1], r["time"]) <= apart(r["time"], spans[k][0])]
        tail = rows[len(head):]
        forth = list(takewhile(lambda r: beside(r, before, seen, errors), head)) if before else []
        back = list(takewhile(lambda r: beside(r, after, seen, errors), reversed(tail))) if after else []
        if before:
            before["rows"] += forth
        if after:
            after["rows"] += back
        if rest := head[len(forth):] + tail[:len(tail) - len(back)]:
            stretches.append(rest)
    parts = [part(stop, v["rows"], v["names"], seen, errors, found) for v in visits]
    parts += [part(stop, rows, set(), seen, errors, found) for rows in stretches]
    return sorted(parts, key=lambda s: (s["start"], s["end"]))


def cut(photos, stops, places, originals=None):
    """Every stop cut into its parts, when the places folder holds an OpenStreetMap extract around the
    stops. The errors of the positions are read from the originals in their folder."""
    located = [r for r in photos if r.get("stop") is not None and r.get("gps")]
    found = usable(features(places, [r["gps"] for r in located]))
    if not found:
        return stops
    errors = {r["number"]: accuracy(Path(originals) / r["name"]) for r in located} if originals else {}
    return [p for s in stops for p in split(s, photos, found, errors)]
