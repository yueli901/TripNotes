import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from tripnotes import pdfio
from tripnotes.book import main
from tripnotes.itinerary import areas, drawable, insert, plan, runs
from tripnotes.places import load, name, propose
from tripnotes.stops import attach, find, merge, regions, visited

QUAY, CAPE, TOWN, HALT, AWAY = [38.7, -9.15], [38.78, -9.5], [41.14, -8.61], [39.6, -9.0], [47.0, 2.0]
PIER = [38.704, -9.146]


def photo(number, time, gps=None, clock="original"):
    return dict(number=number, time="2026-06-03T" + time if time and len(time) == 8 else time, gps=gps, clock=clock)


class Stops(unittest.TestCase):
    def roll(self):
        return [photo(1, "10:00:00", QUAY), photo(2, "10:04:00", [38.7002, -9.1502]), photo(3, "10:30:00", QUAY),
                photo(4, "10:10:00"), photo(5, "10:45:00"), photo(6, "11:20:00"),
                photo(7, "12:00:00", CAPE), photo(8, "12:06:00", CAPE), photo(9, "11:50:00"),
                photo(10, "12:03:00", clock="matched"), photo(11, None)]

    def test_located_frames_close_together_make_one_stop(self):
        stops = find(self.roll())
        self.assertEqual([(s["start"][11:16], s["end"][11:16], s["located"]) for s in stops],
                         [("10:00", "10:30", [1, 2, 3]), ("12:00", "12:06", [7, 8])])
        self.assertEqual(stops[0]["centre"], QUAY)
        self.assertLess(stops[0]["reach"], 40)

    def test_a_frame_without_a_position_joins_a_stop_by_measured_time_only(self):
        photos = self.roll()
        stops = attach(photos, find(photos))
        self.assertEqual({r["number"]: r.get("stop") for r in photos},
                         {1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: None, 7: 1, 8: 1, 9: 1, 10: None, 11: None})
        self.assertEqual([s["timed"] for s in stops], [[4, 5], [9]])

    def test_a_stop_ends_with_its_day_and_a_far_move_starts_a_region(self):
        photos = [photo(1, "2026-06-03T23:30:00", QUAY), photo(2, "2026-06-04T02:10:00", QUAY),
                  photo(3, "2026-06-04T09:00:00", QUAY), photo(4, "2026-06-04T16:00:00", TOWN),
                  photo(5, "2026-06-04T16:20:00", [41.1392, -8.6092])]
        stops = find(photos)
        self.assertEqual([(s["day"], s["located"]) for s in stops],
                         [("2026-06-03", [1, 2]), ("2026-06-04", [3]), ("2026-06-04", [4, 5])])
        self.assertEqual([[s["located"] for s in g] for g in regions(stops[1:])], [[[3]], [[4, 5]]])

    def test_one_frame_alone_is_no_stop_and_neighbours_with_one_name_are_one_stop(self):
        photos = [photo(1, "10:00:00", QUAY), photo(2, "10:05:00", QUAY), photo(3, "11:00:00", CAPE),
                  photo(4, "12:00:00", [38.7031, -9.15]), photo(5, "12:10:00", [38.7031, -9.15])]
        stops = visited(photos, attach(photos, find(photos)))
        self.assertEqual([s["located"] for s in stops], [[1, 2], [4, 5]])
        self.assertIsNone(photos[2].get("stop"))
        for s in stops:
            s["name"] = "老码头"
        merged = merge(photos, stops)
        self.assertEqual([(s["located"], s["start"][11:16], s["end"][11:16]) for s in merged],
                         [([1, 2, 4, 5], "10:00", "12:10")])
        self.assertEqual([r.get("stop") for r in photos], [0, 0, None, 0, 0])


def entry(label, lat, lon, kind, code):
    return "\t".join(["1", label, label, "", str(lat), str(lon), kind, code, "XX"] + [""] * 10)


class Places(unittest.TestCase):
    def gazetteer(self, base):
        (base / "XX.txt").write_text("\n".join([
            entry("Mercado Azul", 38.7003, -9.1502, "S", "MKT"), entry("Hotel Sol", 38.7, -9.15, "S", "HTL"),
            entry("Freguesia Velha", 38.7, -9.15, "A", "ADM3"), entry("Vila Nova", 38.704, -9.154, "P", "PPL"),
            entry("Praia Clara", 38.7015, -9.1512, "T", "BCH"), entry("Longe", 39.9, -8.0, "P", "PPL")]), encoding="utf8")
        return load(base, [QUAY, CAPE])

    def test_a_landmark_at_the_spot_comes_first_then_the_settlement(self):
        with tempfile.TemporaryDirectory() as tmp:
            entries = self.gazetteer(Path(tmp))
            self.assertEqual(sorted(e[0] for e in entries), ["Mercado Azul", "Praia Clara", "Vila Nova"])
            self.assertEqual([n["name"] for n in propose(QUAY, entries)], ["Mercado Azul", "Vila Nova", "Praia Clara"])
            self.assertEqual([n["name"] for n in propose([38.7032, -9.1532], entries)][0], "Vila Nova")
            self.assertEqual([(n["name"], n["close"]) for n in propose(QUAY, entries)],
                             [("Mercado Azul", True), ("Vila Nova", True), ("Praia Clara", False)])
            self.assertEqual([(n["name"], n["close"]) for n in propose([38.7095, -9.159], entries)],
                             [("Vila Nova", False), ("Praia Clara", False), ("Mercado Azul", False)])
            self.assertEqual(propose(CAPE, entries), [])
            self.assertEqual(load(Path(tmp) / "absent", [QUAY]), [])

    def test_a_person_names_a_place_once_and_a_proposal_stands_in_elsewhere(self):
        with tempfile.TemporaryDirectory() as tmp:
            entries = self.gazetteer(Path(tmp))
            stops = [dict(centre=QUAY), dict(centre=[38.7032, -9.1532]), dict(centre=CAPE), dict(centre=[38.7095, -9.159])]
            counts = name(stops, [["老码头", 38.7001, -9.1501]], entries)
            self.assertEqual([(s["name"], s["named"]) for s in stops],
                             [("老码头", "person"), ("Vila Nova", "proposed"), ("", "unnamed"), ("", "unnamed")])
            self.assertEqual(counts, dict(person=1, proposed=1, unnamed=2))


class Opening(unittest.TestCase):
    def test_stops_too_close_to_tell_apart_share_one_mark(self):
        stops = [dict(centre=QUAY, order=1), dict(centre=[38.7, -9.141], order=2), dict(centre=CAPE, order=3)]
        marks, scale = plan(stops)
        self.assertEqual([[s["order"] for s in m["stops"]] for m in marks], [[1, 2], [3]])
        self.assertGreater(marks[0]["x"], marks[1]["x"])
        self.assertLess(scale, .1)

    def test_a_day_with_two_places_opens_with_a_day_page_and_a_route(self):
        photos = [photo(1, "10:00:00", QUAY), photo(2, "10:20:00"), photo(3, "12:00:00", CAPE), photo(4, "15:00:00")]
        stops = attach(photos, find(photos))
        name(stops, [["老码头", *QUAY], ["Cabo Claro", *CAPE]])
        def page(rows, opener):
            return dict(kind="photos", chapter=1, day="2026-06-03", opener=opener, title="海边", latin="Costa",
                        theme=None, city=None, photos=rows, quotes=[])
        pages = [dict(kind="cover", photos=[], quotes=[]), page(photos[:2], True), page(photos[2:], False),
                 dict(kind="back", photos=[], quotes=[])]
        out, opened = insert(pages, stops, dict(days={"2026-06-03": dict(events=["看海"])}))
        self.assertEqual([p["kind"] for p in out], ["cover", "day", "route", "photos", "photos", "back"])
        self.assertEqual(opened, {"2026-06-03": 2})
        self.assertEqual([(p.get("opener"), p.get("place")) for p in out[1:5]],
                         [(True, None), (False, None), (False, "老码头"), (False, "Cabo Claro")])
        self.assertEqual((out[1]["events"], [s["order"] for s in out[1]["stops"]]), (["看海"], [1, 2]))
        self.assertEqual(drawable(stops[:1]), [])
        alone = [dict(kind="cover", photos=[], quotes=[]), page(photos[:2], True)]
        self.assertEqual([p["kind"] for p in insert(alone, stops[:1], {})[0]], ["cover", "photos"])

    def test_a_trip_of_two_days_opens_with_its_days_and_a_diagram_of_the_whole(self):
        photos = [photo(1, "10:00:00", QUAY), photo(2, "10:20:00"), photo(3, "12:00:00", CAPE), photo(4, "12:05:00"),
                  photo(5, "2026-06-04T09:00:00", QUAY), photo(6, "2026-06-04T09:10:00"),
                  photo(7, "2026-06-04T16:00:00", TOWN), photo(8, "2026-06-04T16:10:00"),
                  photo(9, "06:00:00", HALT), photo(10, "06:02:00", HALT)]
        photos += [photo(11 + k, f"2026-06-04T22:0{k}:00", AWAY) for k in range(5)]
        stops = attach(photos, find(photos))
        name(stops, [["老码头", *QUAY], ["Cabo Claro", *CAPE], ["Vila Alta", *TOWN]])
        def page(rows, chapter, title):
            return dict(kind="photos", chapter=chapter, day=rows[0]["time"][:10], opener=True, title=title, latin="",
                        theme=None, city=None, photos=rows, quotes=[])
        def book(*body):
            return [dict(kind="cover", photos=[], quotes=[]), *body, dict(kind="back", photos=[], quotes=[])]
        pages = book(page(photos[:4], 1, "海边"), page(photos[4:], 2, ""))
        out, opened = insert(pages, stops, dict(days={"2026-06-04": dict(events=["赶路"], city="Norte")}))
        self.assertEqual([p["kind"] for p in out],
                         ["cover", "itinerary", "overview", "day", "route", "photos", "photos", "back"])
        self.assertEqual([s["city"] for s in out[2]["stops"]], ["", "", "Norte", "Norte"])
        self.assertIn("Norte", out[0]["glyphs"])
        self.assertEqual(opened, {"2026-06-03": 3})
        self.assertEqual([(r["chapter"], r["day"], r["title"], r["names"], r["events"]) for r in out[1]["rows"]],
                         [(1, "2026-06-03", "海边", ["老码头", "Cabo Claro"], []),
                          (2, "2026-06-04", "", ["老码头", "Vila Alta"], ["赶路"])])
        self.assertEqual(([(s["chapter"], s["name"]) for s in out[2]["stops"]], out[2]["elsewhere"]),
                         ([(1, "老码头"), (1, "Cabo Claro"), (2, "老码头"), (2, "Vila Alta")], 2))
        self.assertEqual([[s["chapter"] for s in m["stops"]] for m in plan(out[2]["stops"])[0]], [[1, 2], [1], [2]])
        self.assertEqual((runs([1, 2, 3, 5]), runs([2])), ("1–3 · 5", "2"))
        day = [photo(1, "10:00:00", QUAY), photo(2, "10:20:00"), photo(3, "12:00:00", CAPE), photo(4, "12:05:00")]
        alone = attach(day, find(day))
        name(alone)
        self.assertEqual([p["kind"] for p in insert(book(page(day, 1, "海边")), alone, {})[0]],
                         ["cover", "day", "route", "photos", "back"])

    def test_a_city_names_the_one_mark_where_most_of_its_days_stopped(self):
        def mark(*stops):
            return dict(stops=[dict(name=label, day=day, city=city, located=[0] * frames, timed=[])
                               for label, day, city, frames in stops])
        town = mark(("老码头", 1, "南岸", 2), ("Mercado Novo", 2, "南岸", 5), ("老码头", 3, "北城", 2))
        coast = mark(("Cabo Claro", 2, "南岸", 9), ("Farol Velho", 2, "南岸", 2))
        north = mark(("Vila Alta", 3, "北城", 4), ("Ponte Alta", 4, "北城", 2))
        self.assertEqual(areas([town, coast, north]), ["南岸", "Cabo Claro", "北城"])
        self.assertEqual(areas([coast, town]), ["Cabo Claro", "南岸"])
        self.assertEqual(areas([mark(("老码头", 1, "南岸", 2), ("老码头", 2, "南岸", 5))]), ["老码头"])
        self.assertEqual(areas([mark(("老码头", 1, "南岸", 2), ("Cabo Claro", 2, "北城", 5))]), ["Cabo Claro"])
        self.assertEqual(areas([mark(("老码头", 1, "", 2), ("Cabo Claro", 2, None, 5))]), ["Cabo Claro"])
        self.assertEqual(areas([mark(("", 1, "南岸", 2), ("Cabo Claro", 2, "南岸", 5)), mark(("", 1, "", 2))]),
                         ["Cabo Claro", ""])

    def test_a_build_prints_the_day_page_the_route_and_the_stop_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            roll = base / "photos"
            roll.mkdir()
            shots = [(9, 10, QUAY)] * 6 + [(9, 13, CAPE)] * 6 + [(10, 9, QUAY)] * 3 + [(10, 11, PIER)] * 3
            shots += [(10, 16, TOWN)] * 3
            for n, (date, hour, (lat, lon)) in enumerate(shots):
                tags = Image.Exif()
                tags[36867] = f"2025:02:{date:02d} {hour:02d}:{n % 6 * 4:02d}:00"
                if n % 3 == 0:
                    tags[34853] = {1: "N", 2: (int(lat), (lat % 1) * 60, 0.0), 3: "W", 4: (int(-lon), (-lon % 1) * 60, 0.0)}
                Image.new("RGB", (640, 480), (n * 13, 22 + n * 9, 85)).save(roll / f"photo{n:02d}.jpg", exif=tags)
            story = dict(days={"2025-02-09": dict(title="海边", latin="Costa", city="南岸", events=["看海", "吃鱼"]),
                               "2025-02-10": dict(city="南岸")},
                         places=[["老码头", *QUAY], ["Cabo Claro", *CAPE], ["Mercado Novo", *PIER]])
            (base / "story.json").write_text(json.dumps(story), encoding="utf8")
            args = ["book.py", "--lite", "--photos", str(roll), "--story", str(base / "story.json"),
                    "--out", str(base / "out"), "--title", "海边", "--city", "Costa"]
            with patch.dict(os.environ, {"TRIPNOTES_MODELS": str(base / "models")}), patch.object(sys, "argv", args), \
                    contextlib.redirect_stdout(io.StringIO()):
                main()
                report = json.loads((base / "out" / "review.private.json").read_text())
                self.assertEqual(report["errors"], [])
                self.assertEqual(report["stops"], dict(stops=5, days_opened=2, trip_opened=True,
                                                       names=dict(person=4, proposed=0, unnamed=1),
                                                       photos_by_position=7, photos_by_time=14))
                self.assertEqual(report["doubts"], dict(found=1, asked=1, kinds=dict(unnamed=1)))
                doubts = json.loads((base / "out" / "record" / "doubts.private.json").read_text(encoding="utf8"))
                self.assertEqual([(d["kind"], d["day"], d["order"], d["asked"]) for d in doubts],
                                 [("unnamed", "2025-02-10", 3, True)])
                self.assertIn("书里这一站只印了时间", (base / "out" / "review.html").read_text(encoding="utf8"))
                pdf = pdfio.open_pdf(base / "out" / "album.pdf")
                try:
                    printed = ["".join(pdfio.text(pdf[i]).split()) for i in range(len(pdf))]
                finally:
                    pdf.close()
                for phrase in ("行程", "I09.02", "海边Costa", "老码头·CaboClaro", "II10.02"):
                    self.assertIn(phrase, printed[1])
                for phrase in ("全程", "I–II南岸", "ICaboClaro", "km"):
                    self.assertIn(phrase, printed[2])
                for phrase in ("看海·吃鱼", "老码头", "CaboClaro", "10:00–10:12"):
                    self.assertIn(phrase, printed[3])
                for phrase in ("路线", "1老码头", "2CaboClaro", "km"):
                    self.assertIn(phrase, printed[4])
                self.assertTrue(any("老码头" in text for text in printed[5:-1]))
                args[args.index(str(base / "out"))] = str(base / "plain")
                with patch.object(sys, "argv", args + ["--disable", "route"]):
                    main()
                plain = json.loads((base / "plain" / "review.private.json").read_text())
                self.assertEqual((plain["errors"], plain["pages"]), ([], report["pages"] - 6))
                self.assertEqual(plain["doubts"], dict(found=0, asked=0, kinds={}))


if __name__ == "__main__":
    unittest.main()
