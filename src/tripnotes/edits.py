"""Edits made in Photos, each read in place of the files it stands in for: the original it edits and its
earlier edits, in its folder, and a copy of one of them anywhere among the photographs."""
import re
from pathlib import Path

# Apple names an edited copy IMG_E1234 beside IMG_1234. The phone names an edit so, or with _E after an
# original named another way, and adds the time the edit was last changed, in UTC, after a tilde.
APPLE = re.compile(r"(.*_)E(\d+)(?:~(\d{8}T\d{6}))?")
OTHER = re.compile(r"(.+)_E(?:~(\d{8}T\d{6}))?")


def edit(stem):
    """The stem of the original that a file of this stem edits and the time the edit was last changed, empty
    when the name gives none, or None for a file that is no edit."""
    found = APPLE.fullmatch(stem)
    if found:
        return found[1] + found[2], found[3] or ""
    found = OTHER.fullmatch(stem)
    return (found[1], found[2] or "") if found else None


def replaced(names):
    """The files among names, all stills or all movies of one folder, that an edit stands in for, each with
    the edit: the original it edits and its earlier edits. The edit changed last stands."""
    edits = {}
    for name in names:
        found = edit(Path(name).stem)
        if found:
            edits.setdefault(found[0], []).append((found[1], name))
    last = {stem: max(versions)[1] for stem, versions in edits.items()}
    out = {}
    for name in names:
        found = edit(Path(name).stem)
        stem = found[0] if found else Path(name).stem
        if stem in last and last[stem] != name:
            out[name] = last[stem]
    return out


def ordered(paths, edited):
    """paths, in their order, without those an edit stands in for as edited says, each edit in the place of
    the first of the files it stands in for."""
    named = {p.name: p for p in paths}
    out, seen = [], set()
    for p in paths:
        name = edited.get(p.name, p.name)
        if name not in seen:
            seen.add(name)
            out.append(named[name])
    return out


def standing(rows):
    """rows without a copy of a file that an edit among them stands in for, which joins the files the edit
    replaces."""
    stand = {s["sha256"]: r for r in rows for s in r.get("replaces", [])}
    kept = []
    for r in rows:
        by = stand.get(r["sha256"], r)
        if by is r:
            kept.append(r)
        else:
            by["replaces"].append({k: r[k] for k in ("roll", "name", "sha256") if k in r})
    return kept


def given(said, row):
    """The time a person gave the photograph of row, or a file its edit stands in for, or None."""
    return next((said[h] for h in [row["sha256"], *(s["sha256"] for s in row.get("replaces", []))] if h in (said or {})), None)
