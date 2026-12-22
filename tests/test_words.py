from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tripnotes import voice
from tripnotes.words import correct

NAME = "evening recap.m4a"


def track(rows, name=NAME):
    return dict(id=1, path=Path(name), sha="s", start=datetime(2026, 6, 3, 22), duration=60, rows=rows)


def heard():
    return [dict(start=0.0, end=4.2, text="我们到了河边的罗西奥广场"),
            dict(start=4.5, end=9.0, text="買了兩個蛋挞，又買了一杯咖啡"),
            dict(start=9.4, end=12.0, text="广播里说请系好安全带"),
            dict(start=12.5, end=15.0, text="然后我们坐电车上山")]


class Words(unittest.TestCase):
    def test_a_correction_is_applied_satisfied_or_reported(self):
        rows = heard()
        spec = dict(fix=[[NAME, 0.0, "罗西奥", "罗西欧"], [NAME, 4.5, "蛋挞", "蛋塔"], [NAME, 12.5, "点车", "电车"],
                         [NAME, 4.5, "买", "卖"], [NAME, 30.0, "山", "桥"]],
                    skip=[[NAME, 9.4, 12.0, "announcement"]])
        (fixed,), report = correct([track(rows)], spec)
        self.assertEqual([r["text"] for r in fixed["rows"]],
                         ["我们到了河边的罗西欧广场", "买了两个蛋塔，又买了一杯咖啡", "", "然后我们坐电车上山"])
        self.assertEqual((report["applied"], report["satisfied"], report["skipped"]), (2, 1, 1))
        self.assertEqual([(c["at"], c["why"]) for c in report["conflicts"]],
                         [(4.5, "found 2 times"), (30.0, "no segment at this moment")])
        self.assertEqual(rows, heard())

    def test_a_correction_finds_its_place_in_another_recognisers_segments(self):
        other = [dict(start=0.0, end=9.2, text="我们到了河边的罗西奥广场买了两个蛋挞"),
                 dict(start=9.2, end=15.0, text="广播里说请系好安全带然后我们坐点车上山")]
        spec = dict(fix=[[NAME, 0.0, "罗西奥", "罗西欧"], [NAME, 4.5, "蛋挞", "蛋塔"], [NAME, 12.5, "点车", "电车"]])
        (fixed,), report = correct([track(other)], spec)
        self.assertEqual((report["applied"], report["conflicts"]), (3, []))
        self.assertEqual(fixed["rows"][1]["text"], "广播里说请系好安全带然后我们坐电车上山")

    def test_excluded_recordings_keep_their_number_and_unknown_names_stop(self):
        tracks = [track(heard()), dict(track(heard(), "work call.m4a"), id=2)]
        fixed, report = correct(tracks, dict(exclude={"work call.m4a": "not from the trip"}))
        self.assertEqual([(t["id"], len(t["rows"]), t.get("excluded", False)) for t in fixed], [(1, 4, False), (2, 0, True)])
        self.assertEqual(report["excluded"], ["work call.m4a"])
        with self.assertRaises(ValueError):
            correct(tracks, dict(fix=[["renamed.m4a", 0.0, "a", "b"]]))
        self.assertEqual(correct(tracks, None), (tracks, None))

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


if __name__ == "__main__":
    unittest.main()
