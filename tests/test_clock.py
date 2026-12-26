import contextlib
from datetime import datetime, timedelta
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
from sycamo.clock import PLACED, Recovery, limits, recover, seconds
from sycamo.rolls import inventory
from sycamo.store import Store
from sycamo.voice import digest

START = datetime(2026, 6, 3, 9)


def scene(k):
    v = np.zeros(16)
    v[k % 16], v[(k + 1) % 16] = 1, .3
    return v / np.linalg.norm(v)


def trip(camera_stamp=None):
    """A phone every 30 minutes and a camera every 15 minutes that sees the same twelve scenes."""
    rows, vectors, truth = [], {}, {}
    for k in range(12):
        t = (START + timedelta(minutes=30 * k)).isoformat()
        rows.append(dict(roll="phone", name=f"phone/IMG_{k}.HEIC", sha256=f"p{k}", device="iPhone",
                         time=t, local_time=t, clock="original"))
        vectors[f"p{k}"] = scene(k)
    for k in range(24):
        t = START + timedelta(minutes=15 * k + 1)
        local = camera_stamp(t) if camera_stamp else None
        rows.append(dict(roll="cam", name=f"cam/P{k:04}.JPG", sha256=f"c{k}", device="Camera",
                         time=local, local_time=local, clock="original"))
        vectors[f"c{k}"] = scene(k // 2)
        truth[f"cam/P{k:04}.JPG"] = t
    return rows, vectors, truth


class ClockTest(unittest.TestCase):
    def errors(self, rows, truth):
        cam = [r for r in rows if r["roll"] == "cam"]
        self.assertTrue(all(r["time"] and r["clock"] in PLACED for r in cam))
        times = [r["time"] for r in cam]
        self.assertEqual(times, sorted(times))
        return [abs(seconds(r["time"]) - seconds(truth[r["name"]].isoformat())) / 60 for r in cam]

    def test_camera_without_clock_follows_the_phone(self):
        rows, vectors, truth = trip()
        report = recover(rows, lambda rs: vectors)
        self.assertLessEqual(max(self.errors(rows, truth)), 16)
        self.assertEqual(report["groups"][0]["still_untimed"], 0)
        # No frame of the camera has a time of its own, so each one is only held by the limits of the trip.
        self.assertEqual({tuple(r["span"]) for r in rows if r["roll"] == "cam"}, {(None, None)})
        self.assertEqual(report["frames"]["cam/P0003.JPG"]["span"], [None, None])

    def test_a_placed_frame_keeps_the_span_between_its_timed_neighbours(self):
        rows, vectors, truth = trip(lambda t: t.isoformat())
        gap = [r for r in rows if r["name"] in {f"cam/P{k:04}.JPG" for k in range(8, 12)}]
        for r in gap:
            r.update(time=None, local_time=None)
        report = recover(rows, lambda rs: vectors)
        self.assertEqual({tuple(r["span"]) for r in gap}, {("2026-06-03T10:46:00", "2026-06-03T12:01:00")})
        self.assertTrue(all(r["span"][0] <= r["time"] <= r["span"][1] for r in gap))
        self.assertEqual(report["frames"]["cam/P0009.JPG"]["span"], ["2026-06-03T10:46:00", "2026-06-03T12:01:00"])
        self.assertNotIn("span", rows[0])

    def test_camera_set_to_another_year_gets_one_offset(self):
        rows, vectors, truth = trip(lambda t: (t - timedelta(days=9650)).isoformat())
        report = recover(rows, lambda rs: vectors)
        self.assertLessEqual(max(self.errors(rows, truth)), 16)
        self.assertEqual({r["clock"] for r in rows if r["roll"] == "cam"}, {"offset"})
        self.assertEqual(report["groups"][0]["offsets"][0]["matches"], 24)

    def test_copy_in_another_folder_takes_its_twin_time(self):
        rows, vectors, truth = trip()
        rows.append(dict(roll="phone", name="phone/IMG_99.JPG", sha256="copy", device="Camera",
                         time=None, local_time=None, clock="original"))
        vectors["copy"] = vectors["c7"]
        recover(rows, lambda rs: vectors)
        twin = next(r for r in rows if r["name"] == "cam/P0007.JPG")
        copy = rows[-1]
        self.assertEqual((copy["time"], copy["clock"], copy["span"]), (twin["time"], "copy", twin["span"]))

    def test_a_time_a_person_gives_holds_the_frames_around_it(self):
        # The camera ends the first day on the terrace, which looks as it does the next morning.
        day = [("p0", 0, "09:00"), ("p1", 2, "12:00"), ("p2", 4, "18:00")]
        rows, vectors = [], {}
        for sha, k, t in day + [("p3", 0, "09:00"), ("p4", 6, "12:00")]:
            rows.append(dict(roll="phone", name=f"phone/{sha}.HEIC", sha256=sha, device="iPhone", clock="original",
                             time=("2026-06-03T" if (sha, k, t) in day else "2026-06-04T") + t + ":00"))
            vectors[sha] = scene(k)
        for j, k in enumerate((2, 4, 0, 0, 6)):
            rows.append(dict(roll="cam", name=f"cam/P{j}.JPG", sha256=f"c{j}", device="Camera", time=None, local_time=None, clock="original"))
            vectors[f"c{j}"] = scene(k)

        def days(said):
            found = [dict(r) for r in rows]
            for r in found:
                if r["sha256"] in said:
                    r.update(time=said[r["sha256"]], clock="said")
            recover(found, lambda rs: vectors)
            return [(r["time"][:10], r["clock"]) for r in found if r["roll"] == "cam"]
        self.assertEqual(days({}), [("2026-06-03", "matched")] * 2 + [("2026-06-04", "matched")] * 3)
        self.assertEqual(days({"c3": "2026-06-03T21:30:00"}), [("2026-06-03", "matched")] * 2 + [("2026-06-03", "spread"), ("2026-06-03", "said"),
                                                                                          ("2026-06-04", "matched")])

    def test_a_time_a_person_gives_is_never_an_outlier(self):
        rows, vectors, truth = trip(lambda t: (t - timedelta(days=9650)).isoformat())
        said = next(r for r in rows if r["name"] == "cam/P0005.JPG")
        said.update(time="2026-06-03T10:20:00", clock="said")
        recover(rows, lambda rs: vectors)
        self.assertEqual((said["time"], said["clock"]), ("2026-06-03T10:20:00", "said"))
        self.assertEqual({r["clock"] for r in rows if r["roll"] == "cam" and r is not said}, {"offset"})

    def test_nothing_to_place_loads_no_model(self):
        rows, vectors, truth = trip(lambda t: t.isoformat())

        def refuse(rs):
            raise AssertionError("no vectors needed")
        self.assertIsNone(recover(rows, refuse))

    def test_a_stretch_too_short_for_an_offset_compares_nothing(self):
        def camera(frames):
            rows, vectors, truth = trip(lambda t: (t - timedelta(days=9650)).isoformat())
            return [r for r in rows if r["roll"] == "phone" or int(r["name"][5:9]) < frames], vectors

        def refuse(rs):
            raise AssertionError("no vectors needed")
        rows, vectors = camera(7)
        report = recover(rows, refuse)
        self.assertEqual((report["groups"][0]["offsets"], report["compared"], report["references"]),
                         ([dict(frames=7, matches=None, seconds=None, iqr=None)], 0, 12))
        self.assertEqual({(r["time"], r["clock"]) for r in rows if r["roll"] == "cam"}, {(None, "outlier")})
        rows, vectors = camera(8)
        asked = []
        report = recover(rows, lambda rs: asked.extend(r["sha256"] for r in rs) or {r["sha256"]: vectors[r["sha256"]] for r in rs})
        self.assertEqual((report["groups"][0]["offsets"][0]["matches"], sorted(asked), report["compared"]),
                         (8, sorted([f"c{k}" for k in range(8)] + [f"p{k}" for k in range(12)]), 20))
        rows, vectors = camera(8)
        self.assertEqual(recover(rows, lambda rs: vectors)["compared"], 20)
        self.assertEqual({r["clock"] for r in rows if r["roll"] == "cam"}, {"offset"})

    def test_a_project_store_keeps_the_likeness_vectors_for_the_next_make(self):
        made = []

        def embed(rows, root, net):
            made.extend(r["sha256"] for r in rows)
            return {r["sha256"]: vectors[r["sha256"]] for r in rows}
        with tempfile.TemporaryDirectory() as tmp, patch("sycamo.clock.embed", embed), \
                patch("sycamo.vision.weights", lambda *a: "scene.onnx"), patch("sycamo.vision.session", lambda path: object()), \
                contextlib.redirect_stdout(io.StringIO()):
            base, builds = Path(tmp), []
            for k in range(2):
                rows, vectors, truth = trip(lambda t: (t - timedelta(days=9650)).isoformat())
                store = Store(base / "store")
                recovery = Recovery(base, base / "models", store=store)
                recovery(rows)
                (base / str(k)).mkdir()
                recovery.save(base / str(k))
                builds.append(([(r["name"], r["time"], r["clock"]) for r in rows], store.counts(), len(made)))
                with np.load(base / str(k) / "clock.private.npz") as kept:
                    self.assertEqual(sorted(kept), sorted(vectors))
        (first, counts, computed), (again, later, recomputed) = builds
        self.assertEqual((first, counts, computed, later, recomputed),
                         (again, dict(clock=dict(found=0, kept=36)), 36, dict(clock=dict(found=36, kept=0)), 36))
        self.assertEqual({clock for name, _, clock in first if name.startswith("cam")}, {"offset"})

    def test_folder_dates_bound_the_frames(self):
        lo, hi = limits("100MEDIA_20250602_20250604")
        self.assertEqual((lo, hi), (seconds("2025-06-02T00:00:00"), seconds("2025-06-05T03:00:00")))
        self.assertEqual(limits("DCIM"), (-np.inf, np.inf))
        self.assertEqual(limits("100MEDIA_20250602_20250604", ("2025-06-03", "2025-06-03")),
                         (seconds("2025-06-03T00:00:00"), seconds("2025-06-04T03:00:00")))

    def test_inventory_orders_by_recovered_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for roll, stamps in (("phone", ["10:00", "12:00"]), ("cam", [None, None])):
                (base / roll).mkdir()
                for j, s in enumerate(stamps):
                    tags = Image.Exif()
                    tags[272] = "Cam" if roll == "cam" else "Phone"
                    if s:
                        tags[36867] = "2026:06:03 " + s + ":00"
                    Image.new("RGB", (32, 24), (j * 90, 40, 80)).save(base / roll / f"{j}.jpg", exif=tags)

            def clock(rows):
                cam = [r for r in rows if r["roll"] == "cam"]
                for r, t in zip(cam, ["2026-06-03T13:00:00", "2026-06-03T11:00:00"]):
                    r.update(time=t, clock="matched")
            rows = inventory(base, ["phone", "cam"], recovery=clock)
            # A time a person gives is in before the clock step, which leaves it be.
            said = inventory(base, ["phone", "cam"], said={digest(base / "cam" / "0.jpg"): "2026-06-03T09:00:00"},
                             recovery=lambda rows: [r.update(time="2026-06-03T11:00:00", clock="matched") for r in rows if not r["time"]])
        self.assertEqual([r["name"] for r in rows], ["phone/0.jpg", "cam/1.jpg", "phone/1.jpg", "cam/0.jpg"])
        self.assertEqual([r["number"] for r in rows], [1, 2, 3, 4])
        self.assertEqual([(r["name"], r["clock"]) for r in said],
                         [("cam/0.jpg", "said"), ("phone/0.jpg", "original"), ("cam/1.jpg", "matched"), ("phone/1.jpg", "original")])

    def test_without_the_trips_dates_a_frame_a_month_from_its_main_stretch_is_an_outlier(self):
        def clocks(rolls, window=None, said=None):
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                for roll, frames in rolls.items():
                    (base / roll).mkdir()
                    for j, (stamp, offset) in enumerate(frames):
                        tags = Image.Exif()
                        tags[36867] = stamp
                        if offset:
                            tags[36881] = offset
                        Image.new("RGB", (32, 24), (j * 40, len(roll) * 30, 80)).save(base / roll / f"{j}.jpg", exif=tags)
                given = {digest(base / name): t for name, t in (said or {}).items()}
                return {r["name"]: r["clock"] for r in inventory(base, list(rolls), "Europe/London", window, said=given)}

        def outliers(found):
            return sorted(name for name, clock in found.items() if clock == "outlier")
        reset, trip = ("2000:01:01 00:05:50", None), [("2026:06:03 10:00:00", None), ("2026:06:04 11:00:00", None)]
        # A phone sets its clock from the network and records its zone, so each stretch that holds one of its
        # photographs is of the trip, even one alone a year before with a frame of the camera beside it.
        phone = [("2025:06:01 12:00:00", "+01:00"), ("2026:06:03 09:00:00", "+01:00"), ("2026:06:04 18:00:00", "+01:00")]
        self.assertEqual(outliers(clocks(dict(cam=[reset, ("2025:06:02 12:00:00", None), *trip], phone=phone))), ["cam/0.jpg"])
        # Without a phone, the trip is the stretch with the most photographs, and a run of frames after a reset lies outside it.
        run = [reset, ("2000:01:01 00:20:00", None), *trip, ("2026:06:05 08:00:00", None)]
        self.assertEqual(outliers(clocks(dict(cam=run))), ["cam/0.jpg", "cam/1.jpg"])
        # The trip's dates, when the story gives them, say alone what lies outside the trip.
        self.assertEqual(outliers(clocks(dict(cam=run), window=["1999-12-31", "2026-06-05"])), [])
        said = clocks(dict(cam=run), said={"cam/0.jpg": "2026-01-01T12:00:00"})
        self.assertEqual((said["cam/0.jpg"], outliers(said)), ("said", ["cam/1.jpg"]))


if __name__ == "__main__":
    unittest.main()
