"""What the travellers of a trip send: posts, each kept as it arrived.

A post is what one member of the trip adds to it: words typed on the way, the photographs the words are
about, or both, with the time of writing and its offset. A post may say which day, moment, photograph or
other post it tells of, who may see it (everyone in the trip, or the author alone) and whether it goes
into the book. A post kept out of the book is a memo, and a post about a memo stays out too unless its
author says otherwise.

Each accepted post is one file under trip/posts, numbered in the order of arrival. The same post sent
again, with the same identifier and the same contents, gets the receipt it got the first time. An author
corrects or withdraws a post with a later post, so no file is ever changed. No build writes there.
"""
import argparse
from contextlib import contextmanager
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import re
import time
from zoneinfo import ZoneInfo

from .days import day as book_day
from .recap import refer

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
SHA = re.compile(r"[0-9a-f]{64}")
CONTENT = ("text", "photos", "about", "visible", "book")
FIELDS = {"id", "author", "at", "corrects", "withdraws", *CONTENT}
ABOUT = ("day", "moment", "photo", "post")
SEEN = ("trip", "author")


def members(story):
    """The members of a trip by identifier, each with the name the book prints."""
    found = story.get("members") or {}
    if not isinstance(found, dict) or not all(isinstance(k, str) and NAME.fullmatch(k) and isinstance(v, str) and v.strip()
                                              for k, v in found.items()):
        raise ValueError("Give the members of a trip as identifiers, each with the name the book prints")
    return found


@contextmanager
def lock(folder):
    """Posts are kept one at a time. A build never takes this lock, so a post never waits for one."""
    (folder / "posts").mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / ".posting"
    for _ in range(200):
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            time.sleep(.05)
    else:
        raise ValueError(f"Another post is being kept. If none is, delete {path}")
    try:
        yield
    finally:
        path.unlink()


def read(folder):
    """The accepted posts of a trip, in the order they arrived."""
    where = folder / "posts" if folder else None
    if not where or not where.is_dir():
        return []
    found = []
    for path in sorted(where.iterdir()):
        if path.name.startswith("."):
            continue
        if not re.fullmatch(r"\d{6}\.private\.json", path.name):
            raise ValueError("Unexpected file among the posts of the trip: " + path.name)
        found.append(json.loads(path.read_text(encoding="utf8")))
    if [p["seq"] for p in found] != list(range(1, len(found) + 1)):
        raise ValueError("The posts of the trip are not numbered from 1 without a gap")
    return found


def state(accepted):
    """The posts as their authors last left them: corrections applied, withdrawals marked."""
    current = {}
    for p in accepted:
        if p.get("withdraws"):
            current[p["withdraws"]]["withdrawn"] = p["seq"]
        elif p.get("corrects"):
            old = current[p["corrects"]]
            old.update({k: p[k] for k in CONTENT if k in p})
            old["corrected"] = old.get("corrected", 0) + 1
        else:
            current[p["id"]] = dict(p)
    return list(current.values())


def stamp(value, what):
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(f"{what} is not a time: {value}") from None


def check(post, accepted, known):
    """Refuses, with the reason, a post that the trip cannot keep."""
    odd = sorted(set(post) - FIELDS)
    if odd:
        raise ValueError("A post has no field " + ", ".join(odd))
    for key in ("id", "author"):
        if not isinstance(post.get(key), str) or not NAME.fullmatch(post[key]):
            raise ValueError(f"A post needs {key}, of up to 64 letters, digits, dots, hyphens and underscores")
    if post["author"] not in known:
        raise ValueError(post["author"] + " is not a member of the trip")
    if stamp(post.get("at"), "The time the post was written").tzinfo is None:
        raise ValueError("Give the time a post was written with its offset, such as 2026-06-04T08:05:00+01:00")
    current = {p["id"]: p for p in state(accepted)}
    target = post.get("corrects") or post.get("withdraws")
    if "corrects" in post and "withdraws" in post:
        raise ValueError("A post corrects or withdraws, not both")
    if "corrects" in post or "withdraws" in post:
        old = current.get(target)
        if old is None or old["author"] != post["author"]:
            raise ValueError(f"{post['author']} has no post {target} to change")
        if "withdrawn" in old:
            raise ValueError(f"Post {target} was withdrawn")
        if "withdraws" in post and any(k in post for k in CONTENT):
            raise ValueError("A withdrawal carries nothing else")
        if "corrects" in post and not any(k in post for k in CONTENT):
            raise ValueError("A correction holds what changes")
    elif not (isinstance(post.get("text"), str) and post["text"].strip()) and not post.get("photos"):
        raise ValueError("A post holds words or photographs")
    if not isinstance(post.get("text", ""), str):
        raise ValueError("The words of a post are a string")
    photos = post.get("photos", [])
    if not isinstance(photos, list) or len({str(x) for x in photos}) != len(photos) or not all(
            isinstance(x, dict) and set(x) == {"sha256"} and isinstance(x["sha256"], str) and SHA.fullmatch(x["sha256"]) for x in photos):
        raise ValueError('Name each photograph of a post once, as {"sha256": the SHA-256 of its file}')
    about = post.get("about")
    if about is not None:
        if not isinstance(about, dict) or len(about) != 1 or next(iter(about)) not in ABOUT:
            raise ValueError("A post tells of one day, moment, photo or post")
        (kind, value), = about.items()
        if kind == "day" and not (isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) and date.fromisoformat(value)):
            raise ValueError(f"The day a post tells of is not a date: {value}")
        if kind == "moment" and stamp(value, "The moment the post tells of").tzinfo is not None:
            raise ValueError("Give the moment a post tells of in the time of the trip, without an offset")
        if kind == "photo" and not (isinstance(value, str) and SHA.fullmatch(value)):
            raise ValueError("Name the photograph a post tells of by the SHA-256 of its file")
        if kind == "post":
            other = current.get(value)
            if other is None or "withdrawn" in other:
                raise ValueError(f"There is no post {value} to tell of")
            if other["author"] != post["author"] and other.get("visible") == "author":
                raise ValueError(f"Post {value} is seen by its author alone")
    if post.get("visible", "trip") not in SEEN:
        raise ValueError("A post is seen by the trip or by its author alone")
    if not isinstance(post.get("book", True), bool):
        raise ValueError("Say whether a post goes into the book with true or false")


def receipt(post, repeated):
    return dict(id=post["id"], author=post["author"], seq=post["seq"], received=post["received"], repeated=repeated)


def accept(folder, post, known):
    """Keeps one post in a trip folder and gives its receipt. The same post sent again gets the receipt it
    got the first time. known holds the members of the trip."""
    if not isinstance(post, dict):
        raise ValueError("A post is a JSON object")
    with lock(folder):
        accepted = read(folder)
        same = next((p for p in accepted if p["id"] == post.get("id")), None)
        if same is not None:
            if {k: v for k, v in same.items() if k not in ("seq", "received")} != post:
                raise ValueError(f"Post {post['id']} was kept with other contents. A change is a new post that corrects it")
            return receipt(same, True)
        check(post, accepted, known)
        kept = dict(seq=len(accepted) + 1, received=datetime.now(timezone.utc).isoformat(timespec="seconds"), **post)
        path = folder / "posts" / f"{kept['seq']:06d}.private.json"
        part = path.with_name(f".{path.name}.{os.getpid()}")
        part.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf8")
        part.replace(path)
        return receipt(kept, False)


def place(current, known, photos, zone=None, recap=True):
    """The posts with words for the book, each with the day and the moment it tells of and how that was
    found, and for every post what became of it.

    The first rule that holds places a post. A post that names a day goes to that day, after what
    happened in it. One that names a moment goes there, and one that names a photograph of the build
    goes to its time. One that names another post goes with that post. One that shows photographs of
    the build goes to the earliest of them. Any other post goes to the time it was written, unless its
    opening names an earlier day, as a recording's can. Times are in the trip's zone, or where the post
    was written when the trip has none.
    """
    zone = ZoneInfo(zone) if zone else None
    by_id = {p["id"]: p for p in current}
    # A post that shows a file an edit made in Photos stands in for shows the edit.
    edited = {s["sha256"]: r["sha256"] for r in photos for s in r.get("replaces", [])}
    taken = {r["sha256"]: datetime.fromisoformat(r["time"]) for r in photos if r.get("time")}
    taken.update({h: taken[e] for h, e in edited.items() if e in taken})
    held = {r["sha256"] for r in photos}

    def written(p):
        t = datetime.fromisoformat(p["at"])
        return (t.astimezone(zone) if zone else t).replace(tzinfo=None)

    def where(p, seen=()):
        """The day a post goes to, the moment it is sorted by, and the rule that found them."""
        about = p.get("about") or {}
        if "day" in about:
            return date.fromisoformat(about["day"]), written(p), "day"
        if "moment" in about:
            at = datetime.fromisoformat(about["moment"])
            return book_day(at), at, "moment"
        if about.get("photo") in taken:
            return book_day(taken[about["photo"]]), taken[about["photo"]], "photo"
        if about.get("post") in by_id and p["id"] not in seen:
            day, at, _ = where(by_id[about["post"]], (*seen, p["id"]))
            return day, at, "post"
        shown = sorted(taken[x["sha256"]] for x in p.get("photos", []) if x["sha256"] in taken)
        if shown:
            return book_day(shown[0]), shown[0], "photos"
        w = written(p)
        back = refer(p.get("text") or "", w) if recap else None
        return (back[0], w, "recap") if back else (book_day(w), w, "time")

    def kept(p, seen=()):
        if "book" in p:
            return p["book"]
        other = by_id.get((p.get("about") or {}).get("post"))
        return kept(other, (*seen, p["id"])) if other and p["id"] not in seen else True

    notes, fates = [], []
    for p in current:
        fate = dict(id=p["id"], seq=p["seq"], author=p["author"], written=written(p).isoformat(), visible=p.get("visible", "trip"),
                    corrected=p.get("corrected", 0), photos=[dict(sha256=x["sha256"], held=edited.get(x["sha256"], x["sha256"]) in held,
                                                                  **({"edit": edited[x["sha256"]]} if x["sha256"] in edited else {}))
                                                             for x in p.get("photos", [])])
        if "withdrawn" in p:
            fate["outcome"] = "withdrawn"
        elif not kept(p):
            fate["outcome"] = "memo"
        elif not (p.get("text") or "").strip():
            fate["outcome"] = "photographs only"
        else:
            day, at, how = where(p)
            fate.update(outcome="diary", day=day.isoformat(), at=at.isoformat(), by=how)
            notes.append(dict(id=p["id"], author=p["author"], name=known[p["author"]], written=fate["written"],
                              day=fate["day"], at=fate["at"], by=how, text=p["text"]))
        fates.append(fate)
    return notes, fates


def shown(fates):
    """The posts that show each photograph, by its identifier, that of the edit made in Photos for a file it
    stands in for."""
    found = {}
    for f in fates:
        if f["outcome"] != "withdrawn":
            for x in f["photos"]:
                found.setdefault(x.get("edit", x["sha256"]), []).append(f["id"])
    return found


def counts(accepted, fates):
    live = [f for f in fates if f["outcome"] != "withdrawn"]
    return dict(received=len(accepted), corrections=sum(bool(p.get("corrects")) for p in accepted),
                withdrawn=len(fates) - len(live), memos=sum(f["outcome"] == "memo" for f in fates),
                book=sum(f["outcome"] == "diary" for f in fates), photos=sum(len(f["photos"]) for f in live),
                missing=sum(not x["held"] for f in live for x in f["photos"]))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="tripnotes post", description=(
        "Keep posts from the travellers of a project: typed words, the photographs they show, or both. "
        "Prints one receipt for each post."))
    parser.add_argument("project", type=Path, help="project folder")
    parser.add_argument("posts", type=Path, help="JSON file with one post or a list of posts")
    args = parser.parse_args(argv)
    if not (args.project / "project.private.json").is_file():
        raise ValueError(f"{args.project} is not a project folder")
    known = members(json.loads((args.project / "story.private.json").read_text(encoding="utf8")))
    given = json.loads(args.posts.read_text(encoding="utf8"))
    for post in given if isinstance(given, list) else [given]:
        print(json.dumps(accept(args.project / "trip", post, known), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
