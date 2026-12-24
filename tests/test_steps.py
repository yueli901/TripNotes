"""Every step declares what it adds, and one command prints every score."""
import contextlib
import io
import json
import sys
from unittest.mock import patch

from PIL import Image

from tripnotes import project
from tripnotes.book import main
from tripnotes.cli import main as command
from tripnotes.scores import card, cost, value
from tripnotes.steps import STEPS, Watch, undeclared


def photo(path, minute):
    tags = Image.Exif()
    tags[36867] = f"2026:03:12 14:{minute:02}:00"
    Image.new("RGB", (324, 243), (30 + 40 * minute % 180, 70, 110)).save(path, exif=tags)


def test_a_watch_gives_each_step_its_time_and_the_fields_it_added():
    watch = Watch()
    rows = [dict(number=1, name="a.jpg")]
    watch.load(rows=[dict(number=1)])
    watch.lap("inventory", rows=rows)
    rows[0]["scene"] = 1
    watch.lap("selection", rows=rows, pages=[dict(kind="cover")])
    build, steps = watch.report("cold")
    adds = {s["name"]: s["adds"] for s in steps}
    assert (adds["inventory"], adds["selection"], adds["scan"]) == (dict(rows=["name"]), dict(rows=["scene"], pages=["kind"]), {})
    assert [s["name"] for s in steps] == [s["name"] for s in STEPS]
    assert build["kind"] == "cold" and build["peak_memory"] > 2**20 and build["cores"] >= 1


def test_what_no_step_declares_is_named():
    review = dict(pages=3, steps=[dict(name="scan", seconds=1.0, adds=dict(rows=["file", "colour"]))], novel=1)
    tables = dict(rows=[dict(file="0001.jpg", colour="red")])
    files = ["album.pdf", "stills/0001.jpg", "scenes/01_2026-03-12T14-02/compare-01.jpg", "notes.txt"]
    assert undeclared(review, tables, files) == ["scan adds rows.colour", "rows.colour", "file notes.txt", "review.novel"]


def test_a_score_reads_a_count_a_tally_and_a_sum():
    review = dict(pages=12, times=dict(original=5, zone=2), stops=dict(stops=3, names=dict(person=1, proposed=2)), errors=[])
    paths = ("pages", "times.original+digitized+zone", "times.outlier", "stops.names.unnamed", "stops.stops", "diary.days", "errors")
    assert [value(review, p) for p in paths] == [12, 7, 0, 0, 3, None, []]


def test_one_command_prints_every_score_of_a_project(tmp_path):
    folder, root = tmp_path / "photos", tmp_path / "project"
    folder.mkdir()
    for n in range(1, 5):
        photo(folder / f"{n}.jpg", 2 * n)
    args = ["book.py", "--lite", "--project", str(root), "--photos", str(folder), "--title", "花园", "--city", "Garden"]
    with contextlib.redirect_stdout(io.StringIO()):
        with patch.object(sys, "argv", args):
            main()
    lines, odd = card(root)
    assert odd == [] and lines[2] == "Checks      passed" and ", cold build, " in lines[1]
    assert [line.split("  ·  ")[0].split()[-1] for line in lines if "  ·  " in line] == [s["name"] for s in STEPS]
    later = "\n".join(lines[lines.index("Budget, for a machine with 4 cores, 8 GB of memory and no GPU"):])
    assert "4 photographs" in later and later.count("not measured") == 6
    with contextlib.redirect_stdout(io.StringIO()):
        project.run(root, "reflow")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        command(["scorecard", str(root)])
    printed = out.getvalue()
    assert printed.startswith(f"Scorecard   {root / 'book'}") and ", reflow build, " in printed
    # A reflow of what the build before it read follows no edit, so the rebuild after one edit is still not measured.
    assert printed.count("not measured") == 6 and "every field, file and number of this build is declared" in printed
    review = root / "book" / "review.private.json"
    older = json.loads(review.read_text(encoding="utf8"))
    older["steps"] = [s for s in older["steps"] if s["name"] != "doubts"]
    del older["doubts"]
    review.write_text(json.dumps(older), encoding="utf8")
    lines, odd = card(root)
    at = next(i for i, line in enumerate(lines) if line.endswith("doubts  ·  not run in this build"))
    assert odd == [] and lines[at + 2].split()[-1] == "-"


def test_a_make_that_finds_one_new_day_is_the_added_day_of_the_budget(tmp_path):
    folder, root = tmp_path / "photos", tmp_path / "project"
    folder.mkdir()
    for n in range(1, 4):
        photo(folder / f"{n}.jpg", 2 * n)
    args = ["book.py", "--lite", "--project", str(root), "--photos", str(folder), "--title", "花园", "--city", "Garden"]
    with contextlib.redirect_stdout(io.StringIO()):
        with patch.object(sys, "argv", args):
            main()
        project.run(root, "make")

    def budget():
        lines, odd = card(root)
        assert odd == []
        return lines[1], {line[6:64].strip(): line[64:] for line in lines[lines.index("Budget, for a machine with 4 cores, 8 GB of memory and no GPU") + 1:][:4]}
    review = root / "book" / "review.private.json"
    warm = json.loads(review.read_text(encoding="utf8"))
    built, lines = budget()
    assert ", warm build, " in built and warm["store"]["developed"]["kept"] == 0 < warm["store"]["developed"]["found"]
    # A make that read what the build before it read follows no edit.
    assert (lines["rebuild after one edit"], lines["one added day, 10 min at most"]) == ("not measured", "not measured")
    edit = tmp_path / "edit.json"
    edit.write_text(json.dumps({"develop": {"2": {"tone": False}}}), encoding="utf8")
    with contextlib.redirect_stdout(io.StringIO()):
        project.run(root, "make", edit)
    edited = json.loads(review.read_text(encoding="utf8"))
    built, lines = budget()
    assert edited["build"]["revision"] != warm["build"]["revision"]
    assert (lines["rebuild after one edit"], lines["one added day, 10 min at most"]) == (cost(edited["build"], True), "not measured")
    edited["store"]["stills"] = dict(found=3, kept=1, new_days=1)
    review.write_text(json.dumps(edited), encoding="utf8")
    built, lines = budget()
    assert (lines["rebuild after one edit"], lines["one added day, 10 min at most"]) == ("not measured", cost(edited["build"], True))
