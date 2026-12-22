"""A person's corrections to the recognised words. The transcript on disk is never changed.

A correction names its recording by file name and a moment in seconds, so it finds its place again
when another recogniser cuts the same recording into other pieces. Every correction is applied, is
found already satisfied, or is reported as a conflict.
"""
from .passages import TO_SIMPLIFIED

NEAR = .051


def target(rows, at):
    """The segments a correction points at: one that starts at that moment, else one that contains it."""
    return ([r for r in rows if abs(r["start"] - at) < NEAR]
            or [r for r in rows if r["start"] <= at < r["end"]])


def correct(tracks, spec):
    """Tracks with corrected rows, and a report on every correction."""
    if not spec:
        return tracks, None
    names = {t["path"].name for t in tracks}
    asked = ({f[0] for f in spec.get("fix", [])} | {s[0] for s in spec.get("skip", [])}
             | set(spec.get("exclude", {})))
    if asked - names:
        raise ValueError("No recording named " + ", ".join(sorted(asked - names)))
    report = dict(applied=0, satisfied=0, conflicts=[], skipped=0, excluded=sorted(spec.get("exclude", {})))
    out = []
    for t in tracks:
        name = t["path"].name
        if name in spec.get("exclude", {}):
            out.append(dict(t, rows=[], excluded=True, reason=spec["exclude"][name]))
            continue
        rows = [dict(r) for r in t["rows"]]
        for _, at, old, new in (f for f in spec.get("fix", []) if f[0] == name):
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
        for _, a, b, why in (s for s in spec.get("skip", []) if s[0] == name):
            span = [r for r in rows if a - NEAR <= r["start"] <= b + NEAR]
            if not span:
                report["conflicts"].append(dict(recording=name, at=a, old="", new="", why="skip covers no segment"))
            for r in span:
                r.update(text="", skipped=why)
            report["skipped"] += len(span)
        out.append(dict(t, rows=rows))
    return out, report
