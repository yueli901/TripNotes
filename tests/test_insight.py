"""What the local photo review reads from a still apart from the models themselves: the share of each
kind it shows, how far each face turns from the camera, and which member of the trip each face is."""
import re

import numpy as np
import pytest

from tripnotes.insight import FEELINGS, KINDS, faces_marked, placed, shares, tally, travellers, turn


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

    from tripnotes.contact import board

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

    from tripnotes.insight import inspect

    class Judge:
        """One face alike in every still, large and clear in the first four and small in the last four."""
        def __init__(self, folder):
            pass

        def __call__(self, path, image=True):
            found = dict(topics={}, aesthetic=5.0, kinds={}, faces=[[.1, .1, .3, .3]], looks=[])
            return found, [(0, np.full(4, .5), int(path.stem) <= 4)]

    rows = [dict(number=n, file=f"{n}.jpg", sha256=f"h{n}", clock="original", time=f"2026-06-03T{4 + 2 * n:02}:00:00") for n in range(1, 9)]
    with patch("tripnotes.insight.Judge", Judge):
        inspect(rows, tmp_path, tmp_path / "models")
    assert [r.get("recurring") for r in rows] == [[0]] * 4 + [None] * 4
