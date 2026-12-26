"""Which stop a stretch of a day's telling is about.

People who look back on a day name its places in the order they went. Every place a recording names is
found, and the longest run of names that follows the order of the day's stops is taken as the thread
of the telling. What is said after a name on the thread belongs to that stop until the next stop is
named. A name off the thread is a look back or a comparison: it speaks for its own sentence, and what
follows is left open until the thread is picked up again. Nothing is assumed across a stop that is
never named: where the stop after this one stays unnamed, only the sentences that name this one count.
What follows the name of the day's last stop may tell of that stop or of the evening after it, so it
counts for neither and is only known to come after. Words spoken while a stop was being photographed
are left to the clock.
"""
from bisect import bisect_right
from datetime import datetime, timedelta
import re
import unicodedata

from .passages import TO_SIMPLIFIED

LIVE = timedelta(minutes=10)


def plain(text):
    """Text as it is compared: simplified Han, no accents, lower case."""
    text = unicodedata.normalize("NFKD", TO_SIMPLIFIED.convert(text))
    return re.sub(r"\s+", " ", "".join(ch for ch in text if not unicodedata.combining(ch))).casefold().strip()


def han(text):
    return sum("\u3400" <= ch <= "\u9fff" for ch in text)


def spoken(stop, said):
    """The names a recording may use for a stop: its printed name, the other names its place file lists,
    and the travellers' own words for it. Two Han letters or four Latin ones are the least that count."""
    own = {plain(n) for n in said.get(stop.get("name"), [])} if stop.get("name") else set()
    listed = {plain(n) for n in [stop.get("name") or ""] + list(stop.get("also", []))}
    return {n for n in own if len(n) >= 2} | {n for n in listed if han(n) >= 2 or (not han(n) and len(re.sub("[^a-z0-9]", "", n)) >= 4)}


def hear(rows, names):
    """Names in the order they are spoken: [row, name, stops it may mean]. A longer name hides a shorter
    one inside it, and a name may run over two rows."""
    text, starts = "", []
    for row in rows:
        part = plain(row["text"])
        if text and part and text[-1].isascii() and part[0].isascii():
            text += " "
        starts.append(len(text))
        text += part
    hits = {}
    for k, options in enumerate(names):
        for name in options:
            pattern = re.escape(name) if han(name) else "(?<![a-z0-9])" + re.escape(name) + "(?![a-z0-9])"
            for m in re.finditer(pattern, text):
                hits.setdefault((m.start(), -len(name), name), []).append(k)
    out, end = [], 0
    for (start, size, name), stops in sorted(hits.items()):
        if start >= end:
            out.append([bisect_right(starts, start) - 1, name, sorted(stops)])
            end = start - size
    return out


def thread(found):
    """For each name the stop it means on the longest run that follows the order of the stops, else None.
    Of two runs of one length, the one that has moved on further wins, so the odd name is a look back."""
    best = []
    for i, (_, _, options) in enumerate(found):
        best.append({c: max(((best[j][p][0] + 1, p, j) for j in range(i) for p in best[j] if p <= c),
                            default=(1, None, None)) for c in options})
    chosen = [None] * len(found)
    if found:
        _, i, c = max((best[i][c][0], i, c) for i in range(len(found)) for c in best[i])
        while i is not None:
            chosen[i] = c
            _, c, i = best[i][c]
    return chosen


def follow(days, tracks, stops, said=None):
    """What the spoken rows tell of, and the evidence for each day.

    A row maps to dict(stop=index, named=whether the row names it), with the name as it was spoken when
    it does. A stop of None means the day has a thread and this row is off it, and after=index marks a
    row that follows the name of the day's last stop. A row that is missing was spoken at a stop, or on a
    day without a thread.
    """
    by_id = {t["id"]: t for t in tracks}
    told, evidence = {}, []
    for d in days:
        mine = [i for i, s in enumerate(stops) if s["day"] == d["day"]]
        keys = [(e["track"], k) for e in d["entries"] for k in e["rows"]]
        if not mine or not keys:
            continue
        found = hear([by_id[t]["rows"][k] for t, k in keys], [spoken(stops[i], said or {}) for i in mine])
        path = thread(found)
        ahead = [c for c in path if c is not None]
        labels, current, sure, last, at, passed = {}, None, False, False, 0, 0
        for n, key in enumerate(keys):
            named = None
            while at < len(found) and found[at][0] == n:
                c = path[at]
                if c is None:
                    sure = last = False
                    c = min(found[at][2], key=lambda k: abs(k - (current or 0)))
                else:
                    passed += 1
                    current = c
                    onward = next((k for k in ahead[passed:] if k != c), None)
                    sure, last = onward == c + 1, onward is None and c == len(mine) - 1
                named = (c, found[at][1]) if named is None else named
                at += 1
            if named is not None:
                labels[key] = dict(stop=mine[named[0]], named=True, name=named[1])
            elif ahead:
                labels[key] = dict(stop=mine[current] if sure else None, named=False, **(dict(after=mine[current]) if last else {}))
        spans = [(datetime.fromisoformat(stops[i]["start"]) - LIVE, datetime.fromisoformat(stops[i]["end"]) + LIVE) for i in mine]
        for track, k in keys:
            t = by_id[track]
            when = t["start"] + timedelta(seconds=t["rows"][k]["start"]) if t["start"] else None
            if when and any(a <= when <= b for a, b in spans):
                labels.pop((track, k), None)
        told.update(labels)
        evidence.append(dict(
            day=d["day"], rows=len(keys), told=sum(v["stop"] is not None for v in labels.values()),
            names=[dict(track=keys[n][0], row=keys[n][1], name=name, stop=mine[c] if c is not None else None)
                   for (n, name, _), c in zip(found, path)],
            silent=[dict(stop=i, name=stops[i].get("name", ""), start=stops[i]["start"])
                    for k, i in enumerate(mine) if k not in ahead]))
    return told, evidence


def mark(told, q):
    """What an excerpt tells of: the stop it names, else what its first row tells of."""
    keys = [(q["track"], k) for k in range(q["first"], q["stop"])]
    return next((told[k] for k in keys if k in told and told[k]["named"]), told.get(keys[0]))


def halt(page):
    """The stop most photographs of a page belong to."""
    marks = [r["stop"] for r in page["photos"] if r.get("stop") is not None]
    return max(sorted(set(marks)), key=marks.count) if marks else None


def gaps(pages):
    """For each photo page at no stop, by its place in the book: the stop before it and the stop after
    it on its day."""
    out = {}
    for side, order in enumerate((range(len(pages)), range(len(pages) - 1, -1, -1))):
        latest = {}
        for n in order:
            if pages[n]["kind"] == "photos":
                at = halt(pages[n])
                if at is None:
                    out.setdefault(n, [None, None])[side] = latest.get(pages[n]["day"])
                else:
                    latest[pages[n]["day"]] = at
    return out


def turns(told, tracks, whole=None):
    """Rows before which an excerpt ends: each begins a sentence that names another stop than the one
    the recording named last. whole gives the rows of each track after which a sentence ends."""
    out = set()
    for t in tracks:
        closed = whole.get(t["id"], set()) if whole is not None else None
        last = None
        for k in range(len(t["rows"])):
            now = told.get((t["id"], k))
            if now and now["named"]:
                first = k
                while closed is not None and first and first - 1 not in closed:
                    first -= 1
                if now["stop"] != last:
                    out.add((t["id"], first))
                last = now["stop"]
    return out
