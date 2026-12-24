"""A project keeps the work done for each photograph by its content, and a later make takes it back."""
import contextlib
import io
import json
import os
from pathlib import Path
import stat
import sys
import time
from unittest.mock import patch

import numpy as np
from PIL import Image

from tripnotes import develop, measures, project
from tripnotes.book import main
from tripnotes.curate import select
from tripnotes.insight import inspect
from tripnotes.poster import strangers
from tripnotes.stills import listing, scan
from tripnotes.store import Hashes, Store
from tripnotes.voice import digest


def photo(path, stamp, colour):
    tags = Image.Exif()
    tags[36867] = stamp
    Image.new("RGB", (360, 240), colour).save(path, exif=tags)


@contextlib.contextmanager
def models():
    """Stand-ins for the orientation, people and likeness models, counting what each one looks at."""
    ran = dict(turned=0, looked=0, described=0)

    class Upright:
        def __init__(self, folder):
            pass

        def __call__(self, image, override=None):
            ran["turned"] += 1
            angle = override or 0
            return image.rotate(angle, expand=True) if angle else image, dict(
                ccw=angle, confidence=.9, suggested=0, review=False, override=override is not None)

    class People:
        def __init__(self, folder):
            pass

        def __call__(self, image):
            ran["looked"] += 1
            return [[.1, .2, .5, .9, .8]]

    def vector(net, image):
        ran["described"] += 1
        v = np.asarray(image.convert("RGB").resize((4, 4)), np.float32).ravel() + 1
        return v / np.linalg.norm(v)

    with patch("tripnotes.vision.Upright", Upright), patch("tripnotes.vision.People", People), \
            patch("tripnotes.vision.scene_vector", vector), patch("tripnotes.vision.weights", lambda *a: "scene.onnx"), \
            patch("tripnotes.vision.session", lambda path: object()), contextlib.redirect_stdout(io.StringIO()):
        yield ran


def stills(folder):
    rows = json.loads((folder / "photos.private.json").read_text(encoding="utf8"))
    with np.load(folder / "features.private.npz") as kept:
        vectors = {k: kept[k].tolist() for k in kept}
    return rows, vectors, {p.name: p.read_bytes() for p in sorted(folder.glob("*.jpg"))}


def test_a_second_scan_takes_every_still_from_the_store(tmp_path):
    folder, shelves = tmp_path / "photos", tmp_path / "store"
    folder.mkdir()
    for n, (stamp, colour) in enumerate([("2026:06:03 10:00:00", (200, 30, 30)), ("2026:06:03 11:00:00", (30, 200, 30)),
                                         ("2026:06:04 10:00:00", (30, 30, 200)), ("2026:06:04 12:00:00", (200, 200, 30))], 1):
        photo(folder / f"{n}.jpg", stamp, colour)

    def scanned(name, **kw):
        store = Store(shelves)
        with models() as ran:
            rows = scan(folder, tmp_path / name, models=tmp_path / "models", store=store, **kw)
        return rows, store.counts()["stills"], ran

    rows, counts, ran = scanned("first")
    assert counts == dict(found=0, kept=4, new_days=2) and ran == dict(turned=4, looked=4, described=4)
    rows, counts, ran = scanned("again")
    assert counts == dict(found=4, kept=0, new_days=0) and ran == dict(turned=0, looked=0, described=0)
    assert stills(tmp_path / "again") == stills(tmp_path / "first")
    [shelf] = (shelves / "stills").iterdir()
    held = tmp_path / "again" / "0001.jpg"
    assert os.stat(held).st_ino in {os.stat(p).st_ino for p in shelf.glob("*.jpg")}
    assert stat.S_IMODE(os.stat(held).st_mode) == 0o400

    # A photograph turned by a person is read again, and only that one.
    rows, counts, ran = scanned("turned", rotate={rows[0]["sha256"]: 90})
    assert counts == dict(found=3, kept=1, new_days=0) and ran == dict(turned=1, looked=1, described=1)
    assert (rows[0]["width"], rows[0]["height"], rows[0]["rotation"]["ccw"]) == (240, 360, 90)

    # A day added before the others moves every number, and the stills follow their photographs.
    photo(folder / "0.jpg", "2026:06:02 09:00:00", (90, 90, 90))
    rows, counts, ran = scanned("added")
    assert counts == dict(found=4, kept=1, new_days=1) and ran == dict(turned=1, looked=1, described=1)
    first, vectors, files = stills(tmp_path / "first")
    added, later, moved = stills(tmp_path / "added")
    assert [r["name"] for r in added] == ["0.jpg", "1.jpg", "2.jpg", "3.jpg", "4.jpg"]
    assert [{k: v for k, v in r.items() if k not in ("number", "file")} for r in added[1:]] == \
        [{k: v for k, v in r.items() if k not in ("number", "file")} for r in first]
    assert [later[str(n + 1)] for n in range(1, 5)] == [vectors[str(n)] for n in range(1, 5)]
    assert [moved[f"{n + 1:04}.jpg"] for n in range(1, 5)] == [files[f"{n:04}.jpg"] for n in range(1, 5)]

    # Another setting starts a new shelf and removes the old one.
    rows, counts, ran = scanned("smaller", edge=200)
    assert counts == dict(found=0, kept=5, new_days=3) and [p.name for p in (shelves / "stills").iterdir()] != [shelf.name]
    assert len(list((shelves / "stills").iterdir())) == 1


def test_the_measures_of_stills_are_kept_by_their_bytes(tmp_path):
    folder = tmp_path / "stills"
    folder.mkdir()
    base = np.random.default_rng(3).integers(0, 255, (240, 360, 3), dtype=np.uint8)
    for n in range(1, 5):
        Image.fromarray(np.roll(base, 3 * n, axis=1)).save(folder / f"{n}.jpg", quality=90)
    np.savez(folder / "features.private.npz", **{str(n): np.full(4, .5) for n in range(1, 5)})

    def measured(store=None, seconds=10):
        rows = [dict(number=n, name=f"p{n}.jpg", file=f"{n}.jpg", sha256=f"h{n}", day="2026-06-03", ratio=1.5, pixels=12e6,
                     time=f"2026-06-03T10:{seconds * n // 60:02}:{seconds * n % 60:02}", people=[[.1, .2, .5, .9, .8]])
                for n in range(1, 5)]
        with patch("tripnotes.measures.still", wraps=measures.still) as looked, \
                patch("tripnotes.measures.pair", wraps=measures.pair) as paired, contextlib.redirect_stdout(io.StringIO()):
            pairs = select(rows, folder, {}, store=store)
        return ([{k: r.get(k) for k in ("quality", "highlights", "human_share", "duplicate")} for r in rows], pairs,
                looked.call_count, paired.call_count, store and store.counts()["measures"])

    plain, shelves = measured(), tmp_path / "store"
    assert plain[2:] == (4, 6, None) and plain[0][0]["human_share"] == .224
    assert measured(Store(shelves)) == plain[:2] + (4, 6, dict(found=0, kept=4))
    assert measured(Store(shelves)) == plain[:2] + (0, 0, dict(found=4, kept=0))
    [shelf] = (shelves / "measures").iterdir()
    assert {p.suffix for p in shelf.iterdir()} == {".json"}

    # Pairs measured a minute or more apart were never aligned. Taken close together, they are measured again.
    far, apart = measured(seconds=70), tmp_path / "apart"
    assert far[:2] != plain[:2] and measured(Store(apart), seconds=70) == far[:2] + (4, 6, dict(found=0, kept=4))
    assert measured(Store(apart)) == plain[:2] + (4, 6, dict(found=4, kept=3))
    assert measured(Store(apart), seconds=70) == far[:2] + (0, 0, dict(found=4, kept=0))

    # A still made again with other bytes is measured again, with each pair it makes.
    Image.fromarray(np.roll(base, 40, axis=0)).save(folder / "2.jpg", quality=90)
    fresh = measured()
    assert fresh[:2] != plain[:2] and measured(Store(shelves)) == fresh[:2] + (4, 3, dict(found=3, kept=3))


def test_the_review_of_each_still_is_kept_and_the_features_of_faces_are_not(tmp_path):
    folder = tmp_path / "stills"
    folder.mkdir()
    for n in range(1, 6):
        Image.new("RGB", (64, 48), (40 * n, 90, 60)).save(folder / f"{n}.jpg")
    ran = dict(loaded=0, image=0, faces=0)

    class Judge:
        """A stand-in for the models: the first four stills show one face, the fifth none."""
        def __init__(self, folder):
            ran["loaded"] += 1

        def __call__(self, path, image=True):
            ran["image" if image else "faces"] += 1
            found = dict(topics={"view": .3}, aesthetic=5.0, kinds=dict(scenery=1.0, people=0.0, food=0.0, things=0.0)) if image else {}
            faces = [] if path.name == "5.jpg" else [[.1, .1, .3, .3]]
            found["faces"] = faces
            if image:
                found["looks"] = [dict(feelings=[0, 0, 0, 1, 0, 0, 0], turn=0.0) for _ in faces]
            return found, [(0, np.full(4, .5), True)] if faces else []

    def reviewed(store=None, times=("10:00", "11:30", "13:00", "14:30", "16:00"), marks=None):
        rows = [dict(number=n, file=f"{n}.jpg", sha256=f"h{n}", clock="original", time=f"2026-06-03T{t}:00")
                for n, t in enumerate(times, 1)]
        with patch("tripnotes.insight.Judge", Judge):
            inspect(rows, folder, tmp_path / "models", store=store, marks=marks)
        counts = dict(ran)
        ran.update(loaded=0, image=0, faces=0)
        return rows, counts, store and store.counts()["insights"]

    plain, counts, _ = reviewed()
    assert counts == dict(loaded=1, image=5, faces=0) and [r.get("recurring") for r in plain] == [[0]] * 4 + [None]
    shelves = tmp_path / "store"
    assert reviewed(Store(shelves)) == (plain, dict(loaded=1, image=5, faces=0), dict(found=0, kept=6))
    assert reviewed(Store(shelves)) == (plain, dict(loaded=0, image=0, faces=0), dict(found=1, kept=0))

    # Another time for one photograph: each still keeps what it gave, and its faces are described again to be compared.
    late = ("10:00", "11:30", "13:00", "10:30", "16:00")
    fresh = reviewed(times=late)[0]
    assert [r.get("recurring") for r in fresh] == [None, None, [0], None, None]
    assert reviewed(Store(shelves), late) == (fresh, dict(loaded=1, image=0, faces=4), dict(found=5, kept=1))
    # A face marked as a member's: the faces like it are that member's, and the faces of the trip are compared again.
    marked = reviewed(Store(shelves), late, {"1": [["a", [.1, .1, .3, .3]]]})
    assert [r.get("members") for r in marked[0]] == [[[0, "a", "marked", None]]] + [[[0, "a", "strict", 1.0]]] * 3 + [None]
    assert marked[1:] == (dict(loaded=1, image=0, faces=4), dict(found=5, kept=1))
    [shelf] = (shelves / "insights").iterdir()
    assert {p.suffix for p in shelf.iterdir()} == {".json"}
    assert {tuple(json.loads(p.read_text())) for p in shelf.iterdir()} == {("topics", "aesthetic", "kinds", "faces", "looks", "described"),
                                                                       ("results",)}


def test_a_print_from_the_store_gives_its_photograph_what_a_fresh_print_gives(tmp_path):
    folder, store = tmp_path / "stills", Store(tmp_path / "store")
    folder.mkdir()
    Image.new("RGB", (400, 300), (120, 90, 60)).save(folder / "a.jpg", quality=95)

    def made(name):
        row = dict(number=1, name="a.jpg", file="a.jpg", sha256=digest(folder / "a.jpg"), time="2026-03-12T10:00:00", scene=0,
                   width=400, height=300, ratio=4 / 3, people=[[.3, .2, .7, .9, .9]], faces=[[.4, .25, .6, .5]])
        (tmp_path / name).mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            develop.develop([row], folder, folder, tmp_path / name, {}, store=store)
        return row, [[type(v) for v in box] for box in row["people"] + row["faces"]]

    fresh, kept = made("fresh"), made("kept")
    assert store.counts()["developed"] == dict(found=1, kept=0) and fresh == kept
    assert type(strangers(fresh[0])) is int


def originals(review):
    """The originals a build either read for their hash or found in the store's table."""
    hashes = review["store"]["hashes"]
    return hashes["found"] + hashes.get("hashed", 0)


def test_a_second_make_takes_every_print_from_the_store(tmp_path):
    folder, root = tmp_path / "photos", tmp_path / "trip"
    folder.mkdir()
    for n in range(3):
        photo(folder / f"{n}.jpg", f"2026:06:03 1{n}:00:00", (10 + 80 * n, 15, 17))
    args = ["book.py", "--lite", "--project", str(root), "--photos", str(folder), "--title", "花园", "--city", "Garden"]

    def made():
        review = json.loads((root / "book" / "review.private.json").read_text(encoding="utf8"))
        book = json.loads((root / "book" / "book.private.json").read_text(encoding="utf8"))
        scenes = {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted((root / "work" / "scenes").rglob("*")) if p.is_file()}
        return review, (book["photos"], book["pages"]), scenes

    with patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
        main()
    review, book, scenes = made()
    assert set(review["store"]) == {"developed", "hashes"} and review["build"]["kind"] == "cold"
    assert review["store"]["developed"] == dict(found=0, kept=3) and originals(review) == 3
    with patch("tripnotes.develop.source", side_effect=AssertionError), contextlib.redirect_stdout(io.StringIO()):
        project.run(root, "make")
    again, same, kept = made()
    assert again["store"]["developed"] == dict(found=3, kept=0) and originals(again) == 3
    assert again["build"]["kind"] == "warm"
    assert (same, kept) == (book, scenes)

    # Another option for one photograph develops that one again, from its original.
    story = tmp_path / "edit.json"
    story.write_text(json.dumps({"develop": {"2": {"tone": False}}}), encoding="utf8")
    with patch("tripnotes.develop.source", wraps=develop.source) as read, contextlib.redirect_stdout(io.StringIO()):
        project.run(root, "make", story)
    assert [c.args[0]["number"] for c in read.call_args_list] == [2]
    assert json.loads((root / "book" / "review.private.json").read_text())["store"]["developed"] == dict(found=2, kept=1)
    with contextlib.redirect_stdout(io.StringIO()):
        project.run(root, "clean")
    assert not (root / "store").exists() and (root / "book" / "album.pdf").is_file()


def test_a_project_on_a_drive_that_refuses_links_and_permissions(tmp_path):
    folder, root = tmp_path / "photos", tmp_path / "trip"
    folder.mkdir()
    for n in range(2):
        photo(folder / f"{n}.jpg", f"2026:06:03 1{n}:00:00", (10 + 80 * n, 15, 17))
    args = ["book.py", "--lite", "--project", str(root), "--photos", str(folder), "--title", "花园", "--city", "Garden"]
    refused = PermissionError(1, "Operation not permitted")
    with patch("os.link", side_effect=refused), patch("os.chmod", side_effect=refused), \
            contextlib.redirect_stdout(io.StringIO()):
        with patch.object(sys, "argv", args):
            main()
        project.run(root, "make")
    review = json.loads((root / "book" / "review.private.json").read_text(encoding="utf8"))
    assert review["build"]["kind"] == "warm" and review["store"]["developed"]["kept"] == 0 < review["store"]["developed"]["found"]
    [shelf] = (root / "store" / "developed").iterdir()
    kept, printed = sorted(shelf.glob("*.jpg")), sorted((root / "work" / "scenes").rglob("0*.jpg"))
    assert len(kept) == len(printed) > 0
    assert {os.stat(p).st_ino for p in kept}.isdisjoint(os.stat(p).st_ino for p in printed)


def test_an_original_is_read_again_only_once_it_changes(tmp_path):
    folder = tmp_path / "photos"
    folder.mkdir()
    for n in range(3):
        photo(folder / f"{n}.jpg", f"2026:06:03 1{n}:00:00", (10 + 80 * n, 15, 17))
    plain = [digest(folder / f"{n}.jpg") for n in range(3)]
    later = time.time_ns() + 3 * 10**9

    def listed():
        store, read = Store(tmp_path / "store"), []
        hashes = Hashes(store)
        with patch("tripnotes.store.digest", side_effect=lambda p: read.append(p.name) or digest(p)):
            rows = listing(folder, hashes)
        hashes.save()
        return [r["sha256"] for r in rows], read, store.counts()["hashes"]

    # Just written, so hashed and not kept: a second write within 2 seconds could leave the same times.
    assert listed() == (plain, ["0.jpg", "1.jpg", "2.jpg"], dict(found=0, kept=0, hashed=3))
    assert Hashes()(folder / "0.jpg") == plain[0]
    with patch("tripnotes.store.time_ns", return_value=later):
        assert listed() == (plain, ["0.jpg", "1.jpg", "2.jpg"], dict(found=0, kept=3, hashed=3))
        assert listed() == (plain, [], dict(found=3, kept=0))
        # An edit that keeps the size and sets back the modified time still moves the inode time.
        edited, held = folder / "1.jpg", os.stat(folder / "1.jpg")
        time.sleep(.05)
        data = bytearray(edited.read_bytes())
        data[len(data) // 2] ^= 1
        edited.write_bytes(bytes(data))
        os.utime(edited, ns=(held.st_atime_ns, held.st_mtime_ns))
        assert (os.stat(edited).st_size, os.stat(edited).st_mtime_ns) == (held.st_size, held.st_mtime_ns)
        plain[1] = digest(edited)
        assert listed() == (plain, ["1.jpg"], dict(found=2, kept=1, hashed=1))
        # An original gone from the folder leaves the table.
        (folder / "2.jpg").unlink()
        assert listed() == (plain[:2], [], dict(found=2, kept=0))
    [shelf] = (tmp_path / "store" / "hashes").iterdir()
    table = json.loads((shelf / "index.json").read_text(encoding="utf8"))
    assert sorted(Path(k).name for k in table) == ["0.jpg", "1.jpg"]


def test_a_second_prepare_reads_no_original_for_its_hash(tmp_path):
    photos, root = tmp_path / "photos", tmp_path / "trip"
    for n, roll in enumerate(("phone-a", "phone-a", "phone-b")):
        (photos / roll).mkdir(parents=True, exist_ok=True)
        photo(photos / roll / f"{n}.jpg", f"2026:06:03 1{n}:00:00", (10 + 80 * n, 15, 17))
    args = ["book.py", "--lite", "--project", str(root), "--prepare", "--photos", str(photos), "--roll", "phone-a", "--roll", "phone-b",
            "--title", "花园", "--city", "Garden"]
    read = []
    with patch("tripnotes.store.time_ns", return_value=time.time_ns() + 3 * 10**9), \
            patch("tripnotes.store.digest", side_effect=lambda p: read.append(p.name) or digest(p)), \
            patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
        main()
        assert sorted(read) == ["0.jpg", "1.jpg", "2.jpg"]
        project.run(root, "prepare")
    assert sorted(read) == ["0.jpg", "1.jpg", "2.jpg"]
    assert len(json.loads((root / "work" / "stills" / "photos.private.json").read_text(encoding="utf8"))) == 3
