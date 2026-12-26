"""The looks of the carousel: every page of the day's share drawn again in each look, with the same ground,
type and page number on every page, and the small copies that the screens choose from."""
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from sycamo import looks as L
from sycamo.poster import BASE, SIZE
from sycamo.themes import resolve

PORTRAIT, LANDSCAPE, ROUTE = (40, 150, 90), (200, 40, 40), (20, 120, 200)
DESIGN = {**BASE, **resolve("catalogue")}


def made_up(tmp):
    """The prints of a day of two picks, a portrait and a wide landscape, and a third page of the carousel
    that shows no photograph of its own, as the route card does."""
    prints = Path(tmp)
    for name in ("picks", "carousel"):
        (prints / name).mkdir()
    Image.new("RGB", (300, 400), PORTRAIT).save(prints / "picks" / "01.jpg")
    Image.new("RGB", (640, 360), LANDSCAPE).save(prints / "picks" / "02.jpg")
    for k, shade in enumerate((PORTRAIT, LANDSCAPE, ROUTE), 1):
        Image.new("RGB", SIZE, shade).save(prints / "carousel" / f"{k:02}.jpg")
    picks = [dict(number=1, print="picks/01.jpg", width=300, height=400, time="2026-03-12T09:10:00", place="湖边", exif={}),
             dict(number=2, print="picks/02.jpg", width=640, height=360, time="2026-03-12T11:20:00", place="山脚", exif={})]
    day = dict(date="2026-03-12", title="湖光山色", latin="Lago", city="Vila", issue=3, stops=[], moments=[], picks=picks)
    carousel = [dict(file="carousel/01.jpg", number=1), dict(file="carousel/02.jpg", number=2), dict(file="carousel/03.jpg")]
    return prints, day, carousel


def at(path, x, y):
    """The mean colour of the nine by nine pixels about x, y, which grain and JPEG leave as drawn."""
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"), dtype=float)[y - 4:y + 5, x - 4:x + 5].mean((0, 1)).round()


def near(found, shade, within=10):
    return bool(np.all(np.abs(np.asarray(found) - shade) <= within))


class Looks(unittest.TestCase):
    def test_every_look_draws_each_page_of_the_carousel_in_its_order_and_a_small_copy(self):
        found = L.looks()
        self.assertEqual([(t["rank"], t["id"]) for t in found], sorted((t["rank"], t["id"]) for t in found))
        self.assertEqual(len({t["id"] for t in found}), len(found))
        self.assertNotIn("original", {t["id"] for t in found})
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            files = []
            for look in found:
                # One photograph on every page: the first, one between and the last.
                for k in (1, 2, 3):
                    self.assertEqual(sum(e["kind"] == "photo" and L.shown_on(e, k, 3) for e in look["elements"]), 1, (look["id"], k))
                made = L.dress(look, day, prints, DESIGN, carousel)
                self.assertEqual(made, [f"looks/{look['id']}/{k:02}.jpg" for k in (1, 2, 3)])
                for name in made:
                    with Image.open(prints / name) as image:
                        self.assertEqual((image.size, image.format), (SIZE, "JPEG"), name)
                files += made
            kept = (prints / files[0]).read_bytes()
            L.dress(found[0], day, prints, DESIGN, carousel)
            self.assertEqual((prints / files[0]).read_bytes(), kept)
            L.previews(prints, files)
            for name in files:
                with Image.open(prints / "small" / name) as image:
                    self.assertEqual((image.size, image.format), ((SIZE[0] // L.PREVIEW, SIZE[1] // L.PREVIEW), "JPEG"), name)

    def test_a_landscape_photograph_takes_the_wide_box_and_a_page_without_one_is_set_whole(self):
        gallery, film = (L.looks([name])[0] for name in ("gallery", "film"))
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            first, second, third = (prints / f for f in L.dress(gallery, day, prints, DESIGN, carousel))
            x, y, w, h = next(e for e in gallery["elements"] if e["kind"] == "photo")["wide"]
            ground = tuple(int(gallery["ground"][i:i + 2], 16) for i in (1, 3, 5))
            # Above the wide box, inside the box of a page standing up.
            self.assertTrue(near(at(first, 720, 300), PORTRAIT), at(first, 720, 300))
            self.assertTrue(near(at(second, 720, 300), ground), at(second, 720, 300))
            # The wide box is filled to its top, where the whole photograph set on the mat in the other box would leave the mat.
            for down in (40, h // 2):
                self.assertTrue(near(at(second, x + w // 2, y + down), LANDSCAPE), (down, at(second, x + w // 2, y + down)))
            self.assertTrue(near(at(third, 720, 960), ROUTE), at(third, 720, 960))
            # The page number is the only words in its box, and it counts the pages.
            x, y, w, h = next(e for e in gallery["elements"] if e.get("text") == "{page}")["box"]
            crops = [np.asarray(Image.open(p).convert("L"), dtype=int)[y:y + h, x:x + w] for p in (first, second)]
            self.assertGreater(crops[0].std(), 8)
            self.assertGreater(np.abs(crops[0] - crops[1]).mean(), 1)
            # Film colours a photograph of the day and leaves a page that is no photograph as it is.
            first, _, third = (prints / f for f in L.dress(film, day, prints, DESIGN, carousel))
            self.assertFalse(near(at(first, 720, 960), PORTRAIT), at(first, 720, 960))
            self.assertTrue(near(at(third, 720, 960), ROUTE), at(third, 720, 960))

    def test_a_grade_tones_a_photograph_of_the_day_and_leaves_a_page_that_is_no_photograph(self):
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            for grade in ("ccd", "cinema", "video", "mono"):
                look = dict(id=grade, version=1, name=grade, rank=1, ground="white",
                            elements=[dict(kind="photo", box=[0, 0, *SIZE], mat="blur", grade=grade)])
                first, _, third = (prints / f for f in L.dress(look, day, prints, DESIGN, carousel))
                self.assertGreater(np.abs(at(first, 720, 960) - PORTRAIT).max(), 6, (grade, at(first, 720, 960)))
                self.assertTrue(near(at(third, 720, 960), ROUTE), (grade, at(third, 720, 960)))
            # The last is mono, grey in every channel alike.
            self.assertLess(np.ptp(at(first, 720, 960)), 4, at(first, 720, 960))
            with self.assertRaisesRegex(ValueError, "No grade sepia"):
                L.dress(dict(look, elements=[dict(kind="photo", box=[0, 0, *SIZE], grade="sepia")]), day, prints, DESIGN, carousel)

    def test_a_photograph_set_whole_on_a_mat_keeps_its_tone_and_its_date_within_itself(self):
        mat = (32, 48, 64)
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            for ground in ("#203040", "blur"):
                look = dict(id="dated", version=1, name="dated", rank=1, ground="#203040",
                            elements=[dict(kind="photo", box=[0, 0, *SIZE], mat=ground, film=True, stamp=60)])
                second = prints / L.dress(look, day, prints, DESIGN, carousel)[1]
                with Image.open(second) as image:
                    a = np.asarray(image.convert("RGB"), dtype=int)
                # The landscape of 640 by 360 is set whole across the page, 1440 by 810 from 555 down, and
                # the date a film camera prints is orange, where the landscape is red.
                lit = (a[..., 0] > 200) & (a[..., 1] > 120)
                self.assertGreater(lit[1250:1365, 900:].sum(), 200, ground)
                self.assertEqual(lit[1365:].sum(), 0, ground)
                self.assertFalse(near(at(second, 720, 960), LANDSCAPE), (ground, at(second, 720, 960)))
                if ground != "blur":
                    # A mat of one colour keeps its colour, where film would lift it.
                    self.assertTrue(near(at(second, 720, 200), mat), at(second, 720, 200))

    def test_a_landscape_on_the_roll_of_film_shows_the_photographs_before_and_after_it(self):
        film = L.looks(["film"])[0]
        x, y, w, h = next(e for e in film["elements"] if e["kind"] == "photo")["wide"]
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            # The landscape after the portrait and before the route card, then first and before the portrait.
            for order, above, below in (((0, 1, 2), True, False), ((1, 0, 2), False, True)):
                made = L.dress(film, day, prints, DESIGN, [carousel[i] for i in order])
                with Image.open(prints / made[order.index(1)]) as image:
                    a = np.asarray(image.convert("RGB"), dtype=int)

                def orange(rows):
                    part = a[rows, x:x + w]
                    return int(((part[..., 0] > 120) & (part[..., 0] - part[..., 1] > 40)).sum())

                for shown, rows in ((above, slice(250, y - 60)), (below, slice(y + h + 60, 1690))):
                    # The portrait stays green under film and darkened, where the roll is nearly black.
                    part = a[rows, x + 40:x + w - 40]
                    self.assertEqual((part[..., 1] > part[..., 0] + 30).mean() > .5, shown, (order, rows))
                # Only the photograph above shows the date in its corner.
                self.assertEqual(orange(slice(y - 150, y - 44)) > 50, above, order)
                self.assertEqual(orange(slice(1600, 1710)), 0, order)

    def test_an_element_marked_own_skips_a_page_without_a_photograph_and_wide_keys_stand_in_on_a_landscape(self):
        look = dict(id="keys", version=1, name="keys", rank=1, ground="white", elements=[
            dict(kind="photo", box=[0, 0, *SIZE], wide=[0, 420, 1440, 1080], mat="white"),
            dict(kind="rule", box=[100, 100, 120, 120], colour="#ff00ff", own=True),
            dict(kind="badge", box=[600, 100, 120, 120], wide_box=[600, 1700, 120, 120], colour="#00c800"),
            {"kind": "dots", "from": [100, 1800], "to": [1300, 1800], "wide_from": [100, 200], "wide_to": [1300, 200], "dot": 10, "pitch": 24,
             "colour": "#0000ff"}])
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            first, second, third = (prints / f for f in L.dress(look, day, prints, DESIGN, carousel))

            def blue(path, y):
                with Image.open(path) as image:
                    a = np.asarray(image.convert("RGB"), dtype=int)[y - 10:y + 11, 100:1300]
                return int(((a[..., 2] > 180) & (a[..., 0] < 80) & (a[..., 1] < 80)).sum())

            self.assertTrue(near(at(first, 160, 160), (255, 0, 255)), at(first, 160, 160))
            self.assertTrue(near(at(second, 160, 160), (255, 0, 255)), at(second, 160, 160))
            self.assertTrue(near(at(third, 160, 160), ROUTE), at(third, 160, 160))
            self.assertTrue(near(at(first, 660, 160), (0, 200, 0)), at(first, 660, 160))
            self.assertTrue(near(at(second, 660, 1760), (0, 200, 0)), at(second, 660, 1760))
            self.assertTrue(near(at(second, 660, 160), (255, 255, 255), 16), at(second, 660, 160))
            self.assertEqual([blue(first, 1800) > 0, blue(first, 200) > 0, blue(second, 200) > 0, blue(second, 1800) > 0], [True, False, True, False])

    def test_a_look_names_what_it_draws(self):
        with self.assertRaisesRegex(ValueError, "No look nonesuch"):
            L.looks(["nonesuch"])
        gallery = L.looks(["gallery"])[0]
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            with self.assertRaisesRegex(ValueError, "Unknown element spiral in the look gallery"):
                L.dress(dict(gallery, elements=[*gallery["elements"], dict(kind="spiral")]), day, prints, DESIGN, carousel)
