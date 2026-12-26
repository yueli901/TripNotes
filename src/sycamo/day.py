"""One day of a trip: its moments, its best photographs and the posters made of them.

A day runs from three in the morning to three in the morning, as in the book. On a prepared project
its photographs go through the book's own steps: scenes, duplicates, stops and the travellers' posts.
The chosen photographs are developed as the book develops its photographs, and the posters take the
colours the book would give them. No page is composed and the book stays as it was.
"""
import argparse
from collections import Counter
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import sys
from time import perf_counter
from uuid import uuid4

import numpy as np

MOST, SHARE = 9, 3
ALIKE = .85
# A person over .09 of the frame is what a photograph shows, the share at which the book features a
# photograph for its people (curate.select), and a figure counts from .08 of the frame's height, as
# poster.guarded counts one.
SUBJECT, FIGURE = .09, .08
# Two photographs of one moment that show the same travellers within ten seconds are one shot: past it,
# the gaps between shots of the same travellers thin out.
WINDOW = 10
# The day's own rules, each with the switch of `sycamo day --disable` that turns it off. A person's own
# choices in the story file hold with any of them off.
MODULES = dict(
    travellers="know the travellers by the faces marked on the trip, which every rule below needs",
    held="hold back a photograph of someone else, or of food or things, that shows no traveller",
    shot="pass over a photograph of the travellers within ten seconds of a chosen one of their moment",
    smile="weigh what the travellers add to a photograph by how happy their faces read",
    lead="let the best pick of a happy traveller or of an empty view lead the day",
    food="gather the photographs of food that show no traveller on the day's food page",
    visits="cut each stop into visits named by the places their photographs show, from an OpenStreetMap extract",
    essay="order the carousel as a photo essay: the lead first, the picks that change most from one to the next, a closing view or dusk last",
    route="draw the day's route between its named stops after the carousel's first picture, leaving out any place to stay",
    video="make the day's video: the cover and the carousel, a Live Photo or a frame of a clip playing its movie with its sound",
    motion="in the video, move each still photograph slowly towards the faces in it that come back across the trip, or back from its middle when it has none, and dissolve each picture into the next",
    live="make each picture of the carousel that shows a photograph a Live Photo of the share, which plays its movie as the video does, or its slow move",
    looks="draw the carousel again in every look of looks/, the same pages in one frame each with the ground, type and page number of the look")
# The rules of MODULES that stay off unless a person turns them on with `sycamo day --enable`: the photo essay,
# until its order is measured against the order taken.
ASKED = ("essay",)


def likeness(r, others, vectors):
    """How much r looks like the closest of others, by the vectors of the scan, and which one that is."""
    v = vectors.get(r["number"])
    found = [(float(v @ vectors[o["number"]]), o["number"]) for o in others
             if v is not None and o is not r and o["number"] in vectors]
    return max(found, default=(None, None))


def seen(r, party):
    """What a photograph shows of the travellers, the members of party, by the faces taken for them.

    Its subject is its largest figure when that is over SUBJECT of the frame: a traveller when a face
    taken for a member lies in it, and otherwise someone else. It is held back when its subject is
    someone else and no traveller's face shows, or when food or things are what it shows most and no
    traveller's face shows. The travellers add to it what the book's score gives the largest person and
    up to two faces, counted for them alone, times the mean probability that their faces read as happy,
    and all of it when none of their faces shows. It may lead the day when it shows a view or people,
    its subject is not someone else and every traveller's face in it reads as happy and was marked or
    taken strictly, or when it is a view with no traveller's face and no subject."""
    from .insight import FEELINGS
    happy = FEELINGS.index("happy")
    faces, looks = r.get("faces", []), r.get("looks", [])
    mine = [m for m in r.get("members", []) if m[1] in party]

    def whose(b):
        inner = [m for m in mine if b[0] <= (faces[m[0]][0] + faces[m[0]][2]) / 2 <= b[2] and b[1] <= (faces[m[0]][1] + faces[m[0]][3]) / 2 <= b[3]]
        return next((m[1] for m in inner if m[2] != "loose"), inner[0][1] if inner else None)

    figures = [((b[2] - b[0]) * (b[3] - b[1]) * b[4], whose(b)) for b in r.get("people", []) if b[3] - b[1] >= FIGURE]
    largest = max(figures, key=lambda f: f[0], default=None)
    subject = None if not largest or largest[0] <= SUBJECT else "traveller" if largest[1] else "someone else"
    kinds = r.get("kinds") or {}
    kind = max(kinds, key=kinds.get) if kinds else None
    held = ("its subject is not a traveller" if subject == "someone else" and not mine
            else f"it shows {kind} and no traveller" if kind in ("food", "things") and not mine else None)
    glad = bool(mine) and all(m[2] != "loose" and int(np.argmax(looks[m[0]]["feelings"])) == happy for m in mine)
    lead = (glad and subject != "someone else" and kind in ("scenery", "people")) or (not mine and subject is None and kind == "scenery")
    travel = max((a for a, who in figures if who), default=0)
    return dict(travellers=sorted({m[1] for m in mine}), kind=kind, subject=subject, held=held, lead=lead,
                smile=float(np.mean([looks[m[0]]["feelings"][happy] for m in mine])) if mine else 1.,
                credit=min(1.1, 2.5 * travel) + .42 * min(2, len(mine)))


def story_digest(story, when):
    """What a day reads of the story, to tell whether a later story could change it: every key, with only
    the day's own entry under days, so that another day's title or theme leaves it as it was made."""
    own = dict(story, days={d: v for d, v in story.get("days", {}).items() if d == when})
    return hashlib.sha256(json.dumps(own, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def scan_digest(scan):
    """What a day reads of the trip's scan, given as the bytes of its photos.private.json, to tell whether a
    later prepare could change it. It is the whole scan, since where the travellers slept on any day may hide
    a stop of this one."""
    return hashlib.sha256(scan).hexdigest()[:16]


def picks(rows, story, shown, vectors, most=MOST, share=SHARE, score=None, party=(), off=(), listed=()):
    """The best photographs of a day in the order they were taken, each with the rule that chose it,
    and every other candidate with the reason it was passed over. One pick leads the day's posters.

    A person's own choice comes first: a photograph to lead the day, the cover, a featured or kept
    photograph, or one a traveller showed in a post. Then the best of the others by the score the book
    chooses frames by, while each looks like none already chosen and its moment holds fewer than share,
    up to most. A day of fewer different photographs gives fewer. Without the vectors of a scan with
    models nothing tells that two photographs differ, so a moment gives one photograph.

    With party, the members whose faces were found on the trip, a photograph scores how well it is made
    with what the travellers add to it, as seen tells, and one seen holds back stays out. So does one
    that shows the same travellers as a chosen photograph of its moment within WINDOW seconds. The best
    pick that may lead the day leads it. Without party, only a photograph the person chose to lead does.
    off names the rules of MODULES that are switched off. listed, the numbers of the photographs a person set
    as the day's picks under its own entry of the story, makes them the picks, and every other photograph
    is passed over for them.
    """
    from .curate import merit, subject
    omitted = {int(n) for n in story.get("omit", {})}
    listed = {int(n) for n in listed}
    candidates = [r for r in rows if "file" in r and r["number"] not in omitted]
    by_number = {r["number"]: r for r in candidates}
    x = {n: seen(r, party) for n, r in by_number.items()} if party else {}
    if not score:
        def score(r):
            if not party:
                return merit(r)
            v = x[r["number"]]
            return (r["quality"] - min(1.1, 2.5 * r["human_share"]) - 2.2 * r["highlights"] + .19 * (r.get("aesthetic", 5) - 5)
                    + v["credit"] * (1 if "smile" in off else v["smile"]))

    def own(r):
        n = r["number"]
        if listed and n not in listed:
            return None
        return ("lead" if n in story.get("lead", []) else "cover" if n == story.get("cover")
                else "featured" if n in story.get("feature", []) else "kept" if n in story.get("keep", [])
                else "posted" if r["sha256"] in shown else "chosen" if listed else None)

    def near(r):
        found, like = likeness(r, [by_number[c] for c in chosen], vectors)
        return (found, like) if found is not None and found >= ALIKE else None

    def shot(r):
        n = r["number"]
        if not x[n]["travellers"] or not r.get("time"):
            return None
        at = datetime.fromisoformat(r["time"])
        gaps = [(c, abs((at - datetime.fromisoformat(by_number[c]["time"])).total_seconds())) for c in chosen
                if by_number[c]["scene"] == r["scene"] and x[c]["travellers"] == x[n]["travellers"] and by_number[c].get("time")]
        return next(((c, gap) for c, gap in gaps if gap <= WINDOW), None)

    order = ("lead", "cover", "featured", "kept", "posted", "chosen")
    chosen, passed = {}, {}
    mine = sorted((r for r in candidates if own(r)), key=lambda r: (order.index(own(r)), -score(r), r["number"]))
    for r in mine + sorted((r for r in candidates if not own(r)), key=lambda r: (-score(r), r["number"])):
        n, found = r["number"], near(r)
        held = sum(by_number[c]["scene"] == r["scene"] for c in chosen)
        if listed and n not in listed:
            passed[n] = dict(reason="the day lists its own picks")
        elif party and x[n]["held"] and not own(r) and "held" not in off:
            passed[n] = dict(reason=x[n]["held"])
        elif len(chosen) >= most:
            passed[n] = dict(reason="the day is full")
        elif own(r):
            chosen[n] = own(r)
        elif found:
            passed[n] = dict(reason="looks like a chosen photograph", like=found[1], likeness=round(found[0], 3))
        elif party and "shot" not in off and (same := shot(r)):
            passed[n] = dict(reason="one shot with a chosen photograph", like=same[0], seconds=same[1])
        elif held >= (share if vectors else 1):
            passed[n] = dict(reason="its moment holds enough chosen photographs", held=held)
        else:
            chosen[n] = "best of the rest"
    keyed = [n for n, rule in chosen.items() if rule == "lead"]
    lead = keyed[0] if keyed else max((n for n in chosen if party and x[n]["lead"] and "lead" not in off),
                                      key=lambda n: (score(by_number[n]), -n), default=None)

    def evidence(n):
        v = x.get(n)
        return {} if v is None else dict(travellers=v["travellers"], kind=v["kind"], subject=v["subject"],
                                          smile=round(v["smile"], 3), credit=round(v["credit"], 3))

    def entry(n, rule):
        r = by_number[n]
        group = sorted((k for k in by_number if by_number[k]["scene"] == r["scene"]), key=lambda k: (-score(by_number[k]), k))
        found, like = likeness(r, [by_number[c] for c in chosen], vectors)
        return dict(number=n, name=r["name"], sha256=r["sha256"], time=r.get("time"), rule=rule, lead=n == lead,
                    score=round(score(r), 3), rank=group.index(n) + 1, of=len(group), topic=subject(r),
                    aesthetic=r.get("aesthetic"), quality=r["quality"], highlights=r["highlights"],
                    people=r.get("people", []), recurring=r.get("recurring", []),
                    like=like, likeness=None if found is None else round(found, 3), **evidence(n))

    timed = sorted(chosen.items(), key=lambda c: (by_number[c[0]].get("time") or "", c[0]))
    return ([entry(n, rule) for n, rule in timed],
            [dict(number=n, sha256=by_number[n]["sha256"], time=by_number[n].get("time"), score=round(score(by_number[n]), 3), **why, **evidence(n))
             for n, why in sorted(passed.items())])


def food(chosen, passed, rows, story, vectors, most=MOST, share=SHARE, off=()):
    """The photographs of the day's food page, best first, and why each other photograph held back for
    its food stays off it. The page belongs to the share alone, and the album keeps food in time order.

    The page gathers the photographs passed over that show food and no traveller, best first by
    the score of the picks and as the picks are gathered: while each shows no person, a face or a figure
    a cut keeps whole, looks like none already on the page and its moment holds fewer than share there,
    up to most, unless off holds food. A photograph of the day that the story's food sets true goes on the
    page first, and one it sets false stays off."""
    from .poster import guarded
    said = {int(n): bool(v) for n, v in story.get("food", {}).items()}
    scored = {p["number"]: p for p in chosen + passed}
    by_number = {r["number"]: r for r in rows if r["number"] in scored}
    plates = [] if "food" in off else [p for p in passed if p.get("kind") == "food" and p.get("subject") != "someone else" and p.get("travellers") == []]
    mine = sorted((p for p in scored.values() if said.get(p["number"])), key=lambda p: (-p["score"], p["number"]))
    page, left = [], [dict(number=p["number"], reason="a person keeps it off the page") for p in plates if said.get(p["number"]) is False]
    for p in mine + sorted((p for p in plates if p["number"] not in said), key=lambda p: (-p["score"], p["number"])):
        n = p["number"]
        found, like = likeness(by_number[n], [by_number[q["number"]] for q in page], vectors)
        held = sum(by_number[q["number"]]["scene"] == by_number[n]["scene"] for q in page)
        if len(page) >= most:
            left.append(dict(number=n, reason="the page is full"))
        elif said.get(n):
            page.append(dict(number=n, rule="food", score=p["score"]))
        elif guarded(by_number[n]):
            left.append(dict(number=n, reason="it shows a person"))
        elif found is not None and found >= ALIKE:
            left.append(dict(number=n, reason="looks like a photograph on the page", like=like, likeness=round(found, 3)))
        elif held >= (share if vectors else 1):
            left.append(dict(number=n, reason="its moment holds enough photographs on the page", held=held))
        else:
            page.append(dict(number=n, rule="held food", score=p["score"]))
    return page, sorted(left, key=lambda e: e["number"])


def moments(rows, halts, notes, spans, chosen):
    """The scenes of a day in order, each with its times, its stop, its photographs, who took them and
    the posts that tell of it. A post about the whole day belongs to no moment. A moment is known by the
    identifier of the photograph that opens it, which holds when another moment is split or joined."""
    from .curate import representative
    from .record import device
    from .trace import carrier
    groups = {}
    for r in rows:
        if "scene" in r:
            groups.setdefault(r["scene"], []).append(r)
    by_number = {r["number"]: r for r in rows if "file" in r}
    picked = {p["number"] for p in chosen}
    found = []
    for k, scene in enumerate(sorted(groups), 1):
        members = groups[scene]
        opener = min(members, key=lambda r: (r.get("time") is None, r.get("time") or "", r["number"]))
        times = sorted(r["time"] for r in members if r.get("time"))
        kept = [r["number"] for r in members if "file" in r]
        stops = Counter(r["stop"] for r in members if r.get("stop") is not None)
        stop = stops.most_common(1)[0][0] if stops else None
        found.append(dict(moment=k, id=opener["sha256"], start=times[0] if times else None, end=times[-1] if times else None, stop=stop,
                          place=halts[stop]["name"] if stop is not None else "",
                          photographs=[r["number"] for r in members], candidates=kept,
                          duplicates=sum("duplicate" in r for r in members), set_aside=sum("omitted" in r for r in members),
                          representative=representative(kept, by_number) if kept else None,
                          picks=[n for n in kept if n in picked], devices=sorted({device(r) for r in members}),
                          carriers=sorted({w for r in members for w in [carrier(spans.get(device(r)), r.get("time"))] if w}),
                          posts=[]))
    for n in notes:
        if n["by"] == "day":
            continue
        at = datetime.fromisoformat(n["at"])
        timed = [m for m in found if m["start"] and datetime.fromisoformat(m["start"]) <= at]
        inside = [m for m in timed if at <= datetime.fromisoformat(m["end"])]
        home = (inside or timed or [None])[-1]
        if home:
            home["posts"].append(n["id"])
    return found


def counts(rows, found, chosen, notes, halts):
    return dict(photographs=len(rows), candidates=sum("file" in r for r in rows),
                duplicates=sum("duplicate" in r for r in rows), set_aside=sum("omitted" in r for r in rows),
                moments=len(found), picks=len(chosen), posts=len(notes), stops=len(halts))


def make(root, when, out=None, member=None, only=None, off=(), on=()):
    """Write the outputs of one day of a prepared project into out, or else into the project's days folder.

    The day is seen by the whole trip, or by member, who also sees the posts kept for their own eyes. A post
    seen by its author alone never makes a photograph count as shown to the trip. only names the posters
    to make, all of them by default, off the rules of MODULES to switch off, and on those of ASKED to switch on."""
    from . import __version__
    from . import posts as sent
    from .book import prepare
    from .curate import choose, features, measure
    from .develop import develop
    from .essay import order
    from .itinerary import survey
    from .lodging import hidden, public
    from .looks import dress, looks, passed_over, previews
    from .poster import BASE, render, templates
    from .project import latest, locked, settings
    from .record import carriers, device
    from .routecard import route
    from .sequence import day as day_of
    from .steps import Watch
    from .stills import exposure
    from .store import Store
    started, begun = perf_counter(), datetime.now(timezone.utc)
    off = sorted((set(ASKED) - set(on)) | set(off))
    root = root.resolve()
    token = json.loads((root / "project.private.json").read_text(encoding="utf8"))["id"]
    work = root / "work"
    folder = work / "stills"
    marker = work / ".sycamo"
    if work.is_symlink() or not marker.is_file() or marker.read_text() != token or not (folder / "photos.private.json").is_file():
        raise ValueError("Run prepare or make first")
    target = (out.resolve() if out else root / "days" / when.isoformat())
    if member and root / "days" in (target, *target.parents):
        raise ValueError("A member's own view of a day goes into a folder of its own, given by --out, outside the project's days folder, "
                         "which the household service shows every device")
    if out and target.exists():
        raise ValueError(f"{out} exists")
    if work in target.parents or target == work or root / "book" in (target, *target.parents):
        raise ValueError("Keep the outputs of a day outside work and book")
    templates(only)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = target.with_name("." + target.name + "-" + uuid4().hex[:10])
    with locked(root):
        temp.mkdir(mode=0o700)
        try:
            args = argparse.Namespace(**dict(settings(root), stills=folder, trip=root / "trip"))
            story = json.loads(latest(root).read_text(encoding="utf8"))
            read = story_digest(story, when.isoformat())
            members = sent.members(story)
            if member and member not in (members or {}):
                raise ValueError(f"{member} is not a member of the trip")
            store = Store(root / "store")
            scanned = scan_digest((folder / "photos.private.json").read_bytes())
            photos, story = prepare(args, folder, story, Watch(), cached=True, store=store)
            rows = [r for r in photos if day_of(r) == when.isoformat()]
            if not rows:
                raise ValueError(f"The project has no photograph of {when.isoformat()}")
            accepted = sent.read(args.trip)
            notes, fates = sent.place(sent.state(accepted), members, photos, args.zone, "recap" not in args.disable)
            fates = [f for f in fates if f["visible"] == "trip" or f["author"] == member]
            shown = sent.shown(fates)
            choose(rows, folder, story, shown, store)
            for r in rows:
                if "file" in r and "quality" not in r:
                    measure(folder, r)
            halts, _ = survey(rows, story, args.models, args.photos, [*off, *(getattr(args, "disable", None) or [])])
            seen = {f["id"]: f["visible"] for f in fates}
            notes = [dict(n, visible=seen[n["id"]]) for n in notes if n["id"] in seen and n["day"] == when.isoformat()]
            spans = carriers(story.get("carriers") or {}, {device(s) for r in photos for s in r.get("sources", [r])}, members)
            party = [] if "travellers" in off else sorted({m[1] for r in photos for m in r.get("members", []) if m[1]})
            vectors = features(folder)
            told = story.get("days", {}).get(when.isoformat(), {})
            chosen, passed = picks(rows, story, shown, vectors, party=party, off=off, listed=told.get("picks", []))
            plates, left = food(chosen, passed, rows, story, vectors, off=off)
            found = moments(rows, halts, notes, spans, chosen)
            for m in found:
                for p in chosen:
                    if p["number"] in m["picks"]:
                        p.update(moment=m["moment"], place=m["place"])
            said = {str(n): " ".join(v.split()) for n, v in (told.get("captions") or {}).items() if isinstance(v, str)}
            for p in chosen:
                if said.get(str(p["number"])):
                    p["caption"] = said[str(p["number"])]
            by_number = {r["number"]: r for r in rows}
            selected = [by_number[p["number"]] for p in chosen]
            # Copies taken before the picks develop, so that a photograph of the food page keeps its still
            # for the route and is developed apart from the picks, whose light develop matches in a scene.
            cooked = [dict(by_number[p["number"]]) for p in plates]
            develop(selected, args.photos, folder, temp / "develop", story, args.disable, store=store)
            (temp / "picks").mkdir()
            for k, (p, r) in enumerate(zip(chosen, selected), 1):
                p["print"] = f"picks/{k:02}.jpg"
                shutil.copyfile(temp / "develop" / r["file"], temp / p["print"])
                p.update({key: r[key] for key in ("width", "height", "people", "faces", "development") if key in r})
                p["exif"] = exposure(Path(args.photos) / r["name"])
            shutil.rmtree(temp / "develop")
            if cooked:
                develop(cooked, args.photos, folder, temp / "develop", story, args.disable, store=store)
                (temp / "food").mkdir()
                for k, (p, r) in enumerate(zip(plates, cooked), 1):
                    p.update(name=r["name"], sha256=r["sha256"], time=r.get("time"), print=f"food/{k:02}.jpg")
                    shutil.copyfile(temp / "develop" / r["file"], temp / p["print"])
                    p.update({key: r[key] for key in ("width", "height", "people", "faces", "development") if key in r})
                shutil.rmtree(temp / "develop")
            window = story.get("window")
            dated = sorted({day_of(r) for r in photos if r.get("time")})
            issue = ((when - date.fromisoformat(window[0])).days + 1 if window
                     else dated.index(when.isoformat()) + 1 if when.isoformat() in dated else None)
            spec = story.get("theme", "auto" if args.insights else "catalogue")
            if spec == "auto":
                from .palette import derive
                design = derive(folder, selected={p["number"] for p in chosen} or None)[0]
            else:
                from .themes import resolve
                design = resolve(spec)
            essay = None if "essay" in off else order(chosen, vectors)[1]
            hide = hidden(halts, rows, photos, when.isoformat(), story.get("places", []))
            drawn = None if "route" in off else route(halts, hide)
            day = dict(date=when.isoformat(), project=token, member=member, issue=issue, title=told.get("title"), latin=told.get("latin"),
                       city=told.get("city") or args.city, events=told.get("events", []), design=design,
                       stops=[{k: s[k] for k in ("start", "end", "name", "named", "located", "timed", "choices", "evidence")
                               if k in s} for s in halts],
                       hidden=[dict(stop=i, start=halts[i]["start"], reason=why) for i, why in sorted(hide.items())],
                       moments=found, picks=chosen, passed=passed, food=dict(photos=plates, left=left), essay=essay, route=drawn, posts=notes,
                       counts=counts(rows, found, chosen, notes, halts), off=sorted(off), on=sorted(set(ASKED) - set(off)), story=read,
                       scan=scanned)
            shown = public(day, hide)
            day["posters"], day["carousel"] = render(shown, temp, design, folder, {r["number"]: r for r in rows}, only)
            # "原图" is the carousel itself, whose pages are Live Photos as the day is made.
            day["looks"] = [dict(id="original", name="原图", files=[c["file"] for c in day["carousel"]])]
            if "looks" not in off:
                day["looks"] += [dict(id=t["id"], version=t["version"], name=t["name"], files=dress(t, shown, temp, {**BASE, **design}, day["carousel"]))
                                 for t in looks()]
            previews(temp, [p["file"] for p in day["posters"] if "file" in p] + [f for look in day["looks"] for f in look["files"]])
            passed_over(temp, folder, passed, by_number)
            day["previews"] = "small"
            if "video" not in off:
                from .video import film
                day["video"] = film(day, temp, Path(args.photos), {r["number"]: r for r in rows}, moving="motion" not in off)
            if "live" not in off:
                from .video import lives
                made = lives(day, temp, Path(args.photos), {r["number"]: r for r in rows}, moving="motion" not in off)
                for entry in day["carousel"]:
                    if entry["file"] in made:
                        entry["live"] = made[entry["file"]]
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
            day["made"] = dict(version=__version__, started=begun.isoformat(), finished=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               seconds=round(perf_counter() - started, 1), peak_memory=peak,
                               cores=len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count())
            (temp / "day.private.json").write_text(json.dumps(day, ensure_ascii=False, indent=2, default=str), encoding="utf8")
            if target.exists():
                old = target.with_name("." + target.name + "-old-" + uuid4().hex[:10])
                target.rename(old)
                temp.rename(target)
                shutil.rmtree(old)
            else:
                temp.rename(target)
        finally:
            if temp.exists():
                shutil.rmtree(temp)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sycamo day", description=__doc__.split("\n\n")[0])
    parser.add_argument("project", type=Path, help="project folder, after prepare or make")
    parser.add_argument("date", type=date.fromisoformat, help="the day, such as 2025-12-03")
    parser.add_argument("--out", type=Path, help="new folder for the outputs (default: PROJECT/days/DATE)")
    parser.add_argument("--member", help="the member who sees the day, with the posts kept for their own eyes, into the folder of --out "
                                         "(default: the whole trip)")
    parser.add_argument("--templates", help="the posters to make, such as magazine,frames (default: all)")
    parser.add_argument("--disable", action="append", choices=list(MODULES), default=[],
                        help="switch off one of the day's rules, as docs/day.md describes them. Repeatable")
    parser.add_argument("--enable", action="append", choices=list(ASKED), default=[],
                        help="switch on a rule that is off unless asked for: the photo essay. Repeatable")
    args = parser.parse_args(argv)
    only = [t.strip() for t in args.templates.split(",") if t.strip()] if args.templates else None
    print("Ready", make(args.project, args.date, args.out, args.member, only, args.disable, args.enable), flush=True)


if __name__ == "__main__":
    main()
