import math

from tripnotes.lodging import hidden, public, stays

ORIGIN = (10.0, 20.0)
NORTH = 6371000 * math.radians(1)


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


def halt(name, east, north, start, located):
    return dict(name=name, start=f"2026-06-02T{start}:00", end=f"2026-06-02T{start}:30", centre=at(east, north),
                located=list(located), timed=[])


def square():
    """A day between two days far away: a guest house, a square beside it, a museum, a stop without a name
    beside the guest house, a garden, and a second square of the first one's name across the town."""
    halts = [halt("Casa Rosa Guest House", 0, 0, "08:00", [10]), halt("Praça Velha", 150, 0, "09:00", [11]),
             halt("Museu Azul", 1500, 0, "10:00", [12]), halt("", 100, 100, "10:30", [13]),
             halt("Jardim Novo", 2000, -800, "11:00", [14]), halt("Praça Velha", 2600, 900, "12:00", [15])]
    rows = [dict(number=n, time=s["start"], gps=s["centre"], topics={"view": .3}) for s in halts for n in s["located"]]
    photos = rows + [shot(1, 1, "09:00", 90000, 90000), shot(2, 3, "09:00", -90000, 90000)]
    return halts, rows, photos


def test_every_stop_near_a_place_to_stay_is_hidden_and_so_is_every_stop_of_its_name():
    halts, rows, photos = square()
    assert hidden(halts, rows, photos, "2026-06-02") == {
        0: "its name is a place to stay", 1: "within a stop's radius of a place to stay",
        3: "within a stop's radius of a place to stay", 5: "it has the name of a stop hidden"}
    far = [dict(s, name="Praça Nova") if i == 5 else s for i, s in enumerate(halts)]
    assert 5 not in hidden(far, rows, photos, "2026-06-02")


def test_the_pictures_see_no_name_of_a_hidden_stop_while_the_record_keeps_it():
    halts, rows, photos = square()
    hide = hidden(halts, rows, photos, "2026-06-02")
    stops = [dict(s, choices=[dict(name=s["name"])]) for s in halts]
    moments = [dict(moment=k + 1, start=s["start"], end=s["end"], stop=k, place=s["name"], picks=s["located"])
               for k, s in enumerate(halts)]
    picks = [dict(number=s["located"][0], moment=k + 1, place=s["name"]) for k, s in enumerate(halts)]
    day = dict(date="2026-06-02", stops=stops, moments=moments, picks=picks)
    seen = public(day, hide)
    kept = ["", "", "Museu Azul", "", "Jardim Novo", ""]
    assert [s.get("name", "") for s in seen["stops"]] == kept
    assert [m["place"] for m in seen["moments"]] == kept and [p["place"] for p in seen["picks"]] == kept
    assert [sorted(s) for i, s in enumerate(seen["stops"]) if i in hide] == [["end", "located", "start", "timed"]] * 4
    assert [s["located"] for s in seen["stops"]] == [s["located"] for s in halts]
    assert [s["name"] for s in day["stops"]] == [s["name"] for s in halts] and day["picks"][5]["place"] == "Praça Velha"
