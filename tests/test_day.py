"""One day of a project without building the book: its moments, best photographs, posters and the
pictures of one shape for a post, as the whole trip or one member sees them."""
import contextlib
from datetime import date
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from sycamo import day as D
from sycamo import poster as P
from sycamo import project
from sycamo.book import main as book
from sycamo.cli import main as command
from sycamo.example import ROLLS
from sycamo.insight import recurring
from sycamo.lodging import public
from sycamo.looks import looks
from sycamo.video import degrees

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "lisboa-porto"
MEMBERS = {"a": "旅人甲", "b": "旅人乙"}
RULES = {"cover", "featured", "kept", "posted", "best of the rest"}


def photo(path, when, shade):
    tags = Image.Exif()
    tags[36867] = when
    Image.new("RGB", (324, 243), (28 + shade * 30, 21 + shade * 25, 65 + shade * 15)).save(path, exif=tags)


def quiet(call, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return call(*args)


TEMPLATES = ["magazine", "quad", "walk", "block", "vertical", "frames", "torn", "film", "quiet", "nine", "stamps", "booth",
             "ticket", "press", "camcorder", "exif", "route"]
SETTINGS = dict(camera="Camera X", focal="35mm", aperture="f/2", shutter="1/250s", iso="ISO 100")


def made_up(folder, title="湖光山色", scores=(9, 8.9, 7, 6, 5, 4, 3, 2, 1), settings=True):
    """A day of nine chosen photographs from six moments at five named stops and a place to stay, with a
    print of each in folder."""
    places = ["望湖台", "望湖台", "听松亭", "Mercado Azul", "湖畔宾馆", "半山桥", "半山桥", "云谷寺", "云谷寺"]
    moments = [1, 1, 2, 3, 4, 5, 5, 6, 6]
    picks = []
    for k in range(9):
        wide = k % 2 == 0
        Image.new("RGB", (400, 300) if wide else (300, 400), (30 + 24 * k, 140 - 10 * k, 90 + 15 * k)).save(folder / f"{k + 1}.jpg")
        picks.append(dict(number=k + 1, sha256=f"{k + 1}" * 64, score=scores[k], width=400 if wide else 300, height=300 if wide else 400, print=f"{k + 1}.jpg",
                          time=f"2026-03-12T{9 + k:02}:{10 + k:02}:00", place=places[k], moment=moments[k],
                          exif=dict(SETTINGS) if settings and k % 3 == 0 else {}))
    found = [dict(moment=m, start=f"2026-03-12T{9 + k:02}:00:00", end=f"2026-03-12T{9 + k:02}:40:00", place=places[k],
                  picks=[p["number"] for p in picks if p["moment"] == m]) for k, m in enumerate(moments) if m not in moments[:k]]
    halts = [dict(name=n, located=[1] * (3 if n == "湖畔宾馆" else 1), timed=[]) for n in dict.fromkeys(places)]
    return dict(date="2026-03-12", title=title, latin="Lago", city="Vila", issue=3, stops=halts, moments=found, picks=picks)


def size(path):
    with Image.open(path) as im:
        return im.size, im.format


def record(folder):
    return json.loads((folder / "day.private.json").read_text(encoding="utf8"))


class Posters(unittest.TestCase):
    def test_a_cut_keeps_faces_and_upper_bodies_whole(self):
        pick = dict(people=[[.40, .30, .60, .90, .9], [.05, .5, .08, .55, .4]], faces=[[.45, .32, .55, .42]])
        boxes = P.guarded(pick)
        self.assertEqual(len(boxes), 2)
        self.assertAlmostEqual(boxes[0][3], .30 + .45 * .60)
        self.assertEqual(boxes[1][4], 1)
        upright = P.window(3000, 2000, boxes, .75)
        x, _, w, _ = upright["box"]
        self.assertTrue(x <= .40 and x + w >= .60)
        self.assertEqual(upright["lost"], .5)
        wide = P.window(2000, 3000, boxes, 2.025)
        self.assertTrue(wide["box"][1] <= .30 and wide["box"][1] + wide["box"][3] >= .57)
        self.assertIsNone(P.window(2000, 3000, [[.40, .30, .60, .90, .9]], 2.025))
        self.assertIsNone(P.window(3000, 2000, [[.10, .30, .90, .40, 1]], .75))

    def test_a_place_to_stay_is_never_named_and_no_words_come_twice(self):
        for name in ("湖畔宾馆", "西岭饭店", "Hotel Aurora", "Pousada do Rio", "Grande Hostel", "B&B Serra", "Pensão Lua"):
            self.assertEqual(P.shown(name), "", name)
        for name in ("望湖台", "Mercado Azul", "Innsbruck", "Café Aurora"):
            self.assertEqual(P.shown(name), name)
        day = dict(date="2026-03-12", stops=[dict(name="湖畔宾馆", located=[1] * 9, timed=[]),
                                             dict(name="望湖台", located=[2, 3], timed=[4]),
                                             dict(name="听松亭", located=[5], timed=[])])
        found = P.fields(day)
        self.assertEqual((found["place"], found["stops"]), ("望湖台", "望湖台  ·  听松亭"))
        self.assertEqual(P.words(["{title}", "{place}"], found), "望湖台")
        self.assertIsNone(P.words(["{title}", "{place}", "{city}"], found, ["望湖台"]))
        self.assertEqual(P.words(["{latin}", "{city}"], dict(latin="Serra", city="Vila"), ["Serra"]), "Vila")

    def test_a_photographs_own_words_stand_for_its_stop_on_its_page(self):
        day = dict(date="2026-03-12", stops=[])
        pick = dict(number=4, time="2026-03-12T09:30:00+08:00", place="望湖台")
        self.assertEqual(P.fields(day, dict(pick=pick, index=0))["spot"], "望湖台")
        self.assertEqual(P.fields(day, dict(pick=dict(pick, caption="雾散了"), index=0))["spot"], "雾散了")

    def test_a_rule_that_goes_with_a_title_is_left_out_when_the_title_has_no_words(self):
        template = dict(id="t", version=1, name="t", canvas=[200, 100], ground="white", elements=[
            dict(kind="text", name="title", text=["{title}"], box=[10, 10, 180, 40], size=30, colour="black"),
            {"kind": "rule", "with": ["title"], "box": [10, 60, 180, 10], "colour": "black"}])
        with tempfile.TemporaryDirectory() as tmp:
            for title, words in (("海边", ["海边"]), ("", [])):
                made = P.poster(template, dict(date="2026-03-12", title=title, stops=[], picks=[], moments=[]), Path(tmp), dict(P.BASE))
                self.assertEqual(made["words"], words)
                with Image.open(Path(tmp) / made["file"]) as im:
                    self.assertEqual(im.convert("L").getpixel((100, 65)) < 60, bool(words))

    def test_strangers_are_faces_of_some_size_that_do_not_come_back(self):
        pick = dict(faces=[[.1, .1, .2, .2], [.3, .1, .32, .13], [.5, .1, .6, .25]], recurring=[2])
        self.assertEqual(P.strangers(pick), 1)
        self.assertEqual(P.strangers(dict(faces=[], recurring=[])), 0)

    def test_a_busy_wall_reads_busier_than_a_clear_sky(self):
        with tempfile.TemporaryDirectory() as tmp:
            sky, wall = Path(tmp) / "sky.jpg", Path(tmp) / "wall.jpg"
            Image.new("RGB", (600, 800), (120, 160, 200)).save(sky)
            blocks = np.random.default_rng(3).integers(0, 256, (200, 150, 3), dtype=np.uint8)
            Image.fromarray(blocks).resize((600, 800), Image.Resampling.NEAREST).save(wall)
            clear = [[0, 0, 1, .3]]
            self.assertLess(P.busy(sky, [0, 0, 1, 1], clear), .05)
            self.assertGreater(P.busy(wall, [0, 0, 1, 1], clear), .5)
            self.assertEqual(P.busy(wall, [0, 0, 1, 1], []), 0)

    def test_a_masthead_keeps_its_hairlines_in_the_feed(self):
        import cv2
        from PIL import ImageDraw
        for size in (250, 200, 160, 120):
            im = Image.new("L", (2 * size, 2 * size), 0)
            ImageDraw.Draw(im).text((size // 2, size // 2), "H", font=P.font("bodoni-italic", size, 640), fill=255)
            seen = round(2 * size * 3 * P.FEED / P.SIZE[0])
            for picture, least in ((im, 128), (im.resize((seen, seen), Image.Resampling.BILINEAR), 64)):
                ink = (np.asarray(picture) >= least).astype(np.uint8)
                self.assertEqual(cv2.connectedComponents(ink)[0] - 1, 1, (size, picture.size))

    def test_a_face_hands_the_letters_it_lacks_to_the_nearest_face_that_draws_them(self):
        from PIL import ImageDraw
        self.assertEqual([P.face_for(face, text) for face, text in (("geometric", "Lisboa 12:09"), ("geometric", "里斯本"), ("monospace", "DEC 03"),
                                                                     ("monospace", "周三"), ("sans", "梧桐记"), ("script", "里斯本"), ("display", "里斯本"))],
                         ["geometric", "sans", "monospace", "sans", "sans", "serif", "serif"])
        rare = next(chr(u) for u in sorted(P.drawn("serif") - P.drawn("sans")) if 0x4e00 <= u <= 0x9fff)
        self.assertEqual(P.face_for("geometric", "里" + rare), "serif")
        # The cut of Noto Sans SC draws every Chinese character that a template or a look prints as it stands.
        fixed = set("周" + P.WEEKDAYS)
        for folder in ("posters", "looks"):
            for path in (Path(P.__file__).parent / folder).glob("*.json"):
                fixed |= set("".join(P.HAN.findall(path.read_text(encoding="utf8"))))
        self.assertEqual(sorted(c for c in fixed if ord(c) not in P.drawn("sans")), [])

        def ink(face, weight, text):
            im = Image.new("L", (400, 200), 0)
            ImageDraw.Draw(im).text((20, 20), text, font=P.font(face, 120, weight), fill=255)
            return np.asarray(im, dtype=float).sum()

        # Heavier words lay more ink, and the sans face drawn without a weight is the regular one, not the
        # thinnest that the font itself starts at. The medium cut of the mono face is its own file.
        self.assertGreater(ink("sans", None, "国"), ink("sans", 300, "国"))
        self.assertGreater(ink("sans", 800, "国"), ink("sans", None, "国"))
        self.assertGreater(ink("geometric", 800, "H"), ink("geometric", 300, "H"))
        self.assertGreater(ink("monospace", 500, "H"), ink("monospace", None, "H"))
        self.assertEqual([Path(P.font("monospace", 60, w).path).name for w in (None, 500)], ["DMMono-Regular.ttf", "DMMono-Medium.ttf"])

    def test_the_first_slot_takes_the_pick_that_leads_the_day_when_it_fits(self):
        magazine, = P.templates(["magazine"])
        with tempfile.TemporaryDirectory() as tmp:
            for k in (1, 2, 3):
                Image.new("RGB", (400, 300), (40 * k, 90, 120)).save(Path(tmp) / f"{k}.jpg")
            picks = [dict(number=k, score=s, width=400, height=300, print=f"{k}.jpg", lead=k == 2) for k, s in ((1, 3), (2, 1), (3, 2))]
            self.assertEqual(P.assign(magazine, picks, Path(tmp))[0][0]["pick"]["number"], 2)
            picks[1]["people"] = [[0, .1, 1, .9, .9]]
            self.assertEqual(P.assign(magazine, picks, Path(tmp))[0][0]["pick"]["number"], 1)

    def test_the_food_page_comes_last_in_cells_closest_in_shape_to_its_photographs(self):
        area = (P.SIZE[0] - 2 * P.MARGIN, P.SIZE[1] - 2 * P.MARGIN - 70 - P.GAP)
        self.assertEqual([P.grid(n, aspect, *area) for n, aspect in ((1, 4 / 3), (5, .75), (5, 4 / 3), (9, .75))],
                         [(1, 1), (3, 2), (2, 3), (3, 3)])
        with tempfile.TemporaryDirectory() as tmp:
            for name, shape in (("pick", (400, 300)), ("a", (300, 400)), ("b", (300, 400)), ("c", (300, 400))):
                Image.new("RGB", shape, (200, 120, 60)).save(Path(tmp) / f"{name}.jpg")
            pick = dict(number=1, sha256="1" * 64, time="2026-03-12T10:00:00", width=400, height=300, print="pick.jpg")
            plates = [dict(number=k, width=300, height=400, print=f"{name}.jpg") for k, name in ((7, "a"), (5, "b"), (6, "c"))]
            plates[2]["faces"] = [[.1, 0, .9, 1]]
            day = dict(date="2026-03-12", stops=[], picks=[pick], food=dict(photos=plates, left=[]))
            design = dict(P.BASE, paper="#f3eee4", ink="#262320", accent="#a4553a")
            made = P.carousel(day, Path(tmp), design)
            self.assertEqual([(c["file"], c["id"]) for c in made], [("carousel/01.jpg", "1" * 64), ("carousel/02.jpg", "food")])
            self.assertEqual(([c["number"] for c in made[1]["food"]], made[1]["columns"], made[1]["rows"]), ([7, 5, 6], 2, 2))
            self.assertEqual([c.get("whole", False) for c in made[1]["food"]], [False, False, True])
            self.assertEqual(size(Path(tmp) / "carousel/02.jpg"), ((1440, 1920), "JPEG"))
            self.assertEqual(len(P.carousel(dict(day, food=dict(photos=[], left=[])), Path(tmp), design)), 1)

    def test_every_template_is_drawn_or_skipped_with_its_reason(self):
        self.assertEqual([t["id"] for t in P.templates()], TEMPLATES)
        design = dict(P.BASE, paper="#f3eee4", ink="#262320", accent="#a4553a", dark="#2b3a4a", foil="#e8d3a0")
        with tempfile.TemporaryDirectory() as tmp:
            day = made_up(Path(tmp))
            posters, _ = P.render(day, Path(tmp), design)
            made = {p["template"]: p for p in posters}
            self.assertEqual(sorted(made), sorted(TEMPLATES))
            for name, p in made.items():
                self.assertIn("file", p, (name, p.get("skipped")))
                self.assertEqual(size(Path(tmp) / p["file"]), ((1440, 1920), "JPEG"))
                self.assertEqual(len(set(p["words"])), len(p["words"]), name)
                self.assertFalse(any("湖畔宾馆" in w for w in p["words"]), name)
            self.assertIn("湖光山色", made["vertical"]["words"])
            self.assertIn("35mm  f/2  1/250s  ISO 100", made["exif"]["words"])
            self.assertIn("望湖台", made["ticket"]["words"])
            self.assertIn("云谷寺", made["ticket"]["words"])
            untitled = {p["template"]: p for p in P.render(dict(day, title=""), Path(tmp), design)[0]}
            for name, p in untitled.items():
                self.assertIn("file", p, (name, p.get("skipped")))
                self.assertEqual(len(set(p["words"])), len(p["words"]), name)
            self.assertEqual(untitled["walk"]["words"].count("望湖台"), 1)
            ticket, = P.templates(["ticket"])
            stamps, = P.templates(["stamps"])
            back = dict(moment=7, start="2026-03-12T19:00:00", end="2026-03-12T19:30:00", place="望湖台", picks=[])
            self.assertEqual(P.poster(ticket, dict(day, moments=day["moments"] + [back]), Path(tmp), design)["skipped"],
                             "the day has no words for from")
            self.assertIn("file", P.poster(stamps, dict(day, moments=day["moments"][:3]), Path(tmp), design))
            vertical, = P.templates(["vertical"])
            self.assertIn("望湖台", P.poster(vertical, dict(day, title="Lake Day"), Path(tmp), design)["words"])
            latin = P.poster(vertical, dict(day, title="Lake Day", stops=[]), Path(tmp), design)
            self.assertEqual(latin["skipped"], "the day has no words for title")
            bare = P.poster(P.templates(["exif"])[0], made_up(Path(tmp), settings=False), Path(tmp), design)
            self.assertEqual(bare["skipped"], "no photograph for slot 1 gives its camera's settings")

    def test_no_picture_to_share_prints_the_name_of_a_hidden_stop(self):
        design = dict(P.BASE, paper="#f3eee4", ink="#262320", accent="#a4553a", dark="#2b3a4a", foil="#e8d3a0")
        with tempfile.TemporaryDirectory() as tmp:
            day = made_up(Path(tmp))
            self.assertEqual(day["stops"][4]["name"], "半山桥")

            def printed(seen):
                posters, pictures = P.render(seen, Path(tmp), design)
                found = [w for p in posters for w in p.get("words", [])] + [w for c in pictures for w in c.get("words", [])]
                slots = [None] + [dict(pick=p, index=k) for k, p in enumerate(seen["picks"])]
                return found, [str(v) for s in slots for v in P.fields(seen, s).values()] + [row[1] for row in P.stops(seen)]

            words, sources = printed(day)
            self.assertTrue(any("半山桥" in w for w in words) and any("半山桥" in w for w in sources))
            words, sources = printed(public(day, {4: "within a stop's radius of a place to stay"}))
            self.assertFalse(any("半山桥" in w for w in words + sources))
            self.assertTrue(any("云谷寺" in w for w in words))
            self.assertEqual(day["stops"][4]["name"], "半山桥")

    def test_printed_times_stand_in_order_from_as_many_moments_as_the_day_has(self):
        booth, = P.templates(["booth"])
        with tempfile.TemporaryDirectory() as tmp:
            day = made_up(Path(tmp), scores=(9, 8.9, 1, 2, 3, 4, 5, 6, 7))
            slots, why = P.assign(booth, day["picks"], Path(tmp))
            self.assertIsNone(why)
            times = [s["pick"]["time"] for s in slots]
            self.assertEqual(times, sorted(times))
            self.assertEqual(len({s["pick"]["moment"] for s in slots}), 4)
            quad, = P.templates(["quad"])
            self.assertFalse(any("{time}" in json.dumps(e) for e in quad["elements"]))
            self.assertEqual(len(P.assign(quad, day["picks"], Path(tmp))[0]), 4)

    def test_a_walk_takes_one_photograph_of_each_of_four_named_stops(self):
        walk, = P.templates(["walk"])
        with tempfile.TemporaryDirectory() as tmp:
            day = made_up(Path(tmp))
            slots, why = P.assign(walk, day["picks"], Path(tmp))
            self.assertIsNone(why)
            spots = [s["pick"]["place"] for s in slots]
            self.assertEqual(len(set(spots)), 4)
            self.assertNotIn("湖畔宾馆", spots)
            for p in day["picks"]:
                if p["place"] in ("半山桥", "云谷寺"):
                    p["place"] = "听松亭"
            self.assertEqual(P.assign(walk, day["picks"], Path(tmp))[1],
                             "no photographs of different named stops fit the slots in the order they were taken")

    def test_lines_are_even_and_upright_words_are_chinese_alone(self):
        f = P.font("serif", 100, 700)
        self.assertEqual(P.balanced("走到大陆的尽头", f, 560), ["走到大陆", "的尽头"])
        self.assertEqual(P.balanced("12:00  Mercado Azul do Norte\n13:00  Ponte de Ferro", P.font("serif", 30), 300),
                         ["12:00  Mercado", "Azul do Norte", "13:00  Ponte", "de Ferro"])
        canvas = Image.new("RGB", (400, 900), "white")
        spec = dict(text=["{title}", "{city}"], box=[100, 0, 200, 900], size=150, vertical=True, colour="black")
        self.assertEqual(P.write(canvas, spec, dict(title="Lake", city="湖畔"), dict(P.BASE)), "湖畔")
        self.assertIsNone(P.write(canvas, spec, dict(title="Lake", city="Vila"), dict(P.BASE)))
        self.assertEqual(P.write(canvas, dict(spec, least=150), dict(title="湖光山色与云海", city="湖畔"), dict(P.BASE)), "湖畔")
        self.assertLess(np.asarray(canvas.convert("L"))[:, 100:300].min(), 60)

    def test_the_camera_settings_of_a_photograph(self):
        from sycamo.stills import exposure
        with tempfile.TemporaryDirectory() as tmp:
            tags = Image.Exif()
            tags[272] = "Camera X"
            inner = tags.get_ifd(34665)
            inner.update({33434: 1 / 122, 33437: 1.8, 34855: 640, 37386: 5.96, 41989: 26})
            Image.new("RGB", (40, 30)).save(Path(tmp) / "a.jpg", exif=tags)
            self.assertEqual(exposure(Path(tmp) / "a.jpg"), dict(camera="Camera X", focal="26mm", aperture="f/1.8", shutter="1/122s", iso="ISO 640"))
            tags = Image.Exif()
            tags[272] = "video"
            Image.new("RGB", (40, 30)).save(Path(tmp) / "b.jpg", exif=tags)
            self.assertEqual(exposure(Path(tmp) / "b.jpg"), {})
            self.assertEqual(exposure(Path(tmp) / "none.jpg"), {})

    def test_a_card_can_be_round_seen_through_and_shadowed(self):
        canvas = Image.new("RGB", (300, 300), "white")
        P.rule(canvas, dict(box=[100, 100, 100, 100], colour="#000000", alpha=.5, radius=30), dict(P.BASE))
        grey = np.asarray(canvas.convert("L"))
        self.assertTrue(120 <= grey[150, 150] <= 135)
        self.assertGreater(grey[101, 101], 250)
        self.assertGreater(grey[215, 160], 250)
        P.rule(canvas, dict(box=[100, 100, 100, 100], colour="black", shadow=True), dict(P.BASE))
        self.assertLess(np.asarray(canvas.convert("L"))[215, 160], 250)

    def test_a_template_the_day_cannot_fill_is_skipped_with_the_reason(self):
        frames, = P.templates(["frames"])
        picks = [dict(number=k, score=1, width=400, height=300) for k in range(3)]
        self.assertEqual(P.assign(frames, picks, Path("."))[1], "needs 5 photographs, the day has 3")
        with self.assertRaisesRegex(ValueError, "No poster template nonesuch"):
            P.templates(["magazine", "nonesuch"])


class Picks(unittest.TestCase):
    def rows(self):
        return [dict(number=k, name=f"IMG_{k:04}.jpg", sha256=f"{k:064x}", file=f"{k}.jpg", scene=1 if k <= 6 else 2,
                     quality=1 - k / 10, highlights=0, time=f"2026-03-12T10:{k:02}:00") for k in range(1, 9)]

    def vectors(self):
        found = {k: np.eye(8)[k - 1] for k in range(1, 9)}
        found[2] = np.eye(8)[0] * .95 + np.eye(8)[1] * .31
        found[2] /= np.linalg.norm(found[2])
        return found

    def test_a_moment_gives_at_most_three_and_no_look_alikes(self):
        chosen, passed = D.picks(self.rows(), {}, {}, self.vectors())
        self.assertEqual([p["number"] for p in chosen], [1, 3, 4, 7, 8])
        self.assertEqual({p["number"]: p["reason"] for p in passed},
                         {2: "looks like a chosen photograph", 5: "its moment holds enough chosen photographs",
                          6: "its moment holds enough chosen photographs"})
        self.assertEqual([p["number"] for p in D.picks(self.rows(), {}, {}, {})[0]], [1, 7])

    def test_a_persons_choice_comes_first_and_counts_in_its_moment(self):
        chosen, _ = D.picks(self.rows(), {"keep": [6]}, {}, self.vectors())
        self.assertEqual([(p["number"], p["rule"]) for p in chosen],
                         [(1, "best of the rest"), (3, "best of the rest"), (6, "kept"), (7, "best of the rest"), (8, "best of the rest")])
        shown = {f"{5:064x}": ["a-1"]}
        self.assertEqual(D.picks(self.rows(), {"omit": {"1": "blurred"}}, shown, self.vectors())[0][0]["number"], 2)
        self.assertIn((5, "posted"), [(p["number"], p["rule"]) for p in D.picks(self.rows(), {}, shown, self.vectors())[0]])

    def test_a_day_that_lists_its_own_picks_takes_them_and_passes_over_the_rest(self):
        chosen, passed = D.picks(self.rows(), {"lead": [2], "keep": [6]}, {}, self.vectors(), listed=[2, 5, 6, 99])
        self.assertEqual([(p["number"], p["rule"], p["lead"]) for p in chosen], [(2, "lead", True), (5, "chosen", False), (6, "kept", False)])
        self.assertEqual([(p["number"], p["time"], p["reason"]) for p in passed],
                         [(k, f"2026-03-12T10:{k:02}:00", "the day lists its own picks") for k in (1, 3, 4, 7, 8)])
        chosen, passed = D.picks(self.rows(), {}, {}, self.vectors(), most=2, listed=[1, 2, 3])
        self.assertEqual(([p["number"] for p in chosen], {p["number"]: p["reason"] for p in passed}[3]), ([1, 2], "the day is full"))
        self.assertEqual([p["number"] for p in D.picks(self.rows(), {"omit": {"5": "blurred"}}, {}, self.vectors(), listed=[5, 6])[0]], [6])

    def day(self):
        """A day of one traveller, a: a view, a smiling, a frowning, a stranger, a plate, things with a's face, and
        two more of the smiling a's moment five and thirty seconds after it."""
        glad, cross = [0, 0, 0, .9, .1, 0, 0], [0, 0, 0, .1, .9, 0, 0]
        figure, face = [.3, .1, .7, .9, 1], [.45, .15, .55, .3]

        def row(k, scene, at, kind, quality, people=(), faces=(), looks=(), members=()):
            return dict(number=k, name=f"IMG_{k:04}.jpg", sha256=f"{k:064x}", file=f"{k}.jpg", scene=scene, time=f"2026-03-12T{at}",
                        quality=quality, highlights=0, aesthetic=5, human_share=max((round((c - a) * (d - b) * s, 3) for a, b, c, d, s in people), default=0),
                        kinds={k: float(k == kind) for k in ("scenery", "people", "food", "things")}, people=list(people), faces=list(faces),
                        looks=[dict(feelings=f, turn=0) for f in looks], members=list(members))
        return [row(1, 1, "10:00:00", "scenery", 1), row(2, 2, "11:00:00", "people", 1.8, [figure], [face], [glad], [[0, "a", "marked", None]]),
                row(3, 3, "12:00:00", "people", 1.8, [figure], [face], [cross], [[0, "a", "strict", .6]]),
                row(4, 4, "13:00:00", "people", 2.1, [[.2, .1, .8, .9, 1]], [face], [glad]), row(5, 5, "14:00:00", "food", 1.5),
                row(6, 6, "15:00:00", "things", 1, faces=[[.1, .1, .15, .17]], looks=[glad], members=[[0, "a", "loose", .4]]),
                row(7, 2, "11:00:05", "people", 1.7, [figure], [face], [glad], [[0, "a", "strict", .7]]),
                row(8, 2, "11:00:30", "people", 1.6, [figure], [face], [glad], [[0, "a", "strict", .7]])]

    def test_the_travellers_smiles_weigh_in_and_strangers_plates_and_one_shot_stay_out(self):
        rows, vectors = self.day(), {k: np.eye(8)[k - 1] for k in range(1, 9)}
        chosen, passed = D.picks(rows, {}, {}, vectors, party=["a"])
        self.assertEqual([(p["number"], p["lead"]) for p in chosen], [(1, False), (2, True), (8, False), (3, False), (6, False)])
        scores = {p["number"]: p["score"] for p in chosen}
        self.assertAlmostEqual(scores[2] - scores[3], (.8 + .42) * (.9 - .1))
        self.assertEqual({p["number"]: (p["reason"], p.get("like"), p.get("seconds")) for p in passed},
                         {4: ("its subject is not a traveller", None, None), 5: ("it shows food and no traveller", None, None),
                          7: ("one shot with a chosen photograph", 2, 5.)})
        self.assertEqual({k: chosen[1][k] for k in ("travellers", "kind", "subject", "smile", "credit")},
                         dict(travellers=["a"], kind="people", subject="traveller", smile=.9, credit=1.22))
        kept = D.picks(rows, {"keep": [4, 5], "lead": [3]}, {}, vectors, party=["a"])[0]
        self.assertEqual({p["number"]: p["rule"] for p in kept if p["rule"] != "best of the rest"}, {3: "lead", 4: "kept", 5: "kept"})
        self.assertEqual([p["number"] for p in kept if p["lead"]], [3])
        before, passed = D.picks(rows, {}, {}, vectors)
        self.assertEqual([p["number"] for p in before], [1, 2, 7, 8, 3, 4, 5, 6])
        self.assertFalse(any(p["lead"] or "travellers" in p for p in before) or any("travellers" in p for p in passed))
        self.assertEqual([p["number"] for p in D.picks(rows, {"lead": [1]}, {}, vectors)[0] if p["lead"]], [1])

    def test_the_food_page_takes_the_plates_held_back_best_first_and_a_person_sets_it(self):
        rows = self.day()
        rows += [dict(rows[4], number=k, name=f"IMG_{k:04}.jpg", sha256=f"{k:064x}", file=f"{k}.jpg", scene=scene, time=f"2026-03-12T{at}", quality=q)
                 for k, scene, at, q in ((9, 7, "16:00:00", 1.4), (10, 7, "16:00:20", 1.3), (11, 8, "17:00:00", 1.2), (12, 7, "16:05:00", 1.25))]
        vectors = {k: np.eye(12)[k - 1] for k in range(1, 13)}
        vectors[10] = (np.eye(12)[8] * .95 + np.eye(12)[9] * .31) / np.linalg.norm([.95, .31])
        chosen, passed = D.picks(rows, {}, {}, vectors, party=["a"])
        page, left = D.food(chosen, passed, rows, {}, vectors)
        self.assertEqual([(p["number"], p["rule"]) for p in page], [(5, "held food"), (9, "held food"), (12, "held food"), (11, "held food")])
        self.assertEqual(left, [dict(number=10, reason="looks like a photograph on the page", like=9, likeness=.951)])
        self.assertEqual(D.food(chosen, passed, rows, {}, vectors, most=2)[1], [dict(number=n, reason="the page is full") for n in (10, 11, 12)])
        self.assertEqual([(e["number"], e["reason"], e.get("held")) for e in D.food(chosen, passed, rows, {}, vectors, share=1)[1]],
                         [(10, "looks like a photograph on the page", None), (12, "its moment holds enough photographs on the page", 1)])
        page, left = D.food(chosen, passed, rows, {"food": {"11": True, "5": False, "1": True}}, vectors)
        self.assertEqual([(p["number"], p["rule"]) for p in page], [(11, "food"), (1, "food"), (9, "held food"), (12, "held food")])
        self.assertEqual([(e["number"], e["reason"]) for e in left], [(5, "a person keeps it off the page"), (10, "looks like a photograph on the page")])
        seated = [dict(r, people=[[.3, .4, .4, .85, .7]]) if r["number"] == 12 else r for r in rows]
        self.assertIn(dict(number=12, reason="it shows a person"), D.food(*D.picks(seated, {}, {}, vectors, party=["a"]), seated, {}, vectors)[1])
        self.assertEqual(D.food(*D.picks(rows, {}, {}, vectors), rows, {}, vectors), ([], []))
        full = {p["number"]: p["reason"] for p in D.picks(rows, {}, {}, vectors, most=1, party=["a"])[1]}
        self.assertEqual((full[5], full[9]), ("it shows food and no traveller",) * 2)

    def test_each_rule_of_the_day_switches_off_alone_and_a_persons_choice_holds(self):
        rows, vectors = self.day(), {k: np.eye(8)[k - 1] for k in range(1, 9)}

        def run(off, story=None, most=D.MOST):
            chosen, passed = D.picks(rows, story or {}, {}, vectors, most=most, party=["a"], off=off)
            return chosen, {p["number"]: p["reason"] for p in passed}

        chosen, passed = run({"held"})
        self.assertEqual(([p["number"] for p in chosen], passed), ([1, 2, 8, 3, 4, 5, 6], {7: "one shot with a chosen photograph"}))
        self.assertEqual([p["number"] for p in run({"shot"})[0]], [1, 2, 7, 8, 3, 6])
        scores = {p["number"]: p["score"] for p in run({"smile"})[0]}
        self.assertEqual(scores[2], scores[3])
        self.assertFalse(any(p["lead"] for p in run({"lead"})[0]))
        self.assertEqual([p["number"] for p in run({"lead"}, {"lead": [3]})[0] if p["lead"]], [3])
        chosen, passed = D.picks(rows, {}, {}, vectors, party=["a"])
        self.assertEqual(D.food(chosen, passed, rows, {}, vectors, off={"food"}), ([], []))
        self.assertEqual([p["number"] for p in D.food(chosen, passed, rows, {"food": {"5": True}}, vectors, off={"food"})[0]], [5])
        self.assertEqual(D.food(*D.picks(rows, {}, {}, vectors, party=["a"], off={"held"}), rows, {}, vectors), ([], []))
        full = D.picks(rows, {}, {}, vectors, most=2, party=["a"], off={"held"})
        self.assertEqual([p["number"] for p in D.food(*full, rows, {}, vectors)[0]], [5])

    def test_only_a_face_marked_or_taken_strictly_lets_a_photograph_lead(self):
        row = self.day()[1]
        self.assertTrue(D.seen(row, ["a"])["lead"])
        loose = D.seen(dict(row, members=[[0, "a", "loose", .4]]), ["a"])
        self.assertEqual((loose["lead"], loose["subject"], loose["held"]), (False, "traveller", None))
        nobody = D.seen(dict(row, members=[[0, None, "marked", None]]), ["a"])
        self.assertEqual((nobody["travellers"], nobody["subject"], nobody["held"], nobody["smile"]), ([], "someone else", "its subject is not a traveller", 1.))
        short = D.seen(dict(row, people=[[.3, .2, .7, .27, 1]], faces=[[.45, .21, .55, .26]]), ["a"])
        self.assertEqual((short["subject"], short["credit"]), (None, .42))


class Faces(unittest.TestCase):
    def test_a_face_comes_back_only_across_an_hour(self):
        times = {1: "2026-03-12T10:00:00", 2: "2026-03-12T10:02:00", 3: "2026-03-12T10:05:00", 4: "2026-03-12T10:09:00",
                 5: "2026-03-12T13:00:00", 6: "2026-03-12T16:00:00", 7: "2026-03-13T09:00:00"}
        rows = [dict(number=k, roll="a", time=t, local_time=t) for k, t in times.items()]
        stranger, traveller = np.eye(4)[0], np.eye(4)[1]
        features = [(1, 0, stranger), (1, 1, traveller), (2, 0, stranger), (3, 0, stranger), (4, 0, stranger),
                    (5, 0, traveller), (6, 0, traveller), (7, 0, traveller)]
        results = {k: {} for k in times}
        recurring(rows, results, features)
        self.assertEqual({k: r["recurring"] for k, r in results.items() if r.get("recurring")}, {1: [1], 5: [0], 6: [0], 7: [0]})
        results = {k: {} for k in times}
        recurring([dict(r, time=None) for r in rows], results, features)
        self.assertEqual(results[2].get("recurring"), [0])


class Day(unittest.TestCase):
    def test_a_day_knows_its_travellers_by_the_faces_marked_on_the_trip(self):
        class Judge:
            """A stand-in for the models: every still a view with one happy face, the same face throughout."""
            def __init__(self, folder, recognition=True):
                pass

            def __call__(self, path, image=True):
                with Image.open(path) as im:
                    plate = np.asarray(im.convert("RGB"))[..., 0].mean() > 100
                if plate:
                    return dict(topics={"food": .3}, aesthetic=5., kinds=dict(scenery=0., people=0., food=1., things=0.), faces=[], looks=[]), []
                found = dict(topics={"view": .3}, aesthetic=5., kinds=dict(scenery=1., people=0., food=0., things=0.)) if image else {}
                found["faces"] = [[.4, .3, .6, .5]]
                if image:
                    found["looks"] = [dict(feelings=[0, 0, 0, 1, 0, 0, 0], turn=0.)]
                return found, [(0, np.full(4, .5), True)]

        with tempfile.TemporaryDirectory() as tmp:
            photos, root, story = Path(tmp) / "photos", Path(tmp) / "project", Path(tmp) / "story.json"
            photos.mkdir()
            for k in range(4):
                photo(photos / f"{k}.jpg", f"2026:03:12 1{k}:00:00", k)
            story.write_text(json.dumps(dict(members=MEMBERS, theme="catalogue", faces={"1": [["a", [.4, .3, .6, .5]]]})), encoding="utf8")
            with patch("sycamo.insight.Judge", Judge):
                quiet(book, ["--photos", str(photos), "--story", str(story), "--lite", "--insights", str(Path(tmp) / "models"),
                             "--title", "海边", "--city", "Coast", "--project", str(root), "--prepare"])
                quiet(command, ["day", str(root), "2026-03-12", "--disable", "video", "--disable", "live", "--disable", "looks"])
            out = root / "days" / "2026-03-12"
            day = record(out)
            picks = day["picks"]
            self.assertEqual([p["travellers"] for p in picks], [["a"]] * len(picks))
            self.assertEqual(sum(p["lead"] for p in picks), 1)
            plate, = day["food"]["photos"]
            self.assertEqual((plate["rule"], plate["print"], plate["time"]), ("held food", "food/01.jpg", "2026-03-12T13:00:00"))
            self.assertEqual(size(out / plate["print"])[1], "JPEG")
            carousel = day["carousel"]
            self.assertEqual((day["off"], day["on"], day["essay"], day["route"]["marks"]), (["essay", "live", "looks", "video"], [], None, []))
            self.assertFalse("video" in day or (out / "video").exists())
            self.assertEqual([c["file"] for c in carousel], [f"carousel/{k:02}.jpg" for k in range(1, len(picks) + 2)])
            self.assertEqual([c.get("number") for c in carousel], [p["number"] for p in picks] + [None])
            self.assertEqual([c["number"] for c in carousel[-1]["food"]], [plate["number"]])
            quiet(command, ["day", str(root), "2026-03-12", "--out", str(Path(tmp) / "essay"), "--enable", "essay", "--disable", "video", "--disable", "live", "--disable", "looks"])
            told = record(Path(tmp) / "essay")
            essay, carousel = told["essay"], told["carousel"]
            self.assertEqual((told["off"], told["on"], essay["rule"], essay["lead"]),
                             (["live", "looks", "video"], ["essay"], "essay", next(p["number"] for p in picks if p["lead"])))
            self.assertEqual([c.get("number") for c in carousel], essay["order"][:-1] + [None, essay["ending"]])
            self.assertEqual([c["number"] for c in carousel[-2]["food"]], [plate["number"]])
            quiet(command, ["day", str(root), "2026-03-12", "--out", str(Path(tmp) / "alone"), "--disable", "travellers", "--disable", "food",
                            "--enable", "essay", "--disable", "essay", "--disable", "route", "--disable", "video", "--disable", "live", "--disable", "looks"])
            alone = record(Path(tmp) / "alone")
            self.assertEqual((alone["off"], alone["on"], alone["food"]["photos"], len(alone["carousel"])),
                             (["essay", "food", "live", "looks", "route", "travellers", "video"], [], [], len(alone["picks"])))
            self.assertEqual((alone["essay"], alone["route"]), (None, None))
            self.assertFalse(any("travellers" in p or p["lead"] for p in alone["picks"]))
            for wrong in (["--disable", "nonesuch"], ["--enable", "food"]):
                with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                    command(["day", str(root), "2026-03-12", *wrong])

    def test_no_picture_of_a_day_names_a_stop_beside_where_the_travellers_sleep(self):
        def at(east):
            return [10.0, round(20 + east / (6371000 * np.radians(1) * np.cos(np.radians(10))), 7)]

        shots = [("11 18:00", 50000), ("11 18:05", 50010), ("12 09:00", 0), ("12 09:05", 10), ("12 10:00", 3000), ("12 10:05", 3010),
                 ("12 12:00", 200), ("12 12:05", 210), ("12 14:00", 5000), ("12 14:05", 5010),
                 ("13 08:00", -30000), ("13 08:05", -30010), ("13 09:00", 220), ("13 09:05", 230), ("13 12:00", -50000), ("13 12:05", -50010)]
        with tempfile.TemporaryDirectory() as tmp:
            photos, root, story = Path(tmp) / "photos", Path(tmp) / "project", Path(tmp) / "story.json"
            photos.mkdir()
            for k, (when, east) in enumerate(shots):
                tags = Image.Exif()
                tags[36867] = f"2026:03:{when}:00"
                lat, lon = at(east)
                tags[34853] = {1: "N", 2: degrees(lat), 3: "E", 4: degrees(lon)}
                Image.new("RGB", (324, 243), (20 + 19 * k, 200 - 13 * k, 60 + 11 * k)).save(photos / f"{k}.jpg", exif=tags)
            places = [["湖畔宾馆", *at(0)], ["听松亭", *at(3000)], ["望湖台", *at(200)], ["云谷寺", *at(5000)]]
            story.write_text(json.dumps(dict(theme="catalogue", places=places)), encoding="utf8")
            quiet(book, ["--photos", str(photos), "--story", str(story), "--lite", "--title", "海边", "--city", "Coast",
                         "--project", str(root), "--prepare"])
            for off in ([], ["--disable", "route"]):
                out = Path(tmp) / f"day{len(off)}"
                quiet(command, ["day", str(root), "2026-03-12", "--out", str(out), *off, "--disable", "video", "--disable", "live", "--disable", "looks"])
                day = record(out)
                self.assertEqual([s["name"] for s in day["stops"]], ["湖畔宾馆", "听松亭", "望湖台", "云谷寺"])
                self.assertEqual([(h["stop"], h["reason"]) for h in day["hidden"]],
                                 [(0, "its name is a place to stay"), (2, "within a stop's radius of a place to stay")])
                words = [w for p in [*day["posters"], *day["carousel"]] for w in p.get("words", [])]
                self.assertFalse(any("望湖台" in w or "湖畔宾馆" in w for w in words), off)
                self.assertTrue(any("听松亭" in w for w in words) and any("云谷寺" in w for w in words), off)
                self.assertIn("望湖台", [p["place"] for p in day["picks"]])
                self.assertTrue(any(c.get("mat") and any("云谷寺" in w for w in c["words"]) for c in day["carousel"]), off)
            self.assertEqual(day["route"], None)
            out = Path(tmp) / "later"
            quiet(command, ["day", str(root), "2026-03-13", "--out", str(out), "--disable", "video", "--disable", "live", "--disable", "looks"])
            day = record(out)
            self.assertEqual([s.get("name") for s in day["stops"]], ["", "望湖台", ""])
            self.assertEqual([(h["stop"], h["reason"]) for h in day["hidden"]], [
                (1, "within a stop's radius of a place to stay the story names"), (2, "where the trip ended, which may be the home")])
            self.assertFalse(any("望湖台" in w for p in [*day["posters"], *day["carousel"]] for w in p.get("words", [])))

    def test_the_example_day_without_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            args = ["--photos", str(EXAMPLE / "photos"), "--story", str(EXAMPLE / "story.json"), "--zone", "Europe/Lisbon", "--lite",
                    "--title", "海边", "--city", "Coast", "--project", str(root), "--prepare"]
            for roll in ROLLS:
                args += ["--roll", roll]
            quiet(book, args)
            quiet(command, ["day", str(root), "2025-12-03", "--disable", "video", "--disable", "live"])
            out = root / "days" / "2025-12-03"
            day = record(out)
            picks = day["picks"]
            self.assertEqual((day["date"], day["member"], day["counts"]["picks"]), ("2025-12-03", None, len(picks)))
            self.assertTrue(1 <= len(picks) <= 9)
            self.assertEqual([p["time"] or "" for p in picks], sorted(p["time"] or "" for p in picks))
            self.assertLessEqual({p["rule"] for p in picks}, RULES)
            self.assertEqual(len({p["moment"] for p in picks}), len(picks))
            for k, p in enumerate(picks, 1):
                self.assertEqual(p["print"], f"picks/{k:02}.jpg")
                self.assertEqual(size(out / p["print"])[1], "JPEG")
            candidates = {n for m in day["moments"] for n in m["candidates"]}
            self.assertEqual({p["number"] for p in picks} | {p["number"] for p in day["passed"]}, candidates)
            self.assertFalse((out / "develop").exists())
            made = {p["template"]: p for p in day["posters"]}
            self.assertEqual([p["template"] for p in day["posters"]], TEMPLATES)
            self.assertTrue(made["route"]["skipped"].startswith("needs 3 named stops"))
            self.assertIn("file", made["magazine"])
            for p in made.values():
                self.assertTrue("file" in p or "skipped" in p)
                if "file" in p:
                    self.assertEqual(size(out / p["file"]), ((1440, 1920), "JPEG"))
                    self.assertEqual(len(set(p["words"])), len(p["words"]))
            self.assertEqual(len(day["carousel"]), len(picks))
            # Each page is named by its photograph's SHA-256, and each photograph passed over carries its own.
            sha = {p["number"]: p["sha256"] for p in picks}
            self.assertEqual([c["id"] for c in day["carousel"]], [sha[c["number"]] for c in day["carousel"]])
            self.assertTrue(all(len(p["sha256"]) == 64 and p["sha256"] not in sha.values() for p in day["passed"]))
            names = {day["stops"][h["stop"]].get("name") for h in day["hidden"]} - {None, ""}
            self.assertFalse(any(n in w for n in names for p in [*made.values(), *day["carousel"]] for w in p.get("words", [])))
            for c in day["carousel"]:
                self.assertEqual(size(out / c["file"]), ((1440, 1920), "JPEG"))
            # Every look draws the carousel's pages in its order, and each picture to choose from has a small copy.
            self.assertEqual([(t["id"], t["name"]) for t in day["looks"]], [("original", "原图")] + [(t["id"], t["name"]) for t in looks()])
            self.assertEqual(day["looks"][0]["files"], [c["file"] for c in day["carousel"]])
            for look in day["looks"][1:]:
                self.assertEqual(look["files"], [f"looks/{look['id']}/{Path(c['file']).name}" for c in day["carousel"]])
                for f in look["files"]:
                    self.assertEqual(size(out / f), ((1440, 1920), "JPEG"))
            shown = [p["file"] for p in day["posters"] if "file" in p] + [f for look in day["looks"] for f in look["files"]]
            self.assertEqual(day["previews"], "small")
            self.assertEqual(sorted(p.relative_to(out / "small").as_posix() for p in (out / "small").rglob("*.jpg")),
                             sorted(shown + [p["small"].removeprefix("small/") for p in day["passed"]]))
            for f in shown:
                self.assertEqual(size(out / "small" / f), ((480, 640), "JPEG"))
            # Each photograph passed over has its time and a small copy as long as a small copy of a picture is tall.
            self.assertTrue(day["passed"])
            for p in day["passed"]:
                self.assertEqual((p["small"], p["time"][:10]), (f"small/passed/{p['number']}.jpg", "2025-12-03"))
                (w, h), kind = size(out / p["small"])
                self.assertEqual((max(w, h), kind), (640, "JPEG"))
            self.assertEqual(day["story"], D.story_digest(json.loads(project.latest(root).read_text(encoding="utf8")), "2025-12-03"))
            again = Path(tmp) / "again"
            quiet(command, ["day", str(root), "2025-12-03", "--out", str(again), "--templates", "magazine", "--disable", "video", "--disable", "live", "--disable", "looks"])
            second = record(again)
            self.assertEqual(([t["id"] for t in second["looks"]], sorted(p.name for p in (again / "small").iterdir())), (["original"], ["carousel", "passed", "posters"]))
            self.assertEqual([p["template"] for p in second["posters"]], ["magazine"])
            self.assertEqual([p["number"] for p in second["picks"]], [p["number"] for p in picks])
            self.assertEqual((again / "posters/magazine.jpg").read_bytes(), (out / "posters/magazine.jpg").read_bytes())
            # A day that lists its own picks under its entry of the story takes them, and the pick it leaves out is
            # passed over for them, with a small copy to be chosen again.
            told = json.loads(project.latest(root).read_text(encoding="utf8"))
            left, taken = picks[0]["number"], day["passed"][0]["number"]
            mine = [taken] + [p["number"] for p in picks[1:]]
            told.setdefault("days", {}).setdefault("2025-12-03", {})["picks"] = mine
            told["days"]["2025-12-03"]["captions"] = {str(n): f" 海风  {k} " for k, n in enumerate(mine)}
            (root / "story.private.json").write_text(json.dumps(told, ensure_ascii=False), encoding="utf8")
            listed = Path(tmp) / "listed"
            quiet(command, ["day", str(root), "2025-12-03", "--out", str(listed), "--templates", "magazine", "--disable", "video", "--disable", "live", "--disable", "looks"])
            third = record(listed)
            self.assertEqual(sorted(p["number"] for p in third["picks"]), sorted(mine))
            self.assertEqual(next(p["rule"] for p in third["picks"] if p["number"] == taken), "chosen")
            self.assertEqual(next(p["reason"] for p in third["passed"] if p["number"] == left), "the day lists its own picks")
            self.assertTrue((listed / "small" / "passed" / f"{left}.jpg").is_file())
            # Its words for each photograph stand in the pick with their spaces made single, and on the photograph's page.
            self.assertEqual({p["number"]: p["caption"] for p in third["picks"]}, {n: f"海风 {k}" for k, n in enumerate(mine)})
            matted = [c for c in third["carousel"] if c.get("mat")]
            self.assertTrue(matted)
            self.assertTrue(all(f"海风 {mine.index(c['number'])}" in c["words"][0] for c in matted))
            self.assertNotEqual(third["story"], second["story"])
            with self.assertRaisesRegex(ValueError, "No poster template nonesuch"):
                D.make(root, date(2025, 12, 3), Path(tmp) / "none", only=["nonesuch"])
            with self.assertRaisesRegex(ValueError, "not a member"):
                D.make(root, date(2025, 12, 3), Path(tmp) / "none", member="z")
            with self.assertRaisesRegex(ValueError, "exists"):
                D.make(root, date(2025, 12, 3), again)
            self.assertFalse((Path(tmp) / "none").exists())
            self.assertFalse((root / "book").exists())

    def test_two_travellers_see_the_day_and_a_member_sees_their_own_posts(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            photos, root = base / "photos", base / "project"
            for roll in ("phone-a", "phone-b"):
                (photos / roll).mkdir(parents=True)
            photo(photos / "phone-a" / "IMG_0001.jpg", "2026:03:12 14:02:00", 0)
            photo(photos / "phone-a" / "IMG_0002.jpg", "2026:03:12 14:10:00", 1)
            shutil.copyfile(photos / "phone-a" / "IMG_0002.jpg", photos / "phone-b" / "IMG_5002.jpg")
            photo(photos / "phone-b" / "IMG_5003.jpg", "2026:03:12 16:00:00", 2)
            photo(photos / "phone-a" / "IMG_0004.jpg", "2026:03:12 16:30:00", 3)
            photo(photos / "phone-a" / "IMG_0005.jpg", "2026:03:13 10:05:00", 4)
            sha = {name: hashlib.sha256((photos / path).read_bytes()).hexdigest() for name, path in
                   (("shared", "phone-a/IMG_0002.jpg"), ("later", "phone-b/IMG_5003.jpg"), ("last", "phone-a/IMG_0004.jpg"))}
            (base / "story.json").write_text(json.dumps(dict(members=MEMBERS, carriers={"phone-a": "a", "phone-b": "b"})))
            quiet(book, ["--lite", "--project", str(root), "--prepare", "--photos", str(photos), "--roll", "phone-a", "--roll", "phone-b",
                         "--story", str(base / "story.json"), "--title", "海边", "--city", "Coast"])
            sent = [
                dict(id="a-1", author="a", at="2026-03-12T14:12:00+00:00", text="海边的风好大。", photos=[{"sha256": sha["shared"]}]),
                dict(id="b-1", author="b", at="2026-03-12T14:13:00+00:00", text="同一张照片，我也想说一句。", photos=[{"sha256": sha["shared"]}]),
                dict(id="b-2", author="b", at="2026-03-12T14:20:00+00:00", text="门口见？", book=False),
                dict(id="a-3", author="a", at="2026-03-13T08:05:00+00:00", text="补记：傍晚那家店的橙子。", about={"photo": sha["later"]}),
                dict(id="b-9", author="b", at="2026-03-12T16:31:00+00:00", text="只有我看得到的一句。", visible="author",
                     photos=[{"sha256": sha["last"]}]),
            ]
            (base / "posts.json").write_text(json.dumps(sent, ensure_ascii=False), encoding="utf8")
            quiet(command, ["post", str(root), str(base / "posts.json")])
            quiet(command, ["day", str(root), "2026-03-12", "--disable", "video", "--disable", "live", "--disable", "looks"])
            trip = record(root / "days/2026-03-12")
            self.assertEqual({p["id"] for p in trip["posts"]}, {"a-1", "b-1", "a-3"})
            home = {n: m["moment"] for m in trip["moments"] for n in m["posts"]}
            moment = {m["moment"]: m for m in trip["moments"]}
            self.assertEqual(home["a-1"], home["b-1"])
            self.assertIn("b", moment[home["a-3"]]["carriers"])
            rules = {p["sha256"]: p["rule"] for p in trip["picks"]}
            self.assertEqual(rules[sha["shared"]], "posted")
            self.assertNotEqual(rules.get(sha["last"]), "posted")
            words = " ".join(w for p in trip["posters"] for w in p.get("words", []))
            for post in sent:
                self.assertNotIn(post["text"], words)
            quiet(command, ["day", str(root), "2026-03-12", "--member", "b", "--out", str(base / "b"), "--disable", "video", "--disable", "live", "--disable", "looks"])
            mine = record(base / "b")
            self.assertEqual((mine["member"], {p["id"] for p in mine["posts"]}), ("b", {"a-1", "b-1", "a-3", "b-9"}))
            self.assertEqual({p["sha256"]: p["rule"] for p in mine["picks"]}[sha["last"]], "posted")
            quiet(command, ["day", str(root), "2026-03-12", "--member", "a", "--out", str(base / "a"), "--disable", "video", "--disable", "live", "--disable", "looks"])
            self.assertNotIn("b-9", {p["id"] for p in record(base / "a")["posts"]})
            for out in (None, root / "days" / "2026-03-13", root / "days" / "b"):
                with self.assertRaisesRegex(ValueError, "folder of its own"):
                    D.make(root, date(2026, 3, 12), out, member="b")
            self.assertNotIn("b-9", {p["id"] for p in record(root / "days" / "2026-03-12")["posts"]})

    def test_a_theme_scans_nothing_again_and_a_choice_outlives_a_late_camera(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            photos, root = base / "photos", base / "project"
            for roll in ("phone-a", "camera"):
                (photos / roll).mkdir(parents=True)
            photo(photos / "phone-a" / "IMG_0001.jpg", "2026:03:12 14:02:00", 0)
            photo(photos / "phone-a" / "IMG_0002.jpg", "2026:03:12 14:40:00", 1)
            photo(photos / "phone-a" / "IMG_0004.jpg", "2026:03:12 16:30:00", 3)
            photo(photos / "camera" / "DSC_0100.jpg", "2026:03:12 18:00:00", 4)
            quiet(book, ["--lite", "--project", str(root), "--prepare", "--photos", str(photos), "--roll", "phone-a", "--roll", "camera",
                         "--title", "海边", "--city", "Coast"])
            stills = root / "work/stills"

            def number(name):
                rows = json.loads((stills / "photos.private.json").read_text(encoding="utf8"))
                return next(r["number"] for r in rows for s in r.get("sources", [r]) if s["name"].endswith(name))

            def scan():
                return {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in stills.iterdir() if p.is_file()}

            def tell(**change):
                story = json.loads((root / "story.private.json").read_text(encoding="utf8"))
                (root / "story.private.json").write_text(json.dumps(dict(story, **change)), encoding="utf8")

            kept = number("IMG_0004.jpg")
            tell(keep=[kept])
            quiet(command, ["day", str(root), "2026-03-12", "--disable", "video", "--disable", "live", "--disable", "looks"])
            first = record(root / "days/2026-03-12")
            self.assertIn((kept, "kept"), [(p["number"], p["rule"]) for p in first["picks"]])
            before = scan()
            tell(theme="porto")
            quiet(command, ["day", str(root), "2026-03-12", "--out", str(base / "porto"), "--templates", "magazine", "--disable", "video", "--disable", "live", "--disable", "looks"])
            porto = record(base / "porto")
            self.assertEqual(scan(), before)
            self.assertNotEqual(porto["design"], first["design"])
            self.assertEqual([p["number"] for p in porto["picks"]], [p["number"] for p in first["picks"]])
            self.assertIn("Coast", next(p for p in first["posters"] if p["template"] == "magazine")["words"])
            self.assertNotEqual((base / "porto/carousel/01.jpg").read_bytes(), (root / "days/2026-03-12/carousel/01.jpg").read_bytes())
            photo(photos / "camera" / "DSC_0099.jpg", "2026:03:12 13:00:00", 5)
            quiet(project.run, root, "prepare")
            moved = number("IMG_0004.jpg")
            self.assertEqual(moved, kept + 1)
            quiet(command, ["day", str(root), "2026-03-12", "--out", str(base / "camera"), "--disable", "video", "--disable", "live", "--disable", "looks"])
            later = record(base / "camera")
            self.assertIn((moved, "kept"), [(p["number"], p["rule"]) for p in later["picks"]])
            # A page of a photograph shows it under the same id, its number and file moved by the photograph taken before.
            last = hashlib.sha256((photos / "phone-a" / "IMG_0004.jpg").read_bytes()).hexdigest()
            pages = [{c["id"]: (c.get("number"), c["file"]) for c in r["carousel"]}[last] for r in (first, later)]
            self.assertEqual([n for n, _ in pages], [kept, moved])
            self.assertEqual({c["id"] for c in first["carousel"]} - {c["id"] for c in later["carousel"]}, set())
            self.assertTrue(next(p["name"] for p in later["picks"] if p["rule"] == "kept").endswith("IMG_0004.jpg"))
            self.assertEqual(sum(m["photographs"].count(number("DSC_0099.jpg")) for m in later["moments"]), 1)
            # A moment keeps its identifier when an earlier one comes in, and when a person joins the next one to it.
            self.assertEqual([m["moment"] for m in later["moments"] if m["id"] == first["moments"][0]["id"]], [2])
            self.assertLess({m["id"] for m in first["moments"]}, {m["id"] for m in later["moments"]})
            joined = number("IMG_0002.jpg")
            tell(join=[joined])
            quiet(command, ["day", str(root), "2026-03-12", "--out", str(base / "joined"), "--disable", "video", "--disable", "live", "--disable", "looks"])
            together = record(base / "joined")
            gone = next(m["id"] for m in later["moments"] if m["photographs"] == [joined])
            self.assertEqual({m["id"] for m in together["moments"]}, {m["id"] for m in later["moments"]} - {gone})
            self.assertIn([number("IMG_0001.jpg"), joined], [m["photographs"] for m in together["moments"]])


if __name__ == "__main__":
    unittest.main()
