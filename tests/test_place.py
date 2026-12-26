"""A person's crop and a photograph set beside another: from the story file to the print and the page."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import numpy as np
from PIL import Image
import pytest

from sycamo.book import main
from sycamo.contact import board
from sycamo.curate import select
from sycamo.develop import develop, part
from sycamo.poster import BASE, carousel
from sycamo.press import crop, hours
from sycamo.sequence import sequence
from sycamo.trace import KEYS, said


def photographs(*times):
    return [dict(number=n, name=f"{n}.jpg", file=f"{n}.jpg", sha256=f"h{n}", time=t, day=t[:10], ratio=1.5, scene=n)
            for n, t in enumerate(times, 1)]


def laid(rows, story):
    """The chapters with their photographs in order, and the page of each photograph."""
    pages = [p for p in sequence(rows, Path("."), [], dict(story, cover=1), 6) if p["kind"] == "photos"]
    chapters = {}
    for p in pages:
        chapters.setdefault(p["chapter"], []).extend(r["number"] for r in p["photos"])
    return chapters, {r["number"]: i for i, p in enumerate(pages) for r in p["photos"]}


def test_a_photograph_set_beside_another_follows_it_on_its_page_and_keeps_its_time():
    times = ("2026-06-03T10:00:00", "2026-06-03T12:00:00", "2026-06-03T21:00:00",
             "2026-06-04T08:00:00", "2026-06-04T08:05:00", "2026-06-04T13:00:00", "2026-06-04T15:00:00")
    chapters, page = laid(photographs(*times), {})
    assert chapters == {1: [2, 3], 2: [4, 5, 6, 7]}
    # The hotel in the morning goes with the arrival the night before, on its page.
    rows = photographs(*times)
    chapters, page = laid(rows, dict(beside={"4": 3, "5": 3}))
    assert chapters == {1: [2, 3, 4, 5], 2: [6, 7]} and page[3] == page[4] == page[5]
    assert [r["time"] for r in rows][3:5] == ["2026-06-04T08:00:00", "2026-06-04T08:05:00"]
    # One set beside a photograph that is itself set beside another follows that one.
    chapters, _ = laid(photographs(*times), dict(beside={"4": 3, "5": 3, "6": 4}))
    assert chapters == {1: [2, 3, 4, 6, 5], 2: [7]}
    # Chapters by number take a photograph into the chapter of the one it follows.
    chapters, _ = laid(photographs(*times), dict(beside={"4": 3}, chapters=[{"from": 1}, {"from": 4}]))
    assert chapters == {1: [2, 3, 4], 2: [5, 6, 7]}
    with pytest.raises(ValueError, match="in a ring"):
        laid(photographs(*times), dict(beside={"4": 5, "5": 4}))
    with pytest.raises(ValueError, match="and 1 is not among the photographs of the pages"):
        laid(photographs(*times), dict(beside={"4": 1}))
    with pytest.raises(ValueError, match="and 9 is not among"):
        laid(photographs(*times), dict(beside={"4": 9}))


def test_a_photograph_set_beside_another_is_never_dropped_as_a_duplicate():
    def rows():
        return [dict(number=n, name=f"p{n}.jpg", file=f"{n}.jpg", sha256=f"h{n}", time=f"2026-03-12T14:00:0{n}",
                     day="2026-03-12", ratio=1.5, human_share=0, highlights=0, quality=q, pixels=12e6) for n, q in ((1, 3.), (2, 1.))]
    pair = dict(a=1, b=2, dt=1, cos=.98, sift=.5, ham=3, mad=5, rms=8, shared=.99, residual=2)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        np.savez(folder / "features.private.npz", **{"1": np.array([1., 0.]), "2": np.array([1., 0.])})
        with patch("sycamo.curate.measurements", side_effect=lambda items, folder, shelf: [dict(pair)]):
            plain, placed = rows(), rows()
            select(plain, folder, {})
            select(placed, folder, dict(beside={"2": 1}))
    assert ["file" in r for r in plain] == [True, False]
    assert ["file" in r for r in placed] == [True, True]


def test_a_crop_a_person_sets_is_the_print_and_holds_on_a_reflow():
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        stills, work = base / "stills", base / "work"
        stills.mkdir()
        work.mkdir()
        picture = Image.new("RGB", (400, 300), (200, 30, 30))
        picture.paste((30, 30, 200), (200, 0, 400, 300))
        picture.save(stills / "a.jpg", quality=95)

        def row():
            return dict(number=1, name="a.jpg", file="a.jpg", sha256="h1", time="2026-03-12T10:00:00", scene=0,
                        width=400, height=300, ratio=4 / 3, people=[[.6, .2, .8, .9, .9]], faces=[[.65, .25, .75, .4]])
        story = dict(crop={"1": [.5, 0, 1, 1]})
        made = row()
        with contextlib.redirect_stdout(io.StringIO()):
            develop([made], None, stills, work, story, disabled=("tone", "level"))
        with Image.open(work / made["file"]) as im:
            assert im.size == (200, 300)
            red, _, blue = np.asarray(im, dtype=float).reshape(-1, 3).mean(axis=0)
        assert blue > 180 and red < 50
        assert made["ratio"] == pytest.approx(2 / 3)
        assert made["people"][0] == pytest.approx([.2, .2, .6, .9, .9])
        assert made["faces"][0] == pytest.approx([.3, .25, .5, .4])
        assert made["development"]["crop"] == [.5, 0, 1, 1]
        # The person framed it, so the photograph is not enlarged for the people in it.
        assert made["development"]["options"]["zoom"] is False
        again = row()
        with contextlib.redirect_stdout(io.StringIO()):
            develop([again], None, stills, work, story, disabled=("tone", "level"), reflow=True)
        assert (again["ratio"], again["people"]) == (made["ratio"], made["people"])
        with pytest.raises(ValueError, match="Developed images unavailable or changed"), contextlib.redirect_stdout(io.StringIO()):
            develop([row()], None, stills, work, dict(crop={"1": [.4, 0, 1, 1]}), disabled=("tone", "level"), reflow=True)
    for wrong in ([.5, 0, .4, 1], [0, 0, 1], [0, 0, 1, 1.2], [0, 0, True, 1], "0 0 1 1"):
        with pytest.raises(ValueError, match="Give the crop of photograph 1"):
            part(1, dict(crop={"1": wrong}))
    assert part(1, {}) is None and part(1, dict(crop={"1": [0, 0, 1, 1]})) == [0., 0., 1., 1.]


def test_a_page_prints_the_times_of_its_own_photographs():
    evening = [dict(time="2026-06-03T21:00:00"), dict(time="2026-06-03T21:02:00")]
    morning = dict(time="2026-06-04T08:00:00", beside=2)
    assert hours(dict(photos=evening + [morning])) == "21:00   –   21:02"
    assert hours(dict(photos=[morning, dict(morning, time="2026-06-04T08:05:00")])) == "08:00   –   08:05"
    assert hours(dict(photos=[dict(time="2026-06-03T21:00:00", clock="spread")])) == ""


def test_a_photograph_a_person_cropped_is_never_cut_further():
    slot = (0, 0, 300, 300)
    x, y, w, h = crop(dict(ratio=.9), slot)
    assert (w, round(h)) == (300, 333)
    x, y, w, h = crop(dict(ratio=.9, development=dict(crop=[0, 0, .9, 1])), slot)
    assert (round(w), h, round(x)) == (270, 300, 15)


def test_the_carousel_sets_a_photograph_a_person_cropped_on_the_paper():
    with tempfile.TemporaryDirectory() as tmp:
        prints = Path(tmp)
        (prints / "picks").mkdir()
        Image.new("RGB", (300, 400), (90, 120, 150)).save(prints / "picks" / "01.jpg")
        pick = dict(number=1, sha256="1" * 64, print="picks/01.jpg", width=300, height=400, people=[], faces=[], time="2026-03-12T10:00:00")
        day = dict(date="2026-03-12", stops=[], picks=[pick, dict(pick, number=2, sha256="2" * 64, development=dict(crop=[0, 0, .5, 1]))])
        made = carousel(day, prints, dict(BASE, paper="#f4efe6", ink="#222627", accent="#b54121"))
    assert [("box" in m, m.get("mat")) for m in made] == [(True, None), (False, True)]


def test_the_board_crops_a_photograph_and_sets_one_beside_another(tmp_path):
    rows = [dict(number=n, name=f"{n}.jpg", file=f"{n}.jpg", sha256=f"h{n}", time=f"2026-06-03T1{n}:00:00", scene=n) for n in (1, 2, 3)]
    for r in rows:
        Image.new("RGB", (64, 48), (40 * r["number"], 90, 120)).save(tmp_path / f"{r['number']:04d}.jpg")
    board(rows, tmp_path, tmp_path, dict(crop={"2": [0, 0, .5, 1]}, beside={"3": 1}))
    page = (tmp_path / "review.html").read_text(encoding="utf8")
    for phrase in ("<button>裁剪</button>", "<button>跟在后面</button>", "裁过", "跟在 #001 后", 'aria-label="跟在哪一张后面" value="1"',
                   "setPointerCapture", "story.crop[n]=box", "story.beside[n]=m", "裁剪和“跟在后面”要等下一次 render 或 make"):
        assert phrase in page
    assert page.count("裁过") == 1 and page.count('aria-label="跟在哪一张后面" value=""') == 2


def test_the_board_starts_a_scene_at_a_photograph_or_joins_it_to_the_scene_before(tmp_path):
    rows = [dict(number=n, name=f"{n}.jpg", file=f"{n}.jpg", sha256=f"h{n}", time=f"2026-06-03T1{n}:00:00", scene=s)
            for n, s in ((1, 1), (2, 1), (3, 2), (4, 2), (5, 3))]
    rows.insert(2, dict(number=9, name="9.jpg", sha256="h9", time=None, error="unreadable"))
    for r in rows:
        Image.new("RGB", (64, 48), (40 * r["number"], 90, 120)).save(tmp_path / f"{r['number']:04d}.jpg")
    board(rows, tmp_path, tmp_path, {})
    page = (tmp_path / "review.html").read_text(encoding="utf8")
    tiles = page.split("<figure ")[1:]
    assert [t[t.index('data-n="') + 8:t.index('"', t.index('data-n="') + 8)] for t in tiles] == ["1", "2", "3", "4", "5"]
    assert [("<button>从这张另起</button>" in t, "<button>并到上一场景</button>" in t) for t in tiles] == [
        (False, False), (True, False), (False, True), (True, False), (False, True)]
    for phrase in ("“从这张另起”和“并到上一场景”也一样", "op==='从这张另起'||op==='并到上一场景'", "从这张另起一个场景", "和前一张同一个场景"):
        assert phrase in page


def test_the_trace_names_the_keys_of_crop_and_place():
    story = dict(crop={"2": [0, 0, .5, 1]}, beside={"4": 3})
    assert said(story, 2) == dict(crop=[0, 0, .5, 1]) and said(story, 4) == dict(beside=3)
    assert (KEYS["crop"], KEYS["page"], KEYS["chapter"]) == (("crop",), ("beside",), ("chapters", "beside"))


def test_a_crop_and_a_move_reach_the_book():
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        roll = base / "photos"
        roll.mkdir()
        times = ("2025:02:09 10:00:00", "2025:02:09 12:00:00", "2025:02:09 12:02:00", "2025:02:09 12:04:00", "2025:02:09 12:06:00",
                 "2025:02:09 21:00:00", "2025:02:09 21:02:00", "2025:02:10 08:00:00", "2025:02:10 13:00:00", "2025:02:10 15:00:00")
        for n, t in enumerate(times):
            tags = Image.Exif()
            tags[36867] = t
            Image.new("RGB", (640, 480), (n * 20, 40, 90)).save(roll / f"photo{n}.jpg", exif=tags)
        (base / "story.json").write_text(json.dumps(dict(cover=1, crop={"2": [.5, 0, 1, 1]}, beside={"8": 7})))
        args = ["book.py", "--lite", "--photos", str(roll), "--story", str(base / "story.json"), "--out", str(base / "out"),
                "--title", "花园", "--city", "Garden"]
        with patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
            main()
        out = base / "out"
        assert json.loads((out / "review.private.json").read_text())["errors"] == []
        book = json.loads((out / "book.private.json").read_text())
        page = {r["number"]: p for p in book["pages"] if p["kind"] == "photos" for r in p["photos"]}
        assert page[8]["chapter"] == page[7]["chapter"] != page[9]["chapter"] and page[8] is page[7] and not page[8]["opener"]
        row = {r["number"]: r for r in book["photos"]}
        assert (row[8]["time"], row[8]["beside"]) == ("2025-02-10T08:00:00", 7) and row[2]["ratio"] == pytest.approx(2 / 3)
        from sycamo import pdfio
        pdf = pdfio.open_pdf(out / "album.pdf")
        try:
            shapes = sorted(round(w / h, 2) for i in range(len(pdf)) for im in pdfio.images(pdf[i]) for w, h in [im["pixels"]])
        finally:
            pdf.close()
        assert shapes.count(.67) == 1 and shapes.count(1.33) == 9
        trace = {e["number"]: e for e in json.loads((out / "record" / "trace.private.json").read_text())["photographs"]}
        assert trace[2]["story"] == dict(crop=[.5, 0, 1, 1]) and trace[8]["story"] == dict(beside=7)
