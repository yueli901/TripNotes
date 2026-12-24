"""A build lists what it is unsure of and asks a person at most three questions a day."""
import json

from PIL import Image

from tripnotes.contact import board
from tripnotes.curate import metres
from tripnotes.doubts import counts, questions

DAY, NEXT = "2026-06-03", "2026-06-04"


def stop(day, name, named, *proposals, order=1, chapter=1):
    return dict(day=day, name=name, named=named, proposals=list(proposals), order=order, chapter=chapter,
                centre=[38.7 + (day == NEXT) / 10, -9.15 + order / 100], start=day + "T10:00:00", end=day + "T10:40:00")


def near(name, metres, kind="landmark", close=True):
    return dict(name=name, metres=metres, kind=kind, close=close, also=[])


def shot(number, day, stop=None, doubt=None, lean=90):
    turn = dict(ccw=0, suggested=lean, confidence=doubt, review=True) if doubt else dict(ccw=0, review=False)
    return dict(number=number, name=f"{number}.jpg", day=day, stop=stop, rotation=turn, time=day + "T10:00:00")


def trip():
    halts = [stop(DAY, "老码头", "person"),
             stop(DAY, "", "unnamed", order=2),
             stop(DAY, "Mercado Azul", "proposed", near("Mercado Azul", 40), near("Praia Clara", 120), order=3),
             stop(DAY, "Vila Nova", "proposed", near("Vila Nova", 320, "settlement"), near("Ponte", 700, close=False),
                  order=4),
             stop(DAY, "Fonte", "proposed", near("Fonte", 60), near("Vila Nova", 400, "settlement"), order=5),
             stop(NEXT, "Cabo", "proposed", near("Cabo", 20)),
             stop(NEXT, "Ponte", "proposed", near("Ponte", 30), order=2),
             stop(NEXT, "", "unnamed", order=3, chapter=None)]
    halts[4]["centre"] = [halts[3]["centre"][0] + .0006, halts[3]["centre"][1]]
    photos = [shot(1, DAY, 0), shot(2, DAY, 1), shot(3, DAY, 2), shot(4, DAY, 2), shot(5, DAY, 3),
              shot(6, DAY, 4, doubt=.55), shot(7, DAY, doubt=.7), shot(8, NEXT, 5), shot(9, NEXT, 6), shot(10, NEXT, 6),
              shot(11, NEXT, 7), shot(12, NEXT, doubt=.6), shot(13, DAY, doubt=.4, lean=0)]
    return photos, halts, [dict(photos=[photos[i] for i in (0, 1, 2, 3, 2, 4, 5, 6, 12)], quotes=[]),
                           dict(photos=[photos[i] for i in (7, 8, 9, 10)], quotes=[])]


def test_each_day_asks_first_what_shows_most_in_print():
    found = questions(*trip())
    assert [(d["day"], d["kind"], d.get("name"), d.get("photograph"), d["asked"]) for d in found] == [
        (DAY, "unnamed", "", None, True),
        (DAY, "upright", None, 6, True),
        (DAY, "upright", None, 7, True),
        (DAY, "rival", "Mercado Azul", None, False),
        (DAY, "town", "Vila Nova", None, False),
        (DAY, "proposed", "Fonte", None, False),
        (NEXT, "proposed", "Ponte", None, True),
        (NEXT, "proposed", "Cabo", None, True)]
    assert [d["printed"] for d in found] == [1, 1, 1, 2, 1, 1, 2, 1]
    near_by = int(metres(found[4]["centre"], found[5]["centre"]) / 2)
    assert 30 < near_by < 40 and [d.get("reach") for d in found] == [300, None, None, 300, near_by, near_by, 300, 300]
    assert found[3]["photographs"] == [3, 4] and found[3]["settle"] == "places"
    assert (found[1]["angle"], found[1]["suggested"], found[1]["confidence"], found[1]["settle"]) == (0, 90, .55, "rotate")
    assert counts(found) == dict(found=8, asked=5, kinds=dict(unnamed=1, upright=2, rival=1, town=1, proposed=3))


def test_a_settled_doubt_gives_its_place_to_the_next_one():
    photos, halts, pages = trip()
    halts[1].update(name="小广场", named="person")
    found = questions(photos, halts, pages, dict(rotate={"6": 90}))
    assert [(d["kind"], d["asked"]) for d in found if d["day"] == DAY] == [
        ("upright", True), ("rival", True), ("town", True), ("proposed", False)]
    assert questions(photos, [], []) == []


def test_the_board_opens_with_the_questions_asked(tmp_path):
    photos, halts, pages = trip()
    for r in photos:
        Image.new("RGB", (64, 48), (20 * r["number"], 90, 120)).save(tmp_path / f"{r['number']:04d}.jpg")
    asked = [d for d in questions(photos, halts, pages) if d["asked"]]
    board(photos, tmp_path, tmp_path, {}, asked)
    page = (tmp_path / "review.html").read_text(encoding="utf8")
    assert page.count("<article") == 5 and page.count("<figure") == len(photos)
    for phrase in ("请确认", "6月3日 · 第 2 站 · 10:00 至 10:40 · 入册 1 张", "书里这一站只印了时间",
                   "6月4日 · 第 2 站", "附近的地名：Ponte（30 米）", '<option value="Ponte">', "用这个名字",
                   "模型觉得这张照片也许该逆时针转 90°，可把握只有 55%，所以没有转", 'data-suggested="90"', "按建议转",
                   'data-reach="300"', "story.places.push([name,lat,lon,Number(q.dataset.reach)])",
                   "方向没错", "跳过"):
        assert phrase in page
    assert page.index('id="questions"') < page.index("<main>")
    board(photos, tmp_path, tmp_path, {"places": [["老码头", 38.7, -9.14]]})
    page = (tmp_path / "review.html").read_text(encoding="utf8")
    assert 'id="questions"' not in page and "<main>" in page
    assert json.loads(page.split("const story=")[1].split(";")[0]) == {"places": [["老码头", 38.7, -9.14]]}


def camera(*spec):
    return [dict(number=n, name=f"cam/{n}.jpg", roll="cam", device="Camera", time=t, clock=c, day=t[:10]) for n, t, c in spec]


def test_a_night_the_clock_only_guessed_is_asked_first_until_both_sides_have_a_time(tmp_path):
    cam = camera((20, DAY + "T18:00:00", "matched"), (21, DAY + "T21:00:00", "spread"), (22, NEXT + "T00:00:00", "spread"),
                 (23, NEXT + "T03:30:00", "spread"), (24, NEXT + "T07:00:00", "spread"), (25, NEXT + "T10:00:00", "matched"),
                 (26, NEXT + "T20:00:00", "matched"), (27, "2026-06-05T08:00:00", "matched"))
    phone = [dict(number=n, name=f"phone/{n}.jpg", roll="phone", device="iPhone", time=t, clock="original", day=t[:10])
             for n, t in ((30, DAY + "T22:00:00"), (31, NEXT + "T08:00:00"))]
    photos, halts, pages = trip()
    pages = pages + [dict(photos=cam[1:5], quotes=[])]

    def nights():
        return [d for d in questions(photos + cam + phone, halts, pages) if d["kind"] == "night"]
    found = questions(photos + cam + phone, halts, pages)
    assert (found[0]["kind"], found[0]["day"], found[0]["evening"], found[0]["morning"], found[0]["asked"]) == ("night", DAY, 22, 23, True)
    assert (found[0]["photographs"], found[0]["around"], found[0]["printed"], found[0]["settle"]) == ([21, 22, 23, 24], [20, 21, 22, 23, 24, 25], 4, "times")
    assert len(nights()) == 1 and counts(found)["kinds"]["night"] == 1
    for r in cam:
        Image.new("RGB", (64, 48), (20 * r["number"] % 255, 90, 120)).save(tmp_path / f"{r['number']:04d}.jpg")
    board(cam, tmp_path, tmp_path, {}, [found[0]])
    page = (tmp_path / "review.html").read_text(encoding="utf8")
    for phrase in ('data-around="20,21,22,23,24,25" data-evening="22"', '<div class="shots four">', "scrollIntoView", "6月3日的夜里 · #022 00:00 与 #023 03:30 之间", "看这一段", "用这个时间",
                   'value="2026-06-04T00:00"', "story.times[n]=t", r"/^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d)?$/"):
        assert phrase in page
    # A time for the last frame of the evening leaves the morning a guess. A time for the first frame of the morning settles it.
    cam[2].update(time=DAY + "T23:00:00", clock="said")
    assert [(d["evening"], d["morning"]) for d in nights()] == [(22, 23)]
    cam[3].update(time=NEXT + "T07:00:00", clock="said")
    assert nights() == []
