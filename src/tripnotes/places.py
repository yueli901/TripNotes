"""Names for the places where a day stopped.

A person's own names come first: the story lists them with a position. For a stop without one, the
nearest suitable entries of a GeoNames country file are proposed, and the build says which printed
names are proposals. No position leaves the machine. A country file is fetched once, by country
code alone, and read offline. GeoNames data is licensed CC BY 4.0 (https://www.geonames.org).
"""
import argparse
import csv
import io
from pathlib import Path
from urllib.request import urlopen
import zipfile

from .curate import metres
from .paths import model_dir

SOURCE = "https://download.geonames.org/export/dump/{}.zip"
LODGING = {"HTL", "GHSE", "RSRT", "HSTL", "MOTL"}
HAN = {"CN", "TW", "HK", "MO", "JP"}
OWN, SPOT, SETTLEMENT, AROUND = 300, 150, 600, 2000


def folder(models=None):
    return Path(models or model_dir()) / "places"


def fetch(code, target):
    code = code.upper()
    if not (len(code) == 2 and code.isalpha()):
        raise ValueError("Expected a two-letter country code such as PT")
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
    """Give each stop its name. A person's name within reach wins, else a close first proposal stands in.
    The other names the place file lists for a close proposal are kept: a recording may use one of them."""
    counts = dict(person=0, proposed=0, unnamed=0)
    for s in stops:
        s["proposals"] = propose(s["centre"], entries) if entries else []
        s["also"] = s["proposals"][0]["also"] if s["proposals"] and s["proposals"][0]["close"] else []
        mine = sorted((metres(s["centre"], [a, b]), label) for label, a, b, *reach in own
                      if metres(s["centre"], [a, b]) <= (reach[0] if reach else OWN))
        if mine:
            s.update(name=mine[0][1], named="person")
        elif s["proposals"] and s["proposals"][0]["close"]:
            s.update(name=s["proposals"][0]["name"], named="proposed")
        else:
            s.update(name="", named="unnamed")
        counts[s["named"]] += 1
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(prog="tripnotes places", description=(
        "Fetch the GeoNames place names of one country, used to propose names for the stops of a day."))
    parser.add_argument("country", help="two-letter country code, such as PT or CN")
    parser.add_argument("--dir", type=Path, default=model_dir(), help="model folder (default: $TRIPNOTES_MODELS or ~/.cache/tripnotes/models)")
    args = parser.parse_args(argv)
    print("Saved", fetch(args.country, folder(args.dir)))


if __name__ == "__main__":
    main()
