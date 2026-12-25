"""Names for the places where a day stopped.

A person's own names come first: the story lists them with a position. For a stop without one, the
nearest suitable entries of a GeoNames country file are proposed, and the build says which printed
names are proposals. No position leaves the machine. A country file is fetched once, by country
code alone, and read offline. GeoNames data is licensed CC BY 4.0 (https://www.geonames.org).

An OpenStreetMap extract of a country, downloaded whole by a person, gives the named features that
visits.py names the parts of a stop from: their names, categories and shapes, kept in tiles so that
a build reads only the tiles around its photographs. OpenStreetMap data is © OpenStreetMap
contributors and licensed under the ODbL (https://www.openstreetmap.org/copyright).
"""
import argparse
from collections import Counter, defaultdict
import csv
import io
from math import cos, floor, radians
from pathlib import Path
import shutil
from urllib.request import urlopen
from uuid import uuid4
import zipfile

from .curate import metres
from .paths import model_dir

SOURCE = "https://download.geonames.org/export/dump/{}.zip"
LODGING = {"HTL", "GHSE", "RSRT", "HSTL", "MOTL"}
HAN = {"CN", "TW", "HK", "MO", "JP"}
OWN, SPOT, SETTLEMENT, AROUND = 300, 150, 600, 2000
# The radius of the earth in metres, as curate.metres measures.
EARTH = 6371000
# The keys of OpenStreetMap whose named features an extract keeps, and the tiles they are kept in, a
# tenth of a degree on a side.
KEYS = ("amenity", "shop", "tourism", "historic", "leisure", "building", "railway", "public_transport", "aeroway",
        "man_made", "place", "highway", "craft", "office", "club", "natural", "waterway", "bridge")
TILE = 10


def folder(models=None):
    return Path(models or model_dir()) / "places"


def country(code):
    code = code.upper()
    if not (len(code) == 2 and code.isalpha()):
        raise ValueError("Expected a two-letter country code such as PT")
    return code


def fetch(code, target):
    code = country(code)
    target.mkdir(parents=True, exist_ok=True)
    with urlopen(SOURCE.format(code), timeout=120) as reply:
        archive = zipfile.ZipFile(io.BytesIO(reply.read()))
    (target / (code + ".txt")).write_bytes(archive.read(code + ".txt"))
    return target / (code + ".txt")


def load(source, around):
    """Entries of the country files in a folder that lie in the area of the given positions."""
    rows = []
    if not around or not Path(source).is_dir():
        return rows
    south, north = min(p[0] for p in around) - .05, max(p[0] for p in around) + .05
    west, east = min(p[1] for p in around) - .08, max(p[1] for p in around) + .08
    for path in sorted(Path(source).glob("??.txt")):
        with path.open(encoding="utf8", newline="") as f:
            for r in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
                if len(r) > 7 and r[6] != "A" and r[7] not in LODGING:
                    lat, lon = float(r[4]), float(r[5])
                    if south <= lat <= north and west <= lon <= east:
                        rows.append((local(r) if path.stem in HAN else r[1], lat, lon, r[6], r[7], r[3]))
    return rows


def local(row):
    """Where the country writes in Han characters, the name in them, if the file lists one."""
    written = [n for n in row[3].split(",") if n and all("\u4e00" <= ch <= "\u9fff" for ch in n)]
    return written[0] if written else row[1]


def propose(point, entries, count=3):
    """Names near a position, the likeliest first: a landmark at the spot, else the settlement around it.

    Only those two kinds are close enough to print. The rest are listed for a person to choose from.
    """
    lat, lon = point
    near = sorted((metres(point, [a, b]), name, kind, also) for name, a, b, kind, _, also in entries
                  if abs(a - lat) < .03 and abs(b - lon) < .05)
    near = [n for n in near if n[0] <= AROUND]
    spot = [n for n in near if n[2] != "P" and n[0] <= SPOT][:1]
    town = [n for n in near if n[2] == "P" and n[0] <= SETTLEMENT][:1]
    names = []
    for found in spot + town + [n for n in near if n not in spot + town]:
        distance, name = found[:2]
        if name not in [n["name"] for n in names]:
            names.append(dict(name=name, metres=distance, close=found in spot + town,
                              kind="settlement" if found[2] == "P" else "landmark",
                              also=sorted({a for n in near if n[1] == name for a in n[3].split(",") if a and a != name})))
    return names[:count]


def name(stops, own=(), entries=()):
    """Give each stop its name. A person's name within reach wins. A visit keeps the name its photographs
    gave it, with the names of the place file near it listed after its own for a person to choose from and
    never printed. Any other stop takes a close first proposal. The other names the place file lists for a
    close proposal are kept: a recording may use one of them."""
    counts = dict(person=0, proposed=0, unnamed=0)
    for s in stops:
        if "evidence" not in s:
            s["proposals"] = propose(s["centre"], entries) if entries else []
            s["also"] = s["proposals"][0]["also"] if s["proposals"] and s["proposals"][0]["close"] else []
        else:
            given = {p["name"] for p in s["proposals"]}
            s["proposals"] += [dict(p, close=False) for p in propose(s["centre"], entries) if p["name"] not in given]
        mine = sorted((metres(s["centre"], [a, b]), label) for label, a, b, *reach in own
                      if metres(s["centre"], [a, b]) <= (reach[0] if reach else OWN))
        if mine:
            s.update(name=mine[0][1], named="person")
        elif "evidence" in s:
            pass
        elif s["proposals"] and s["proposals"][0]["close"]:
            s.update(name=s["proposals"][0]["name"], named="proposed")
        else:
            s.update(name="", named="unnamed")
        counts[s["named"]] = counts.get(s["named"], 0) + 1
    return counts


def tiles(south, north, west, east):
    return [(i, j) for i in range(floor(south * TILE), floor(north * TILE) + 1)
            for j in range(floor(west * TILE), floor(east * TILE) + 1)]


class Tiles:
    """Features gathered into tiles, then written to a country's folder in the places folder."""

    def __init__(self):
        self.rows, self.counts = defaultdict(list), Counter()

    def add(self, ident, name, zh, kinds, shape, rings):
        """One feature: its identifier, name, name in Chinese, categories, shape and rings of positions."""
        lats, lons = [p[0] for r in rings for p in r], [p[1] for r in rings for p in r]
        row = "\t".join([ident, name, zh, ";".join(kinds), shape,
                         *(f"{v:.6f}" for v in (min(lats), max(lats), min(lons), max(lons))),
                         "|".join(" ".join(f"{a:.6f},{b:.6f}" for a, b in r) for r in rings)])
        for tile in tiles(min(lats), max(lats), min(lons), max(lons)):
            self.rows[tile].append(row)
        self.counts[shape] += 1

    def write(self, code, target):
        """Write the tiles in place of the folder the country had. Returns the folder and the count of each shape."""
        code = country(code)
        target.mkdir(parents=True, exist_ok=True)
        out, temp = target / f"osm-{code}", target / f".osm-{code}-{uuid4().hex[:10]}"
        temp.mkdir()
        for (i, j), rows in self.rows.items():
            (temp / f"{i}_{j}.tsv").write_text("\n".join(rows) + "\n", encoding="utf8")
        if out.exists():
            shutil.rmtree(out)
        temp.rename(out)
        return out, dict(self.counts)


def extract(source, code, target):
    """Keep each named feature of an OpenStreetMap extract that can name a visit, with its name, its name
    in Chinese, its categories from KEYS and its shape: a point, the line of a way or the outer rings of
    an area. A closed way is an area unless it is a street. Returns the folder written and the count of
    each shape."""
    try:
        import osmium
    except ImportError as err:
        raise ValueError("Reading an OpenStreetMap extract needs pyosmium: pip install 'tripnotes[osm]'") from err
    from .visits import wanted
    code = country(code)
    found = Tiles()

    def clean(text):
        return " ".join(str(text).split())

    def street(tags):
        return "highway" in tags and tags.get("area") != "yes"

    def keep(ident, tags, shape, rings):
        rings = [r for r in rings if r]
        kinds = [f"{k}={clean(v)}" for k in KEYS if k in tags for v in tags[k].split(";") if v.strip()]
        if clean(tags.get("name", "")) and rings and wanted(kinds, shape):
            found.add(ident, clean(tags["name"]), clean(tags.get("name:zh", "")), kinds, shape, rings)

    class Named(osmium.SimpleHandler):
        def node(self, n):
            if "name" in n.tags and n.location.valid():
                keep(f"n{n.id}", n.tags, "point", [[(n.location.lat, n.location.lon)]])

        def way(self, w):
            if "name" in w.tags and (not w.is_closed() or street(w.tags)):
                keep(f"w{w.id}", w.tags, "line", [[(p.lat, p.lon) for p in w.nodes if p.location.valid()]])

        def area(self, a):
            if "name" in a.tags and not street(a.tags):
                keep(("w" if a.from_way() else "r") + str(a.orig_id()), a.tags, "area",
                     [[(p.lat, p.lon) for p in ring if p.location.valid()] for ring in a.outer_rings()])

    Named().apply_file(str(source), locations=True, idx="flex_mem")
    if not found.counts:
        raise ValueError(f"{source} holds no named feature")
    return found.write(code, target)


def features(source, around, margin=SETTLEMENT):
    """The features of the OpenStreetMap folders in a places folder that lie in the tiles within margin
    metres of the given positions, each once, with its bounds. Where the country writes in Han
    characters the name in Chinese comes first, as for a GeoNames file. A feature's shape is read when
    rings() first asks for it."""
    source = Path(source)
    folders = sorted(source.glob("osm-??")) if source.is_dir() else []
    if not (around and folders):
        return []
    wanted = set()
    for lat, lon in around:
        north = margin / (EARTH * radians(1))
        east = min(180, north / cos(radians(lat)))
        wanted.update(tiles(lat - north, lat + north, lon - east, lon + east))
    seen = {}
    for place in folders:
        han = place.name[-2:] in HAN
        for i, j in sorted(wanted):
            path = place / f"{i}_{j}.tsv"
            if not path.is_file():
                continue
            for row in path.read_text(encoding="utf8").splitlines():
                ident, name, zh, kinds, shape, south, north, west, east, points = row.split("\t")
                if ident not in seen:
                    seen[ident] = dict(id=ident, name=zh if han and zh else name, kinds=tuple(kinds.split(";")), shape=shape,
                                       bounds=tuple(map(float, (south, north, west, east))), points=points)
    return list(seen.values())


def rings(feature):
    """The rings of a feature's shape, as lists of positions: one ring of one position for a point."""
    if "rings" not in feature:
        feature["rings"] = [[tuple(map(float, p.split(","))) for p in ring.split(" ")]
                            for ring in feature.pop("points").split("|")]
    return feature["rings"]


def main(argv=None):
    parser = argparse.ArgumentParser(prog="tripnotes places", description=(
        "Fetch the GeoNames place names of one country, used to propose names for the stops of a day, or keep "
        "the named features of an OpenStreetMap extract of it, used to name the visits within a stop."))
    parser.add_argument("country", help="two-letter country code, such as PT or CN")
    parser.add_argument("--osm", type=Path, help="an OpenStreetMap extract of the country (.osm.pbf), downloaded whole, "
                        "to read in place of fetching the GeoNames file")
    parser.add_argument("--dir", type=Path, default=model_dir(), help="model folder (default: $TRIPNOTES_MODELS or ~/.cache/tripnotes/models)")
    args = parser.parse_args(argv)
    if args.osm:
        out, counts = extract(args.osm, args.country, folder(args.dir))
        print("Saved", out, ", ".join(f"{n} {shape}s" for shape, n in sorted(counts.items())))
    else:
        print("Saved", fetch(args.country, folder(args.dir)))


if __name__ == "__main__":
    main()
