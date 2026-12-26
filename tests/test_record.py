"""A person's choices follow their photographs and recordings through every change of the inventory."""
import argparse
import contextlib
from datetime import datetime
import io
import json
from pathlib import Path
import plistlib
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave
import zlib

import numpy as np
from PIL import Image

from sycamo import edits, pdfio, project
from sycamo.book import main, prepare
from sycamo.develop import develop
from sycamo.passages import load_tracks
from sycamo import record as trip
from sycamo.record import carry, merge, pieces, turns
from sycamo.rolls import inventory
from sycamo.scores import card
from sycamo.steps import Watch
from sycamo.stills import listing
from sycamo.voice import digest, save
from sycamo.words import correct


def rows(*hashes, times=()):
    stamps = dict(zip(hashes, times))
    return [dict(number=n, sha256=h, time=stamps.get(h)) for n, h in enumerate(hashes, 1)]


def aae(path, adjustments, form="com.apple.photo"):
    """The recipe of an edit as Photos writes it beside the edit: a property list whose adjustmentData is JSON
    compressed with deflate and no header, each adjustment with its identifier and whether it is on."""
    inner = dict(adjustments=[dict(identifier=name, enabled=on, formatVersion=1, settings={}) for name, on in adjustments], formatVersion=1,
                 metadata=dict(masterWidth=400, masterHeight=300, orientation=1), versionInfo=dict(buildNumber="test", appVersion="1", schemaRevision=0))
    packer = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
    data = packer.compress(json.dumps(inner).encode()) + packer.flush()
    path.write_bytes(plistlib.dumps(dict(adjustmentFormatIdentifier=form, adjustmentFormatVersion="1.4", adjustmentBaseVersion=0, adjustmentData=data,
                                         adjustmentEditorBundleID="com.apple.mobileslideshow", adjustmentRenderTypes=0)))


def photo(path, minute, shade):
    tags = Image.Exif()
    tags[36867] = f"2026:03:12 14:{minute:02}:00"
    Image.new("RGB", (324, 243), (28 + shade * 40, 21 + shade * 33, 65)).save(path, exif=tags)


class Record(unittest.TestCase):
    def test_a_file_taken_in_twice_is_one_photograph_with_two_sources(self):
        found = merge([dict(roll="phone", name="phone/a.jpg", sha256="a"), dict(roll="phone", name="phone/b.jpg", sha256="b"),
                       dict(roll="phone", name="phone/a 2.jpg", sha256="a"), dict(roll="camera", name="camera/x.jpg", sha256="b")])
        self.assertEqual([r["sha256"] for r in found], ["a", "b"])
        self.assertEqual(found[0]["sources"], [dict(roll="phone", name="phone/a.jpg"), dict(roll="phone", name="phone/a 2.jpg")])
        self.assertEqual(found[1]["sources"], [dict(roll="phone", name="phone/b.jpg"), dict(roll="camera", name="camera/x.jpg")])
        self.assertEqual(merge(found), found)

    def test_one_file_from_two_devices_and_twice_in_a_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for roll, names in (("camera", "ab"), ("phone", "c")):
                (base / roll).mkdir()
                for name in names:
                    photo(base / roll / f"{name}.jpg", "abc".index(name) * 2 + 1, "abc".index(name))
            first = (base / "camera" / "a.jpg").read_bytes()
            (base / "camera" / "z.jpg").write_bytes(first)
            (base / "phone" / "sent.jpg").write_bytes(first)
            found = inventory(base, ["camera", "phone"])
            self.assertEqual([(r["number"], r["name"]) for r in found], [(1, "camera/a.jpg"), (2, "camera/b.jpg"), (3, "phone/c.jpg")])
            self.assertEqual(found[0]["sources"], [dict(roll="camera", name="camera/a.jpg"), dict(roll="camera", name="camera/z.jpg"),
                                                   dict(roll="phone", name="phone/sent.jpg")])
            self.assertNotIn("sources", found[1])
            self.assertEqual([r["sha256"] for r in inventory(base, ["phone", "camera"])], [found[i]["sha256"] for i in (0, 1, 2)])
            flat = listing(base / "camera")
            self.assertEqual([(r["number"], r["name"]) for r in flat], [(1, "a.jpg"), (2, "b.jpg")])
            self.assertEqual(flat[0]["sources"], [dict(name="a.jpg"), dict(name="z.jpg")])

    def test_choices_follow_their_photographs_when_a_late_roll_changes_the_order(self):
        story = dict(sources=dict(photos=["a", "b", "c"], audio=["voice"]), keep=[3], omit={"1": "blurred"}, cover=2,
                     rotate={"2": 90, "3": 0}, develop={"3": {"tone": False}}, clippings=[1], feature=[2], repeats={"3": 2}, split=[2], join=[3], apart=[1], lead=[3],
                     times={"2": "2026-06-04T12:40"}, crop={"3": [.1, 0, .9, 1]}, beside={"1": 3}, faces={"3": [["a", [.1, .1, .2, .2]]]},
                     food={"2": False, "3": True}, chapters=[{"from": 1}, {"from": 2, "quotes": [{"range": "1.1-1", "with": 3}, "1.2-2"]},
                               {"from": 4, "day": "2026-06-04"}])
        late = rows("x", "a", "y", "b", "c", "z", times=["2026-06-04T" + t + ":00" for t in ("00:05", "00:20", "10:40", "12:40", "15:37", "20:02")])
        new = carry(story, late)
        self.assertEqual((new["keep"], new["omit"], new["cover"], new["clippings"], new["feature"]), ([5], {"2": "blurred"}, 4, [2], [4]))
        self.assertEqual((new["rotate"], new["develop"], new["repeats"]), ({"4": 90, "5": 0}, {"5": {"tone": False}}, {"5": 4}))
        self.assertEqual((new["split"], new["join"], new["apart"], new["lead"], new["times"]), ([4], [5], [2], [5], {"4": "2026-06-04T12:40"}))
        self.assertEqual((new["crop"], new["beside"], new["faces"]), ({"5": [.1, 0, .9, 1]}, {"2": 5}, {"5": [["a", [.1, .1, .2, .2]]]}))
        self.assertEqual(new["food"], {"4": False, "5": True})
        # The photographs taken after 03:00 go with the day that follows, and a chapter of words alone waits behind the last of its day.
        self.assertEqual([c["from"] for c in new["chapters"]], [1, 3, 6])
        self.assertEqual(new["chapters"][1]["quotes"], [{"range": "1.1-1", "with": 5}, "1.2-2"])
        self.assertEqual(new["sources"], dict(photos=["x", "a", "y", "b", "c", "z"], audio=["voice"]))
        self.assertNotIn("lost", new)
        self.assertEqual((story["cover"], story["sources"]["photos"]), (2, ["a", "b", "c"]))
        self.assertIs(carry(new, late), new)
        night = rows("a", "added", "b", times=["2026-06-03T22:00:00", "2026-06-04T03:30:00", "2026-06-04T09:00:00"])
        two = dict(sources=dict(photos=["a", "b"]), chapters=[{"from": 1}, {"from": 2}])
        self.assertEqual([c["from"] for c in carry(two, night)["chapters"]], [1, 2])
        pause = rows("a", "p", "q", "b", times=["2026-06-04T" + t + ":00" for t in ("10:00", "10:05", "11:20", "11:30")])
        self.assertEqual([c["from"] for c in carry(two, pause)["chapters"]], [1, 3])

    def test_an_edit_made_in_photos_is_read_in_place_of_what_it_stands_in_for(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for roll in ("phone", "camera"):
                (base / roll).mkdir()
            for n, name in enumerate(("IMG_0001.jpg", "IMG_E0001~20261225T090000.jpg", "IMG_E0001~20261225T101500.jpg")):
                photo(base / "phone" / name, 1, n)
            photo(base / "phone" / "IMG_0002.jpg", 3, 3)
            photo(base / "phone" / "mmexport9.jpg", 5, 4)
            photo(base / "phone" / "mmexport9_E.jpg", 5, 5)
            (base / "camera" / "shared.jpg").write_bytes((base / "phone" / "IMG_0001.jpg").read_bytes())
            sha = {p.name: digest(p) for p in (base / "phone").iterdir()}
            last = "IMG_E0001~20261225T101500.jpg"
            for rolls in (["phone", "camera"], ["camera", "phone"]):
                found = inventory(base, rolls, said={sha["IMG_0001.jpg"]: "2026-03-12T14:02:00"})
                self.assertEqual([r["name"] for r in found], ["phone/" + last, "phone/IMG_0002.jpg", "phone/mmexport9_E.jpg"])
                self.assertEqual(found[0]["replaces"], [dict(roll="phone", name="phone/IMG_0001.jpg", sha256=sha["IMG_0001.jpg"]),
                                                        dict(roll="phone", name="phone/IMG_E0001~20261225T090000.jpg",
                                                             sha256=sha["IMG_E0001~20261225T090000.jpg"]),
                                                        dict(roll="camera", name="camera/shared.jpg", sha256=sha["IMG_0001.jpg"])])
                self.assertEqual((found[0]["sha256"], found[0]["time"], found[0]["clock"]), (sha[last], "2026-03-12T14:02:00", "said"))
                self.assertEqual(found[2]["replaces"], [dict(roll="phone", name="phone/mmexport9.jpg", sha256=sha["mmexport9.jpg"])])
                self.assertNotIn("replaces", found[1])
            # In one folder the edit takes the place of its original in the order of names.
            flat = listing(base / "phone")
            self.assertEqual([(r["number"], r["name"]) for r in flat], [(1, last), (2, "IMG_0002.jpg"), (3, "mmexport9_E.jpg")])
            self.assertEqual([s["name"] for s in flat[0]["replaces"]], ["IMG_0001.jpg", "IMG_E0001~20261225T090000.jpg"])
            record = trip.survey([dict(r, clock="original") for r in found], [])
            self.assertEqual(record["assets"][0]["variants"], [
                dict(role="original", id=sha["IMG_0001.jpg"], device="phone", name="phone/IMG_0001.jpg"),
                dict(role="earlier edit", id=sha["IMG_E0001~20261225T090000.jpg"], device="phone", name="phone/IMG_E0001~20261225T090000.jpg"),
                dict(role="original", id=sha["IMG_0001.jpg"], device="camera", name="camera/shared.jpg")])
            self.assertEqual([(d["id"], d["files"], d["photographs"]) for d in record["devices"]], [("phone", 6, 3), ("camera", 1, 0)])
            # One edit sent from two devices replaces the original on each.
            twice = merge([dict(roll=roll, name=f"{roll}/{last}", sha256=sha[last], replaces=[dict(roll=roll, name=f"{roll}/IMG_0001.jpg")])
                           for roll in ("phone", "pad")])
            self.assertEqual(twice[0]["replaces"], [dict(roll="phone", name="phone/IMG_0001.jpg"), dict(roll="pad", name="pad/IMG_0001.jpg")])
            # A folder the trip was prepared from is the same when only the files an edit stands in for are beside it.
            flat = argparse.Namespace(photos=base / "phone", models=None, stills=None, edge=400)
            with contextlib.redirect_stdout(io.StringIO()):
                photos, story = prepare(flat, base / "made", {}, Watch())
                self.assertEqual([r["name"] for r in prepare(flat, base / "made", story, Watch(), cached=True)[0]], [r["name"] for r in photos])
                photo(base / "phone" / "IMG_E0002.jpg", 3, 6)
                with self.assertRaisesRegex(ValueError, "Source files changed"):
                    prepare(flat, base / "made", story, Watch(), cached=True)

    def test_an_edit_keeps_its_own_look_unless_its_recipe_only_frames_or_mends_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            aae(base / "IMG_E0001~20261225T101500.AAE", [("SmartTone", True), ("Effect", True), ("WhiteBalance", False), ("Crop", True)])
            # Apple names the recipe after the original when it exports one, and the edit's own recipe comes first.
            aae(base / "IMG_0001.AAE", [("Crop", True)])
            aae(base / "IMG_0002.AAE", [("Crop", True), ("WhiteBalance", False), ("LivePhotoKeyFrame", True)])
            aae(base / "IMG_E0003.aae", [("Crop", True)], form="com.apple.Markup")
            (base / "IMG_E0004.AAE").write_bytes(b"not a property list")
            (base / "IMG_E0005.AAE").write_bytes(b'<?xml version="1.0"?><plist><dict><key>adjustmentData')
            self.assertEqual(edits.look(base / "IMG_E0001~20261225T101500.jpg"),
                             dict(own=True, why="its recipe sets its light or colour", recipe="IMG_E0001~20261225T101500.AAE",
                                  adjustments=["Crop", "Effect", "SmartTone"]))
            self.assertEqual(edits.look(base / "IMG_E0002.heic"), dict(own=False, why="its recipe only frames or mends it", recipe="IMG_0002.AAE",
                                                                         adjustments=["Crop", "LivePhotoKeyFrame"]))
            unread = "its recipe holds no adjustments of Photos that can be read"
            self.assertEqual(edits.look(base / "IMG_E0003.jpg"), dict(own=True, why=unread, recipe="IMG_E0003.aae", format="com.apple.Markup"))
            for n in (4, 5):
                self.assertEqual(edits.look(base / f"IMG_E000{n}.jpg"), dict(own=True, why=unread, recipe=f"IMG_E000{n}.AAE"))
            self.assertEqual(edits.look(base / "IMG_E0006.jpg"), dict(own=True, why="it has no recipe beside it"))
            self.assertIsNone(edits.look(base / "IMG_0002.heic"))

    def test_the_print_of_an_edit_with_a_look_of_its_own_takes_no_automatic_tone(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            photos, stills = base / "photos", base / "stills"
            photos.mkdir()
            stills.mkdir()
            # A dim ramp, which the automatic tone lightens.
            ramp = np.tile(np.linspace(20, 120, 400).astype(np.uint8), (300, 1))
            names = {1: "IMG_E0001.jpg", 2: "IMG_E0002.jpg", 3: "IMG_0003.jpg"}
            for name in names.values():
                for folder in (photos, stills):
                    Image.fromarray(np.stack([ramp] * 3, axis=2)).save(folder / name, quality=95)
            aae(photos / "IMG_E0001.AAE", [("SmartTone", True)])
            aae(photos / "IMG_E0002.AAE", [("Crop", True)])

            def rows():
                return [dict(number=n, name=name, file=name, sha256=digest(photos / name), time=f"2026-03-12T10:0{n}:00", scene=0,
                             width=400, height=300, ratio=4 / 3) for n, name in names.items()]
            made, again = rows(), rows()
            with contextlib.redirect_stdout(io.StringIO()):
                develop(made, photos, stills, base / "work", {}, disabled=("level",))
                develop(again, photos, stills, base / "again", {"develop": {"1": {"tone": True}}}, disabled=("level",))
            self.assertEqual([r["development"]["options"]["tone"] for r in made], [False, True, True])
            self.assertEqual(made[0]["development"]["edited"], dict(own=True, why="its recipe sets its light or colour", recipe="IMG_E0001.AAE",
                                                                    adjustments=["SmartTone"]))
            self.assertEqual((made[1]["development"]["edited"]["own"], "edited" in made[2]["development"]), (False, False))
            light = []
            for r in made:
                with Image.open(base / "work" / r["file"]) as im:
                    light.append(float(np.asarray(im.convert("L"), dtype=float).mean()))
            # The edit keeps its light, which the automatic tone changes in the others.
            self.assertLess(abs(light[0] - ramp.mean()), 2, light)
            self.assertGreater(min(abs(v - ramp.mean()) for v in light[1:]), 10, light)
            # The story turns the tone back on for the edit.
            self.assertTrue(again[0]["development"]["options"]["tone"])

    def test_an_edit_takes_the_choices_of_its_original_but_those_that_name_a_part_of_the_picture(self):
        story = dict(sources=dict(photos=["a", "b"]), keep=[2], cover=2, lead=[2], times={"2": "2026-06-04T10:00"}, omit={"1": "blurred"},
                     rotate={"2": 90}, crop={"2": [0, 0, .5, 1]}, faces={"2": [["a", [0, 0, .1, .1]]]}, chapters=[{"from": 1}, {"from": 2}])
        new = carry(story, [dict(number=1, sha256="a"), dict(number=2, sha256="e", replaces=[dict(name="IMG_0002.jpg", sha256="b")])])
        self.assertEqual((new["keep"], new["cover"], new["lead"], new["times"], new["omit"], [c["from"] for c in new["chapters"]]),
                         ([2], 2, [2], {"2": "2026-06-04T10:00"}, {"1": "blurred"}, [1, 2]))
        self.assertEqual((new["rotate"], new["crop"], new["faces"], new["sources"]["photos"]), ({}, {}, {}, ["a", "e"]))
        why = "the photograph was edited in Photos since"
        self.assertEqual(new["lost"], [dict(choice="rotate", photograph=2, sha256="b", value=90, why=why),
                                       dict(choice="crop", photograph=2, sha256="b", value=[0, 0, .5, 1], why=why),
                                       dict(choice="faces", photograph=2, sha256="b", value=[["a", [0, 0, .1, .1]]], why=why)])
        # A choice made on the edit stays with it.
        later = carry(dict(new, crop={"2": [0, 0, .5, 1]}), [dict(number=1, sha256="x"), dict(number=2, sha256="a"),
                                                            dict(number=3, sha256="e", replaces=[dict(name="IMG_0002.jpg", sha256="b")])])
        self.assertEqual((later["crop"], later["keep"], later["lost"]), ({"3": [0, 0, .5, 1]}, [3], new["lost"]))

    def test_a_choice_never_moves_to_another_photograph(self):
        story = dict(sources=dict(photos=["a", "b", "c"]), keep=[2, 3], cover=2, omit={"2": "blurred"}, rotate={"2": 90},
                     repeats={"3": 2, "1": 3}, times={"2": "2026-06-04T10:00"}, crop={"2": [0, 0, .5, 1]}, beside={"1": 2, "3": 1},
                     faces={"2": [[None, [0, 0, .1, .1]]]}, chapters=[{"from": 1, "quotes": [{"range": "1.1-1", "with": 2}]}])
        # The second photograph is gone, and the third now stands in its place.
        new = carry(story, rows("a", "c"))
        self.assertEqual((new["keep"], new["omit"], new["rotate"], new["repeats"], new["times"]), ([2], {}, {}, {"1": 2}, {}))
        self.assertEqual((new["crop"], new["beside"], new["faces"]), ({}, {"2": 1}, {}))
        self.assertNotIn("cover", new)
        self.assertEqual(new["chapters"][0]["quotes"], [{"range": "1.1-1"}])
        self.assertEqual(new["lost"], [dict(choice="keep", photograph=2, sha256="b"), dict(choice="cover", photograph=2, sha256="b"),
                                       dict(choice="omit", photograph=2, sha256="b", value="blurred"),
                                       dict(choice="rotate", photograph=2, sha256="b", value=90),
                                       dict(choice="repeats", photograph=2, sha256="b"),
                                       dict(choice="times", photograph=2, sha256="b", value="2026-06-04T10:00"),
                                       dict(choice="crop", photograph=2, sha256="b", value=[0, 0, .5, 1]),
                                       dict(choice="beside", photograph=2, sha256="b"),
                                       dict(choice="faces", photograph=2, sha256="b", value=[[None, [0, 0, .1, .1]]]),
                                       dict(choice="quotes", photograph=2, sha256="b", value="1.1-1")])
        # What was lost stays on the list until a person takes it off.
        self.assertIs(carry(new, rows("a", "c")), new)
        again = carry(new, rows("c"))
        self.assertEqual(again["lost"], new["lost"] + [dict(choice="repeats", photograph=1, sha256="a", value=2),
                                                       dict(choice="beside", photograph=1, sha256="a")])
        with self.assertRaisesRegex(ValueError, "names photograph 4 under keep"):
            carry(dict(story, keep=[4]), rows("a", "c"))
        gone = dict(sources=dict(photos=["a", "b", "c"]), chapters=[{"from": 1}, {"from": 2}, {"from": 3}])
        with self.assertRaisesRegex(ValueError, "Chapter 3 no longer starts after chapter 2"):
            carry(gone, rows("a", "c"))

    def test_a_days_own_picks_and_words_follow_their_photographs(self):
        story = dict(sources=dict(photos=["a", "b", "c"]),
                     days={"2026-06-04": dict(title="望湖台", picks=[3, 2], captions={"2": "雾散了", "3": "海风"}), "2026-06-05": dict(title="听松亭")})
        new = carry(story, rows("x", "a", "b", "c"))
        self.assertEqual(new["days"], {"2026-06-04": dict(title="望湖台", picks=[4, 3], captions={"3": "雾散了", "4": "海风"}),
                                       "2026-06-05": dict(title="听松亭")})
        self.assertNotIn("lost", new)
        self.assertEqual(story["days"]["2026-06-04"]["picks"], [3, 2])
        # The second photograph is gone, and the third now stands in its place.
        gone = carry(story, rows("a", "c"))
        self.assertEqual(gone["days"]["2026-06-04"], dict(title="望湖台", picks=[2], captions={"2": "海风"}))
        self.assertEqual(gone["lost"], [dict(choice="picks", day="2026-06-04", photograph=2, sha256="b"),
                                        dict(choice="captions", day="2026-06-04", photograph=2, sha256="b", value="雾散了")])
        with self.assertRaisesRegex(ValueError, "names photograph 4 under captions"):
            carry(dict(story, days={"2026-06-04": dict(captions={"4": "灯下"})}), rows("a", "c"))

    def test_another_order_of_the_same_photographs(self):
        story = dict(sources=dict(photos=["a", "b", "c", "d"]), keep=[1], cover=4, omit={"2": "blurred"},
                     chapters=[{"from": 1}, {"from": 3}])
        new = carry(story, rows("b", "a", "c", "d"))
        self.assertEqual((new["keep"], new["cover"], new["omit"]), ([2], 4, {"1": "blurred"}))
        self.assertEqual([c["from"] for c in new["chapters"]], [1, 3])
        with self.assertRaisesRegex(ValueError, "order across the start of a chapter"):
            carry(story, rows("a", "c", "b", "d"))
        del story["chapters"]
        self.assertEqual(carry(story, rows("d", "c", "b", "a"))["omit"], {"3": "blurred"})

    def test_excerpts_follow_their_recordings(self):
        story = dict(sources=dict(photos=["a"], audio=["one", "two"]), punctuation={"2.1-2": "好，走吧。"},
                     chapters=[{"from": 1, "quotes": ["1.3-4", {"range": "2.1-2", "reflection": True}]}])
        def tracks(*shas, cut="first"):
            return [dict(id=n, sha=sha, cut=cut) for n, sha in enumerate(shas, 1)]
        earlier = carry(story, rows("a"), tracks("zero", "one", "two"))
        self.assertEqual(earlier["punctuation"], {"3.1-2": "好，走吧。"})
        self.assertEqual(earlier["chapters"][0]["quotes"], ["2.3-4", {"range": "3.1-2", "reflection": True}])
        self.assertEqual(earlier["sources"], dict(photos=["a"], audio=["zero", "one", "two"], transcripts=["first"] * 3))
        self.assertNotIn("lost", earlier)
        # The first recording is gone, and another one stands in its place.
        new = carry(story, rows("a"), tracks("other", "two"))
        self.assertEqual((new["punctuation"], new["chapters"][0]["quotes"]), ({"2.1-2": "好，走吧。"}, [{"range": "2.1-2", "reflection": True}]))
        self.assertEqual(new["lost"], [dict(choice="quotes", range="1.3-4", sha256="one", why="the recording is gone")])
        with self.assertRaisesRegex(ValueError, "Invalid range"):
            carry(dict(story, punctuation={"3.1-1": "好。"}), rows("a"), [])
        # A second recogniser cuts the recordings into other pieces. The same numbers would name other words.
        again = carry(earlier, rows("a"), tracks("zero", "one", "two", cut="second"))
        self.assertEqual((again["punctuation"], again["chapters"][0]["quotes"]), ({}, []))
        why = "the recording was cut into other pieces"
        self.assertEqual(again["lost"], [dict(choice="punctuation", range="3.1-2", sha256="two", value="好，走吧。", why=why),
                                         dict(choice="quotes", range="2.3-4", sha256="one", why=why),
                                         dict(choice="quotes", range="3.1-2", sha256="two", why=why)])
        self.assertEqual(again["sources"]["transcripts"], ["second"] * 3)
        self.assertIs(carry(again, rows("a"), tracks("zero", "one", "two", cut="second")), again)
        # Without the recordings at hand, what the story says of them is left as it is.
        self.assertEqual(carry(story, rows("x", "a"))["chapters"][0]["quotes"], story["chapters"][0]["quotes"])

    def test_a_new_story_counts_as_the_present_inventory_does(self):
        story = dict(keep=[2])
        tied = carry(story, rows("a", "b"))
        self.assertEqual(tied, dict(keep=[2], sources=dict(photos=["a", "b"])))
        self.assertNotIn("sources", story)
        self.assertIs(carry(tied, rows("a", "b")), tied)
        heard = carry(tied, rows("a", "b"), [dict(id=1, sha="one", cut="first")])
        self.assertEqual(heard["sources"], dict(photos=["a", "b"], audio=["one"], transcripts=["first"]))
        later = carry(heard, rows("x", "a", "b"))
        self.assertEqual((later["keep"], later["sources"]), ([3], dict(photos=["x", "a", "b"], audio=["one"], transcripts=["first"])))

    def test_rotations_reach_the_scan_by_identifier(self):
        self.assertEqual(turns(dict(rotate={"2": 90}), rows("a", "b")), {"b": 90})
        self.assertEqual(turns(dict(rotate={"2": 90}, sources=dict(photos=["b", "c"])), rows("a", "b", "c")), {"c": 90})
        with self.assertRaisesRegex(ValueError, "names photograph 0 under rotate"):
            turns(dict(rotate={"0": 90}), rows("a", "b"))

    def test_a_time_a_person_gives_names_its_photograph_by_identifier(self):
        story = dict(sources=dict(photos=["a", "b"]), window=["2026-06-03", "2026-06-04"], times={"2": "2026-06-03T21:30"})
        self.assertEqual(trip.times(story), {"b": "2026-06-03T21:30:00"})
        self.assertEqual(trip.times(dict(story, times={"1": "2026-06-05T02:59:30"})), {"a": "2026-06-05T02:59:30"})
        for value, why in (("2026-06-03", "as in"), ("2026-06-03T21:30+01:00", "as in"), (21, "as in"), ("2026-06-31T21:30", "as in"),
                           ("2026-06-05T03:00", "outside the trip")):
            with self.assertRaisesRegex(ValueError, why):
                trip.times(dict(story, times={"1": value}))
        self.assertEqual(trip.times(dict(times={"2": "2026-06-03T21:30"}), rows("a", "b")), {"b": "2026-06-03T21:30:00"})
        # Rolls are numbered by their times, so before they are numbered a time names a photograph through the sources.
        with self.assertRaisesRegex(ValueError, "names photograph 1 under times, and its sources hold 0"):
            trip.times(dict(times={"1": "2026-06-03T21:30"}))

    def test_a_time_a_person_gives_reaches_both_inventories_and_a_render_holds_to_it(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            base = Path(tmp)
            for roll in ("phone", "camera"):
                (base / roll).mkdir()
            for n in range(3):
                photo(base / "phone" / f"{n}.jpg", 10 * n, n)
            Image.new("RGB", (324, 243), (200, 30, 30)).save(base / "camera" / "0.jpg")
            rolls = argparse.Namespace(photos=base, roll=["phone", "camera"], zone=None, models=None, stills=None, edge=400)
            first, story = prepare(rolls, base / "first", {}, Watch())
            self.assertEqual((first[-1]["name"], first[-1]["time"]), ("camera/0.jpg", None))
            photos, story = prepare(rolls, base / "second", dict(story, times={"4": "2026-03-12T14:05"}), Watch())
            self.assertEqual([(r["name"], r["clock"]) for r in photos[:2]], [("phone/0.jpg", "original"), ("camera/0.jpg", "said")])
            self.assertEqual(story["times"], {"2": "2026-03-12T14:05"})
            with self.assertRaisesRegex(ValueError, "Times changed. Run make."):
                prepare(rolls, base / "second", dict(story, times={"2": "2026-03-12T14:15"}), Watch(), cached=True)
            # In one folder the photographs keep the order of their names.
            flat = argparse.Namespace(photos=base / "phone", models=None, stills=None, edge=400)
            photos, story = prepare(flat, base / "third", dict(times={"2": "2026-03-12T14:25"}), Watch())
            self.assertEqual([(r["name"], r["time"], r["clock"]) for r in photos[1:]],
                             [("1.jpg", "2026-03-12T14:25:00", "said"), ("2.jpg", "2026-03-12T14:20:00", "original")])
            prepare(flat, base / "third", story, Watch(), cached=True)
            with self.assertRaisesRegex(ValueError, "Times changed. Run make."):
                prepare(flat, base / "third", dict(story, times={}), Watch(), cached=True)

    def test_a_recording_taken_in_twice_is_heard_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio, cache = Path(tmp) / "audio", Path(tmp) / "cache"
            audio.mkdir()
            with wave.open(str(audio / "a.wav"), "wb") as w:
                w.setparams((1, 2, 8000, 0, "NONE", "none"))
                w.writeframes(bytes(16000 * 6))
            (audio / "b 2025-02-09 14-06-00.wav").write_bytes((audio / "a.wav").read_bytes())
            save(cache, digest(audio / "a.wav"), dict(duration=6, segments=[dict(start=1, end=5, text="今天第一次看到这么漂亮的花圆")]))
            tracks = load_tracks(audio, cache)
            self.assertEqual([(t["id"], t["path"].name, [p.name for p in t["copies"]]) for t in tracks],
                             [(1, "a.wav", ["b 2025-02-09 14-06-00.wav"])])
            # The name of either file may carry the time.
            self.assertEqual(tracks[0]["start"], datetime(2025, 2, 9, 14, 6))
            self.assertEqual((tracks[0]["cut"], pieces([dict(start=1, end=3), dict(start=3, end=5)]) == tracks[0]["cut"]),
                             (pieces([dict(start=1, end=5, text="")]), False))
            for name in ("a.wav", "b 2025-02-09 14-06-00.wav"):
                fixed, report = correct(tracks, dict(fix=[[name, 1, "花圆", "花园"]]))
                self.assertEqual((fixed[0]["rows"][0]["text"], report["applied"]), ("今天第一次看到这么漂亮的花园", 1))

    def test_the_record_names_devices_sources_and_how_each_time_was_found(self):
        photos = [dict(number=1, sha256="a", roll="camera", name="camera/1.jpg", device="Z 6", time="2026-03-12T14:01:30", local_time="2026-03-12T13:00:00",
                       offset="", clock="offset", pixels=24, gps=None),
                  dict(number=2, sha256="b", roll="camera", name="camera/2.jpg", device="Z 6", time="2026-03-12T14:03:30", local_time="2026-03-12T13:02:00",
                       offset="", clock="offset", pixels=24, gps=None),
                  dict(number=3, sha256="c", roll="phone", name="phone/3.jpg", device="iPhone", time="2026-03-12T14:05:00", local_time="2026-03-12T15:05:00",
                       offset="+01:00", clock="zone", pixels=12, gps=[38.7, -9.1],
                       sources=[dict(roll="phone", name="phone/3.jpg"), dict(roll="camera", name="camera/sent.jpg")]),
                  # The camera's clock was set again, and a frame after that holds no time of its own.
                  dict(number=4, sha256="d", roll="camera", name="camera/4.jpg", device="Z 6", time="2026-03-12T16:00:00", local_time="2026-03-12T14:00:00",
                       offset="", clock="offset", pixels=24, gps=None),
                  dict(number=5, sha256="e", roll="camera", name="camera/5.jpg", device="Z 6", time="2026-03-12T16:20:00", local_time=None,
                       offset="", clock="matched", span=["2026-03-12T16:00:00", None], pixels=24, gps=None)]
        tracks = [dict(sha="one", path=Path("a.m4a"), copies=[Path("b.m4a")], start=datetime(2026, 3, 12, 21), timed="file name", duration=61.5)]
        record = trip.survey(photos, tracks, ["2026-03-12", "2026-03-12"], "Europe/Lisbon")
        self.assertEqual(record["trip"], dict(layout=1, revision=None, window=["2026-03-12", "2026-03-12"], zone="Europe/Lisbon",
                                              photographs=5, recordings=1))
        found = "photographs that match those of another device"
        self.assertEqual(record["devices"], [
            dict(id="camera", carrier=None, models={"Z 6": 4}, files=5, photographs=4, times={"offset": 3, "matched": 1},
                 clock_errors=[dict(seconds=3690, photographs=2, found=found), dict(seconds=7200, photographs=1, found=found)]),
            dict(id="phone", carrier=None, models={"iPhone": 1}, files=1, photographs=1, times={"zone": 1}, clock_errors=[])])
        self.assertEqual(record["assets"][2], dict(
            id="c", kind="photograph", sources=[dict(device="phone", name="phone/3.jpg"), dict(device="camera", name="camera/sent.jpg")], variants=[],
            time=dict(used="2026-03-12T14:05:00", found="zone", device="2026-03-12T15:05:00", offset="+01:00", range=None),
            position=[38.7, -9.1], pixels=12))
        self.assertEqual(record["assets"][4]["time"], dict(used="2026-03-12T16:20:00", found="matched", device=None, offset=None,
                                                           range=["2026-03-12T16:00:00", None]))
        self.assertEqual(record["assets"][5], dict(id="one", kind="recording", sources=[dict(name="a.m4a"), dict(name="b.m4a")], variants=[],
                                                   time=dict(used="2026-03-12T21:00:00", found="file name"), seconds=61.5))
        self.assertEqual(record["trails"], [])
        with tempfile.TemporaryDirectory() as tmp:
            trip.save(Path(tmp) / "record", record)
            self.assertEqual(sorted(p.name for p in (Path(tmp) / "record").iterdir()),
                             ["assets.private.json", "devices.private.json", "trails.private.json", "trip.private.json"])
            self.assertEqual(trip.names(Path(tmp) / "record"),
                             dict(a="camera/1.jpg", b="camera/2.jpg", c="phone/3.jpg", d="camera/4.jpg", e="camera/5.jpg", one="a.m4a"))
        self.assertEqual(trip.names(Path("nowhere")), {})

    def test_who_carried_a_device_is_what_the_story_says(self):
        photos = [dict(number=1, sha256="a", roll="camera", name="camera/1.jpg", time="2026-03-12T10:00:00", clock="original"),
                  dict(number=2, sha256="b", roll="phone", name="phone/2.jpg", time="2026-03-12T11:00:00", clock="original")]
        # The camera changes hands at noon.
        said = dict(camera=[{"who": "traveller-a", "to": "2026-03-12T12:00:00"}, {"who": "traveller-b", "from": "2026-03-12T12:00:00"}],
                    phone="traveller-b")
        carried = {d["id"]: d["carrier"] for d in trip.survey(photos, [], said=said)["devices"]}
        self.assertEqual(carried, dict(camera=[{"who": "traveller-a", "from": None, "to": "2026-03-12T12:00:00"},
                                               {"who": "traveller-b", "from": "2026-03-12T12:00:00", "to": None}],
                                       phone=[{"who": "traveller-b", "from": None, "to": None}]))
        self.assertEqual({d["id"]: d["carrier"] for d in trip.survey(photos, [])["devices"]}, dict(camera=None, phone=None))
        for wrong, why in ((dict(watch="traveller-a"), "no such device"),
                           (dict(camera=[{"who": "a", "to": "2026-03-12T12:00:00"}, {"who": "b", "from": "2026-03-12T11:00:00"}]), "overlap"),
                           (dict(camera=[{"who": "a"}, {"who": "b"}]), "overlap"),
                           (dict(camera=[{"who": "a", "from": "2026-03-12T12:00:00", "to": "2026-03-12T11:00:00"}]), "backwards"),
                           (dict(camera=[{"to": "2026-03-12T12:00:00"}]), "by a name"),
                           (dict(camera={"who": "a"}), "by a name"),
                           (dict(camera=[{"who": "a", "to": "2026-03-12T12:00:00+01:00"}]), "without a zone")):
            with self.assertRaisesRegex(ValueError, why):
                trip.survey(photos, [], said=wrong)

    def test_what_a_person_says_outlives_every_build_and_each_edition_holds_its_own_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            folder, root = base / "photos", base / "project"
            folder.mkdir()
            for n in range(1, 6):
                photo(folder / f"{n}.jpg", 2 * n, n)
            (base / "story.json").write_text(json.dumps(dict(cover=4, feature=[5], carriers=dict(photos="traveller-a"))))
            args = ["book.py", "--lite", "--project", str(root), "--photos", str(folder), "--story", str(base / "story.json"),
                    "--title", "花园", "--city", "Garden"]

            def read(path):
                return json.loads((root / path).read_text())

            def carried(edition="book"):
                return [d["carrier"] for d in read(f"{edition}/record/devices.private.json")]

            def revision(edition="book"):
                found = read(f"{edition}/record/trip.private.json")["revision"]
                self.assertEqual(read(f"{edition}/review.private.json")["build"]["revision"], found)
                return found
            alone = [[{"who": "traveller-a", "from": None, "to": None}]]
            with contextlib.redirect_stdout(io.StringIO()):
                with patch.object(sys, "argv", args):
                    main()
                first = revision()
                self.assertEqual((carried(), (root / "record").exists()), (alone, False))
                # A build that reads the same things has the same revision, whatever an earlier record says.
                (root / "book/record/devices.private.json").write_text("[]")
                project.run(root, "make")
                self.assertEqual((revision(), carried()), (first, alone))
                # An earlier photograph arrives, and the cover is found a second time under another name.
                photo(folder / "0.jpg", 1, 0)
                (folder / "6.jpg").write_bytes((folder / "4.jpg").read_bytes())
                project.run(root, "make")
                added = revision()
                self.assertNotEqual(added, first)
                self.assertEqual((carried(), read("story.private.json")["cover"]), (alone, 5))
                story = read("story.private.json")
                story["carriers"] = dict(photos=[{"who": "traveller-a", "to": "2026-03-12T14:05:00"}, {"who": "traveller-b", "from": "2026-03-12T14:05:00"}])
                (root / "story.private.json").write_text(json.dumps(story))
                project.run(root, "reflow")
                handed = [[{"who": "traveller-a", "from": None, "to": "2026-03-12T14:05:00"}, {"who": "traveller-b", "from": "2026-03-12T14:05:00", "to": None}]]
                self.assertEqual(carried(), handed)
                self.assertNotEqual(revision(), added)
                # A proof that fails keeps its record in the draft, and the edition keeps its own.
                (folder / "4.jpg").unlink()
                (folder / "6.jpg").unlink()
                before = revision()
                with self.assertRaisesRegex(ValueError, "choices without their photograph"):
                    project.run(root, "make")
                self.assertEqual((revision(), carried(), carried("draft")), (before, handed, handed))
                self.assertEqual(read("story.private.json")["carriers"], story["carriers"])
                # Clean takes the work and the store, and the story keeps what a person said.
                project.run(root, "clean")
                settled = read("story.private.json")
                del settled["lost"]
                (root / "story.private.json").write_text(json.dumps(settled))
                # The record of an older project, beside its editions, goes with the next edition.
                (root / "record").mkdir()
                (root / "record/assets.private.json").write_text("[]")
                project.run(root, "make")
                self.assertEqual((carried(), (root / "record").exists(), (root / "draft").exists()), (handed, False, False))

    def test_a_project_through_added_repeated_and_removed_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            folder, root = base / "photos", base / "project"
            folder.mkdir()
            for n in range(1, 6):
                photo(folder / f"{n}.jpg", 2 * n, n)
            (base / "story.json").write_text(json.dumps(dict(omit={"2": "blurred"}, cover=4, feature=[5])))
            args = ["book.py", "--lite", "--project", str(root), "--photos", str(folder), "--story", str(base / "story.json"),
                    "--title", "花园", "--city", "Garden"]

            def story():
                return json.loads((root / "story.private.json").read_text())

            def book():
                return json.loads((root / "book/book.private.json").read_text())

            def named(number):
                return book()["photos"][number - 1]["name"]
            with contextlib.redirect_stdout(io.StringIO()):
                with patch.object(sys, "argv", args):
                    main()
                self.assertEqual((story()["omit"], story()["cover"], len(story()["sources"]["photos"])), ({"2": "blurred"}, 4, 5))
                # An earlier photograph arrives, and the cover is found a second time under another name.
                photo(folder / "0.jpg", 1, 0)
                (folder / "6.jpg").write_bytes((folder / "4.jpg").read_bytes())
                project.run(root, "make")
                self.assertEqual((story()["omit"], story()["cover"], story()["feature"]), ({"3": "blurred"}, 5, [6]))
                self.assertEqual([r["name"] for r in book()["photos"]], [f"{n}.jpg" for n in range(6)])
                self.assertEqual(book()["photos"][4]["sources"], [dict(name="4.jpg"), dict(name="6.jpg")])
                cover = next(p for p in book()["pages"] if p["kind"] == "cover")["photos"][0]["number"]
                self.assertEqual((book()["photos"][2]["omitted"], named(cover)), ("blurred", "4.jpg"))
                review = json.loads((root / "book/review.private.json").read_text())
                self.assertEqual((review["repeated_files"], review["duplicates"], review["errors"]), (1, 0, []))
                # One of the two files is removed. The photograph is still there.
                (folder / "4.jpg").unlink()
                project.run(root, "make")
                self.assertEqual((story()["cover"], story()["feature"], named(6), named(5)), (6, [5], "6.jpg", "5.jpg"))
                self.assertNotIn("lost", story())
                # The other one is removed too. The choice is reported, the book stays, and no other photograph takes the cover.
                (folder / "6.jpg").unlink()
                with self.assertRaisesRegex(ValueError, "choices without their photograph"):
                    project.run(root, "make")
                self.assertEqual((len(book()["photos"]), named(6)), (6, "6.jpg"))
                self.assertNotIn("cover", story())
                self.assertEqual([(e["choice"], e["photograph"], e["name"]) for e in story()["lost"]], [("cover", 6, "6.jpg")])
                kept = {a["id"]: a for a in json.loads((root / "draft/record/assets.private.json").read_text())}
                self.assertEqual((len(kept), story()["lost"][0]["sha256"] in kept), (5, False))
                self.assertEqual((story()["omit"], story()["feature"], len(story()["sources"]["photos"])), ({"3": "blurred"}, [5], 5))
                self.assertEqual(json.loads((root / "draft/review.private.json").read_text())["lost_choices"], story()["lost"])
                lines, odd = card(root)
                self.assertEqual((odd, [line for line in lines if line.startswith("Draft")]),
                                 ([], [f"Draft       {root / 'draft'}, a later proof with 1 failed check"]))
                for name in ("album.pdf", "spreads.pdf"):
                    pdf = pdfio.open_pdf(root / "draft" / name)
                    try:
                        marks = [pdfio.text(pdf[i]) for i in range(len(pdf))]
                    finally:
                        pdf.close()
                    self.assertTrue(all("Draft. The checks did not pass." in page for page in marks))
                    self.assertEqual(["choices without their photograph" in page for page in marks], [True] + [False] * (len(marks) - 1))
                self.assertEqual(list(root.glob(".proof-*")), [])
                # The proof passes again once a person has taken the lost choice off the list.
                settled = story()
                del settled["lost"]
                (root / "story.private.json").write_text(json.dumps(settled))
                project.run(root, "make")
                self.assertEqual((len(book()["photos"]), story()["omit"]), (5, {"3": "blurred"}))
                self.assertFalse((root / "draft").exists())


if __name__ == "__main__":
    unittest.main()
