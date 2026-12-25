import math

from PIL import Image

from tripnotes.poster import BASE, carousel
from tripnotes.routecard import DOT, bounds, dots, frame, label, route, spots, stays

ORIGIN = (10.0, 20.0)
NORTH = 6371000 * math.radians(1)
DESIGN = dict(BASE, paper="#f4efe6", ink="#222627", accent="#b54121")


def at(east, north):
    """A position the given metres east and north of a made-up origin."""
    return [round(ORIGIN[0] + north / NORTH, 7), round(ORIGIN[1] + east / (NORTH * math.cos(math.radians(ORIGIN[0]))), 7)]


def shot(number, day, hour, east, north, **more):
    return dict(number=number, time=f"2026-06-0{day}T{hour}:00", gps=at(east, north), **more)


def trip():
    """Three days: the first ends near where the second begins, the second ends far from anywhere else,
    and the third ends near where it began. A photograph with a guessed clock and one without a position
    count for nothing."""
    return [shot(1, 1, "09:00", 0, 0), shot(2, 1, "22:00", 50, 0),
            shot(3, 2, "08:30", 20, 10), shot(4, 2, "21:00", 5000, 0), shot(7, 2, "23:00", 0, 30, clock="matched"),
            dict(number=8, time="2026-06-02T07:00:00"),
            shot(5, 3, "09:00", 0, 5000), shot(6, 3, "20:00", 0, 5100)]


def test_a_day_begins_or_ends_at_a_place_to_stay_where_another_end_of_the_trip_lies_near():
    photos = trip()
    first, second, third = (stays(f"2026-06-0{d}", photos) for d in (1, 2, 3))
    assert [(e["number"], e["reason"], e.get("back")) for e in first] == [
        (1, "where the trip began, which may be the home", None), (2, "where the day ended at a place to stay", [1, 3])]
    assert [(e["number"], e["reason"], e["back"]) for e in second] == [(3, "where the day began at a place to stay", [1, 2])]
    assert [(e["number"], e["reason"], e.get("back")) for e in third] == [
        (5, "where the day began at a place to stay", [6]), (6, "where the trip ended, which may be the home", None)]
    assert stays("2026-06-04", photos) == []


def halt(name, east, north, start, located, timed=()):
    return dict(day="2026-06-02", name=name, start=f"2026-06-02T{start}:00", end=f"2026-06-02T{start}:00", centre=at(east, north),
                located=list(located), timed=list(timed))


def town():
    """A day between two days far away: a hotel and a square beside it, a museum, a stop without a name, a
    tower with a photograph of a hotel room, a market in two stops, a garden and a bridge in another town."""
    halts = [halt("Hotel Sol", 0, 0, "08:00", [10]), halt("Praça Velha", 150, 0, "09:00", [11]),
             halt("Museu Azul", 1500, 0, "10:00", [12, 13]), halt("", 2000, 500, "11:00", [14]),
             halt("Torre Alta", 2600, 1200, "12:00", [15], [16]), halt("Mercado Verde", 3000, 0, "13:00", [17]),
             halt("Mercado Verde", 3040, 30, "13:30", [18, 19]), halt("Jardim Novo", 2000, -800, "15:00", [20]),
             halt("Ponte Longa", 200000, 0, "18:00", [21])]
    rows = [dict(number=n, time=s["start"], gps=s["centre"], topics={"view": .3}) for s in halts for n in s["located"]]
    rows.append(dict(number=16, time="2026-06-02T12:05:00", topics={"hotel": .4, "view": .3}))
    rows[2]["topics"] = {"view": .3, "hotel": .29}
    photos = rows + [shot(1, 1, "09:00", 90000, 90000), shot(2, 3, "09:00", -90000, 90000)]
    return halts, rows, photos


def test_the_route_leaves_out_every_place_to_stay_and_what_stands_near_it():
    halts, rows, photos = town()
    drawn = route(halts, rows, photos, "2026-06-02")
    assert [(e["stop"], e["reason"]) for e in drawn["left"]] == [
        (0, "its name is a place to stay"), (1, "within a stop's radius of a place to stay"), (3, "it has no name to print"),
        (4, "a photograph of it shows a hotel room"), (8, "in another town of the day")]
    marks = drawn["marks"]
    assert [(m["names"], m["times"], m["stops"]) for m in marks] == [
        (["Museu Azul"], ["10:00"], [2]), (["Mercado Verde"], ["13:00"], [5, 6]), (["Jardim Novo"], ["15:00"], [7])]
    assert drawn["hops"] == [[0, 1], [1, 2]]
    x, y, w, h = frame()
    assert all(x <= m["x"] <= x + w and y <= m["y"] <= y + h for m in marks)
    assert marks[0]["x"] < marks[2]["x"] < marks[1]["x"] and marks[2]["y"] > marks[0]["y"]


def test_the_route_leaves_out_where_the_day_began_at_a_place_to_stay():
    halts = [halt("Largo Antigo", -100, 0, "08:00", [30]), halt("Igreja Nova", 290, 0, "09:00", [31]),
             halt("Museu Azul", 1500, 0, "10:00", [32]), halt("Jardim Novo", 2000, -800, "15:00", [33])]
    rows = [dict(number=n, time=s["start"], gps=s["centre"], topics={}) for s in halts for n in s["located"]]
    rows[0]["gps"] = at(10, 0)
    photos = rows + [shot(1, 1, "22:00", 0, 20), shot(2, 3, "09:00", -90000, 90000)]
    drawn = route(halts, rows, photos, "2026-06-02")
    assert [(e["stop"], e["reason"]) for e in drawn["left"]] == [
        (0, "where the day began at a place to stay"), (1, "within a stop's radius of a place to stay")]
    assert [m["names"] for m in drawn["marks"]] == [["Museu Azul"], ["Jardim Novo"]]
    alone = route(halts[:3], rows[:3], photos, "2026-06-02")
    assert (alone["marks"], alone["hops"], alone["reason"]) == ([], [], "fewer than two places to draw")


def test_the_route_card_follows_the_first_picture_and_the_ending_closes_the_carousel(tmp_path):
    (tmp_path / "picks").mkdir()
    (tmp_path / "food").mkdir()
    for k in (1, 2, 3):
        Image.new("RGB", (300, 400), (40 * k, 90, 120)).save(tmp_path / "picks" / f"0{k}.jpg")
    Image.new("RGB", (400, 300), (200, 120, 60)).save(tmp_path / "food" / "01.jpg")
    picks = [dict(number=k, print=f"picks/0{k}.jpg", width=300, height=400, people=[], faces=[], time=f"2026-06-02T1{k}:00:00")
             for k in (1, 2, 3)]
    halts, rows, photos = town()
    day = dict(date="2026-06-02", stops=halts, picks=picks, food=dict(photos=[dict(number=9, print="food/01.jpg", width=400, height=300)]),
               essay=dict(rule="essay", order=[2, 1, 3], lead=2, ending=3), route=route(halts, rows, photos, "2026-06-02"))
    made = carousel(day, tmp_path, DESIGN)
    assert [m.get("number") for m in made] == [2, None, 1, None, 3]
    assert made[1]["route"] == ["Museu Azul", "Mercado Verde", "Jardim Novo"] and "food" in made[3]
    assert [m["file"] for m in made] == [f"carousel/0{k}.jpg" for k in range(1, 6)]
    with Image.open(tmp_path / "carousel" / "02.jpg") as im:
        assert (im.size, im.format) == ((1440, 1920), "JPEG")
        first, second = (im.getpixel((m["x"], m["y"])) for m in day["route"]["marks"][:2])
    assert max(abs(a - b) for a, b in zip(first, (0xb5, 0x41, 0x21))) < 40
    assert max(abs(a - b) for a, b in zip(second, (0xf4, 0xef, 0xe6))) < 40
    plain = carousel(dict(day, essay=None, route=None), tmp_path, DESIGN)
    assert [m.get("number") for m in plain] == [1, 2, 3, None]
    timed = carousel(dict(day, essay=dict(rule="time", order=[1, 2, 3])), tmp_path, DESIGN)
    assert [m.get("number") for m in timed] == [1, None, 2, 3, None]


def clear(marks, hops):
    """Whether each label stands within its bounds, clear of the rings, the other labels and the line."""
    area = bounds()
    boxes = [box for _, box in spots(marks, hops, [label(m) for m in marks], area).values()]

    def meet(a, b):
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    rings = [(m["x"] - 18, m["y"] - 18, m["x"] + 18, m["y"] + 18) for m in marks]
    line = [(marks[a]["x"] + (marks[b]["x"] - marks[a]["x"]) * t / 100, marks[a]["y"] + (marks[b]["y"] - marks[a]["y"]) * t / 100)
            for a, b in hops for t in range(101)]
    return (all(area[0] <= b[0] and b[2] <= area[2] and area[1] <= b[1] and b[3] <= area[3] for b in boxes)
            and not any(meet(a, b) for a in boxes for b in rings + [c for c in boxes if c is not a])
            and not any(b[0] < x < b[2] and b[1] < y < b[3] for b in boxes for x, y in line))


def test_each_label_stands_within_its_bounds_clear_of_the_rings_the_other_labels_and_the_line():
    halts, rows, photos = town()
    drawn = route(halts, rows, photos, "2026-06-02")
    assert clear(drawn["marks"], drawn["hops"])
    pair = [dict(x=400, y=800, names=["Alpha Beta Gamma"], times=["10:00"]), dict(x=600, y=800, names=["Delta"], times=["11:00"])]
    assert clear(pair, [])


def test_a_label_at_the_head_or_the_foot_of_the_card_stands_beside_its_mark_when_the_line_runs_above_or_below_it():
    left, top, wide, tall = frame()
    area = bounds()
    pair = [dict(x=left + wide // 2, y=top, names=["Alpha Beta Gamma Delta Epsilon"], times=["10:00"]),
            dict(x=left + wide // 2 + 60, y=top + tall, names=["Zeta Eta Theta Iota Kappa"], times=["11:00"])]
    assert all(sum(label(m)[1:]) / 2 > max(top - area[1], area[3] - top - tall) for m in pair)
    assert clear(pair, [[0, 1]])


def test_the_line_leaves_out_its_dots_among_the_words_of_a_label_that_stands_across_it_and_only_there():
    halts, rows, photos = town()
    drawn = route(halts, rows, photos, "2026-06-02")
    placed = spots(drawn["marks"], drawn["hops"], [label(m) for m in drawn["marks"]], bounds())
    assert dots(drawn["marks"], drawn["hops"], placed) == dots(drawn["marks"], drawn["hops"], {})
    near = [dict(x=300, y=800, names=["Alpha"], times=["10:00"]), dict(x=1100, y=800, names=["Beta"], times=["11:00"]),
            dict(x=700, y=742, names=["Gamma"], times=["12:00"])]
    placed = spots(near, [[0, 1]], [label(m) for m in near], bounds())
    assert 800 - 2 * DOT < placed[2][1][3] < 800 - DOT
    assert dots(near, [[0, 1]], placed) == dots(near, [[0, 1]], {})
    star = [dict(x=720, y=1000, names=["Centre"], times=["10:00"])] + [
        dict(x=round(720 + 400 * math.cos(math.radians(a))), y=round(1000 + 400 * math.sin(math.radians(a))), names=[f"Mark {a}"], times=["11:00"])
        for a in range(0, 360, 45)]
    hops = [[0, k] for k in range(1, 9)]
    placed = spots(star, hops, [label(m) for m in star], bounds())
    kept, every = dots(star, hops, placed), dots(star, hops, {})
    x0, y0, x1, y1 = placed[0][1]

    def among(x, y):
        return x0 < x + DOT and x - DOT < x1 and y0 < y + DOT and y - DOT < y1

    assert any(among(x, y) for x, y in every)
    assert not any(among(x, y) for x, y in kept)
