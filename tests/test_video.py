from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from tripnotes import video
from tripnotes.cli import COMMANDS
from tripnotes.stills import photograph_time, position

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
                self.assertEqual((tags[271], tags[272], tags[305], tags[270]), ("Maker", "Phone 9 video", "Tripnotes", "clip.mov at 1.2 s"))

    def test_the_command_is_listed(self):
        self.assertEqual(COMMANDS["frames"][0], "video")


def clip(path, parts, size=(96, 64), rate=20, stamp="2031-05-06T07:08:09.000000Z"):
    """Write a clip of still pictures: each part is (seconds, picture seed)."""
    with av.open(str(path), "w") as box:
        box.metadata["creation_time"] = stamp
        stream = box.add_stream("mpeg4", rate=rate)
        stream.width, stream.height, stream.pix_fmt = size[0], size[1], "yuv420p"
        stream.bit_rate = 2_000_000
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

    def test_the_command_writes_beside_the_rolls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "phone").mkdir()
            clip(root / "phone" / "walk.mp4", [(1.5, 1)])
            video.main([str(root), "--roll", "phone", "--lite"])
            self.assertEqual(len(list((root / "frames").glob("phone-walk-*.jpg"))), 1)
            with self.assertRaisesRegex(FileNotFoundError, "tripnotes models"):
                video.main([str(root), "--roll", "phone", "--models", str(root / "none")])


if __name__ == "__main__":
    unittest.main()
