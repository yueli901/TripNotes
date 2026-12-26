"""What the local photo review reads from a still apart from the models themselves: the share of each
kind it shows, how far each face turns from the camera, which member of the trip each face is, and what
it never reads of a face without recognition."""
from collections import Counter
import contextlib
import io
import json
from pathlib import Path
import re
from types import SimpleNamespace

import numpy as np
import pytest

from sycamo.insight import FEELINGS, KINDS, WEIGHTS, faces_marked, placed, shares, tally, travellers, turn

FACE = [.3, .2, .55, .5]


def test_every_kind_is_written_in_words_the_prompt_tokenizer_takes():
    prompts = [p for v in KINDS.values() for p in v]
    assert list(KINDS) == ["scenery", "people", "food", "things"] and len(set(prompts)) == len(prompts)
    assert all(re.fullmatch("[a-z ]+", p) for p in prompts)
    assert FEELINGS.index("happy") == 3 and len(FEELINGS) == 7


def test_the_shares_of_kinds_sum_to_one_and_follow_the_closest_prompt():
    count = sum(len(v) for v in KINDS.values())
    scores = np.full(count, .20)
    food = len(KINDS["scenery"]) + len(KINDS["people"])
    scores[food + 2] = .26
    got = shares(scores)
    assert list(got) == list(KINDS) and abs(sum(got.values()) - 1) < .002
    assert max(got, key=got.get) == "food" and got["food"] > .9
    # At CLIP's scale a cosine apart of .01 already gives a prompt e times the weight of another.
    scores[food + 2] = .21
    assert .12 < shares(scores)["food"] < .5


def test_a_face_turns_by_the_offset_of_its_nose_whatever_its_tilt():
    face = np.array([[40, 50], [60, 50], [50, 60], [43, 70], [57, 70]], float)
    assert abs(turn(face.ravel())) < 1e-9
    face[2, 0] = 54
    assert abs(turn(face.ravel()) - .2) < 1e-9
    a = np.radians(30)
    tilted = (face - face[2]) @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]) + [300, 200]
    assert abs(turn(tilted.ravel()) - .2) < 1e-9
    face[2, 0] = 46
    assert abs(turn(face.ravel()) + .2) < 1e-9


def test_a_mark_names_the_face_it_covers_by_more_than_half_and_no_other():
    faces = {1: [[.1, .1, .3, .3], [.5, .1, .7, .3]], 2: []}
    marks = {"1": [["a", [.11, .1, .31, .3]], [None, [.6, .1, .8, .3]]], "2": [["b", [.1, .1, .2, .2]]], "3": [["a", [0, 0, 1, 1]]]}
    on, off = placed(marks, faces)
    assert on == {(1, 0): "a"}
    assert off == [[1, None, [.6, .1, .8, .3]], [2, "b", [.1, .1, .2, .2]], [3, "a", [0, 0, 1, 1]]]


def test_each_face_is_the_member_whose_marked_faces_it_is_most_like():
    e = np.eye(4)

    def toward(v, w, cos):
        return cos * v + np.sqrt(1 - cos ** 2) * w

    results = {1: dict(faces=[[.1, .1, .3, .3], [.5, .5, .6, .6]]), 2: dict(faces=[[.1, .1, .3, .3]]),
               3: dict(faces=[[.2, .2, .3, .3], [.4, .4, .5, .5], [.6, .6, .7, .7]])}
    features = [(1, 0, e[0], True), (1, 1, e[1], False), (2, 0, toward(e[0], e[2], .6), False),
                (3, 0, toward(e[0], e[3], .4), True), (3, 1, toward(e[1], e[3], .2), False), (3, 2, e[0], True)]
    travellers(results, features, {"1": [["a", [.1, .1, .3, .3]], ["b", [.5, .5, .6, .6]]], "3": [[None, [.6, .6, .7, .7]]]})
    assert results[1]["members"] == [[0, "a", "marked", None], [1, "b", "marked", None]]
    assert results[2]["members"] == [[0, "a", "strict", .6]]
    # Under .363 a face is nobody's, and a face marked as nobody's stays so however like a member it is.
    assert results[3]["members"] == [[0, "a", "loose", .4], [2, None, "marked", None]]


def test_a_member_is_the_mean_of_the_faces_marked_as_theirs():
    e = np.eye(4)
    results = {1: dict(faces=[[0, 0, .2, .2], [.5, .5, .7, .7]]), 2: dict(faces=[[0, 0, .2, .2]])}
    features = [(1, 0, e[0], True), (1, 1, e[1], True), (2, 0, (e[0] + e[1]) / np.sqrt(2), False)]
    travellers(results, features, {"1": [["a", [0, 0, .2, .2]], ["a", [.5, .5, .7, .7]]]})
    assert results[2]["members"] == [[0, "a", "strict", 1.0]]


def test_a_mark_names_a_member_of_the_story_or_nobody():
    story = dict(members={"a": "Ana"}, faces={"3": [["a", [.1, .1, .2, .2]], [None, [.5, .5, .6, .6]]]})
    assert faces_marked(story) == story["faces"] and faces_marked({}) == {}
    with pytest.raises(ValueError, match="not among the members"):
        faces_marked(dict(story, faces={"3": [["b", [.1, .1, .2, .2]]]}))
    with pytest.raises(ValueError, match=r"not \[member, box\]"):
        faces_marked(dict(story, faces={"3": [["a", [.1, .1, .2]]]}))


def test_the_review_counts_how_faces_were_taken_and_the_marks_on_no_face():
    photos = [dict(number=1, faces=[[.1, .1, .3, .3]], members=[[0, "a", "marked", None]]),
              dict(number=2, faces=[[.1, .1, .3, .3], [.5, .5, .7, .7]], members=[[0, "a", "strict", .7], [1, "b", "loose", .4]]),
              dict(number=3)]
    story = dict(faces={"1": [["a", [.1, .1, .3, .3]]], "3": [["b", [.1, .1, .3, .3]]]})
    assert tally(photos, story) == (dict(marked=1, strict=1, loose=1, unplaced=1), [[3, "b", [.1, .1, .3, .3]]])


def test_the_board_lets_a_person_mark_each_face_for_a_member_or_nobody(tmp_path):
    from PIL import Image

    from sycamo.contact import board

    rows = [dict(number=n, name=f"{n}.jpg", file=f"{n}.jpg", sha256=f"h{n}", time=f"2026-06-03T1{n}:00:00", scene=1) for n in (1, 2)]
    rows[0].update(faces=[[.1, .1, .3, .3]], members=[[0, "a", "loose", .41]])
    for r in rows:
        Image.new("RGB", (64, 48), (40 * r["number"], 90, 120)).save(tmp_path / f"{r['number']:04d}.jpg")
    board(rows, tmp_path, tmp_path, dict(members={"a": "Ana", "b": "Ben"}))
    page = (tmp_path / "review.html").read_text(encoding="utf8")
    tiles = page.split("<figure ")[1:]
    assert ["<button>人脸</button>" in t for t in tiles] == [True, False]
    assert 'data-faces="[[0.1, 0.1, 0.3, 0.3]]" data-who="[[0, &quot;a&quot;, &quot;loose&quot;, 0.41]]"' in tiles[0]
    for phrase in ("function cycle(card,j)", "story.faces[n]=marks", "方向要等 make 转过来再标", "点一张脸，依次标成每位旅伴、不是旅伴，再点回到自动"):
        assert phrase in page
    board(rows, tmp_path, tmp_path, {})
    assert "<button>人脸</button>" not in (tmp_path / "review.html").read_text(encoding="utf8")


def test_only_large_clear_faces_count_as_coming_back(tmp_path):
    from unittest.mock import patch

    from sycamo.insight import inspect

    class Judge:
        """One face alike in every still, large and clear in the first four and small in the last four."""
        def __init__(self, folder, recognition=True):
            pass

        def __call__(self, path, image=True):
            found = dict(topics={}, aesthetic=5.0, kinds={}, faces=[[.1, .1, .3, .3]], looks=[])
            return found, [(0, np.full(4, .5), int(path.stem) <= 4)]

    rows = [dict(number=n, file=f"{n}.jpg", sha256=f"h{n}", clock="original", time=f"2026-06-03T{4 + 2 * n:02}:00:00") for n in range(1, 9)]
    with patch("sycamo.insight.Judge", Judge):
        inspect(rows, tmp_path, tmp_path / "models")
    assert [r.get("recurring") for r in rows] == [[0]] * 4 + [None] * 4


def taken(folder, count=5):
    """Photographs two hours apart, each of its own colour, written once, and their rows afresh at each call."""
    from PIL import Image

    if not folder.is_dir():
        folder.mkdir()
        for n in range(1, count + 1):
            tags = Image.Exif()
            tags[36867] = f"2026:06:03 {6 + 2 * n:02}:00:00"
            Image.new("RGB", (640, 480), (40 * n, 90, 60)).save(folder / f"{n}.jpg", exif=tags)
    return [dict(number=n, file=f"{n}.jpg", sha256=f"h{n}", clock="original", time=f"2026-06-03T{6 + 2 * n:02}:00:00")
            for n in range(1, count + 1)]


@contextlib.contextmanager
def judged(made):
    """The review's own Judge over stand-ins for its weights, counting in made each face model it makes and
    each time one runs. CLIP and the aesthetic head give fixed numbers, YuNet finds one large clear face in
    every still, SFace gives that face the same features in every still and the expression net reads it as happy."""
    from unittest.mock import patch

    class Detector:
        def setInputSize(self, size):
            self.size = size

        def detect(self, frame):
            made["detections"] += 1
            w, h = self.size
            x, y, a, b = FACE[0] * w, FACE[1] * h, (FACE[2] - FACE[0]) * w, (FACE[3] - FACE[1]) * h
            points = [x + .3 * a, y + .4 * b, x + .7 * a, y + .4 * b, x + .5 * a, y + .6 * b, x + .35 * a, y + .8 * b, x + .65 * a, y + .8 * b]
            return 1, np.array([[x, y, a, b, *points, .95]], np.float32)

    class Recognizer:
        def alignCrop(self, frame, box):
            return np.zeros((112, 112, 3), np.uint8)

        def feature(self, aligned):
            made["features"] += 1
            return np.ones((1, 128), np.float32)

    class Expressions:
        def setInput(self, blob):
            pass

        def forward(self, name):
            made["expressions"] += 1
            return np.array([[0, 0, 0, 4, 0, 0, 0]], np.float32)

    class Session:
        def __init__(self, path):
            pass

        def run(self, names, feeds):
            n = len(feeds.get("input_ids", [None]))
            return [np.random.default_rng(n).normal(size=(n, 512)).astype(np.float32)]

    class Archive:
        def __init__(self, path):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *raised):
            return False

        def read(self, name):
            return np.full(512 if name.endswith("0") else 1, .01, "<f4").tobytes()

    def one(name, model):
        made[name] += 1
        return model

    with patch("sycamo.insight.models", lambda folder: {name: Path(folder) / name for name in WEIGHTS}), \
            patch("sycamo.insight.ZipFile", Archive), patch("sycamo.insight.session", Session), \
            patch("sycamo.insight.tokens", lambda path, phrases: np.zeros((len(phrases), 77), np.int64)), \
            patch("cv2.FaceDetectorYN", SimpleNamespace(create=lambda *given: one("YuNet", Detector()))), \
            patch("cv2.FaceRecognizerSF", SimpleNamespace(create=lambda *given: one("SFace", Recognizer()))), \
            patch("cv2.dnn.readNet", lambda *given: one("expression net", Expressions())), \
            patch("cv2.setNumThreads", lambda n: None):
        yield


def test_without_recognition_a_still_keeps_where_its_faces_are_and_nothing_tells_them_apart(tmp_path):
    from sycamo.insight import Judge, inspect

    folder, made, marks = tmp_path / "stills", Counter(), {"1": [["a", FACE]]}
    rows = taken(folder)
    with judged(made):
        found, features = Judge(tmp_path / "models", recognition=False)(folder / "1.jpg")
        inspect(rows, folder, tmp_path / "models", marks=marks, recognition=False)
    assert (found["faces"], features, "looks" in found) == ([FACE], [], False)
    # SFace and the expression net are never made, so no feature or expression of a face exists even in memory.
    assert made == Counter({"YuNet": 2, "detections": 6})
    assert all(r["faces"] == [FACE] and {"topics", "aesthetic", "kinds"} <= set(r) for r in rows)
    assert not any({"looks", "recurring", "members"} & set(r) for r in rows)
    # By default the same stills give the expressions of each face, the faces that come back and the members.
    made.clear()
    rows = taken(folder)
    with judged(made):
        inspect(rows, folder, tmp_path / "models", marks=marks)
    assert made == Counter({"YuNet": 1, "SFace": 1, "expression net": 1, "detections": 5, "features": 5, "expressions": 5})
    assert [r["faces"] for r in rows] == [[FACE]] * 5 and [r["recurring"] for r in rows] == [[0]] * 5
    assert [r["members"] for r in rows] == [[[0, "a", "marked", None]]] + [[[0, "a", "strict", 1.0]]] * 4
    assert all(len(r["looks"]) == 1 and int(np.argmax(r["looks"][0]["feelings"])) == FEELINGS.index("happy") for r in rows)


def test_a_review_with_recognition_is_never_served_to_one_without_it_nor_the_reverse(tmp_path):
    from sycamo.insight import inspect
    from sycamo.store import Store

    folder, made, marks = tmp_path / "stills", Counter(), {"1": [["a", FACE]]}

    def reviewed(recognition, store=None, cache=None):
        rows = taken(folder)
        with judged(made):
            inspect(rows, folder, tmp_path / "models", cache, store, marks, recognition)
        ran = dict(detections=made["detections"], features=made["features"])
        made.clear()
        return rows, ran, store and store.counts()["insights"]

    def told(rows):
        return [sorted({"looks", "recurring", "members"} & set(r)) for r in rows]

    shelves = tmp_path / "store"
    seen, ran, kept = reviewed(True, Store(shelves))
    assert (told(seen), ran, kept) == ([["looks", "members", "recurring"]] * 5, dict(detections=5, features=5), dict(found=0, kept=6))
    blind, ran, kept = reviewed(False, Store(shelves))
    assert (told(blind), ran, kept) == ([[]] * 5, dict(detections=5, features=0), dict(found=0, kept=6))
    assert [r["faces"] for r in blind] == [[FACE]] * 5
    [shelf] = (shelves / "insights").iterdir()
    entries = [json.loads(p.read_text()) for p in shelf.iterdir()]
    assert sorted(tuple(e) for e in entries) == [("results",)] + [("topics", "aesthetic", "kinds", "faces", "described")] * 5
    assert all(e.get("described", []) == [] for e in entries)
    assert reviewed(False, Store(shelves)) == (blind, dict(detections=0, features=0), dict(found=1, kept=0))
    assert reviewed(True, Store(shelves)) == (seen, dict(detections=5, features=5), dict(found=0, kept=6))
    # Nor is the cache of the whole trip read across the switch.
    cache = tmp_path / "insights.private.json"
    assert reviewed(True, cache=cache)[0] == seen
    assert reviewed(False, cache=cache)[:2] == (blind, dict(detections=5, features=0))
    assert reviewed(True, cache=cache)[:2] == (seen, dict(detections=5, features=5))
    assert reviewed(True, cache=cache)[:2] == (seen, dict(detections=0, features=0))


def test_a_project_built_without_recognition_keeps_it_for_its_later_scans_and_days(tmp_path):
    from sycamo import project
    from sycamo.book import main as book
    from sycamo.cli import main as command

    photos, root, story, made = tmp_path / "photos", tmp_path / "project", tmp_path / "story.json", Counter()
    taken(photos)
    story.write_text(json.dumps(dict(members={"a": "Ana"}, theme="catalogue", faces={"1": [["a", FACE]]})), encoding="utf8")
    with judged(made), contextlib.redirect_stdout(io.StringIO()):
        book(["--photos", str(photos), "--story", str(story), "--lite", "--insights", str(tmp_path / "models"), "--disable", "recognition",
              "--title", "海边", "--city", "Coast", "--project", str(root), "--prepare"])
        project.run(root, "prepare")
        command(["day", str(root), "2026-06-03", "--disable", "video", "--disable", "live", "--disable", "looks"])
    assert project.settings(root)["disable"] == ["recognition"]
    # The later prepare and the day take the scan without recognition from the store and the cache, and a scan with it would make SFace.
    assert made == Counter({"YuNet": 1, "detections": 5})
    scan = json.loads((root / "work" / "stills" / "insights.private.json").read_text(encoding="utf8"))["results"]
    assert len(scan) == 5 and all(r["faces"] == [FACE] and not {"looks", "recurring", "members"} & set(r) for r in scan.values())
    day = json.loads((root / "days" / "2026-06-03" / "day.private.json").read_text(encoding="utf8"))
    assert day["picks"] and all(p["recurring"] == [] and "travellers" not in p for p in day["picks"])
