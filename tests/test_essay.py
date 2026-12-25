import numpy as np

from tripnotes.essay import change, order, scale, swapped


def pick(number, clock, kind, topic, people=(), lead=False):
    return dict(number=number, time=f"2026-06-03T{clock}:00", kind=kind, topic=topic, people=[list(b) for b in people],
                lead=lead)


def numbers(picks, vectors=None):
    return [p["number"] for p in order(picks, vectors)[0]]


def day():
    return [pick(1, "09:00", "food", "coffee"), pick(2, "09:30", "food", "dessert"),
            pick(3, "10:00", "people", "portrait", [(.2, .1, .8, .9, .9)], lead=True),
            pick(4, "11:00", "scenery", "view"), pick(5, "12:00", "things", "books"),
            pick(6, "17:00", "people", "sunset", [(.4, .4, .5, .6, .8)])]


def test_the_lead_opens_and_the_last_view_or_dusk_ends_the_essay():
    ordered, trace = order(day())
    assert ordered[0]["number"] == 3 and ordered[-1]["number"] == 6
    assert (trace["rule"], trace["lead"], trace["ending"]) == ("essay", 3, 6)
    assert sorted(trace["order"]) == [1, 2, 3, 4, 5, 6] and trace["order"] == [p["number"] for p in ordered]
    views = [pick(1, "09:00", "scenery", "view"), pick(2, "10:00", "people", "portrait", lead=True),
             pick(3, "11:00", "scenery", "bridge"), pick(4, "12:00", "food", "coffee")]
    assert numbers(views)[-1] == 3


def test_the_middle_changes_most_from_one_picture_to_the_next():
    ordered, trace = order(day())
    assert [p["number"] for p in ordered] == [3, 1, 4, 2, 5, 6]
    assert numbers(list(reversed(day()))) == [3, 1, 4, 2, 5, 6]
    assert trace["change"] > trace["taken"]
    assert trace["change"] == round(sum(trace["changes"]), 3)


def test_of_orders_that_change_as_much_the_one_with_fewest_pairs_swapped_is_kept():
    picks = [pick(1, "09:00", "people", "portrait", [(0, 0, .5, 1, .9)], lead=True),
             pick(2, "10:00", "food", "coffee", [(0, 0, .3, 1, .9)]), pick(3, "11:00", "food", "coffee", [(0, 0, .1, 1, .9)]),
             pick(4, "12:00", "things", "paper"), pick(5, "13:00", "people", "crowd", [(0, 0, .2, 1, .9)])]
    assert numbers(picks) == [1, 4, 2, 5, 3]
    assert swapped([1, 4, 2, 5, 3]) == 3 and swapped([1, 3, 5, 4, 2]) == 4
    plain = [pick(1, "09:00", "people", "portrait", [(0, 0, 1, 1, .9)], lead=True), pick(2, "10:00", "food", "coffee"),
             pick(3, "11:00", "food", "coffee"), pick(4, "12:00", "food", "coffee")]
    assert numbers(plain) == [1, 2, 3, 4]


def test_a_change_of_topic_parts_two_pictures_of_one_kind():
    picks = [pick(1, "09:00", "people", "portrait", lead=True), pick(2, "10:00", "food", "coffee"),
             pick(3, "11:00", "food", "coffee"), pick(4, "12:00", "food", "dessert")]
    assert numbers(picks) == [1, 2, 4, 3]


def test_likeness_parts_two_pictures_that_look_alike():
    picks = [pick(1, "09:00", "people", "portrait", lead=True), pick(2, "10:00", "food", "coffee"),
             pick(3, "11:00", "food", "coffee"), pick(4, "12:00", "food", "coffee")]
    a, b = np.array([1.0, 0.0]), np.array([0.0, 1.0])
    assert numbers(picks, {1: a, 2: a, 3: a, 4: b}) == [1, 2, 4, 3]
    assert change(picks[1], picks[2], {2: a, 3: a}) == 0 and change(picks[1], picks[2], {2: a, 3: b}) == 1
    assert change(picks[1], picks[2], {2: a, 3: -a}) == 1 and change(picks[1], picks[2], {2: a}) == 0


def test_a_day_without_a_lead_keeps_the_order_taken_and_one_without_an_ending_leaves_it_out():
    picks = [p for p in day() if p["number"] != 3]
    ordered, trace = order(picks)
    assert [p["number"] for p in ordered] == [1, 2, 4, 5, 6]
    assert trace == dict(rule="time", reason="no pick leads the day", order=[1, 2, 4, 5, 6])
    plain = [pick(1, "09:00", "food", "coffee"), pick(2, "10:00", "people", "portrait", lead=True), pick(3, "11:00", "things", "books")]
    ordered, trace = order(plain)
    assert trace["ending"] is None and ordered[0]["number"] == 2 and len(ordered) == 3
    assert numbers([pick(1, "09:00", "scenery", "view"), pick(2, "10:00", "people", "portrait", lead=True)]) == [2, 1]
    assert numbers([pick(1, "09:00", "people", "portrait", lead=True)]) == [1]


def test_shot_scale_is_the_share_of_the_largest_person():
    assert scale(dict(people=[[0, 0, .5, .5, .9], [0, 0, .2, .2, .9]])) == .25 and scale(dict(people=[])) == 0
