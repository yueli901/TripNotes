"""A person's corrections to the recognised words. The transcript on disk is never changed.

A correction names its recording by file name and a moment in seconds, so it finds its place again
when another recogniser cuts the same recording into other pieces. Every correction is applied, is
found already satisfied, or is reported as a conflict.
"""
from unicodedata import normalize

from .passages import TO_SIMPLIFIED

NEAR = .051


def named(path_or_name):
    """File names compare alike across systems. macOS stores an accent apart from its letter."""
    return normalize("NFC", getattr(path_or_name, "name", path_or_name))


def names(tracks):
    """Every file name a recording answers to, with its track."""
    return {named(p): t for t in tracks for p in [t["path"], *t.get("copies", [])]}


def target(rows, at):
    """The segments a correction points at: one that starts at that moment, else one that contains it."""
    return ([r for r in rows if abs(r["start"] - at) < NEAR]
            or [r for r in rows if r["start"] <= at < r["end"]])


def correct(tracks, spec):
    """Tracks with corrected rows, and a report on every correction."""
    if not spec:
        return tracks, None
    known = names(tracks)
    asked = {named(x[0]) for x in spec.get("fix", []) + spec.get("skip", [])} | {named(k) for k in spec.get("exclude", {})}
    if asked - set(known):
        raise ValueError("No recording named " + ", ".join(sorted(asked - set(known))))

    def first(name):
        return named(known[named(name)]["path"])
    fixes = [[first(f[0])] + list(f[1:]) for f in spec.get("fix", [])]
    skips = [[first(s[0])] + list(s[1:]) for s in spec.get("skip", [])]
    exclude = {first(k): v for k, v in spec.get("exclude", {}).items()}
    report = dict(applied=0, satisfied=0, unused=0, conflicts=[], skipped=0, excluded=sorted(exclude))
    out = []
    for t in tracks:
        name = named(t["path"])
        if name in exclude or t.get("excluded"):
            # A recording left out, by a person or by the trip window, takes its corrections with it.
            report["unused"] += sum(f[0] == name for f in fixes + skips)
            out.append(dict(t, rows=[], excluded=True, reason=exclude[name]) if name in exclude else t)
            continue
        rows = [dict(r) for r in t["rows"]]
        for _, at, old, new in (f for f in fixes if f[0] == name):
            found = target(rows, at)
            for r in found:
                r["text"] = TO_SIMPLIFIED.convert(r["text"])
            hits = [r for r in found if r["text"].count(old) == 1]
            if len(hits) == 1 and not any(r["text"].count(old) > 1 for r in found):
                hits[0]["text"] = hits[0]["text"].replace(old, new)
                report["applied"] += 1
            elif found and not any(old in r["text"] for r in found) and any(new in r["text"] for r in found):
                report["satisfied"] += 1
            else:
                count = sum(r["text"].count(old) for r in found)
                why = "no segment at this moment" if not found else f"found {count} times"
                report["conflicts"].append(dict(recording=name, at=at, old=old, new=new, why=why))
        for _, a, b, why in (s for s in skips if s[0] == name):
            span = [r for r in rows if a - NEAR <= r["start"] <= b + NEAR]
            if not span:
                report["conflicts"].append(dict(recording=name, at=a, old="", new="", why="skip covers no segment"))
            for r in span:
                r.update(text="", skipped=why)
            report["skipped"] += len(span)
        out.append(dict(t, rows=rows))
    return out, report
