"""What the local photo review reads from a still apart from the models themselves: the share of each
kind it shows and how far each face turns from the camera."""
import re

import numpy as np

from tripnotes.insight import FEELINGS, KINDS, shares, turn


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
