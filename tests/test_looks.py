"""The looks of the carousel: every page of the day's share drawn again in each look, with the same ground,
type and page number on every page, the small copies that the screens choose from, and the share as one
movie."""
import contextlib
from datetime import date
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np
from PIL import Image

from sycamo import looks as L
from sycamo import reels as R
from sycamo import video
from sycamo.poster import BASE, SIZE, cut
from sycamo.themes import luminance, resolve

try:
    import av
except ImportError:
    av = None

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


def live_day(tmp, photos=None):
    """The day of made_up whose portrait moves in the carousel, closing in on its green left from its blue
    right, and whose landscape is a Live Photo that turns from red to yellow after a quarter of a second
    and sounds a tone, as video.lives records them."""
    prints, day, carousel = made_up(tmp)
    halves = np.full((400, 300, 3), PORTRAIT, np.uint8)
    halves[:, 150:] = (20, 40, 200)
    Image.fromarray(halves).save(prints / "picks" / "01.jpg", quality=95)
    photos = Path(photos or Path(tmp) / "photos")
    (photos / "phone").mkdir(parents=True)
    with av.open(str(photos / "phone" / "IMG_2.MOV"), "w") as box:
        pictures, voice = box.add_stream("libx264", rate=30), box.add_stream("aac", rate=44100)
        ctx = pictures.codec_context
        ctx.width, ctx.height, ctx.pix_fmt = 640, 360, "yuv420p"
        ctx.colorspace = ctx.color_primaries = ctx.color_trc = ctx.color_range = 1
        voice.codec_context.layout = "mono"
        voice.codec_context.open()
        for k in range(15):
            frame = av.VideoFrame.from_ndarray(np.full((360, 640, 3), LANDSCAPE if k < 8 else (240, 200, 40), np.uint8), format="rgb24")
            frame.pts = k
            box.mux(pictures.encode(frame.reformat(format="yuv420p", dst_colorspace="itu709")))
        box.mux(pictures.encode())
        wave = (np.sin(2 * np.pi * 440 * np.arange(22050) / 44100) * .3).astype(np.float32)[None]
        for k in range(0, wave.shape[1], voice.codec_context.frame_size):
            part = av.AudioFrame.from_ndarray(np.ascontiguousarray(wave[:, k:k + voice.codec_context.frame_size]), format="fltp", layout="mono")
            part.sample_rate, part.pts = 44100, k
            box.mux(voice.encode(part))
        box.mux(voice.encode())
    carousel[0].update(box=[0, 0, 1, 1], live=dict(file="live/01.mov", seconds=.2, key=0, sound=False,
                                                   motion=dict(kind="push", first=[0, 0, 1, 1], last=[0, 0, .5, .5])))
    carousel[1].update(mat=True, rect=[0, 555, 1440, 810], live=dict(file="live/02.mov", seconds=.5, key=.25, sound=True,
                                                                    movie=dict(kind="live", file="phone/IMG_2.MOV", start=0., end=.5)))
    return prints, day, carousel, photos


def frames(path):
    """Every picture of a movie, upright in sRGB, as the engine reads one."""
    from sycamo import video
    with av.open(str(path)) as box:
        stream, depth, tags, _, _ = video.reading(box)
        return [video.upright(f, depth, tags) for f in box.decode(stream)]


def sound(path):
    """The samples of a movie's sound, or none."""
    with av.open(str(path)) as box:
        if not box.streams.audio:
            return np.zeros(0)
        return np.concatenate([f.to_ndarray() for f in box.decode(box.streams.audio[0])], axis=1)[0]


COVER = (230, 220, 200)


def unlike(a, b):
    """How far each picture of the movie b lies from the same picture of the movie a, as the mean of their differences."""
    with av.open(str(a)) as one, av.open(str(b)) as two:
        return [float(np.abs(x.to_ndarray(format="rgb24").astype(int) - y.to_ndarray(format="rgb24").astype(int)).mean())
                for x, y in zip(one.decode(one.streams.video[0]), two.decode(two.streams.video[0]))]


def times(path):
    """When each picture of a movie shows, in frames from its first."""
    with av.open(str(path)) as box:
        found = [float(f.time) for f in box.decode(box.streams.video[0])]
    return [round((t - found[0]) * video.RATE) for t in found]


def reel_day(tmp, photos=None):
    """The day of live_day as its record keeps it, with a cover and the looks original and gallery."""
    prints, day, carousel, photos = live_day(tmp, photos)
    (prints / "posters").mkdir()
    Image.new("RGB", SIZE, COVER).save(prints / "posters" / "cover.jpg")
    gallery = L.looks(["gallery"])[0]
    record = dict(day, hidden=[], off=[], design=resolve("catalogue"), carousel=carousel, posters=[dict(template="cover", name="封面", file="posters/cover.jpg")],
                  looks=[dict(id="original", name="原图", files=[c["file"] for c in carousel]),
                         dict(id="gallery", version=gallery["version"], name=gallery["name"], files=L.dress(gallery, day, prints, DESIGN, carousel))])
    return prints, record, photos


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

    def test_a_frame_beside_a_landscape_on_the_roll_is_cut_from_its_middle_in_the_shape_of_the_landscape(self):
        self.assertEqual(L.middle(dict(width=300, height=400), 1.5), [0, .25, 1, .5])
        self.assertEqual(L.middle(dict(width=640, height=360), .75), [.2890625, 0, .421875, 1])
        film = L.looks(["film"])[0]
        x, y, w, h = next(e for e in film["elements"] if e["kind"] == "photo")["wide"]
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            # A portrait whose last quarter is blue: its middle, which the strip shows the end of, stays green.
            banded = np.full((400, 300, 3), PORTRAIT, np.uint8)
            banded[300:] = (20, 40, 200)
            Image.fromarray(banded).save(prints / "picks" / "01.jpg")
            with Image.open(prints / L.dress(film, day, prints, DESIGN, carousel)[1]) as image:
                part = np.asarray(image.convert("RGB"), dtype=int)[250:y - 60, x + 40:x + w - 40]
            self.assertGreater((part[..., 1] > part[..., 0] + 30).mean(), .9)
            self.assertLess((part[..., 2] > part[..., 1] + 30).mean(), .02)

    def test_a_moving_photograph_draws_the_page_as_its_print_does_and_a_frame_its_own_grain(self):
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            picks = [None, *day["picks"], None, None]
            for name, grains in (("gallery", False), ("film", True), ("ccd", True), ("block", False), ("frost", False)):
                look = L.looks([name])[0]
                photo = next(e for e in look["elements"] if e["kind"] == "photo")
                ground = L.paper(look, day, DESIGN)
                for k in (1, 2):
                    pick, asked = picks[k], []

                    def printed(share, size, pick=pick, asked=asked):
                        asked.append(size)
                        return cut(prints / pick["print"], share, size)

                    args = (look, day, prints, DESIGN, carousel[k - 1], pick, k, 3, ground, (picks[k - 1], picks[k + 1]))
                    still = np.asarray(L.page(*args), dtype=int)
                    self.assertTrue(np.array_equal(np.asarray(L.page(*args, moving=printed), dtype=int), still), (name, k))
                    self.assertEqual(len(asked), 1, (name, k))
                    third = np.asarray(L.page(*args, moving=printed, frame=3), dtype=int)
                    changed = np.abs(third - still).max(axis=2) > 0
                    self.assertEqual(bool(changed.any()), grains, (name, k))
                    # And each frame a grain of its own, which would else stay put as the photograph moves under it.
                    self.assertEqual(bool((np.asarray(L.page(*args, moving=printed, frame=4), dtype=int) != third).any()), grains, (name, k))
                    if grains:
                        bx, by, bw, bh = photo["wide"] if k == 2 and photo.get("wide") else photo["box"]
                        rows, columns = np.nonzero(changed)
                        self.assertTrue(rows.min() >= by and rows.max() < by + bh and columns.min() >= bx and columns.max() < bx + bw, (name, k))

    @unittest.skipUnless(av, "needs PyAV (extra: video)")
    def test_each_page_of_a_look_is_a_live_photo_that_moves_or_plays_as_its_picture_in_the_carousel_does(self):
        gallery = L.looks(["gallery"])[0]
        x, y, w, h = next(e for e in gallery["elements"] if e["kind"] == "photo")["box"]
        wx, wy, ww, wh = next(e for e in gallery["elements"] if e["kind"] == "photo")["wide"]
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel, photos = live_day(tmp)
            stills = L.dress(gallery, day, prints, DESIGN, carousel)
            for cores in (1, 2):
                made = L.live(gallery, day, prints, photos, DESIGN, carousel, cores)
                self.assertEqual(made, {"looks/gallery/01.jpg": dict(file="looks/gallery/live/01.mov", seconds=.2, key=0, sound=False),
                                        "looks/gallery/02.jpg": dict(file="looks/gallery/live/02.mov", seconds=.5, key=.25, sound=True)}, cores)
                self.assertEqual(sorted(p.name for p in (prints / "looks" / "gallery").iterdir()), ["01.jpg", "02.jpg", "03.jpg", "live"])
                self.assertEqual(sorted(p.name for p in (prints / "looks" / "gallery" / "live").iterdir()), ["01.mov", "02.mov"])
            first, second = (frames(prints / made[name]["file"]) for name in stills[:2])
            self.assertEqual([len(first), len(second), first[0].shape, len(sound(prints / made[stills[1]]["file"])) > 0],
                             [6, 15, (SIZE[1], SIZE[0], 3), True])
            # The key photo of each is the page as drawn: a push starts on it.
            with Image.open(prints / stills[0]) as image:
                page = np.asarray(image.convert("RGB"), dtype=int)
            self.assertLess(np.abs(first[0].astype(int) - page).mean(), 6)
            # The push closes in on the green top left, where the right half of the portrait was blue, and the ground stays.
            right = (x + 3 * w // 4, y + h // 2)
            self.assertTrue(near(first[0][right[1] - 4:right[1] + 5, right[0] - 4:right[0] + 5].mean((0, 1)), (20, 40, 200), 24))
            self.assertTrue(near(first[-1][right[1] - 4:right[1] + 5, right[0] - 4:right[0] + 5].mean((0, 1)), PORTRAIT, 24))
            self.assertLess(np.abs(first[-1][:y - 20].astype(int) - first[0][:y - 20]).mean(), 2)
            # The movie of the landscape plays in the wide box, red and then yellow, with its sound.
            middle = (wx + ww // 2, wy + wh // 2)
            for frame, shade in ((second[3], LANDSCAPE), (second[12], (240, 200, 40))):
                self.assertTrue(near(frame[middle[1] - 4:middle[1] + 5, middle[0] - 4:middle[0] + 5].mean((0, 1)), shade, 24))
            self.assertGreater(np.sqrt((sound(prints / made[stills[1]]["file"]) ** 2).mean()), .1)
            # A movie gone from the photographs leaves the page as drawn for every frame, and says so.
            (photos / "phone" / "IMG_2.MOV").rename(photos / "phone" / "gone.MOV")
            self.assertEqual(L.live(gallery, day, prints, photos, DESIGN, carousel, 1)[stills[1]],
                             dict(file="looks/gallery/live/02.mov", seconds=.5, key=.25, sound=False,
                                  broken="its movie stopped after 0 of 15 frames: No such file or directory"))
            gone = frames(prints / "looks" / "gallery" / "live" / "02.mov")
            with Image.open(prints / stills[1]) as image:
                page = np.asarray(image.convert("RGB"), dtype=int)
            self.assertEqual(len(gone), 15)
            self.assertLess(max(np.abs(f.astype(int) - page).mean() for f in gone), 6)
            # A picture the carousel keeps still stays still, with its reason, and so does one whose movie says
            # nothing of what it plays, as a day made before looks moved would.
            carousel[0]["live"] = dict(skipped="its travellers fill the picture")
            carousel[1]["live"] = dict(file="live/02.mov", seconds=.5, key=.25, sound=True)
            self.assertEqual(L.live(gallery, day, prints, photos, DESIGN, carousel, 1),
                             {"looks/gallery/01.jpg": dict(skipped="its travellers fill the picture"),
                              "looks/gallery/02.jpg": dict(skipped="its Live Photo was made before a look could play it: make the day again")})
            self.assertEqual(list((prints / "looks" / "gallery" / "live").iterdir()), [])

    def test_a_slow_move_carries_every_part_of_the_print_with_the_part_the_carousel_shows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "print.jpg"
            ramp = np.zeros((300, 400, 3), np.uint8)
            ramp[..., 0] = np.linspace(0, 255, 400)[None, :]
            ramp[..., 1] = np.linspace(0, 255, 300)[:, None]
            Image.fromarray(ramp).save(path, quality=95)
            # The carousel shows the middle of the print and closes in to a quarter of it: the whole print,
            # asked for, closes in by as much about the same point.
            whole, last = [.2, 0, .6, 1], [.3, .25, .3, .5]
            first, end = L.drifted(path, dict(kind="push", first=whole, last=last), whole, 5)[::4]
            for view, part in ((first, [0, 0, 1, 1]), (end, [.2, .25, .5, .5])):
                shown = np.asarray(view([0, 0, 1, 1], (200, 150)), dtype=int)
                self.assertLess(np.abs(shown - np.asarray(cut(path, part, (200, 150)), dtype=int)).mean(), 3, part)

    @unittest.skipUnless(av, "needs PyAV (extra: video)")
    def test_the_key_photo_of_a_page_has_the_grain_of_the_page_as_drawn_and_every_other_frame_its_own(self):
        film = L.looks(["film"])[0]
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel, photos = live_day(tmp)
            asked, draw = [], L.Page.draw

            def drawn(page, moving=None, frame=None):
                asked.append(frame)
                return draw(page, moving, frame)

            with mock.patch.object(L.Page, "draw", drawn):
                L.live(film, day, prints, photos, DESIGN, carousel, 1)
        # A push keys its first frame, and the movie its frame at a quarter of a second.
        self.assertEqual(asked, [None, 1, 2, 3, 4, 5] + [k if k != 8 else None for k in range(15)])

    @unittest.skipUnless(av, "needs PyAV (extra: video)")
    def test_the_command_makes_a_made_day_live_in_one_look_and_keeps_what_it_made_in_the_record(self):
        gallery = L.looks(["gallery"])[0]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            folder = root / "days" / "2026-03-12"
            folder.mkdir(parents=True)
            prints, day, carousel, photos = live_day(folder, Path(tmp) / "photos")
            (root / "project.private.json").write_text(json.dumps(dict(id="t", settings=dict(photos=str(photos)))), encoding="utf8")
            record = dict(day, hidden=[], design=resolve("catalogue"), carousel=carousel,
                          looks=[dict(id="original", name="原图", files=[c["file"] for c in carousel]),
                                 dict(id="gallery", version=gallery["version"], name=gallery["name"], files=L.dress(gallery, day, prints, DESIGN, carousel))])
            (folder / "day.private.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf8")
            with contextlib.redirect_stdout(io.StringIO()) as said:
                L.main([str(root), "2026-03-12", "gallery"])
            self.assertEqual(said.getvalue().strip(), f"Ready {folder.resolve() / 'looks' / 'gallery' / 'live'}")
            kept = json.loads((folder / "day.private.json").read_text(encoding="utf8"))
            self.assertEqual(kept["looks"][1]["live"]["looks/gallery/02.jpg"], dict(file="looks/gallery/live/02.mov", seconds=.5, key=.25, sound=True))
            self.assertEqual(dict(kept, looks=[kept["looks"][0], {k: v for k, v in kept["looks"][1].items() if k != "live"}]),
                             json.loads(json.dumps(record, ensure_ascii=False)))
            self.assertFalse((root / ".running").exists())
            with self.assertRaisesRegex(ValueError, "made without the look film: make the day again"):
                L.main([str(root), "2026-03-12", "film"])
            record["looks"][1]["version"] = gallery["version"] - 1
            (folder / "day.private.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "made before this version of the look gallery"):
                L.main([str(root), "2026-03-12", "gallery"])
            with self.assertRaisesRegex(ValueError, "Make the day 2026-03-13 first"):
                L.main([str(root), "2026-03-13", "gallery"])

    @unittest.skipUnless(av, "needs PyAV (extra: video)")
    def test_the_share_is_one_movie_of_its_pictures_in_their_order_look_and_shape(self):
        gallery = L.looks(["gallery"])[0]
        wx, wy, ww, wh = next(e for e in gallery["elements"] if e["kind"] == "photo")["wide"]
        middle = (round((wx + ww // 2) * .75), round((wy + wh // 2) * .75) + 240)
        pictures = ["posters/cover.jpg", "looks/gallery/02.jpg", "looks/gallery/01.jpg", "looks/gallery/03.jpg"]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(video, "BEAT", .5):
            prints, record, photos = reel_day(tmp)
            made = {1: R.reel(record, prints, photos, DESIGN, R.shared(record, pictures), "9:16", 1)}
            alone = shutil.copy(prints / made[1]["file"], Path(tmp) / "alone.mp4")
            made[2] = R.reel(record, prints, photos, DESIGN, R.shared(record, pictures), "9:16", 2)
            # Drawn in stretches by one process or side by side, the movie shows the same pictures. The encoder and the
            # arithmetic of some machines need not give the same bytes in two processes, so each picture is held within a
            # level on average, far less than a frame out of place or drawn otherwise would move it.
            self.assertEqual(made[1], made[2])
            self.assertEqual(times(alone), times(prints / made[2]["file"]))
            self.assertLess(max(unlike(alone, prints / made[2]["file"])), 1)
            movie = made[1]
            self.assertRegex(movie["file"], r"^video/reel-9x16-[0-9a-f]{8}\.mp4$")
            self.assertEqual([p.name for p in (prints / "video").iterdir()], [Path(movie["file"]).name])
            # The cover and the route card stay for half a second each, the landscape plays its movie and the portrait moves,
            # each dissolving into the next.
            self.assertEqual({k: movie[k] for k in ("pictures", "seconds", "rate", "sound", "dissolve")},
                             dict(pictures=pictures, seconds=1.4, rate=30, sound=True, dissolve=.5))
            self.assertEqual([(b["picture"], b["start"], b["seconds"], b.get("still"), "movie" in b, "motion" in b) for b in movie["beats"]],
                             [("posters/cover.jpg", 0, .5, "it is the cover", False, False), ("looks/gallery/02.jpg", .333, .5, None, True, False),
                              ("looks/gallery/01.jpg", .767, .2, None, False, True), ("looks/gallery/03.jpg", .9, .5, "it shows no photograph of its own", False, False)])
            seen = frames(prints / movie["file"])
            self.assertEqual([len(seen), seen[0].shape, times(prints / movie["file"])], [42, (1920, 1080, 3), list(range(42))])
            # The page in the middle at the movie's width, the ground of the look above and below.
            ground = np.asarray(L.paper(gallery, record, DESIGN), dtype=float).mean((0, 1))
            for frame in (seen[3], seen[30]):
                self.assertTrue(near(frame[:200].mean((0, 1)), ground, 3))
                self.assertTrue(near(frame[1730:].mean((0, 1)), ground, 3))
            self.assertTrue(near(seen[3][950:970, 530:550].mean((0, 1)), COVER, 8))
            # The landscape's movie plays red and then yellow in its wide box, with its tone.
            for frame, shade in ((seen[16], LANDSCAPE), (seen[22], (240, 200, 40))):
                self.assertTrue(near(frame[middle[1] - 4:middle[1] + 5, middle[0] - 4:middle[0] + 5].mean((0, 1)), shade, 24))
            heard = sound(prints / movie["file"])
            self.assertGreater(np.sqrt((heard[round(.45 * 44100):round(.75 * 44100)] ** 2).mean()), .1)
            self.assertLess(np.abs(heard[:round(.25 * 44100)]).max(), .01)

    @unittest.skipUnless(av, "needs PyAV (extra: video)")
    def test_a_share_without_pictures_is_the_day_as_made_and_a_post_is_three_by_four(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(video, "BEAT", .5):
            prints, record, photos = reel_day(tmp)
            beats = R.shared(record)
            self.assertEqual([b["picture"] for b in beats], ["posters/cover.jpg", "carousel/01.jpg", "carousel/02.jpg", "carousel/03.jpg"])
            movie = R.reel(record, prints, photos, DESIGN, beats, "3:4", 1)
            seen = frames(prints / movie["file"])
            # The carousel's landscape plays on its mat, as the day's video shows it.
            self.assertEqual([len(seen), seen[0].shape, movie["seconds"]], [42, (1920, 1440, 3), 1.4])
            for frame, shade in ((seen[23], LANDSCAPE), (seen[26], (240, 200, 40))):
                self.assertTrue(near(frame[955:965, 715:725].mean((0, 1)), shade, 24))
            # A movie gone from its folder leaves its page as it stands, drawn in another process too, and the beat says why.
            (photos / "phone" / "IMG_2.MOV").rename(photos / "phone" / "gone.MOV")
            movie = R.reel(record, prints, photos, DESIGN, R.shared(record, ["posters/cover.jpg", "carousel/02.jpg"]), "3:4", 2)
            self.assertEqual([movie["sound"], movie["beats"][1]["broken"], movie["beats"][1]["movie"]["sound"], len(frames(prints / movie["file"]))],
                             [False, "its movie stopped after 0 of 15 frames: No such file or directory", False, 25])
            # A picture the day has not is refused, and a page whose picture moves in no Live Photo stays still with the reason.
            with self.assertRaisesRegex(ValueError, "The day has no picture posters/none.jpg"):
                R.shared(record, ["posters/none.jpg"])
            record["carousel"][0]["live"] = dict(skipped="its travellers fill the picture")
            record["carousel"][1]["live"] = dict(file="live/02.mov", seconds=.5, key=.25, sound=True)
            self.assertEqual([b.get("still") for b in R.shared(record, ["looks/gallery/01.jpg", "looks/gallery/02.jpg"])],
                             ["its travellers fill the picture", "its Live Photo was made before a share could play it: make the day again"])

    @unittest.skipUnless(av, "needs PyAV (extra: video)")
    def test_the_command_keeps_the_last_movie_of_each_shape_in_the_record(self):
        gallery = L.looks(["gallery"])[0]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(video, "BEAT", .5):
            root = Path(tmp) / "project"
            folder = root / "days" / "2026-03-12"
            folder.mkdir(parents=True)
            prints, record, photos = reel_day(folder, Path(tmp) / "photos")
            record.update(stops=[dict(name="湖边")], hidden=[dict(stop=0, reason="its own")])
            (root / "project.private.json").write_text(json.dumps(dict(id="t", settings=dict(photos=str(photos)))), encoding="utf8")
            (folder / "day.private.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf8")
            with contextlib.redirect_stdout(io.StringIO()) as said, mock.patch.object(R, "reel", wraps=R.reel) as reeled:
                R.main([str(root), "2026-03-12", "--shape", "9:16", "looks/gallery/02.jpg", "looks/gallery/01.jpg"])
            # Its pages are drawn from the day as its pictures to share see it, without the name of a hidden stop.
            self.assertEqual([p["place"] for p in reeled.call_args.args[0]["picks"]], ["", "山脚"])
            kept = json.loads((folder / "day.private.json").read_text(encoding="utf8"))
            first = kept["reels"]["9:16"]
            self.assertEqual(said.getvalue().strip(), f"Ready {folder.resolve() / first['file']}")
            self.assertEqual([first["pictures"], first["sound"], {k: v for k, v in kept.items() if k != "reels"}],
                             [["looks/gallery/02.jpg", "looks/gallery/01.jpg"], True, json.loads(json.dumps(record, ensure_ascii=False))])
            # Another share of the same shape takes its place, and one of the other shape stands beside it.
            again = R.made(root, date(2026, 3, 12), ["looks/gallery/01.jpg"], "9:16", cores=1)
            R.made(root, date(2026, 3, 12), None, "3:4", cores=1)
            kept = json.loads((folder / "day.private.json").read_text(encoding="utf8"))
            self.assertEqual([sorted(kept["reels"]), kept["reels"]["9:16"]["pictures"], again.name], [["3:4", "9:16"], ["looks/gallery/01.jpg"], Path(kept["reels"]["9:16"]["file"]).name])
            self.assertNotEqual(again.name, Path(first["file"]).name)
            self.assertEqual(sorted(p.name for p in (folder / "video").iterdir()), sorted(Path(r["file"]).name for r in kept["reels"].values()))
            self.assertFalse((root / ".running").exists())
            with self.assertRaisesRegex(ValueError, "The day has no picture looks/film/01.jpg"):
                R.made(root, date(2026, 3, 12), ["looks/film/01.jpg"], "9:16", cores=1)
            record["looks"][1]["version"] = gallery["version"] - 1
            (folder / "day.private.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "made before this version of the look gallery"):
                R.made(root, date(2026, 3, 12), ["looks/gallery/01.jpg"], "9:16", cores=1)
            with self.assertRaisesRegex(ValueError, "Make the day 2026-03-13 first"):
                R.made(root, date(2026, 3, 13), None, "9:16", cores=1)

    def test_a_ground_of_the_pages_own_is_its_tone_or_its_blur_and_another_stands_in_where_pages_share_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            for name in ("tone", "blur"):
                look = dict(id=name, version=1, name=name, rank=1, ground=name, elements=[dict(kind="photo", box=[400, 400, 640, 640], mat="#ffffff")])
                pages = [prints / f for f in L.dress(look, day, prints, DESIGN, carousel)]
                for page, shade in zip(pages, (PORTRAIT, LANDSCAPE, ROUTE)):
                    # Each page's own picture: its colour as dark as white words need, or itself enlarged over the page,
                    # blurred and darkened.
                    expected = (np.array([int(L.darkened("#%02x%02x%02x" % shade)[i:i + 2], 16) for i in (1, 3, 5)]) if name == "tone"
                                else np.round(np.array(shade) * .62))
                    self.assertTrue(near(at(page, 100, 100), expected, 6), (name, page.name, at(page, 100, 100), expected))
            self.assertTrue(near(np.asarray(L.paper(dict(look, ground="tone"), day, DESIGN))[5, 5], L.colour("dark", DESIGN), 1))
            self.assertTrue(near(np.asarray(L.paper(dict(look, ground="blur"), day, DESIGN))[5, 5], L.colour("black", DESIGN), 1))

    def test_a_colour_is_darkened_in_its_hue_until_white_words_read_on_it(self):
        lit = luminance(BASE["white"]) + .05
        for code in ("#28965a", "#f0e6c8", "#ffffff", "#c82828", "#203040"):
            dark = L.darkened(code)
            self.assertGreaterEqual(lit / (luminance(dark) + .05), L.READ, code)
            rgb, got = (np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], dtype=float) for c in (code, dark))
            if dark == code:
                continue
            # The hue stays, each channel scaled alike, and a level lighter would not read.
            self.assertLess(np.abs(got - rgb * got.max() / rgb.max()).max(), 1, code)
            self.assertLess(lit / (luminance(L.hexed(rgb * (got.max() + 1) / rgb.max())) + .05), L.READ, code)
        # A red and a navy read as they are.
        self.assertEqual([L.darkened("#c82828"), L.darkened("#203040")], ["#c82828", "#203040"])

    def test_the_colours_of_a_picture_are_its_swatches_the_most_of_it_first_and_its_tone(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "two.png"
            # Small enough that it is read as it is: 64 columns of red and 26 of blue.
            image = Image.new("RGB", (90, 90), (200, 40, 40))
            image.paste((40, 40, 200), (64, 0, 90, 90))
            image.save(path)
            found = L.tints(path)
            self.assertEqual([found[f"swatch{k}"] for k in range(1, 6)], ["#c82828", "#2828c8", "#2828c8", "#2828c8", "#2828c8"])
            self.assertEqual(found["tone"], L.darkened("#c82828"))
            self.assertEqual(sorted(L.tints(path, 7)), ["swatch1", "swatch2", "swatch3", "swatch4", "swatch5", "swatch6", "swatch7", "tone"])

    def test_a_photograph_that_hugs_its_box_is_set_whole_at_its_own_shape_in_the_middle(self):
        look = dict(id="hug", version=1, name="hug", rank=1, ground="#ffffff",
                    elements=[dict(kind="photo", box=[120, 120, 1200, 1200], mat="#000000", hug=True, radius=40)])
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            first, second, third = (prints / f for f in L.dress(look, day, prints, DESIGN, carousel))
            # The portrait of 300 by 400 stands 900 by 1200 from 270 across, the landscape of 640 by 360 lies 1200 by 675
            # from 382 down, and the route card of 1440 by 1920 stands as the portrait does, each on the ground, not on the mat.
            for page, shade, outside in ((first, PORTRAIT, (200, 720)), (second, LANDSCAPE, (720, 300)), (third, ROUTE, (200, 720))):
                self.assertTrue(near(at(page, 720, 720), shade), (page.name, at(page, 720, 720)))
                self.assertTrue(near(at(page, *outside), (255, 255, 255)), (page.name, at(page, *outside)))
            # The round corners are the photograph's own.
            self.assertTrue(near(at(first, 278, 128), (255, 255, 255), 24), at(first, 278, 128))
            self.assertTrue(near(at(first, 290, 700), PORTRAIT), at(first, 290, 700))

    def test_a_photo_element_may_let_a_cut_take_more_of_its_photograph(self):
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            # A landscape of 3:2 cut to a square loses a third of it.
            Image.new("RGB", (600, 400), LANDSCAPE).save(prints / "picks" / "02.jpg")
            day["picks"][1].update(width=600, height=400)
            for loss, filled in ((None, False), (.34, True)):
                photo = dict(kind="photo", box=[120, 120, 1200, 1200], mat="#000000", **({"loss": loss} if loss else {}))
                second = prints / L.dress(dict(id="square", version=1, name="square", rank=1, ground="#ffffff", elements=[photo]),
                                          day, prints, DESIGN, carousel)[1]
                self.assertEqual(near(at(second, 720, 200), LANDSCAPE), filled, (loss, at(second, 720, 200)))

    def test_swatches_set_out_the_colours_of_the_page_picture_in_rings_with_their_codes(self):
        look = dict(id="card", version=1, name="card", rank=1, ground="#ffffff", elements=[
            dict(kind="photo", box=[0, 0, 1440, 960], mat="#ffffff"),
            dict(kind="swatches", box=[100, 1100, 1240, 300], gap=40, height=200, ring="#000000", ring_width=12,
                 label=dict(font="monospace", size=40, lines=1, align="center", valign="center", colour="#000000"))])
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            image = Image.new("RGB", (68, 90), (200, 40, 40))
            image.paste((40, 40, 200), (0, 63, 68, 90))
            image.save(prints / "picks" / "01.png")
            day["picks"][0].update(print="picks/01.png", width=68, height=90)
            first, _, third = (prints / f for f in L.dress(look, day, prints, DESIGN, carousel))
            # Five swatches 216 wide, 40 apart from 100 across: red, then the blue it holds less of, repeated.
            for k, shade in enumerate(((200, 40, 40), (40, 40, 200), (40, 40, 200), (40, 40, 200), (40, 40, 200))):
                self.assertTrue(near(at(first, 208 + 256 * k, 1200), shade), (k, at(first, 208 + 256 * k, 1200)))
            self.assertTrue(near(at(first, 94, 1200), (0, 0, 0), 16), at(first, 94, 1200))
            with Image.open(first) as page:
                # Under the ring, which ends at 1312.
                code = np.asarray(page.convert("L"), dtype=int)[1320:1390, 100:316]
            self.assertGreater((code < 100).sum(), 200)
            self.assertTrue(near(at(third, 208, 1200), ROUTE), at(third, 208, 1200))

    def test_progress_shows_how_far_into_the_day_a_photograph_was_taken(self):
        look = dict(id="player", version=1, name="player", rank=1, ground="#ffffff", elements=[
            dict(kind="photo", box=[0, 0, 1440, 960], mat="#ffffff"),
            dict(kind="progress", box=[120, 1200, 1200, 40], at="time", start="first_time", end="last_time", colour="#000000", rest="#00c800")])
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            day["moments"] = [dict(start="2026-03-12T09:00:00", end="2026-03-12T10:00:00"), dict(start="2026-03-12T10:30:00", end="2026-03-12T13:00:00")]
            first, second, third = (prints / f for f in L.dress(look, day, prints, DESIGN, carousel))
            # 09:10 is a twenty-fourth of the way from 09:00 to 13:00, filled to the bar's height, and 11:20 seven twelfths.
            for page, edge in ((first, 170), (second, 820)):
                self.assertTrue(near(at(page, edge - 30, 1220), (0, 0, 0), 16), (page.name, at(page, edge - 30, 1220)))
                self.assertTrue(near(at(page, edge + 30, 1220), (0, 200, 0), 16), (page.name, at(page, edge + 30, 1220)))
            # The route card has no time of its own.
            self.assertTrue(near(at(third, 720, 1220), (255, 255, 255)), at(third, 720, 1220))
        bar = dict(box=[0, 10, 400, 20], at="time", start="first_time", end="last_time", colour="#000000", rest="#00c800", knob=36)
        canvas = Image.new("RGB", (400, 40), "white")
        L.progress(canvas, bar, dict(time="00:30", first_time="21:00", last_time="01:00"), DESIGN)
        a = np.asarray(canvas, dtype=int)
        # From 21:00 to 01:00 the next day is four hours, and 00:30 three and a half of them, where the knob stands.
        self.assertTrue(near(a[20, 330], (0, 0, 0)) and near(a[20, 370], (0, 200, 0)) and near(a[6, 350], (0, 0, 0)), (a[20, 330], a[20, 370], a[6, 350]))
        canvas = Image.new("RGB", (400, 40), "white")
        L.progress(canvas, bar, dict(time="", first_time="21:00", last_time="01:00"), DESIGN)
        self.assertEqual(np.asarray(canvas).min(), 255)

    def test_icons_draw_the_signs_of_a_player_within_their_box(self):
        drawn = {}
        for name in ("previous", "play", "pause", "next", "heart"):
            canvas = Image.new("RGB", (200, 200), "white")
            L.icon(canvas, dict(name=name, box=[50, 50, 100, 100], colour="#000000"), DESIGN)
            ink = np.asarray(canvas.convert("L"), dtype=int) < 128
            self.assertEqual(ink.sum(), ink[50:150, 50:150].sum(), name)
            self.assertGreater(ink.sum(), 100 * 100 * .3, name)
            drawn[name] = ink[50:150, 50:150]
        # previous is next turned about, play points right, pause leaves a gap down its middle, and a heart is alike on either side.
        self.assertLess((drawn["previous"] != drawn["next"][:, ::-1]).sum(), 50)
        self.assertGreater(drawn["play"][:, :50].sum(), drawn["play"][:, 50:].sum() * 2)
        self.assertEqual(drawn["pause"][:, 50].sum(), 0)
        self.assertLess((drawn["heart"] != drawn["heart"][:, ::-1]).sum(), 50)
        with self.assertRaisesRegex(ValueError, "No icon spiral"):
            L.icon(Image.new("RGB", (10, 10)), dict(name="spiral", box=[0, 0, 10, 10]), DESIGN)

    def test_a_look_names_what_it_draws(self):
        with self.assertRaisesRegex(ValueError, "No look nonesuch"):
            L.looks(["nonesuch"])
        gallery = L.looks(["gallery"])[0]
        with tempfile.TemporaryDirectory() as tmp:
            prints, day, carousel = made_up(tmp)
            with self.assertRaisesRegex(ValueError, "Unknown element spiral in the look gallery"):
                L.dress(dict(gallery, elements=[*gallery["elements"], dict(kind="spiral")]), day, prints, DESIGN, carousel)
