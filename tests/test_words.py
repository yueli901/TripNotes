import contextlib
from datetime import datetime
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

from PIL import Image
from tripnotes import press, voice
from tripnotes.book import main
from tripnotes.diary import compose, paragraphs
from tripnotes.passages import letters
from tripnotes.spacing import NO_START, wrap
from tripnotes.words import correct

NAME = "evening recap.m4a"


def track(rows, name=NAME):
    return dict(id=1, path=Path(name), sha="s", start=datetime(2026, 6, 3, 22), duration=60, rows=rows)


def heard():
    return [dict(start=0.0, end=4.2, text="我们到了河边的罗西奥广场"),
            dict(start=4.5, end=9.0, text="買了兩個蛋挞，又買了一杯咖啡"),
            dict(start=9.4, end=12.0, text="旁边有人在大声打电话"),
            dict(start=12.5, end=15.0, text="然后我们坐电车上山")]


class Words(unittest.TestCase):
    def test_a_correction_is_applied_satisfied_or_reported(self):
        rows = heard()
        spec = dict(fix=[[NAME, 0.0, "罗西奥", "罗西欧"], [NAME, 4.5, "蛋挞", "蛋塔"], [NAME, 12.5, "点车", "电车"],
                         [NAME, 4.5, "买", "卖"], [NAME, 30.0, "山", "桥"]],
                    skip=[[NAME, 9.4, 12.0, "someone else speaking"]])
        (fixed,), report = correct([track(rows)], spec)
        self.assertEqual([r["text"] for r in fixed["rows"]],
                         ["我们到了河边的罗西欧广场", "买了两个蛋塔，又买了一杯咖啡", "", "然后我们坐电车上山"])
        self.assertEqual((report["applied"], report["satisfied"], report["skipped"]), (2, 1, 1))
        self.assertEqual([(c["at"], c["why"]) for c in report["conflicts"]],
                         [(4.5, "found 2 times"), (30.0, "no segment at this moment")])
        self.assertEqual(rows, heard())

    def test_a_correction_finds_its_place_in_another_recognisers_segments(self):
        other = [dict(start=0.0, end=9.2, text="我们到了河边的罗西奥广场买了两个蛋挞"),
                 dict(start=9.2, end=15.0, text="旁边有人在大声打电话然后我们坐点车上山")]
        spec = dict(fix=[[NAME, 0.0, "罗西奥", "罗西欧"], [NAME, 4.5, "蛋挞", "蛋塔"], [NAME, 12.5, "点车", "电车"]])
        (fixed,), report = correct([track(other)], spec)
        self.assertEqual((report["applied"], report["conflicts"]), (3, []))
        self.assertEqual(fixed["rows"][1]["text"], "旁边有人在大声打电话然后我们坐电车上山")

    def test_excluded_recordings_keep_their_number_and_unknown_names_stop(self):
        tracks = [track(heard()), dict(track(heard(), "work call.m4a"), id=2)]
        fixed, report = correct(tracks, dict(exclude={"work call.m4a": "not from the trip"},
                                             fix=[["work call.m4a", 0.0, "罗西奥", "罗西欧"]]))
        self.assertEqual([(t["id"], len(t["rows"]), t.get("excluded", False)) for t in fixed], [(1, 4, False), (2, 0, True)])
        self.assertEqual((report["excluded"], report["unused"], report["conflicts"]), (["work call.m4a"], 1, []))
        accented = [track(heard(), "Esta\u0303o.m4a")]
        self.assertEqual(correct(accented, dict(fix=[["Est\u00e3o.m4a", 0.0, "罗西奥", "罗西欧"]]))[1]["applied"], 1)
        with self.assertRaises(ValueError):
            correct(tracks, dict(fix=[["renamed.m4a", 0.0, "a", "b"]]))
        self.assertEqual(correct(tracks, None), (tracks, None))

    def test_two_recordings_with_one_file_name_are_named_by_their_identifiers(self):
        # Two phones each name a recording memo.m4a.
        a = dict(track(heard(), "phone-a/memo.m4a"), id=1, sha="a" * 64)
        b = dict(track(heard(), "phone-b/memo.m4a"), id=2, sha="b" * 64)
        with self.assertRaisesRegex(ValueError, "2 recordings are named memo.m4a: a{64}, b{64}. Name one by its SHA-256"):
            correct([a, b], dict(exclude={"memo.m4a": "not from the trip"}))
        fixed, report = correct([a, b], dict(exclude={"b" * 64: "not from the trip"}, fix=[["a" * 64, 0.0, "罗西奥", "罗西欧"]]))
        self.assertEqual([(t["id"], t.get("excluded", False)) for t in fixed], [(1, False), (2, True)])
        self.assertEqual((fixed[0]["rows"][0]["text"], report["applied"], report["excluded"]), ("我们到了河边的罗西欧广场", 1, ["memo.m4a"]))
        # The same bytes under two names are one recording, and either name finds it.
        one = dict(track(heard(), "phone-a/memo.m4a"), copies=[Path("phone-b/memo.m4a"), Path("phone-b/copy.m4a")])
        self.assertEqual(correct([one], dict(exclude={"memo.m4a": "not from the trip"}))[1]["excluded"], ["memo.m4a"])

    def test_another_recogniser_does_not_overwrite_a_transcript(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio, cache = Path(tmp) / "audio", Path(tmp) / "cache"
            audio.mkdir()
            (audio / "memo.wav").write_bytes(b"not really audio")
            sha = voice.digest(audio / "memo.wav")

            def recognizer(model, device, batch, language):
                return lambda path: dict(engine="test", model=Path(model).name, language=language, duration=1,
                                         segments=[dict(start=0, end=1, text=model)])
            with patch.object(voice, "recognizer", recognizer):
                voice.process(audio, cache, "large-v3", "cpu", 1, "zh")
                voice.process(audio, cache, "large-v3", "cpu", 1, "zh")
                voice.process(audio, cache, "small", "cpu", 1, "zh")
            files = {p.name: json.loads(p.read_text(encoding="utf8"))["segments"][0]["text"] for p in cache.iterdir()}
            self.assertEqual(files, {sha + ".private.json": "small", sha + ".large-v3-zh.private.json": "large-v3"})


def spoken(name, start, rows, number=1):
    return dict(id=number, path=Path(name), sha=name, start=start, duration=60,
                rows=[dict(start=a, end=b, text=t) for a, b, t in rows])


class Diary(unittest.TestCase):
    def test_paragraphs_add_marks_and_keep_every_word(self):
        rows = [dict(start=0, end=3, text="今天我们起得很早"), dict(start=3.2, end=6, text="然后去了湖边 风很大"),
                dict(start=14, end=17, text="晚上吃了面条,花了3.5欧")]
        self.assertEqual(paragraphs(rows), ["今天我们起得很早，然后去了湖边，风很大。", "晚上吃了面条，花了3.5欧。"])

        class Engine:
            def add_punctuation(self, text):
                return text.replace("起得很早", "起得很早！")
        self.assertEqual(paragraphs(rows[:2], Engine()), ["今天我们起得很早！然后去了湖边，风很大。"])

    def test_words_go_to_the_day_they_describe_or_the_day_they_were_recorded(self):
        tracks = [spoken("evening.m4a", datetime(2026, 6, 3, 21), [(0, 3, "今天我们起得很早"), (3.2, 6, "然后去了湖边")]),
                  spoken("night.m4a", datetime(2026, 6, 4, 0, 40),
                         [(1, 4, "回到酒店已经很晚了"), (4.2, 8, "昨天下飞机的时候下着小雨"), (8.4, 11, "明天要早起")], 2)]
        days, errors = compose(tracks, {})
        self.assertEqual(errors, [])
        self.assertEqual([(d["day"], [e["label"] for e in d["entries"]]) for d in days],
                         [("2026-06-03", ["6月3日 21:00 录", "6月4日 00:40 录"])])
        spec = dict(days={"2026-06-02": dict(passages=[["night.m4a", 4.2, 8]])},
                    marks=[["回到酒店已经很晚了。", "回到酒店，已经很晚了。"]])
        days, errors = compose(tracks, spec)
        self.assertEqual(errors, [])
        self.assertEqual([(d["day"], [(e["by"], e["rows"]) for e in d["entries"]]) for d in days],
                         [("2026-06-02", [("person", [1])]),
                          ("2026-06-03", [("rule", [0, 1]), ("rule", [0]), ("rule", [2])])])
        self.assertEqual(days[1]["entries"][1]["paragraphs"], ["回到酒店，已经很晚了。"])
        with self.assertRaises(ValueError):
            compose(tracks, dict(days={"2026-06-02": dict(passages=[["night.m4a", 4.2, 8], ["night.m4a", 1, 5]])}))
        with self.assertRaises(ValueError):
            compose(tracks, dict(marks=[["回到酒店已经很晚了。", "回到旅馆已经很晚了。"]]))
        twins = [dict(spoken("phone-a/memo.m4a", datetime(2026, 6, 3, 21), [(0, 3, "今天我们起得很早")]), sha="a" * 64),
                 dict(spoken("phone-b/memo.m4a", datetime(2026, 6, 3, 22), [(0, 3, "昨天下飞机的时候下着小雨")], 2), sha="b" * 64)]
        with self.assertRaisesRegex(ValueError, "Name one by its SHA-256"):
            compose(twins, dict(days={"2026-06-02": dict(passages=[["memo.m4a", 0, 3]])}))
        days, errors = compose(twins, dict(days={"2026-06-02": dict(passages=[["b" * 64, 0, 3]])}))
        self.assertEqual((errors, [(d["day"], [e["track"] for e in d["entries"]]) for d in days]),
                         ([], [("2026-06-02", [2]), ("2026-06-03", [1])]))
        undated = [dict(tracks[0], start=None)]
        self.assertEqual(compose(undated, {})[1], ["no recording time for evening.m4a"])

    def test_lines_keep_latin_words_whole_and_marks_off_the_line_start(self):
        text = "我们在Blue Harbour Market吃了午饭，味道很好。然后慢慢走回酒店（很近），路上买了Pastel de Nata。"
        press.fonts(text)
        for width in (60, 75, 90, 120):
            rows = wrap(text, 20, width, 10.2, press.length)
            self.assertEqual(letters("".join(rows)), letters(text))
            self.assertFalse([r for r in rows if r[0] in NO_START or r[-1] in "（"])
            self.assertEqual(sum(r.count("Market") + r.count("Pastel") + r.count("Nata") for r in rows), 3)

    def test_a_build_prints_every_word_once(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            roll, audio, cache = base / "photos", base / "audio", base / "cache"
            roll.mkdir()
            audio.mkdir()
            for n in range(12):
                tags = Image.Exif()
                tags[36867] = f"2025:02:09 14:{n*3:02d}:00"
                Image.new("RGB", (640, 480), (n * 19, 22, 85)).save(roll / f"photo{n}.jpg", exif=tags)
            clips = {"2025-02-09_2025-02-09 14-06-00.wav": [(1, 5, "今天第一次看到这么漂亮的花圆"),
                                                           (5.5, 9, "我们在Garden Cafe喝了咖啡 坐了很久"),
                                                           (20, 24, "门票一共花了12.5欧")],
                     "2025-02-10_2025-02-10 00-40-00.wav": [(1, 4, "回到酒店已经很晚了"), (4.2, 8, "昨天下飞机的时候下着小雨")]}
            for k, (name, rows) in enumerate(clips.items()):
                with wave.open(str(audio / name), "wb") as w:
                    w.setparams((1, 2, 8000, 0, "NONE", "none"))
                    w.writeframes(bytes(16000 * (30 + k)))
                voice.save(cache, voice.digest(audio / name),
                           dict(duration=30 + k, segments=[dict(start=a, end=b, text=t) for a, b, t in rows]))
            first, second = clips
            story = dict(words=dict(fix=[[first, 1, "花圆", "花园"]]), days={"2025-02-08": dict(events=["到达"])},
                         diary=dict(days={"2025-02-08": dict(passages=[[second, 4.2, 8]])}))
            (base / "story.json").write_text(json.dumps(story), encoding="utf8")
            args = ["book.py", "--lite", "--photos", str(roll), "--audio", str(audio), "--cache", str(cache),
                    "--story", str(base / "story.json"), "--out", str(base / "out"), "--title", "花园", "--city", "Garden"]
            with patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
                main()
            report = json.loads((base / "out" / "review.private.json").read_text())
            self.assertEqual(report["errors"], [])
            self.assertEqual(report["pages"] % 2, 0)
            self.assertEqual((report["words"]["applied"], report["words"]["conflicts"]), (1, []))
            self.assertEqual({k: report["diary"][k] for k in ("days", "pages", "entries", "segments", "placed_by_person")},
                             dict(days=2, pages=2, entries=3, segments=5, placed_by_person=1))
            days = json.loads((base / "out" / "diary.private.json").read_text())
            self.assertEqual([[e["paragraphs"] for e in d["entries"]] for d in days],
                             [[["昨天下飞机的时候下着小雨。"]],
                              [["今天第一次看到这么漂亮的花园，我们在Garden Cafe喝了咖啡，坐了很久。", "门票一共花了12.5欧。"],
                               ["回到酒店已经很晚了。"]]])
            from tripnotes import pdfio
            pdf = pdfio.open_pdf(base / "out" / "album.pdf")
            try:
                printed = "".join("".join(pdfio.text(pdf[i]).split()) for i in range(len(pdf)))
            finally:
                pdf.close()
            for phrase in ("昨天下飞机的时候下着小雨。", "门票一共花了12.5欧。", "GardenCafe喝了咖啡", "2月9日星期日", "到达"):
                self.assertIn(phrase, printed)
            self.assertNotIn("花圆", printed)
            del story["diary"]
            (base / "story.json").write_text(json.dumps(story), encoding="utf8")
            args[args.index(str(base / "out"))] = str(base / "plain")
            with patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
                main()
            self.assertNotIn("diary", json.loads((base / "plain" / "review.private.json").read_text()))


if __name__ == "__main__":
    unittest.main()
