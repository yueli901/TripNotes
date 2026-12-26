import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
from unittest import mock

import numpy as np
from PIL import Image, ImageOps

from sycamo import poster, video
from sycamo.book import main as book
from sycamo.cli import COMMANDS
from sycamo.cli import main as command
from sycamo.example import ROLLS
from sycamo.stills import FORMATS
from sycamo.stills import photograph_time, position

try:
    import av
except ImportError:
    av = None


def planes(rgb, kr, kb, depth):
    """Limited-range planes of a non-linear R'G'B' colour, one pixel each."""
    r, g, b = rgb
    y = kr * r + (1 - kr - kb) * g + kb * b
    unit = 2 ** (depth - 8)
    return [np.full((2, 2), v) for v in ((16 + 219 * y) * unit, (128 + 224 * (b - y) / (2 * (1 - kb))) * unit,
                                         (128 + 224 * (r - y) / (2 * (1 - kr))) * unit)]


def light(pixel):
    c = np.asarray(pixel, dtype=float) / 255
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


class Colour(unittest.TestCase):
    def test_a_standard_clip_keeps_its_colours(self):
        for rgb in ((1, 0, 0), (0, 1, 0), (0, 0, 1), (.5, .5, .5), (1, 1, 1), (0, 0, 0)):
            for matrix, (kr, kb) in ((1, video.MATRIX[1]), (6, video.MATRIX[6])):
                got = video.still(*planes(rgb, kr, kb, 8), depth=8, matrix=matrix)[0, 0]
                self.assertLessEqual(np.abs(got - np.array(rgb) * 255).max(), 1, (rgb, matrix, got))

    def test_full_range_and_small_colour_planes(self):
        got = video.still(np.full((4, 6), 255), np.full((2, 3), 128), np.full((2, 3), 128), limited=False)
        self.assertEqual(got.shape, (4, 6, 3))
        self.assertEqual(set(got.ravel().tolist()), {255})

    def test_an_hlg_grey_is_shown_as_a_standard_screen_shows_it(self):
        hlg = dict(depth=10, matrix=9, transfer=18, primaries=9)
        for signal in (0., .25, .5, .75, 1.):
            got = video.still(*planes((signal,) * 3, *video.MATRIX[9], 10), **hlg)[0, 0]
            self.assertLessEqual(int(got.max()) - int(got.min()), 1, got)
            self.assertAlmostEqual(float(light(got).mean()), signal ** 2.4, delta=.006)

    def test_a_colour_outside_srgb_moves_towards_grey_and_keeps_its_lightness(self):
        hlg = dict(depth=10, matrix=9, transfer=18, primaries=9)
        for strongest, rgb in enumerate(((1, 0, 0), (0, 1, 0), (0, 0, 1))):
            got = video.still(*planes(rgb, *video.MATRIX[9], 10), **hlg)[0, 0]
            self.assertAlmostEqual(float(light(got) @ video.LUMA), (.2627, .6780, .0593)[strongest], delta=.01)
            self.assertEqual(int(np.argmax(got)), strongest)
            self.assertTrue(got.min() == 0 or got.max() == 255, got)


def glances(parts, step=.1):
    """Glances of a clip made of (seconds, grey level, sharpest moment) parts."""
    out, t = [], 0.
    for seconds, level, best in parts:
        for k in range(round(seconds / step)):
            out.append((round(t, 2), np.full((18, 32), level, dtype=np.float32), 2. if abs(k * step - best) < step / 2 else 1.))
            t += step
    return out


class Views(unittest.TestCase):
    def test_each_lasting_view_gives_its_sharpest_frame(self):
        seen = glances([(2, .1, .5), (.3, .9, .1), (3, .5, 2.)])
        found = video.views(seen)
        self.assertEqual([(a, b) for a, b, _ in found], [(0., 1.9), (2.3, 5.2)])
        self.assertEqual([seen[k][0] for _, _, k in found], [.5, 4.3])

    def test_a_slow_change_opens_a_new_view_once_it_has_gone_far_enough(self):
        seen = [(round(k * .1, 2), np.full((18, 32), k * .03, dtype=np.float32), 1.) for k in range(40)]
        found = video.views(seen, least=.2)
        self.assertEqual([(a, b) for a, b, _ in found[:3]], [(0., .3), (.4, .7), (.8, 1.1)])

    def test_a_clip_in_which_nothing_lasts_gives_its_longest_view(self):
        seen = glances([(.3, .1, 0), (.5, .9, .2), (.2, .3, 0)])
        found = video.views(seen)
        self.assertEqual([(a, b, seen[k][0]) for a, b, k in found], [(.3, .7, .5)])

    def test_an_empty_clip_gives_nothing(self):
        self.assertEqual(video.views([]), [])

    def test_a_view_joins_the_first_scene_whose_views_it_resembles_on_average(self):
        def towards(degrees):
            return np.array([np.cos(np.radians(degrees)), np.sin(np.radians(degrees))])
        self.assertEqual(video.scenes([towards(a) for a in (0, 30, 80, 10, 60)]), [[0, 1, 3, 4], [2]])
        self.assertEqual(video.scenes([towards(a) for a in (0, 50, 100, 110)]), [[0, 1], [2, 3]])
        self.assertEqual(video.scenes([]), [])


class Notes(unittest.TestCase):
    def test_position(self):
        self.assertEqual(video.position("+10.5000+020.2500+012.000/"), [10.5, 20.25])
        self.assertEqual(video.position("-10.5000-020.2500/"), [-10.5, -20.25])
        self.assertIsNone(video.position(None))
        self.assertIsNone(video.position("somewhere"))

    def test_the_clip_keeps_its_own_offset(self):
        when = video.started({"com.apple.quicktime.creationdate": "2031-05-06T07:08:09+0800", "creation_time": "2031-05-05T23:08:09.000000Z"})
        self.assertEqual(when.isoformat(), "2031-05-06T07:08:09+08:00")
        self.assertEqual(video.started({"creation_time": "2031-05-05T23:08:09.000000Z"}), datetime(2031, 5, 5, 23, 8, 9, tzinfo=timezone.utc))
        self.assertIsNone(video.started({"creation_time": "soon"}))
        self.assertIsNone(video.started({}))

    def test_a_saved_frame_reads_like_a_photograph(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "frame.jpg"
            when = datetime(2031, 5, 6, 7, 8, 9, tzinfo=timezone(timedelta(hours=8)))
            video.save(np.full((6, 8, 3), 90, dtype=np.uint8), target, when, [-10.5, 20.25], "clip.mov at 1.2 s", ("Maker", "Phone 9"))
            with Image.open(target) as im:
                self.assertEqual(im.size, (8, 6))
                self.assertEqual(photograph_time(im), ("2031-05-06T07:08:09", "original"))
                self.assertEqual(position(im), [-10.5, 20.25])
                tags = im.getexif()
                self.assertEqual(tags.get_ifd(34665)[36881], "+08:00")
                self.assertEqual((tags[271], tags[272], tags[305], tags[270]), ("Maker", "Phone 9 video", "Sycamo", "clip.mov at 1.2 s"))

    def test_the_command_is_listed(self):
        self.assertEqual((COMMANDS["frames"][0], COMMANDS["live"][0], COMMANDS["reel"][0]), ("video", "looks", "reels"))


def clip(path, parts, size=(96, 64), rate=20, stamp="2031-05-06T07:08:09.000000Z"):
    """Write a clip of still pictures: each part is (seconds, picture seed)."""
    with av.open(str(path), "w") as box:
        box.metadata["creation_time"] = stamp
        stream = box.add_stream("mpeg4", rate=rate)
        ctx = stream.codec_context
        ctx.width, ctx.height, ctx.pix_fmt = size[0], size[1], "yuv420p"
        ctx.bit_rate = 2_000_000
        for seconds, seed in parts:
            picture = np.random.default_rng(seed).integers(0, 2, (size[1] // 8, size[0] // 8, 1)).repeat(8, 0).repeat(8, 1)
            picture = (picture * np.array([200, 150 + 10 * seed, 60]) + 30).astype(np.uint8)
            for _ in range(round(seconds * rate)):
                for packet in stream.encode(av.VideoFrame.from_ndarray(picture, format="rgb24")):
                    box.mux(packet)
        for packet in stream.encode():
            box.mux(packet)


class Net:
    """Stands in for the likeness model: a coarse copy of the picture is its vector."""
    def run(self, _, feed):
        return [feed["pixel_values"][:, :, ::28, ::28].reshape(1, 1, -1)]


@unittest.skipUnless(av, "needs PyAV (extra: video)")
class Clips(unittest.TestCase):
    def test_a_clip_gives_one_frame_for_each_lasting_view(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "walk.mp4"
            clip(path, [(1.5, 1), (.2, 2), (1.5, 3)])
            frames, meta, evidence = video.sample(path)
            self.assertEqual(len(frames), 2)
            self.assertEqual([f.shape for _, f in frames], [(64, 96, 3)] * 2)
            self.assertLess(frames[0][0], 1.5)
            self.assertGreater(frames[1][0], 1.7)
            self.assertEqual([round(v["start"], 1) for v in evidence["views"]], [.4, 1.7])
            self.assertEqual(evidence["tags"]["depth"], 8)
            self.assertGreater(float(np.abs(frames[0][1].astype(int) - frames[1][1].astype(int)).mean()), 20)

    def test_views_of_one_scene_give_one_frame_when_the_likeness_model_is_at_hand(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "back.mp4"
            clip(path, [(1.5, 1), (1.5, 3), (1.5, 1)])
            self.assertEqual(len(video.sample(path)[0]), 3)
            frames, _, evidence = video.sample(path, net=Net())
            self.assertEqual([v["scene"] for v in evidence["views"]], [0, 1, 0])
            self.assertEqual(sorted(v["kept"] for v in evidence["views"]), [False, True, True])
            self.assertTrue(evidence["views"][1]["kept"])
            self.assertEqual([t for t, _ in frames], [v["chosen"] for v in evidence["views"] if v["kept"]])

    def test_frames_are_written_as_photographs_of_their_moment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "phone").mkdir()
            clip(root / "phone" / "walk.mp4", [(1.5, 1), (1.5, 3)])
            clip(root / "phone" / "live.mp4", [(1.5, 4)])
            Image.new("RGB", (8, 8)).save(root / "phone" / "live.jpg")
            (root / "phone" / "broken.mov").write_bytes(b"not a clip")
            report = video.extract(root, ["phone"], root / "frames")
            by = {e["name"]: e for e in report}
            self.assertEqual(by["live.mp4"]["skipped"], "the moving half of a live photograph")
            self.assertIn("skipped", by["broken.mov"])
            names = by["walk.mp4"]["frames"]
            self.assertEqual(len(names), 2)
            self.assertEqual(sorted(p.name for p in (root / "frames").iterdir()), sorted(names + ["frames.private.json"]))
            self.assertEqual(json.loads((root / "frames" / "frames.private.json").read_text(encoding="utf8")), report)
            for name, view in zip(names, by["walk.mp4"]["views"]):
                self.assertTrue(name.startswith("phone-walk-"))
                with Image.open(root / "frames" / name) as im:
                    stamp, _ = photograph_time(im)
                    self.assertEqual(datetime.fromisoformat(stamp), datetime(2031, 5, 6, 7, 8, 9) + timedelta(seconds=int(view["chosen"])))
                    self.assertEqual(im.getexif().get_ifd(34665)[36881], "+00:00")
                    self.assertIsNone(position(im))

    def test_an_edit_made_in_photos_gives_the_frames_of_a_clip_and_plays_its_own_moving_half(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            phone = root / "phone"
            phone.mkdir()
            clip(phone / "IMG_0007.MOV", [(1.5, 1), (1.5, 3)])
            clip(phone / "IMG_E0007~20261225T101500.mov", [(1.5, 2)])
            for stem in ("IMG_0008", "IMG_E0008~20261225T101500", "IMG_0009"):
                Image.new("RGB", (96, 64)).save(phone / f"{stem}.jpg")
                clip(phone / f"{stem}.mov", [(1.5, 4)])
            Image.new("RGB", (96, 64), (9, 9, 9)).save(phone / "IMG_E0009.jpg")
            by = {e["name"]: e for e in video.extract(root, ["phone"], root / "frames")}
            self.assertEqual(by["IMG_0007.MOV"]["skipped"], "its edit IMG_E0007~20261225T101500.mov is read in its place")
            self.assertEqual([n.startswith("phone-IMG_E0007~20261225T101500-") for n in by["IMG_E0007~20261225T101500.mov"]["frames"]], [True])
            self.assertEqual({by[f"{stem}.mov"]["skipped"] for stem in ("IMG_0008", "IMG_E0008~20261225T101500", "IMG_0009")},
                             {"the moving half of a live photograph"})
            self.assertEqual(video.moving(root, dict(name="phone/IMG_E0008~20261225T101500.jpg")),
                             ("live", phone / "IMG_E0008~20261225T101500.mov", 0., None, None))
            # An edit that leaves the Live Photo with no moving half of its own stays still.
            self.assertIsNone(video.moving(root, dict(name="phone/IMG_E0009.jpg")))

    def test_a_later_run_reads_only_the_clips_changed_since_and_removes_the_frames_of_those_gone(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out, phone = root / "frames", root / "phone"
            for roll in ("phone", "camera"):
                (root / roll).mkdir()
            clip(phone / "walk.mp4", [(1.5, 1), (1.5, 3)])
            clip(phone / "gone.mp4", [(1.5, 2)])
            clip(phone / "live.mp4", [(1.5, 4)])
            Image.new("RGB", (8, 8)).save(phone / "live.jpg")
            clip(root / "camera" / "pier.mp4", [(1.5, 5)])
            pier = video.extract(root, ["camera"], out)[0]["frames"]
            first = {e["name"]: e for e in video.extract(root, ["phone"], out)}
            self.assertEqual(len(first["gone.mp4"]["frames"]), 1)
            # A frame named in the record outside the folder, or a file that is no frame, is never removed.
            listed = json.loads((out / "frames.private.json").read_text(encoding="utf8"))
            listed.append(dict(roll="phone", name="old.mp4", frames=["../keep.jpg", "notes.txt"]))
            (out / "frames.private.json").write_text(json.dumps(listed), encoding="utf8")
            (root / "keep.jpg").write_bytes(b"a photograph")
            (out / "notes.txt").write_text("notes", encoding="utf8")
            (phone / "gone.mp4").unlink()
            (phone / "live.jpg").unlink()

            def run(models=None):
                with mock.patch.object(video, "sample", wraps=video.sample) as sampled, \
                        mock.patch("sycamo.vision.weights", return_value=root / "scene.onnx"), \
                        mock.patch("sycamo.vision.session", return_value=Net()) as loaded:
                    report = video.extract(root, ["phone"], out, models)
                return sorted(c.args[0].name for c in sampled.call_args_list), loaded.call_count, {e["name"]: e for e in report}

            # The clip that is a Live Photo no more is read, and the one that has not changed keeps its frames.
            read, _, again = run()
            self.assertEqual((read, again["walk.mp4"]), (["live.mp4"], first["walk.mp4"]))
            self.assertEqual((sorted(again), len(again["live.mp4"]["frames"])), (["live.mp4", "walk.mp4"], 1))
            self.assertEqual([(e["roll"], e["name"]) for e in json.loads((out / "frames.private.json").read_text(encoding="utf8"))],
                             [("camera", "pier.mp4"), ("phone", "live.mp4"), ("phone", "walk.mp4")])
            self.assertEqual(sorted(p.name for p in out.iterdir()),
                             sorted(pier + again["walk.mp4"]["frames"] + again["live.mp4"]["frames"] + ["frames.private.json", "notes.txt"]))
            self.assertTrue((root / "keep.jpg").is_file())
            walk = phone / "walk.mp4"
            stamp = walk.stat().st_mtime_ns
            os.utime(walk, ns=(stamp, stamp + 10 ** 9))
            self.assertEqual(run()[0], ["walk.mp4"])
            stamp = walk.stat().st_mtime_ns
            clip(walk, [(1.5, 6)])
            os.utime(walk, ns=(stamp, stamp))
            read, _, again = run()
            self.assertEqual((read, len(again["walk.mp4"]["frames"])), (["walk.mp4"], 1))
            self.assertEqual(sorted(p.name for p in out.glob("phone-walk-*.jpg")), again["walk.mp4"]["frames"])
            (out / again["live.mp4"]["frames"][0]).unlink()
            self.assertEqual(run()[0], ["live.mp4"])
            # The likeness model groups the views of every clip read without it, and is loaded only for a clip to read.
            self.assertEqual(run(root)[:2], (["live.mp4", "walk.mp4"], 1))
            self.assertEqual(run(root)[:2], ([], 0))

    def test_the_command_writes_beside_the_rolls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "phone").mkdir()
            clip(root / "phone" / "walk.mp4", [(1.5, 1)])
            video.main([str(root), "--roll", "phone", "--lite"])
            self.assertEqual(len(list((root / "frames").glob("phone-walk-*.jpg"))), 1)
            with self.assertRaisesRegex(FileNotFoundError, "sycamo models"):
                video.main([str(root), "--roll", "phone", "--models", str(root / "none")])


if __name__ == "__main__":
    unittest.main()


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "lisboa-porto"


def movie(path, picture, seconds, tone=None, rate=30, turned=False):
    """Write a movie of a picture, or of the picture a function gives for each moment in seconds, with a
    tone of the pitch given as its sound. A turned movie lies on its side with the flag in its track's
    matrix that stands it up, as a phone keeps a clip taken upright."""
    shot = picture if callable(picture) else (lambda t: picture)
    height, width = shot(0).shape[:2]
    with av.open(str(path), "w") as box:
        stream = box.add_stream("libx264", rate=rate)
        ctx = stream.codec_context
        ctx.width, ctx.height, ctx.pix_fmt = width, height, "yuv420p"
        ctx.colorspace = ctx.color_primaries = ctx.color_trc = ctx.color_range = 1
        sound = None
        if tone:
            sound = box.add_stream("aac", rate=44100)
            sound.codec_context.layout = "mono"
            sound.codec_context.open()
        for k in range(round(seconds * rate)):
            frame = av.VideoFrame.from_ndarray(shot(k / rate), format="rgb24").reformat(format="yuv420p", dst_colorspace="itu709")
            frame.pts = k
            box.mux(stream.encode(frame))
        box.mux(stream.encode())
        if sound:
            wave = (np.sin(2 * np.pi * tone * np.arange(round(seconds * 44100)) / 44100) * .3).astype(np.float32)[None]
            step = sound.codec_context.frame_size
            for k in range(0, wave.shape[1], step):
                part = av.AudioFrame.from_ndarray(np.ascontiguousarray(wave[:, k:k + step]), format="fltp", layout="mono")
                part.sample_rate, part.pts = 44100, k
                box.mux(sound.encode(part))
            box.mux(sound.encode())
    if turned:
        data = bytearray(path.read_bytes())
        at = data.index(b"tkhd") + 4
        matrix = at + 4 + (32 if data[at] == 1 else 20) + 16
        data[matrix:matrix + 36] = struct.pack(">9i", 0, 1 << 16, 0, -(1 << 16), 0, 0, height << 16, 0, 1 << 30)
        path.write_bytes(bytes(data))


def flat(size, colour, inside=None, part=(0, 0, 1, 1)):
    """A picture of one colour, with the part given, as fractions of left, top, right and bottom, in another."""
    picture = np.full((size[1], size[0], 3), colour, np.uint8)
    if inside:
        picture[round(part[1] * size[1]):round(part[3] * size[1]), round(part[0] * size[0]):round(part[2] * size[0])] = inside
    return picture


def seen(path, moments):
    """The upright sRGB pictures of a video at the moments given, in seconds."""
    found = {}
    with av.open(str(path)) as box:
        stream, depth, tags, _, first = video.reading(box)
        for frame in box.decode(stream):
            t = float(frame.time) - first
            for m in moments:
                if m not in found and t >= m - 1e-6:
                    found[m] = video.upright(frame, depth, tags)
    return [found[m] for m in moments]


def loudness(path, spans):
    """How loud a video's sound is over each span of seconds, as the root mean square of its samples."""
    with av.open(str(path)) as box:
        sound = box.streams.audio[0]
        samples = np.concatenate([f.to_ndarray() for f in box.decode(sound)], axis=1)
        rate = sound.codec_context.rate
    return [float(np.sqrt((samples[:, round(a * rate):round(b * rate)] ** 2).mean())) for a, b in spans]


def near(picture, point, colour, within=12):
    return np.abs(picture[point[1], point[0]].astype(int) - colour).max() < within


@unittest.skipUnless(av, "needs PyAV (extra: video)")
class DayVideo(unittest.TestCase):
    """The day's video at a small size, so that each test makes it in a moment. A test of what a movie plays
    makes it without the motion of the stills and the dissolves, which tests of their own take."""
    def setUp(self):
        patcher = mock.patch.object(poster, "SIZE", (144, 192))
        patcher.start()
        self.addCleanup(patcher.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.prints, self.photos = Path(tmp.name) / "day", Path(tmp.name) / "photos"
        (self.photos / "phone").mkdir(parents=True)

    def page(self, name, colour, photo=None):
        """A picture of the share of one colour, with the place of its photograph in another when photo gives it."""
        path = self.prints / name
        path.parent.mkdir(parents=True, exist_ok=True)
        picture = Image.new("RGB", poster.SIZE, colour)
        if photo:
            rect, shade = photo
            picture.paste(Image.new("RGB", rect[2:], shade), rect[:2])
        picture.save(path, quality=95)

    def still(self, name, size=(400, 300)):
        Image.new("RGB", size, (90, 90, 90)).save(self.photos / "phone" / name)

    def test_a_live_photo_plays_its_movie_in_its_place_with_its_sound(self):
        for n in (1, 2):
            self.still(f"IMG_{n}.JPG")
        # The middle, which the picture's box keeps, turns from red to green after a second.
        movie(self.photos / "phone" / "IMG_1.MOV", lambda t: flat((160, 120), (120, 60, 160), (230, 40, 40) if t < 1 else (40, 200, 40), (.2, 0, .8, 1)),
              2, tone=440)
        self.page("posters/magazine.jpg", (20, 20, 20))
        self.page("carousel/01.jpg", (200, 200, 40))
        self.page("carousel/02.jpg", (40, 40, 200))
        cut = dict(box=[.21875, 0, .5625, 1], lost=.4375)
        day = dict(posters=[dict(template="quad", skipped="needs four photographs"), dict(template="magazine", file="posters/magazine.jpg")],
                   picks=[dict(number=n, width=400, height=300) for n in (1, 2)],
                   carousel=[dict(number=n, file=f"carousel/{n:02}.jpg", **cut) for n in (1, 2)])
        made = video.film(day, self.prints, self.photos, {n: dict(number=n, name=f"phone/IMG_{n}.JPG") for n in (1, 2)}, moving=False)
        self.assertEqual(made, dict(file="video/day.mp4", seconds=8, rate=30, sound=True, beats=[
            dict(picture="posters/magazine.jpg", start=0, seconds=3),
            dict(picture="carousel/01.jpg", number=1, movie=dict(kind="live", file="phone/IMG_1.MOV", start=0, end=2, sound=True), start=3, seconds=2),
            dict(picture="carousel/02.jpg", number=2, still="it has no movie", start=5, seconds=3)]))
        out = self.prints / "video" / "day.mp4"
        with av.open(str(out)) as box:
            pictures, sound = box.streams.video[0], box.streams.audio[0]
            self.assertEqual((pictures.codec_context.width, pictures.codec_context.height, pictures.frames, sound.codec_context.channels), (144, 192, 240, 1))
        for picture, colour in zip(seen(out, [1, 3.5, 4.5, 6.5]), [(20, 20, 20), (230, 40, 40), (40, 200, 40), (40, 40, 200)]):
            for point in ((72, 96), (4, 96), (139, 96)):
                self.assertTrue(near(picture, point, colour), (point, picture[point[1], point[0]]))
        before, during, after = loudness(out, [(.2, 2.8), (3.2, 4.8), (5.2, 7.8)])
        self.assertLess(max(before, after), .01)
        self.assertGreater(during, .1)

    def test_a_matted_photograph_plays_on_its_paper_and_a_movie_of_another_shape_stays_still(self):
        for n in (1, 2):
            self.still(f"IMG_{n}.JPG")
        movie(self.photos / "phone" / "IMG_1.MOV", flat((160, 120), (230, 40, 40)), 1)
        movie(self.photos / "phone" / "IMG_2.MOV", flat((160, 90), (230, 40, 40)), 1)
        rect = [24, 30, 96, 72]
        for n in (1, 2):
            self.page(f"carousel/{n:02}.jpg", (250, 240, 230), (rect, (90, 90, 90)))
        day = dict(posters=[dict(template="magazine", skipped="needs a title")], picks=[dict(number=n, width=400, height=300) for n in (1, 2)],
                   carousel=[dict(number=n, file=f"carousel/{n:02}.jpg", mat=True, rect=rect, words=["09:10"]) for n in (1, 2)])
        made = video.film(day, self.prints, self.photos, {n: dict(number=n, name=f"phone/IMG_{n}.JPG") for n in (1, 2)}, moving=False)
        self.assertEqual(made["beats"], [
            dict(picture="carousel/01.jpg", number=1, movie=dict(kind="live", file="phone/IMG_1.MOV", start=0, end=1, sound=False), start=0, seconds=1),
            dict(picture="carousel/02.jpg", number=2, still="its movie has another shape than the photograph", start=1, seconds=3)])
        self.assertFalse(made["sound"])
        out = self.prints / "video" / "day.mp4"
        with av.open(str(out)) as box:
            self.assertEqual((len(box.streams.audio), box.streams.video[0].frames), (0, 120))
        playing, still = seen(out, [.5, 2.5])
        self.assertTrue(near(playing, (72, 66), (230, 40, 40)), playing[66, 72])
        self.assertTrue(near(still, (72, 66), (90, 90, 90)), still[66, 72])
        for picture in (playing, still):
            self.assertTrue(near(picture, (10, 10), (250, 240, 230)), picture[10, 10])
            self.assertTrue(near(picture, (72, 150), (250, 240, 230)), picture[150, 72])

    def test_a_movie_is_cut_framed_lit_and_stood_up_as_its_photograph_was(self):
        rects = {1: [24, 30, 64, 96], 2: [24, 30, 96, 72], 3: [24, 30, 96, 72], 4: [24, 30, 72, 96], 5: [24, 30, 72, 96]}
        sizes = {1: (400, 300), 2: (400, 300), 3: (400, 300), 4: (300, 400), 5: (400, 300)}
        for n in rects:
            self.still(f"IMG_{n}.JPG", sizes[n])
            self.page(f"carousel/{n:02}.jpg", (250, 240, 230), (rects[n], (90, 90, 90)))
        movie(self.photos / "phone" / "IMG_1.MOV", flat((160, 120), (40, 40, 200), (230, 40, 40), (0, 0, .5, 1)), 1)
        movie(self.photos / "phone" / "IMG_2.MOV", flat((160, 120), (40, 40, 200), (230, 40, 40), (.25, .25, .75, .75)), 1)
        movie(self.photos / "phone" / "IMG_3.MOV", flat((160, 120), (90, 90, 90)), 1)
        movie(self.photos / "phone" / "IMG_4.MOV", flat((160, 120), (40, 40, 200), (230, 40, 40), (0, 0, .5, 1)), 1, turned=True)
        # A camera that keeps no flag in its movies, whose photograph the scan turned upright.
        movie(self.photos / "phone" / "IMG_5.MOV", flat((160, 120), (40, 40, 200), (230, 40, 40), (0, 0, .5, 1)), 1)
        developments = {1: dict(crop=[0, 0, .5, 1]), 2: dict(framing=dict(scale=2, matrix=[[2, 0, -.5], [0, 2, -.5], [0, 0, 1]])),
                        3: dict(curve=[255] * 18, detail=0, vibrance=0), 4: {}, 5: {}}
        printed = {1: (200, 300), 2: (400, 300), 3: (400, 300), 4: (300, 400), 5: (300, 400)}
        day = dict(posters=[], picks=[dict(number=n, width=printed[n][0], height=printed[n][1], development=developments[n]) for n in rects],
                   carousel=[dict(number=n, file=f"carousel/{n:02}.jpg", mat=True, rect=rects[n]) for n in rects])
        rows = {n: dict(name=f"phone/IMG_{n}.JPG", **(dict(rotation=dict(ccw=90)) if n == 5 else {})) for n in rects}
        made = video.film(day, self.prints, self.photos, rows, moving=False)
        self.assertEqual([b["movie"]["file"] for b in made["beats"]], [f"phone/IMG_{n}.MOV" for n in rects])
        self.assertEqual([b["movie"].get("turn") for b in made["beats"]], [None, None, None, None, 90])
        cut, framed, lit, turned, scanned = seen(self.prints / "video" / "day.mp4", [.5, 1.5, 2.5, 3.5, 4.5])
        self.assertTrue(near(cut, (84, 78), (230, 40, 40)), cut[78, 84])
        self.assertTrue(near(framed, (28, 34), (230, 40, 40)), framed[34, 28])
        self.assertTrue(near(lit, (72, 66), (255, 255, 255)), lit[66, 72])
        self.assertTrue(near(turned, (60, 40), (230, 40, 40)), turned[40, 60])
        self.assertTrue(near(turned, (60, 116), (40, 40, 200)), turned[116, 60])
        self.assertTrue(near(scanned, (60, 40), (40, 40, 200)), scanned[40, 60])
        self.assertTrue(near(scanned, (60, 116), (230, 40, 40)), scanned[116, 60])

    def test_a_frame_of_a_clip_plays_a_beat_around_its_moment_inside_its_view(self):
        clip(self.photos / "phone" / "walk.mp4", [(3, 1), (3, 2)])
        entry, = video.extract(self.photos, ["phone"], self.photos / "frames")
        views = [v for v in entry["views"] if v["kept"]]
        self.assertEqual(len(entry["frames"]), 2)
        rect = [24, 48, 96, 64]
        for n in (1, 2):
            self.page(f"carousel/{n:02}.jpg", (250, 240, 230), (rect, (90, 90, 90)))
        day = dict(posters=[], picks=[dict(number=n, width=96, height=64) for n in (1, 2)],
                   carousel=[dict(number=n, file=f"carousel/{n:02}.jpg", mat=True, rect=rect) for n in (1, 2)])
        rows = {n: dict(number=n, name=f"frames/{name}") for n, name in zip((1, 2), entry["frames"])}
        made = video.film(day, self.prints, self.photos, rows, moving=False)
        for beat, view in zip(made["beats"], views):
            start, end = max(view["start"], view["chosen"] - 1.5), min(view["end"], view["chosen"] + 1.5)
            self.assertEqual(beat["movie"], dict(kind="clip", file="phone/walk.mp4", start=round(start, 3), end=round(end, 3),
                                                 moment=round(view["chosen"], 3), sound=False))
            self.assertEqual(beat["seconds"], round(round((end - start) * 30) / 30, 3))
        moments = [b["start"] + v["chosen"] - b["movie"]["start"] for b, v in zip(made["beats"], views)]
        # The Live Photo of each picture holds its photograph's moment as its key photo.
        lives = video.lives(day, self.prints, self.photos, rows, moving=False)
        keys = [seen(self.prints / lives[b["picture"]]["file"], [lives[b["picture"]]["key"]])[0] for b in made["beats"]]
        self.assertEqual([lives[b["picture"]]["key"] for b in made["beats"]], [round(v["chosen"] - b["movie"]["start"], 3) for b, v in zip(made["beats"], views)])
        for picture, name in zip(seen(self.prints / "video" / "day.mp4", moments) + keys, entry["frames"] * 2):
            with Image.open(self.photos / "frames" / name) as im:
                frame = np.asarray(im.convert("RGB").resize(rect[2:], Image.Resampling.LANCZOS)).astype(int)
            self.assertLess(np.abs(picture[48:112, 24:120].astype(int) - frame).mean(), 12)
        # A photograph taken at the very end of its view holds the last frame of its Live Photo as its key photo.
        report = json.loads((self.photos / "frames" / "frames.private.json").read_text(encoding="utf8"))
        view = [v for v in report[0]["views"] if v["kept"]][0]
        view["chosen"] = view["end"]
        (self.photos / "frames" / "frames.private.json").write_text(json.dumps(report), encoding="utf8")
        last = video.lives(day, self.prints, self.photos, rows, moving=False)["carousel/01.jpg"]
        self.assertEqual(last["key"], round((round(last["seconds"] * 30) - 1) / 30, 3))

    def test_a_still_is_pushed_towards_its_travellers_or_pulled_back_from_its_middle(self):
        cut = dict(box=[.25, 0, .5, 1])
        pull = video.motion(cut, dict(width=400, height=300))
        self.assertEqual((pull["kind"], pull["last"], pull["why"]), ("pull", [.25, 0, .5, 1], "it shows no traveller"))
        x, y, w, h = pull["first"]
        self.assertEqual([round(v, 3) for v in (w, h, x + w / 2, y + h / 2)], [round(.5 / video.ZOOM, 3), round(1 / video.ZOOM, 3), .5, .5])
        # A traveller's face near the right of the cut: the push ends as near its middle as keeps it whole, with
        # the margin of a cut, inside the part shown first.
        push = video.motion(cut, dict(width=400, height=300, faces=[[.6, .3, .7, .45]], recurring=[0]))
        self.assertEqual((push["kind"], push["first"], push["last"]), ("push", [.25, 0, .5, 1], [.3, 0, .45, .9]))
        # A stranger at the edge of the cut does not hold the push back from the traveller, and a stranger
        # alone is no traveller.
        passer = [.26, .1, .3, .5, .9]
        self.assertEqual(video.motion(cut, dict(width=400, height=300, faces=[[.6, .3, .7, .45]], recurring=[0], people=[passer]))["last"],
                         [.3, 0, .45, .9])
        self.assertEqual(video.motion(cut, dict(width=400, height=300, faces=[[.6, .3, .7, .45]], people=[passer]))["kind"], "pull")
        # The figure a traveller's face lies in counts by its head and chest, as a cut keeps them, and a push
        # stops where they stay whole.
        wide = video.motion(cut, dict(width=400, height=300, faces=[[.45, .05, .55, .2]], recurring=[0], people=[[.28, .02, .72, 1, .9]]))
        self.assertEqual((wide["kind"], wide["last"][2]), ("push", .46))
        self.assertLess(.46, .5 / video.ZOOM + .02)
        filled = video.motion(cut, dict(width=400, height=300, faces=[[.25, 0, .75, 1]], recurring=[0]))
        self.assertEqual((filled["kind"], filled["why"]), ("still", "its travellers fill the picture"))
        # A traveller the cut leaves out is not in the picture.
        self.assertEqual(video.motion(cut, dict(width=400, height=300, faces=[[.05, .3, .15, .45]], recurring=[0]))["kind"], "pull")
        self.assertEqual(video.motion(dict(mat=True, rect=[0, 0, 40, 30]), dict(width=400, height=300))["last"], [0, 0, 1, 1])
        first, last = push["first"], push["last"]
        self.assertEqual([round(v, 6) for v in video.framed(first, last, 0)], first)
        self.assertEqual([round(v, 6) for v in video.framed(first, last, 1)], last)
        self.assertAlmostEqual(video.framed(first, last, .5)[2], (.5 * .45) ** .5)
        # Rounded, the sides of a part may scale by ratios a little apart, and the move still ends on its last part.
        odd = video.motion(dict(box=[.21875, 0, .5625, 1]), dict(width=400, height=300))
        self.assertNotEqual(odd["last"][2] / odd["first"][2], odd["last"][3] / odd["first"][3])
        self.assertEqual([round(v, 6) for v in video.framed(odd["first"], odd["last"], 1)], odd["last"])

    def test_a_still_moves_through_its_beat_and_each_picture_dissolves_into_the_next(self):
        cut, size = [.21875, 0, .5625, 1], (400, 300)
        (self.prints / "picks").mkdir(parents=True)
        prints = {}
        for n, tint in zip((1, 2, 3), ((120, 30, 30), (30, 30, 120), (30, 120, 30))):
            blocks = np.random.default_rng(n).integers(0, 2, (size[1] // 20, size[0] // 20, 1)).repeat(20, 0).repeat(20, 1)
            prints[n] = Image.fromarray((blocks * 110 + np.array(tint)).astype(np.uint8))
            prints[n].save(self.prints / "picks" / f"{n:02}.jpg", quality=95)
            self.still(f"IMG_{n}.JPG")
            # The picture of the share is not what a moving still or a movie shows.
            self.page(f"carousel/{n:02}.jpg", (0, 0, 0))
        movie(self.photos / "phone" / "IMG_2.MOV", flat((160, 120), (200, 40, 200)), 3, tone=440)
        day = dict(posters=[], picks=[dict(number=n, width=400, height=300, print=f"picks/{n:02}.jpg",
                                           **(dict(faces=[[.6, .3, .7, .45]], recurring=[0]) if n == 3 else {})) for n in (1, 2, 3)],
                   carousel=[dict(number=n, file=f"carousel/{n:02}.jpg", box=cut, lost=.4375) for n in (1, 2, 3)])
        made = video.film(day, self.prints, self.photos, {n: dict(number=n, name=f"phone/IMG_{n}.JPG") for n in (1, 2, 3)})
        one, two, three = made["beats"]
        self.assertEqual((made["seconds"], made["dissolve"], [b["start"] for b in made["beats"]], [b["seconds"] for b in made["beats"]]),
                         (8, .5, [0, 2.5, 5], [3, 3, 3]))
        self.assertEqual((one["motion"]["kind"], "motion" in two, three["motion"]["kind"]), ("pull", False, "push"))
        out = self.prints / "video" / "day.mp4"
        with av.open(str(out)) as box:
            self.assertEqual(box.streams.video[0].frames, 240)

        def expected(n, k):
            """Photograph n as its beat shows it at frame k of its 90."""
            motion = made["beats"][n - 1]["motion"]
            x, y, w, h = video.framed(motion["first"], motion["last"], k / 89)
            box = (max(0, x * 400), max(0, y * 300), min(400, (x + w) * 400), min(300, (y + h) * 300))
            return np.asarray(prints[n].resize(poster.SIZE, Image.Resampling.BILINEAR, box=box)).astype(int)

        # Frames seen alone: the first and a later one of the pull, the first after the dissolve and the last of the push.
        moments = [(0, 1, 0), (60, 1, 60), (165, 3, 15), (239, 3, 89)]
        frames = [f.astype(int) for f in seen(out, [k / 30 for k, _, _ in moments])]
        errors = [np.abs(f - expected(n, k)).mean() for f, (_, n, k) in zip(frames, moments)]
        self.assertLess(max(errors), 8, errors)
        # The frame each beat ends on is not the frame it starts on.
        self.assertGreater(min(np.abs(frames[0] - expected(1, 89)).mean(), np.abs(frames[3] - expected(3, 0)).mean()), 24)
        # Early in the dissolve the pull gives five sixths of what is seen, and halfway the pull and the movie
        # each give half.
        early, middle = seen(out, [77 / 30, 82 / 30])
        self.assertLess(np.abs(early.astype(int) - (5 * expected(1, 77) + np.array([200, 40, 200])) / 6).mean(), 8)
        self.assertLess(np.abs(middle.astype(int) - (expected(1, 82) + np.array([200, 40, 200])) / 2).mean(), 8)
        silent, rising, full, falling, after = loudness(out, [(.2, 2.4), (2.5, 2.75), (3.2, 4.8), (5.25, 5.5), (5.6, 7.8)])
        self.assertLess(max(silent, after), .01)
        self.assertGreater(full, .1)
        for edge in (rising, falling):
            self.assertTrue(.1 * full < edge < .75 * full, (edge, full))

    def test_a_photograph_on_its_paper_moves_inside_its_place_while_the_paper_stands_still(self):
        (self.prints / "picks").mkdir(parents=True)
        blocks = np.random.default_rng(4).integers(0, 2, (15, 20, 1)).repeat(20, 0).repeat(20, 1)
        printed = Image.fromarray((blocks * 110 + np.array((120, 30, 30))).astype(np.uint8))
        printed.save(self.prints / "picks" / "01.jpg", quality=95)
        self.still("IMG_1.JPG")
        rect, paper = [12, 40, 120, 90], (230, 220, 200)
        self.page("carousel/01.jpg", paper, (rect, (0, 0, 0)))
        day = dict(posters=[], picks=[dict(number=1, width=400, height=300, print="picks/01.jpg")],
                   carousel=[dict(number=1, file="carousel/01.jpg", mat=True, rect=rect)])
        made = video.film(day, self.prints, self.photos, {1: dict(number=1, name="phone/IMG_1.JPG")})
        motion = made["beats"][0]["motion"]
        self.assertEqual((motion["kind"], motion["last"]), ("pull", [0, 0, 1, 1]))
        left, top, width, height = rect
        for picture, k in zip(seen(self.prints / "video" / "day.mp4", [0, 89 / 30]), (0, 89)):
            x, y, w, h = video.framed(motion["first"], motion["last"], k / 89)
            want = printed.resize((width, height), Image.Resampling.BILINEAR, box=(x * 400, y * 300, (x + w) * 400, (y + h) * 300))
            self.assertLess(np.abs(picture[top:top + height, left:left + width].astype(int) - np.asarray(want)).mean(), 8, k)
            for point in ((left // 2, top // 2), (left + width // 2, (top + height + poster.SIZE[1]) // 2), (poster.SIZE[0] - 3, poster.SIZE[1] - 3)):
                self.assertTrue(near(picture, point, paper), (k, point))

    def test_the_sounds_of_two_movies_cross_at_an_even_power(self):
        # Two pitches stand for two sounds that have nothing to do with each other, whose powers add.
        for n, (tone, colour) in enumerate(((440, (200, 40, 40)), (620, (40, 40, 200))), 1):
            self.still(f"IMG_{n}.JPG")
            self.page(f"carousel/{n:02}.jpg", (0, 0, 0))
            movie(self.photos / "phone" / f"IMG_{n}.MOV", flat((160, 120), colour), 3, tone=tone)
        day = dict(posters=[], picks=[dict(number=n, width=400, height=300) for n in (1, 2)],
                   carousel=[dict(number=n, file=f"carousel/{n:02}.jpg", box=[.21875, 0, .5625, 1]) for n in (1, 2)])
        made = video.film(day, self.prints, self.photos, {n: dict(number=n, name=f"phone/IMG_{n}.JPG") for n in (1, 2)})
        self.assertEqual([b["start"] for b in made["beats"]], [0, 2.5])
        # Across the middle of the dissolve an even power keeps the loudness of each alone, where one sound written
        # over the other would leave .71 of it, straight ramps .75 and no ramps 1.41.
        first, crossing, second = loudness(self.prints / "video" / "day.mp4", [(.5, 2.3), (2.6, 2.9), (3.2, 5)])
        for alone in (first, second):
            self.assertTrue(.85 * alone < crossing < 1.15 * alone, (first, crossing, second))

    def test_each_photograph_of_the_carousel_is_a_live_photo_that_plays_as_its_beat_does(self):
        cut, size = [.21875, 0, .5625, 1], (400, 300)
        (self.prints / "picks").mkdir(parents=True)
        for n in (1, 2, 3, 4):
            self.still(f"IMG_{n}.JPG")
            blocks = np.random.default_rng(n).integers(0, 2, (size[1] // 20, size[0] // 20, 1)).repeat(20, 0).repeat(20, 1)
            printed = Image.fromarray((blocks * 110 + np.array((120, 30, 30))).astype(np.uint8))
            printed.save(self.prints / "picks" / f"{n:02}.jpg", quality=95)
            # The picture of the share shows its print cut by its box, as the key photo of its Live Photo.
            box = (cut[0] * size[0], 0, (cut[0] + cut[2]) * size[0], size[1])
            path = self.prints / "carousel" / f"{n:02}.jpg"
            path.parent.mkdir(exist_ok=True)
            printed.resize(poster.SIZE, Image.Resampling.BILINEAR, box=box).save(path, quality=95)
        # The middle, which the picture's box keeps, turns from red to green after a second.
        movie(self.photos / "phone" / "IMG_1.MOV", lambda t: flat((160, 120), (120, 60, 160), (230, 40, 40) if t < 1 else (40, 200, 40), (.2, 0, .8, 1)),
              2, tone=440)
        self.page("posters/magazine.jpg", (20, 20, 20))
        self.page("carousel/05.jpg", (200, 200, 40))
        travellers = {3: [.6, .3, .7, .45], 4: [.21875, 0, .78125, 1]}
        day = dict(posters=[dict(template="magazine", file="posters/magazine.jpg")],
                   picks=[dict(number=n, width=400, height=300, print=f"picks/{n:02}.jpg",
                               **(dict(faces=[travellers[n]], recurring=[0]) if n in travellers else {})) for n in (1, 2, 3, 4)],
                   carousel=[dict(number=n, file=f"carousel/{n:02}.jpg", box=cut, lost=.4375) for n in (1, 2, 3, 4)] + [dict(file="carousel/05.jpg")])
        rows = {n: dict(number=n, name=f"phone/IMG_{n}.JPG") for n in (1, 2, 3, 4)}
        made = video.lives(day, self.prints, self.photos, rows)
        # Each says what it plays, so that a look can draw its page as the picture moves.
        plays = {k: (v.pop("movie", None), v.pop("motion", None)) for k, v in made.items()}
        movie_of, _ = plays.pop("carousel/01.jpg")
        self.assertEqual(({k: v for k, v in movie_of.items() if k != "end"}, round(movie_of["end"])), (dict(kind="live", file="phone/IMG_1.MOV", start=0), 2))
        self.assertEqual(plays, {"carousel/02.jpg": (None, dict(kind="pull", **{k: video.motion(day["carousel"][1], day["picks"][1])[k] for k in ("first", "last")})),
                                 "carousel/03.jpg": (None, dict(kind="push", **{k: video.motion(day["carousel"][2], day["picks"][2])[k] for k in ("first", "last")})),
                                 "carousel/04.jpg": (None, None)})
        self.assertEqual(made, {"carousel/01.jpg": dict(file="live/01.mov", seconds=2, key=1, sound=True),
                                "carousel/02.jpg": dict(file="live/02.mov", seconds=3, key=round(89 / 30, 3), sound=False),
                                "carousel/03.jpg": dict(file="live/03.mov", seconds=3, key=0, sound=False),
                                "carousel/04.jpg": dict(skipped="its travellers fill the picture")})
        self.assertEqual(sorted(p.name for p in (self.prints / "live").iterdir()), ["01.mov", "02.mov", "03.mov"])
        with av.open(str(self.prints / "live" / "01.mov")) as box:
            pictures, sound = box.streams.video[0], box.streams.audio[0]
            self.assertEqual((pictures.codec_context.width, pictures.codec_context.height, pictures.frames, sound.codec_context.channels), (144, 192, 60, 1))
        for picture, colour in zip(seen(self.prints / "live" / "01.mov", [.5, 1.5]), [(230, 40, 40), (40, 200, 40)]):
            self.assertTrue(near(picture, (72, 96), colour), picture[96, 72])
        self.assertGreater(loudness(self.prints / "live" / "01.mov", [(.2, 1.8)])[0], .1)
        # A pull ends on the picture of the share and a push starts on it, so that its key photo is that picture,
        # and the far end of each move is not.
        for n, key, far in ((2, 89 / 30, 0), (3, 0, 89 / 30)):
            with av.open(str(self.prints / "live" / f"{n:02}.mov")) as box:
                self.assertEqual((box.streams.video[0].frames, len(box.streams.audio)), (90, 0))
            with Image.open(self.prints / "carousel" / f"{n:02}.jpg") as im:
                shown = np.asarray(im.convert("RGB")).astype(int)
            at, away = (f.astype(int) for f in seen(self.prints / "live" / f"{n:02}.mov", [key, far]))
            self.assertLess(np.abs(at - shown).mean(), 8, n)
            self.assertGreater(np.abs(away - shown).mean(), 24, n)
        # Without motion a still photograph stands still and makes no Live Photo, and a movie still makes one.
        still = video.lives(day, self.prints, self.photos, rows, moving=False)
        self.assertEqual({k: v.get("skipped", v.get("file")) for k, v in still.items()},
                         {"carousel/01.jpg": "live/01.mov", **{f"carousel/{n:02}.jpg": "its photograph stands still with motion off" for n in (2, 3, 4)}})

    def test_a_movie_that_cannot_be_read_or_gives_no_picture_leaves_its_beat_still_and_says_why(self):
        for n in (1, 2):
            self.still(f"IMG_{n}.JPG", (96, 64))
        (self.photos / "phone" / "IMG_1.MOV").write_bytes(b"not a movie")
        movie(self.photos / "phone" / "IMG_2.MOV", flat((96, 64), (230, 40, 40)), 1)
        clip(self.photos / "phone" / "walk.mp4", [(1.5, 1)])
        frames = self.photos / "frames"
        frames.mkdir()
        Image.new("RGB", (96, 64), (90, 90, 90)).save(frames / "phone-walk-00050.jpg")
        report = [dict(roll="phone", name="walk.mp4", frames=["phone-walk-00050.jpg"], views=[dict(start=4.5, end=5.5, chosen=5., kept=True)])]
        (frames / "frames.private.json").write_text(json.dumps(report), encoding="utf8")
        rect = [24, 48, 96, 64]
        for n in (1, 2, 3):
            self.page(f"carousel/{n:02}.jpg", (250, 240, 230), (rect, (90, 90, 90)))
        day = dict(posters=[], picks=[dict(number=n, width=96, height=64) for n in (1, 2, 3)],
                   carousel=[dict(number=n, file=f"carousel/{n:02}.jpg", mat=True, rect=rect) for n in (1, 2, 3)])
        rows = {1: dict(name="phone/IMG_1.JPG"), 2: dict(name="phone/IMG_2.JPG"), 3: dict(name="frames/phone-walk-00050.jpg")}
        calls, real = [], video.upright

        def failing(*args):
            calls.append(args)
            if len(calls) == 2:
                raise ValueError("a broken frame")
            return real(*args)

        with mock.patch.object(video, "upright", failing):
            made = video.film(day, self.prints, self.photos, rows, moving=False)
        one, two, three = made["beats"]
        self.assertTrue(one["still"].startswith("its movie cannot be read: "), one)
        self.assertNotIn(str(self.photos), one["still"])
        self.assertEqual((two["broken"], two["seconds"]), ("its movie stopped after 1 of 30 frames: a broken frame", 1))
        self.assertEqual((three["broken"], three["seconds"]), ("its movie gave 0 of 30 frames", 1))
        first, later, none = seen(self.prints / "video" / "day.mp4", [3, 3.5, 4.5])
        self.assertTrue(near(first, (72, 80), (230, 40, 40)), first[80, 72])
        for picture in (later, none):
            self.assertTrue(near(picture, (72, 80), (90, 90, 90)), picture[80, 72])


@unittest.skipUnless(av, "needs PyAV (extra: video)")
class ExampleDayVideo(unittest.TestCase):
    def test_the_example_day_plays_the_movies_beside_its_photographs_developed_as_they_were(self):
        with tempfile.TemporaryDirectory() as tmp:
            photos = Path(tmp) / "photos"
            shutil.copytree(EXAMPLE / "photos", photos)
            for roll in ROLLS:
                for path in sorted(p for p in (photos / roll).iterdir() if p.suffix.lower() in FORMATS):
                    with Image.open(path) as im:
                        width, height = ImageOps.exif_transpose(im).size
                    movie(path.with_suffix(".MOV"), flat((192, round(192 * height / width / 2) * 2), (255, 0, 255)), 1, tone=440)
            root = Path(tmp) / "project"
            args = ["--photos", str(photos), "--story", str(EXAMPLE / "story.json"), "--zone", "Europe/Lisbon", "--lite",
                    "--title", "海边", "--city", "Coast", "--project", str(root), "--prepare"]
            for roll in ROLLS:
                args += ["--roll", roll]
            with contextlib.redirect_stdout(io.StringIO()):
                book(args)
                # Two frames a second keep the pictures of the posters' size few enough for a test.
                with mock.patch.object(video, "RATE", 2):
                    command(["day", str(root), "2025-12-03", "--disable", "looks"])
            out = root / "days" / "2025-12-03"
            day = json.loads((out / "day.private.json").read_text(encoding="utf8"))
            names = {r["number"]: r["name"] for r in json.loads((root / "work" / "stills" / "photos.private.json").read_text(encoding="utf8"))}
            made, cover = day["video"], next(p["file"] for p in day["posters"] if "file" in p)
            self.assertEqual([b["picture"] for b in made["beats"]], [cover] + [c["file"] for c in day["carousel"]])
            self.assertEqual((made["file"], made["rate"], made["sound"]), ("video/day.mp4", 2, True))
            for beat in made["beats"][1:]:
                if "number" in beat:
                    self.assertEqual((beat["movie"], beat["seconds"]), (dict(kind="live", file=str(Path(names[beat["number"]]).with_suffix(".MOV")),
                                                                              start=0, end=1, sound=True), 1))
                else:
                    self.assertFalse({"movie", "still"} & set(beat))
            self.assertEqual((made["seconds"], made["dissolve"]), (round(made["beats"][-1]["start"] + made["beats"][-1]["seconds"], 3), .5))
            for one, two in zip(made["beats"], made["beats"][1:]):
                self.assertTrue(0 <= one["start"] + one["seconds"] - two["start"] <= min(.5, one["seconds"] / 3, two["seconds"] / 3) + 1e-6, (one, two))
            with av.open(str(out / made["file"])) as box:
                stream = box.streams.video[0]
                self.assertEqual((stream.codec_context.width, stream.codec_context.height, stream.frames), (*poster.SIZE, round(made["seconds"] * 2)))
            shown = {c["file"]: c for c in day["carousel"]}
            beats = [b for b in made["beats"] if "movie" in b]
            self.assertTrue(beats)
            for beat, picture in zip(beats, seen(out / made["file"], [b["start"] + .5 for b in beats])):
                entry = shown[beat["picture"]]
                left, top, width, height = entry["rect"] if entry.get("mat") else (0, 0, *poster.SIZE)
                red, green, blue = picture[top + height // 2, left + width // 2].astype(int)
                self.assertTrue(red > 150 and blue > 150 and green < 110, (beat, red, green, blue))
                if entry.get("mat"):
                    self.assertTrue(0 <= left and 0 <= top and left + width <= poster.SIZE[0] and top + height <= poster.SIZE[1])
                    with Image.open(out / beat["picture"]) as im:
                        page = np.asarray(im.convert("RGB"))
                    self.assertTrue(near(picture, (left // 2, top // 2), page[top // 2, left // 2]), beat)
            # Each photograph of the carousel is a Live Photo of the share, which plays its movie with its sound.
            for entry in day["carousel"]:
                if "number" not in entry:
                    self.assertNotIn("live", entry)
                    continue
                live = entry["live"]
                self.assertEqual((live["file"], live["seconds"], live["key"], live["sound"]), (f"live/{Path(entry['file']).stem}.mov", 1, .5, True))
                with av.open(str(out / live["file"])) as box:
                    stream = box.streams.video[0]
                    self.assertEqual((stream.codec_context.width, stream.codec_context.height, stream.frames, len(box.streams.audio)), (*poster.SIZE, 2, 1))
            # The switches reach the video and the Live Photos: a day made with --disable motion asks for both without
            # motion, and one made with --disable live makes none.
            with mock.patch.object(video, "film", return_value=dict(skipped="not made in this test")) as made, \
                    mock.patch.object(video, "lives", return_value={}) as lived, contextlib.redirect_stdout(io.StringIO()):
                command(["day", str(root), "2025-12-03", "--disable", "motion", "--disable", "looks"])
                self.assertFalse(made.call_args.kwargs["moving"] or lived.call_args.kwargs["moving"])
                command(["day", str(root), "2025-12-03", "--disable", "live", "--disable", "looks"])
            self.assertEqual(lived.call_count, 1)
            day = json.loads((out / "day.private.json").read_text(encoding="utf8"))
            self.assertFalse([e for e in day["carousel"] if "live" in e])
            self.assertFalse((out / "live").exists())
