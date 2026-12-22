"""A project keeps the work done for each photograph by its content, and a later make takes it back."""
import contextlib
import io
import json
import os
import stat
import sys
from unittest.mock import patch

import numpy as np
from PIL import Image

from tripnotes import develop, project
from tripnotes.book import main
from tripnotes.stills import scan
from tripnotes.store import Store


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
    assert review["store"] == dict(developed=dict(found=0, kept=3)) and review["build"]["kind"] == "cold"
    with patch("tripnotes.develop.source", side_effect=AssertionError), contextlib.redirect_stdout(io.StringIO()):
        project.run(root, "make")
    again, same, kept = made()
    assert again["store"] == dict(developed=dict(found=3, kept=0)) and again["build"]["kind"] == "warm"
    assert (same, kept) == (book, scenes)

    # Another option for one photograph develops that one again, from its original.
    story = tmp_path / "edit.json"
    story.write_text(json.dumps({"develop": {"2": {"tone": False}}}), encoding="utf8")
    with patch("tripnotes.develop.source", wraps=develop.source) as read, contextlib.redirect_stdout(io.StringIO()):
        project.run(root, "make", story)
    assert [c.args[0]["number"] for c in read.call_args_list] == [2]
    assert json.loads((root / "book" / "review.private.json").read_text())["store"] == dict(developed=dict(found=2, kept=1))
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
