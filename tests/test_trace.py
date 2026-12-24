"""Every photograph of a build has a trace: what each step decided about it, where it stands in the book,
which key changes each decision, and what changed since the last edition."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from tripnotes import project
from tripnotes.book import main
from tripnotes.scores import card
from tripnotes.trace import carrier, said


def photo(path, minute, shade):
    tags = Image.Exif()
    tags[36867] = f"2026:03:12 14:{minute:02}:00"
    Image.new("RGB", (324, 243), (28 + shade * 40, 21 + shade * 33, 65 + shade * 20)).save(path, exif=tags)


class Trace(unittest.TestCase):
    def test_a_carrier_at_a_moment_and_what_the_story_says_of_one_photograph(self):
        spans = [{"who": "traveller-a", "from": None, "to": "2026-03-12T12:00:00"}, {"who": "traveller-b", "from": "2026-03-12T12:00:00", "to": None}]
        self.assertEqual([carrier(spans, t) for t in ("2026-03-12T11:59:59", "2026-03-12T12:00:00", None)], ["traveller-a", "traveller-b", None])
        self.assertIsNone(carrier(None, "2026-03-12T12:00:00"))
        story = dict(keep=[3], lead=[3], omit={"2": "blurred"}, rotate={"3": 90}, cover=3, repeats={"4": 3}, develop={"3": dict(tone=False)},
                     food={"3": False}, chapters=[dict(title="一", **{"from": 1}), dict(title="二", **{"from": 3})])
        self.assertEqual(said(story, 3), dict(keep=True, lead=True, rotate=90, develop=dict(tone=False), food=False, cover=True, chapters=2))
        self.assertEqual((said(story, 2), said(story, 4), said(story, 5)), (dict(omit="blurred"), dict(repeats=3), {}))
        self.assertEqual(said(dict(times={"5": "2026-03-12T21:30"}), 5), dict(times="2026-03-12T21:30"))

    def test_the_trace_follows_each_photograph_through_the_builds_of_a_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            folder, root = base / "photos", base / "project"
            folder.mkdir()
            for n in range(1, 7):
                photo(folder / f"{n}.jpg", 2 * n, n)
            carriers = dict(photos=[{"who": "traveller-a", "to": "2026-03-12T14:07:00"}, {"who": "traveller-b", "from": "2026-03-12T14:07:00"}])
            (base / "story.json").write_text(json.dumps(dict(carriers=carriers)))
            args = ["book.py", "--lite", "--project", str(root), "--photos", str(folder), "--story", str(base / "story.json"),
                    "--title", "花园", "--city", "Garden"]

            def traced():
                found = json.loads((root / "book/record/trace.private.json").read_text())
                review = json.loads((root / "book/review.private.json").read_text())
                self.assertEqual((found["revision"], len(found["photographs"])), (review["build"]["revision"], review["traced"]["photographs"]))
                return found, {e["name"]: e for e in found["photographs"]}, review["traced"]

            def board():
                page = (root / "book/review.html").read_text()
                self.assertEqual((page.count("const trace=null;"), page.count("<button>为什么</button>")), (0, len(found["photographs"])))
                start = page.index("<script>const trace=") + len("<script>const trace=")
                return json.loads(page[start:page.index(";</script>", start)])
            with contextlib.redirect_stdout(io.StringIO()):
                with patch.object(sys, "argv", args):
                    main()
                found, by_name, counted = traced()
                self.assertEqual((found["last"], found["gone"], counted), (None, [], dict(photographs=6, changed=0, new=0, gone=0)))
                first = found["revision"]
                self.assertEqual([e["number"] for e in found["photographs"]], [1, 2, 3, 4, 5, 6])
                self.assertEqual([e["sources"][0]["carrier"] for e in found["photographs"]], ["traveller-a"] * 3 + ["traveller-b"] * 3)
                printed = [e for e in found["photographs"] if e["outcome"] == "printed"]
                self.assertTrue(printed)
                for e in printed:
                    self.assertTrue(e["place"]["page"] and e["place"]["kind"] and len(e["place"]["frame"]) == 4)
                    self.assertEqual(list(e["steps"])[:2], ["inventory", "scan"])
                    self.assertIn("placement", e["steps"]["render"])
                    self.assertIn("scene", e["steps"]["selection"])
                self.assertEqual((found["keys"]["stop"], found["keys"]["frame"], found["keys"]["page"]), (None, None, ["beside"]))
                self.assertEqual((found["keys"]["rotation"], found["keys"]["time"]), (["rotate"], ["times"]))
                self.assertEqual({e["changed"] for e in found["photographs"]}, {None})
                seen = board()
                self.assertEqual(seen["keys"], found["keys"])
                self.assertEqual({int(n): (s["outcome"], s["page"], s["scene"], s["changed"]) for n, s in seen["photographs"].items()},
                                 {e["number"]: (e["outcome"], e["place"]["page"], e["place"]["scene"], None) for e in found["photographs"]})
                # A person turns one photograph, takes another out and switches off the tone of a third.
                story = json.loads((root / "story.private.json").read_text())
                story.update(rotate={"2": 90}, omit={"3": "blurred"}, develop={"4": dict(tone=False)})
                (root / "story.private.json").write_text(json.dumps(story))
                project.run(root, "make")
                found, by_name, counted = traced()
                self.assertEqual(found["last"], first)
                self.assertEqual({n: e["story"] for n, e in by_name.items() if e["story"]},
                                 {"2.jpg": dict(rotate=90), "3.jpg": dict(omit="blurred"), "4.jpg": dict(develop=dict(tone=False))})
                self.assertEqual({n for n, e in by_name.items() if "story" in e["changed"]}, {"2.jpg", "3.jpg", "4.jpg"})
                self.assertIn("steps.scan", by_name["2.jpg"]["changed"])
                self.assertEqual((by_name["3.jpg"]["outcome"], by_name["3.jpg"]["place"]["printed"]), ("omitted", False))
                self.assertIn("outcome", by_name["3.jpg"]["changed"])
                if by_name["4.jpg"]["outcome"] == "printed":
                    self.assertIn("steps.develop", by_name["4.jpg"]["changed"])
                self.assertEqual(counted["photographs"], 6)
                seen = board()["photographs"]
                two, three = seen[str(by_name["2.jpg"]["number"])], seen[str(by_name["3.jpg"]["number"])]
                self.assertEqual((two["turn"], two["said"], three["outcome"], three["why"], three["said"], three["page"]),
                                 (90, ["rotate"], "omitted", "blurred", ["omit"], None))
                self.assertIn("outcome", three["changed"])
                # A new photograph arrives, and one is gone. A reflow takes the earlier steps from the work folder.
                photo(folder / "7.jpg", 15, 0)
                (folder / "1.jpg").unlink()
                project.run(root, "make")
                found, by_name, counted = traced()
                self.assertEqual((by_name["7.jpg"]["changed"], [g["name"] for g in found["gone"]], counted["new"], counted["gone"]),
                                 ("new", ["1.jpg"], 1, 1))
                self.assertEqual(board()["photographs"][str(by_name["7.jpg"]["number"])]["changed"], "new")
                project.run(root, "reflow")
                again, by_name, counted = traced()
                self.assertEqual(counted, dict(photographs=6, changed=0, new=0, gone=0))
                self.assertEqual([s["changed"] for s in board()["photographs"].values()], [[]] * 6)
                self.assertEqual([e["steps"] for e in again["photographs"]], [e["steps"] for e in found["photographs"]])
                self.assertEqual(card(root)[1], [])


if __name__ == "__main__":
    unittest.main()
