"""Two travellers post to one trip: each post is kept once as it arrived, its author corrects or withdraws
it, and the diary prints the words of every post for the book once, under its author, at the moment it
tells of."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import pypdfium2 as pdfium

from tripnotes import project
from tripnotes.book import main
from tripnotes.cli import main as command
from tripnotes.posts import accept, place, read, shown, state
from tripnotes.record import carriers
from tripnotes.scores import card

MEMBERS = {"a": "旅人甲", "b": "旅人乙"}


def photo(path, when, shade):
    tags = Image.Exif()
    tags[36867] = when
    Image.new("RGB", (324, 243), (28 + shade * 30, 21 + shade * 25, 65 + shade * 15)).save(path, exif=tags)


def text(pdf):
    doc = pdfium.PdfDocument(str(pdf))
    try:
        return "".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
    finally:
        doc.close()


class Intake(unittest.TestCase):
    def test_a_post_is_kept_once_and_only_its_author_changes_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            trip = Path(tmp) / "trip"
            first = dict(id="a-1", author="a", at="2026-03-12T14:12:00+00:00", text="海边的风好大。")
            got = accept(trip, first, MEMBERS)
            self.assertEqual((got["seq"], got["repeated"]), (1, False))
            again = accept(trip, dict(first), MEMBERS)
            self.assertEqual((again["seq"], again["received"], again["repeated"]), (1, got["received"], True))
            self.assertEqual([p.name for p in (trip / "posts").iterdir()], ["000001.private.json"])
            refused = [
                (dict(first, text="别的话"), "other contents"),
                (dict(id="c-1", author="c", at="2026-03-12T15:00:00+00:00", text="你好"), "not a member"),
                (dict(id="a-2", author="a", at="2026-03-12T15:00:00", text="没有时区"), "offset"),
                (dict(id="a-2", author="a", at="2026-03-12T15:00:00+00:00", text="你好", mood="happy"), "no field mood"),
                (dict(id="a-2", author="a", at="2026-03-12T15:00:00+00:00"), "words or photographs"),
                (dict(id="a-2", author="a", at="2026-03-12T15:00:00+00:00", photos=[{"sha256": "x"}]), "SHA-256"),
                (dict(id="b-1", author="b", at="2026-03-12T15:00:00+00:00", text="改别人的", corrects="a-1"), "no post a-1"),
                (dict(id="a-2", author="a", at="2026-03-12T15:00:00+00:00", text="收回", withdraws="a-1"), "nothing else"),
                (dict(id="a-2", author="a", at="2026-03-12T15:00:00+00:00", text="你好", about={"day": "3月12日"}), "not a date"),
                (dict(id="a-2", author="a", at="2026-03-12T15:00:00+00:00", text="你好", about={"moment": "2026-03-12T14:00:00+00:00"}), "without an offset"),
                (dict(id="a-2", author="a", at="2026-03-12T15:00:00+00:00", text="你好", about={"post": "z-9"}), "no post z-9"),
                (dict(id="a-2", author="a", at="2026-03-12T15:00:00+00:00", text="你好", visible="everyone"), "seen by"),
            ]
            for post, why in refused:
                with self.assertRaisesRegex(ValueError, why):
                    accept(trip, post, MEMBERS)
            accept(trip, dict(id="b-1", author="b", at="2026-03-12T15:00:00+00:00", text="只给自己看", visible="author"), MEMBERS)
            with self.assertRaisesRegex(ValueError, "seen by its author alone"):
                accept(trip, dict(id="a-3", author="a", at="2026-03-12T15:05:00+00:00", text="回复", about={"post": "b-1"}), MEMBERS)
            accept(trip, dict(id="a-4", author="a", at="2026-03-12T15:10:00+00:00", text="海边的风真大。", corrects="a-1"), MEMBERS)
            accept(trip, dict(id="b-2", author="b", at="2026-03-12T15:20:00+00:00", withdraws="b-1"), MEMBERS)
            with self.assertRaisesRegex(ValueError, "withdrawn"):
                accept(trip, dict(id="b-3", author="b", at="2026-03-12T15:30:00+00:00", withdraws="b-1"), MEMBERS)
            kept = read(trip)
            self.assertEqual([p["seq"] for p in kept], [1, 2, 3, 4])
            now = {p["id"]: p for p in state(kept)}
            self.assertEqual((now["a-1"]["text"], now["a-1"]["corrected"], now["b-1"]["withdrawn"]), ("海边的风真大。", 1, 4))
            self.assertNotIn("withdrawn", now["a-1"])

    def test_a_carrier_is_a_member_when_the_trip_has_members(self):
        devices = {"phone-a": {}, "camera": {}}
        self.assertEqual(carriers({"camera": "b"}, devices, MEMBERS)["camera"], [{"who": "b", "from": None, "to": None}])
        with self.assertRaisesRegex(ValueError, "no such member"):
            carriers({"camera": [{"who": "a", "to": "2026-03-12T12:00:00"}, {"who": "c", "from": "2026-03-12T12:00:00"}]}, devices, MEMBERS)
        self.assertEqual(carriers({"camera": "c"}, devices)["camera"][0]["who"], "c")

    def test_each_post_finds_the_day_and_the_moment_it_tells_of(self):
        shared, later = "a" * 64, "b" * 64
        photos = [dict(sha256=shared, time="2026-03-12T14:10:00"), dict(sha256=later, time="2026-03-12T16:00:00")]
        posts = [
            dict(seq=1, id="a-1", author="a", at="2026-03-12T14:12:00+00:00", text="风好大", photos=[{"sha256": shared}]),
            dict(seq=2, id="b-1", author="b", at="2026-03-12T14:20:00+00:00", text="门口见？", book=False),
            dict(seq=3, id="a-2", author="a", at="2026-03-12T14:21:00+00:00", text="好的", about={"post": "b-1"}),
            dict(seq=4, id="a-3", author="a", at="2026-03-13T08:05:00+00:00", text="补记", about={"photo": later}),
            dict(seq=5, id="b-2", author="b", at="2026-03-13T09:00:00+00:00", text="昨天我们沿着海边走了很久。"),
            dict(seq=6, id="b-3", author="b", at="2026-03-13T10:00:00+00:00", text="说回那天", about={"day": "2026-03-12"}),
            dict(seq=7, id="a-4", author="a", at="2026-03-13T11:00:00+00:00", text="接着上一条", about={"post": "a-3"}),
            dict(seq=8, id="a-5", author="a", at="2026-03-13T12:00:00+01:00", text="还没传上来的照片", photos=[{"sha256": "c" * 64}]),
            dict(seq=9, id="b-4", author="b", at="2026-03-13T13:00:00+00:00", photos=[{"sha256": later}]),
            dict(seq=10, id="a-6", author="a", at="2026-03-13T14:00:00+00:00", text="说那张", about={"photo": "d" * 64},
                 photos=[{"sha256": shared}]),
            dict(seq=11, id="a-7", author="a", at="2026-03-14T09:00:00+00:00", text="同意", about={"post": "b-3"}),
        ]
        notes, fates = place(state(posts), MEMBERS, photos, "Europe/London")
        found = {n["id"]: (n["day"], n["at"][11:16], n["by"]) for n in notes}
        self.assertEqual(found, {"a-1": ("2026-03-12", "14:10", "photos"), "a-3": ("2026-03-12", "16:00", "photo"),
                                 "b-2": ("2026-03-12", "09:00", "recap"), "b-3": ("2026-03-12", "10:00", "day"),
                                 "a-4": ("2026-03-12", "16:00", "post"), "a-5": ("2026-03-13", "11:00", "time"),
                                 "a-6": ("2026-03-12", "14:10", "photos"), "a-7": ("2026-03-12", "10:00", "post")})
        outcome = {f["id"]: f["outcome"] for f in fates}
        self.assertEqual((outcome["b-1"], outcome["a-2"], outcome["b-4"]), ("memo", "memo", "photographs only"))
        self.assertEqual(next(f for f in fates if f["id"] == "a-5")["photos"], [dict(sha256="c" * 64, held=False)])
        self.assertEqual(place(state(posts), MEMBERS, photos, "Europe/London", recap=False)[0][2]["by"], "time")


    def test_a_post_that_shows_an_original_shows_the_edit_made_in_photos_in_its_place(self):
        original, edit = "a" * 64, "e" * 64
        photos = [dict(sha256=edit, time="2026-03-12T14:10:00", replaces=[dict(name="IMG_0001.jpg", sha256=original)])]
        posts = [dict(seq=1, id="a-1", author="a", at="2026-03-12T18:00:00+00:00", text="风好大", photos=[{"sha256": original}]),
                 dict(seq=2, id="a-2", author="a", at="2026-03-13T08:00:00+00:00", text="补记", about={"photo": original})]
        notes, fates = place(state(posts), MEMBERS, photos, "Europe/London")
        self.assertEqual([(n["id"], n["day"], n["at"][11:16], n["by"]) for n in notes],
                         [("a-1", "2026-03-12", "14:10", "photos"), ("a-2", "2026-03-12", "14:10", "photo")])
        self.assertEqual((fates[0]["photos"], shown(fates)), ([dict(sha256=original, held=True, edit=edit)], {edit: ["a-1"]}))


class Trip(unittest.TestCase):
    def test_a_post_keeps_its_line_breaks_and_starts_a_paragraph_at_a_blank_line(self):
        from tripnotes import press
        from tripnotes.diary import items, note
        n = dict(id="a-9", author="a", by="a", name="旅人甲", written="2026-03-12T14:12:00+00:00", at="2026-03-12T14:12:00+00:00",
                 day="2026-03-12", text="菜单\r\n烤鱼\n😂\n  \n汤 \t很好\n\n\n最后一句")
        e = note(n)
        self.assertEqual(e["paragraphs"], ["菜单\n烤鱼", "汤 很好", "最后一句"])
        press.fonts("".join(e["paragraphs"]) + e["label"])
        laid = [(it["text"], it["indent"] > 0, it["before"] > 0, it["last"]) for it in items(dict(entries=[e]), 1.7) if it["kind"] == "line"]
        self.assertEqual(laid, [("菜单", True, False, True), ("烤鱼", False, False, True), ("汤 很好", True, True, True), ("最后一句", True, True, True)])

    def test_two_travellers_post_to_one_trip_and_the_book_prints_each_post_once_under_its_author(self):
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
            photo(photos / "phone-b" / "IMG_5006.jpg", "2026:03:13 10:20:00", 5)
            shared = hashlib.sha256((photos / "phone-a" / "IMG_0002.jpg").read_bytes()).hexdigest()
            later = hashlib.sha256((photos / "phone-b" / "IMG_5003.jpg").read_bytes()).hexdigest()
            (base / "story.json").write_text(json.dumps(dict(members=MEMBERS, carriers={"phone-a": "a", "phone-b": "b"})))
            args = ["book.py", "--lite", "--project", str(root), "--photos", str(photos), "--roll", "phone-a", "--roll", "phone-b",
                    "--story", str(base / "story.json"), "--title", "海边", "--city", "Coast"]
            sent = [
                dict(id="a-1", author="a", at="2026-03-12T14:12:00+00:00", text="海边的风好大。\n浪一阵一阵地打上来。\n\n回到车上才暖和。", photos=[{"sha256": shared}]),
                dict(id="b-1", author="b", at="2026-03-12T14:13:00+00:00", text="同一张照片，我也想说一句。", photos=[{"sha256": shared}]),
                dict(id="b-2", author="b", at="2026-03-12T14:20:00+00:00", text="门口见？", book=False),
                dict(id="a-2", author="a", at="2026-03-12T14:21:00+00:00", text="好的，五分钟。", about={"post": "b-2"}),
                dict(id="a-3", author="a", at="2026-03-13T08:05:00+00:00", text="补记：傍晚那家店的橙子是最后一个。😂", about={"photo": later}),
                dict(id="b-3", author="b", at="2026-03-13T09:00:00+00:00", text="昨天我们沿着海边走了很久。"),
                dict(id="a-4", author="a", at="2026-03-13T10:30:00+00:00", text="今天上山。"),
                dict(id="b-4", author="b", at="2026-03-13T10:40:00+00:00", text="只给自己看的备忘。", visible="author", book=False),
                dict(id="a-5", author="a", at="2026-03-13T11:00:00+00:00", text="今天上山，风很大。", corrects="a-4"),
                dict(id="b-5", author="b", at="2026-03-13T12:00:00+00:00", text="这张在我手机里，还没传上来。", photos=[{"sha256": "c" * 64}]),
            ]
            (base / "posts.json").write_text(json.dumps(sent, ensure_ascii=False), encoding="utf8")

            def post(path):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    command(["post", str(root), str(path)])
                return [json.loads(line) for line in out.getvalue().splitlines()]

            def edition():
                book = root / "book"
                review = json.loads((book / "review.private.json").read_text())
                diary = json.loads((book / "diary.private.json").read_text())
                notes = {e["post"]: (d["day"], e["label"], e["paragraphs"]) for d in diary for e in d["entries"] if e.get("post")}
                order = [e["post"] for d in diary for e in d["entries"] if e.get("post")]
                fates = {f["id"]: f for f in json.loads((book / "record/posts.private.json").read_text())}
                traced = {e["name"]: e for e in json.loads((book / "record/trace.private.json").read_text())["photographs"]}
                return review, notes, order, fates, traced, text(book / "album.pdf")

            with contextlib.redirect_stdout(io.StringIO()):
                with patch.object(sys, "argv", args):
                    main()
            self.assertFalse((root / "book/record/posts.private.json").exists())
            receipts = post(base / "posts.json")
            self.assertEqual([r["seq"] for r in receipts], list(range(1, 11)))
            self.assertEqual(post(base / "posts.json")[0], dict(receipts[0], repeated=True))
            with contextlib.redirect_stdout(io.StringIO()):
                project.run(root, "make")
            review, notes, order, fates, traced, printed = edition()
            self.assertEqual(review["errors"], [])
            self.assertEqual(review["posts"], dict(received=10, corrections=1, withdrawn=0, memos=3, book=6, photos=3, missing=1))
            self.assertEqual((review["diary"]["notes"], review["diary"]["unprinted"]), (6, 1))
            self.assertEqual(order, ["a-1", "b-1", "a-3", "b-3", "a-4", "b-5"])
            self.assertEqual(notes["a-1"], ("2026-03-12", "旅人甲\u30003月12日 14:12 写", ["海边的风好大。\n浪一阵一阵地打上来。", "回到车上才暖和。"]))
            self.assertEqual(notes["a-3"], ("2026-03-12", "旅人甲\u30003月13日 08:05 写", ["补记：傍晚那家店的橙子是最后一个。"]))
            self.assertEqual((notes["b-3"][0], notes["a-4"][2], notes["b-5"][0]), ("2026-03-12", ["今天上山，风很大。"], "2026-03-13"))
            self.assertEqual({k: f["outcome"] for k, f in fates.items() if f["outcome"] != "diary"}, {"b-2": "memo", "a-2": "memo", "b-4": "memo"})
            self.assertEqual(traced["phone-a/IMG_0002.jpg"]["posts"], ["a-1", "b-1"])
            self.assertEqual([s["carrier"] for s in traced["phone-a/IMG_0002.jpg"]["sources"]], ["a", "b"])
            for words in ("浪一阵一阵地打上来", "回到车上才暖和", "同一张照片，我也想说一句", "旅人甲", "旅人乙", "今天上山，风很大"):
                self.assertIn(words, printed)
            for words in ("门口见", "五分钟", "只给自己看的备忘", "😂", "今天上山。"):
                self.assertNotIn(words, printed)
            first = review["build"]["revision"]
            with contextlib.redirect_stdout(io.StringIO()):
                project.run(root, "reflow")
            review, again, *_ = edition()
            self.assertEqual((review["build"]["revision"], again), (first, notes))
            (base / "withdraw.json").write_text(json.dumps(dict(id="b-6", author="b", at="2026-03-13T13:00:00+00:00", withdraws="b-1")))
            self.assertEqual(post(base / "withdraw.json")[0]["seq"], 11)
            with contextlib.redirect_stdout(io.StringIO()):
                project.run(root, "make")
            review, notes, order, fates, traced, printed = edition()
            self.assertNotEqual(review["build"]["revision"], first)
            self.assertEqual((review["posts"]["withdrawn"], review["posts"]["book"], fates["b-1"]["outcome"]), (1, 5, "withdrawn"))
            self.assertEqual(order, ["a-1", "a-3", "b-3", "a-4", "b-5"])
            self.assertNotIn("同一张照片，我也想说一句", printed)
            entry = traced["phone-a/IMG_0002.jpg"]
            self.assertEqual((entry["posts"], "posts" in entry["changed"]), (["a-1"], True))
            self.assertEqual(card(root)[1], [])


if __name__ == "__main__":
    unittest.main()
