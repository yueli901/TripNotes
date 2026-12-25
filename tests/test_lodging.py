import math

from tripnotes.lodging import hidden, nights, public, stays
from tripnotes.poster import fields

ORIGIN = (10.0, 20.0)
NORTH = 6371000 * math.radians(1)


def at(east, north):
    """A position the given metres east and north of a made-up origin."""
    return [round(ORIGIN[0] + north / NORTH, 7), round(ORIGIN[1] + east / (NORTH * math.cos(math.radians(ORIGIN[0]))), 7)]


def shot(number, day, hour, east, north, **more):
    return dict(number=number, time=f"2026-06-0{day}T{hour}:00", gps=at(east, north), **more)


def trip():
    """Four days: the first ends near where the second begins, the second ends where the fourth begins,
    the third ends near where it began and the fourth far from anywhere. A photograph with a guessed clock
    and one without a position count for nothing."""
    return [shot(1, 1, "09:00", 0, 0), shot(2, 1, "22:00", 50, 0),
            shot(3, 2, "08:30", 20, 10), shot(4, 2, "21:00", 5000, 0), shot(7, 2, "23:00", 0, 30, clock="matched"),
            dict(number=8, time="2026-06-02T07:00:00"),
            shot(5, 3, "09:00", 0, 5000), shot(6, 3, "20:00", 0, 5100),
            shot(9, 4, "08:00", 5000, 50), shot(10, 4, "19:00", 9000, 9000)]


def test_the_ends_of_a_day_tell_a_night_a_return_and_the_ends_of_the_trip_apart():
    photos = trip()
    assert [(n["night"], n["evening"]["number"], n["morning"]["number"]) for n in nights(photos)] == [("2026-06-01", 2, 3)]
    first, second, third, fourth = ([(e["number"], e["reason"], e.get("back")) for e in stays(f"2026-06-0{d}", photos)]
                                    for d in (1, 2, 3, 4))
    assert first == [(1, "where the trip began, which may be the home", None), (2, "where the travellers slept that night", [1, 3])]
    assert second == [(3, "where the travellers slept the night before", [1, 2]), (4, "where another day began or ended", [9])]
    assert third == [(5, "where the day began and ended", [6]), (6, "where the day began and ended", [5])]
    assert fourth == [(9, "where another day began or ended", [4]), (10, "where the trip ended, which may be the home", None)]
    assert stays("2026-06-05", photos) == []
    gap = [shot(1, 1, "20:00", 0, 0), shot(2, 3, "08:00", 10, 0)]
    assert nights(gap) == [] and [e["reason"] for e in stays("2026-06-03", gap)] == [
        "where another day began or ended", "where the trip ended, which may be the home"]
    both = [shot(1, 1, "09:00", 0, 0), shot(2, 1, "20:00", 9000, 0), shot(3, 2, "09:00", 5000, 0), shot(4, 2, "20:00", 5050, 0),
            shot(5, 3, "09:00", 20000, 0), shot(6, 3, "20:00", 5100, 0)]
    assert [(e["number"], e["kind"], e["back"]) for e in stays("2026-06-02", both)] == [(3, "return", [4, 6]), (4, "return", [3, 6])]


def halt(name, east, north, start, located, day=2):
    return dict(name=name, start=f"2026-06-0{day}T{start}:00", end=f"2026-06-0{day}T{start}:30", centre=at(east, north),
                located=list(located), timed=[])


def test_a_stop_beside_where_the_travellers_slept_is_hidden_on_every_day_of_the_trip():
    photos = [shot(1, 1, "09:00", -9000, 0), shot(2, 1, "20:00", 0, 0), shot(3, 2, "08:00", 10, 0), shot(4, 2, "18:00", 3500, 0),
              shot(5, 3, "09:00", 7000, 0), shot(6, 3, "13:00", 100, 0), shot(7, 3, "19:00", 11000, 0), shot(8, 4, "17:00", 17000, 0)]
    halts = [halt("Theseus Square", 7000, 0, "09:00", [5], 3), halt("Near Sleep Cafe", 100, 0, "13:00", [6], 3),
             halt("Agate Park", 11000, 0, "19:00", [7], 3)]
    hide = hidden(halts, photos[4:7], photos, "2026-06-03")
    assert hide == {1: "within a stop's radius of where the travellers slept the night of 2026-06-01"}
    seen = fields(public(dict(date="2026-06-03", stops=halts, moments=[], picks=[]), hide))["stops"]
    assert "Near Sleep Cafe" not in seen and "Theseus Square" in seen and "Agate Park" in seen


def test_a_loop_and_the_ends_of_the_trip_hide_stops_of_their_own_day_alone():
    photos = trip()
    second = [halt("Praça Redonda", 0, 5050, "12:00", [20]), halt("Miradouro Alto", 9000, 9100, "13:00", [21]),
              halt("Café Lento", 40, 0, "14:00", [22])]
    assert hidden(second, [], photos, "2026-06-02") == {2: "within a stop's radius of a place to stay"}
    third = [halt("Estação Norte", 5000, 100, "12:00", [23], 3), halt("Café Lento", 40, 0, "14:00", [24], 3)]
    assert hidden(third, [], photos, "2026-06-03") == {0: "within a stop's radius of where the travellers came back to on 2026-06-02",
                                                       1: "within a stop's radius of where the travellers slept the night of 2026-06-01"}
    places = [["Casa do Rio Guest House", *at(9000, 9000)], ["Praça Redonda", *at(0, 5000)], ["", *at(0, 5050)]]
    assert hidden(second, [], photos, "2026-06-02", places) == {
        1: "within a stop's radius of a place to stay the story names", 2: "within a stop's radius of a place to stay"}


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
