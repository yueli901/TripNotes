import math

import pytest
from PIL import Image

from tripnotes.contact import WHY
from tripnotes.doubts import collect
from tripnotes.itinerary import survey
from tripnotes.places import Tiles, extract, features, folder, main
from tripnotes.stops import attach, find, merge
from tripnotes.video import degrees
from tripnotes.visits import accuracy, evidence, shown, split, usable

ORIGIN = (10.0, 20.0)
NORTH = 6371000 * math.radians(1)


def at(east, north):
    """A position the given metres east and north of a made-up origin."""
    return [round(ORIGIN[0] + north / NORTH, 7), round(ORIGIN[1] + east / (NORTH * math.cos(math.radians(ORIGIN[0]))), 7)]


def box(west, south, east, north):
    return [[tuple(at(x, y)) for x, y in ((west, south), (east, south), (east, north), (west, north), (west, south))]]


def town(models, *more):
    """A made-up town in a places folder: a café with a hotel beside it, a market hall with a fish stall
    inside, a street to the south, and a district to the north with the town's own mark nearer."""
    found = Tiles()
    found.add("n1", "Café Novo", "", ["amenity=cafe"], "point", [[tuple(at(0, 0))]])
    found.add("r2", "Mercado Verde", "", ["amenity=marketplace", "building=retail"], "area", box(100, -40, 180, 40))
    found.add("n3", "Banca do Peixe", "", ["shop=seafood"], "point", [[tuple(at(140, 0))]])
    found.add("n4", "Hotel Sol", "", ["amenity=restaurant", "tourism=hotel"], "point", [[tuple(at(4, 0))]])
    found.add("w5", "Rua Comprida", "", ["highway=pedestrian"], "line", [[tuple(at(-100, -60)), tuple(at(300, -60))]])
    found.add("n6", "Bairro Novo", "", ["place=neighbourhood"], "point", [[tuple(at(50, 300))]])
    found.add("n9", "Cidade Grande", "", ["place=city"], "point", [[tuple(at(20, 50))]])
    for feature in more:
        found.add(*feature)
    return found.write("ZZ", folder(models))


def photo(number, clock, where=None, topics=None):
    return dict(number=number, time=f"2026-06-03T{clock}:00", clock="original", gps=where, topics=topics or {},
                name=f"{number:02}.jpg")


def day():
    return [photo(1, "10:00", at(2, 1), dict(coffee=.30, food=.25, portrait=.22)),
            photo(2, "10:05", at(40, -2), dict(portrait=.30, street=.25, sky=.21)),
            photo(3, "10:10", at(1, 0), dict(coffee=.28, dessert=.24)),
            photo(9, "10:25", at(48, 0), dict(portrait=.27, crowd=.24)),
            photo(12, "10:35", at(95, 0), dict(portrait=.24)),
            photo(4, "10:40", at(140, 5), dict(market=.29, fish=.26, store=.22)),
            photo(5, "10:50", at(150, -10), dict(market=.27, portrait=.25, crowd=.20)),
            photo(11, "10:52", at(183, 0), dict(portrait=.25)),
            photo(10, "11:00", at(260, 0), dict(portrait=.26)),
            photo(6, "10:20"), photo(7, "10:45"), photo(8, "11:30")]


ERRORS = {1: 10.0, 2: 10.0, 3: 8.0, 9: 10.0, 12: 6.0, 4: 20.0, 11: 5.0, 10: 10.0}


def parts(models, photos, errors=ERRORS):
    stops = attach(photos, find(photos))
    found = usable(features(folder(models), [r["gps"] for r in photos if r["gps"]]))
    return attach(photos, [p for s in stops for p in split(s, photos, found, errors)]), found


def test_a_stop_is_cut_where_its_photographs_show_another_place(tmp_path):
    town(tmp_path)
    photos = day()
    assert [s["located"] for s in attach(photos, find(photos))] == [[1, 2, 3, 9, 12, 4, 5, 11, 10]]
    cut, _ = parts(tmp_path, photos)
    assert [(s["start"][11:16], s["end"][11:16], s["located"], s["timed"], s["name"], s["named"]) for s in cut] == [
        ("10:00", "10:10", [1, 2, 3], [], "Café Novo", "shown"),
        ("10:25", "10:25", [9], [6], "Bairro Novo", "district"),
        ("10:35", "10:52", [12, 4, 5, 11], [7], "Mercado Verde", "shown"),
        ("11:00", "11:00", [10], [], "Bairro Novo", "district")]
    trace = {p["number"]: p for s in cut for p in s["evidence"]["photographs"]}
    assert [c["name"] for c in trace[1]["places"]] == ["Café Novo"]
    assert trace[2] == dict(number=2, error=10.0, topics=["portrait", "street", "sky"], places=[])
    assert trace[4]["places"] == [dict(name="Mercado Verde", id="r2", kinds=["amenity=marketplace", "building=retail"],
                                       metres=0.0, topics=["market", "store"])]
    assert trace[5]["error"] is None and [c["name"] for c in trace[5]["places"]] == ["Mercado Verde"]
    assert photos[-1].get("stop") is None


def test_a_photograph_shows_only_its_three_likeliest_topics_that_score_enough():
    assert shown(dict(topics=dict(portrait=.30, street=.25, sky=.21, coffee=.21))) == ["portrait", "street", "sky"]
    assert shown(dict(topics=dict(coffee=.19, portrait=.18))) == []


def test_a_place_counts_within_the_error_of_a_position_or_around_it(tmp_path):
    town(tmp_path, ("w8", "Ponte Diagonal", "", ["man_made=bridge"], "line", [[tuple(at(400, -100)), tuple(at(600, 100))]]))
    found = usable(features(folder(tmp_path), [at(0, 0)]))
    bridge = dict(bridge=.3)
    assert [c["feature"]["name"] for c in evidence(dict(gps=at(503, 0), topics=bridge), 5.0, found)] == ["Ponte Diagonal"]
    assert evidence(dict(gps=at(550, -50), topics=bridge), 30.0, found) == []
    coffee = dict(coffee=.3)
    assert [c["feature"]["name"] for c in evidence(dict(gps=at(6, 0), topics=coffee), 8.0, found)] == ["Café Novo"]
    assert evidence(dict(gps=at(9, 0), topics=coffee), 8.0, found) == []
    assert evidence(dict(gps=at(1, 0), topics=coffee), None, found) == []
    assert evidence(dict(gps=at(1, 0), topics=dict(portrait=.3)), 8.0, found) == []
    assert [c["feature"]["name"] for c in evidence(dict(gps=at(120, 0), topics=dict(market=.3)), None, found)] == ["Mercado Verde"]


def test_a_stall_gives_way_to_the_hall_that_holds_the_position_and_not_to_one_that_does_not(tmp_path):
    town(tmp_path, ("n7", "Peixaria da Esquina", "", ["shop=seafood"], "point", [[tuple(at(95, 0))]]))
    found = usable(features(folder(tmp_path), [at(100, 0)]))
    fish = dict(fish=.3, market=.25)
    assert [c["feature"]["name"] for c in evidence(dict(gps=at(140, 3), topics=fish), 10.0, found)] == ["Mercado Verde"]
    assert sorted(c["feature"]["name"] for c in evidence(dict(gps=at(102, 0), topics=fish), 10.0, found)) == [
        "Mercado Verde", "Peixaria da Esquina"]
    assert [c["feature"]["name"] for c in evidence(dict(gps=at(93, 0), topics=dict(store=.3)), 5.0, found)] == [
        "Peixaria da Esquina"]


def test_no_place_to_stay_is_named(tmp_path):
    town(tmp_path)
    found = usable(features(folder(tmp_path), [at(0, 0)]))
    assert "Hotel Sol" not in {f["name"] for f in found}
    assert [c["feature"]["name"] for c in evidence(dict(gps=at(4, 0), topics=dict(food=.3)), 10.0, found)] == ["Café Novo"]


def test_two_places_that_agree_leave_the_choice_to_a_person(tmp_path):
    town(tmp_path, ("n7", "Pastelaria Doce", "", ["shop=pastry"], "point", [[tuple(at(6, 0))]]))
    photos = [photo(1, "10:00", at(3, 0), dict(coffee=.30)), photo(2, "10:05", at(3, 1), dict(coffee=.29, food=.25))]
    cut, _ = parts(tmp_path, photos, {1: 10.0, 2: 10.0})
    assert [(s["name"], s["named"], s["choices"]) for s in cut] == [("Bairro Novo", "district", ["Café Novo", "Pastelaria Doce"])]
    assert [(p["name"], p["kind"], p["close"]) for p in cut[0]["proposals"]] == [
        ("Bairro Novo", "settlement", True), ("Café Novo", "landmark", False), ("Pastelaria Doce", "landmark", False)]
    for s in cut:
        s["chapter"] = 1
    asked, = collect(photos, cut, [dict(photos=[photos[0]])])
    assert asked["kind"] == "choice" and asked["printed"] == 1
    assert WHY["choice"].format(**asked) == "照片对得上的地方不止一处：「Café Novo」、「Pastelaria Doce」。书里印的是「Bairro Novo」。"


def test_a_visit_takes_in_its_neighbours_while_each_may_stand_at_its_own_place(tmp_path):
    town(tmp_path, ("n7", "Pastelaria Doce", "", ["shop=pastry"], "point", [[tuple(at(30, 0))]]))
    plain = dict(portrait=.3)
    photos = [photo(1, "10:00", at(15, 0), dict(coffee=.3)), photo(2, "10:01", at(2, 0), dict(coffee=.3)),
              photo(3, "10:02", at(29, 0), plain), photo(4, "10:03", at(1, 0), plain)]
    cut, _ = parts(tmp_path, photos, {1: 16.0, 2: 5.0, 3: 2.0, 4: 5.0})
    assert [(s["name"], s["located"]) for s in cut] == [("Café Novo", [1, 2]), ("Bairro Novo", [3, 4])]


def test_a_photograph_joins_a_visit_where_its_position_and_one_of_the_visits_lie_within_each_others_errors(tmp_path):
    town(tmp_path)
    plain = dict(portrait=.3)
    photos = [photo(1, "10:00", at(20, 0), dict(coffee=.3)), photo(2, "10:01", at(22, 0), plain),
              photo(3, "10:02", at(21, 0), plain), photo(4, "10:03", at(44, 0), plain)]
    cut, _ = parts(tmp_path, photos, {1: 25.0, 2: 10.0, 4: 3.0})
    assert [(s["name"], s["located"]) for s in cut] == [("Café Novo", [1, 2, 3]), ("Bairro Novo", [4])]


def test_a_part_that_shows_no_place_takes_its_street_or_its_district_or_no_name(tmp_path):
    town(tmp_path, ("w8", "Ciclovia Azul", "", ["highway=cycleway"], "line", [[tuple(at(-100, -58.5)), tuple(at(300, -58.5))]]))
    plain = dict(portrait=.3)
    on = [photo(1, "10:00", at(0, -58), plain), photo(2, "10:05", at(40, -57), plain)]
    cut, _ = parts(tmp_path, on, {1: 5.0, 2: 5.0})
    assert [(s["name"], s["named"]) for s in cut] == [("Rua Comprida", "street")]
    off = [photo(1, "10:00", at(0, -58), plain), photo(2, "10:05", at(40, -20), plain)]
    cut, _ = parts(tmp_path, off, {1: 5.0, 2: 5.0})
    assert [(s["name"], s["named"]) for s in cut] == [("Bairro Novo", "district")]
    far = [photo(1, "10:00", at(2000, -58), plain), photo(2, "10:05", at(2010, -58), plain)]
    cut, _ = parts(tmp_path, far, {1: 5.0, 2: 5.0})
    assert [(s["name"], s["named"], s["proposals"]) for s in cut] == [("", "unnamed", [])]


def test_the_error_of_a_position_is_read_from_the_original(tmp_path):
    tags = Image.Exif()
    tags[34853] = {1: "N", 2: degrees(10.0), 3: "E", 4: degrees(20.0), 31: 12.5}
    Image.new("RGB", (8, 8)).save(tmp_path / "a.jpg", exif=tags)
    Image.new("RGB", (8, 8)).save(tmp_path / "b.jpg")
    assert [accuracy(tmp_path / n) for n in ("a.jpg", "b.jpg", "c.jpg")] == [12.5, None, None]


def originals(folder, photos, errors):
    folder.mkdir()
    for r in photos:
        if r["gps"]:
            tags = Image.Exif()
            tags[34853] = {1: "N", 2: degrees(r["gps"][0]), 3: "E", 4: degrees(r["gps"][1])}
            if errors.get(r["number"]) is not None:
                tags[34853][31] = errors[r["number"]]
            Image.new("RGB", (8, 8)).save(folder / r["name"], exif=tags)
    return folder


def test_a_build_cuts_its_stops_with_an_extract_unless_visits_are_off_and_a_person_name_wins(tmp_path):
    photos = day()
    shots = originals(tmp_path / "originals", photos, ERRORS)
    halts, counts = survey(photos, {}, tmp_path, shots)
    assert [(h["name"], h["named"]) for h in halts] == [("", "unnamed")] and "evidence" not in halts[0]
    town(tmp_path)
    (folder(tmp_path) / "ZZ.txt").write_text("\t".join(
        ["1", "Largo Velho", "Largo Velho", "", *map(str, at(10, 10)), "S", "SQR", "ZZ"] + [""] * 10), encoding="utf8")
    halts, counts = survey(photos, {}, tmp_path, shots)
    assert [(h["name"], h["named"]) for h in halts] == [("Café Novo", "shown"), ("Bairro Novo", "district"),
                                                       ("Mercado Verde", "shown"), ("Bairro Novo", "district")]
    assert [(p["name"], p["close"]) for p in halts[0]["proposals"]] == [("Café Novo", True), ("Largo Velho", False)]
    assert counts == dict(person=0, proposed=0, unnamed=0, shown=2, district=2)
    assert [r.get("stop") for r in photos] == [0, 0, 0, 1, 2, 2, 2, 2, 3, 1, 2, None]
    halts, _ = survey(photos, {}, tmp_path, shots, off=["visits"])
    assert [(h["name"], h["named"], h["located"]) for h in halts] == [("Largo Velho", "proposed", [1, 2, 3, 9, 12, 4, 5, 11, 10])]
    halts, _ = survey(photos, dict(places=[["Our Corner", *at(0, 0), 30]]), tmp_path, shots)
    assert [(h["name"], h["named"]) for h in halts] == [("Our Corner", "person"), ("Bairro Novo", "district"),
                                                       ("Mercado Verde", "shown"), ("Bairro Novo", "district")]


def test_a_country_that_writes_in_han_characters_gives_its_names_in_chinese(tmp_path):
    for code, models in (("CN", tmp_path / "cn"), ("ZZ", tmp_path / "zz")):
        found = Tiles()
        found.add("n1", "Cloud Pavilion", "云中亭", ["tourism=viewpoint"], "point", [[tuple(at(0, 0))]])
        found.write(code, folder(models))
    assert [f["name"] for f in features(folder(tmp_path / "cn"), [at(0, 0)])] == ["云中亭"]
    assert [f["name"] for f in features(folder(tmp_path / "zz"), [at(0, 0)])] == ["Cloud Pavilion"]


def test_neighbours_with_one_name_keep_what_each_found_unless_it_names_only_their_district():
    def neighbours(name, named):
        first = dict(day="2026-06-03", start="2026-06-03T10:00:00", end="2026-06-03T10:05:00", centre=at(0, 0), reach=0,
                     located=[1], timed=[], name=name, named=named, evidence=dict(rule=named, photographs=[dict(number=1)]))
        return [first, dict(first, start="2026-06-03T10:06:00", end="2026-06-03T10:10:00", located=[2],
                            evidence=dict(rule=named, photographs=[dict(number=2)]))]
    merged, = merge([], neighbours("Café Novo", "shown"))
    assert merged["located"] == [1, 2] and [p["number"] for p in merged["evidence"]["photographs"]] == [1, 2]
    assert [s["located"] for s in merge([], neighbours("Rua Comprida", "street"))] == [[1, 2]]
    assert [s["located"] for s in merge([], neighbours("Bairro Novo", "district"))] == [[1], [2]]


def test_an_extract_keeps_its_named_features_with_their_shapes(tmp_path, capsys):
    pytest.importorskip("osmium")
    nodes = "".join(f'<node id="{i}" version="1" lat="{lat}" lon="{lon}"/>' for i, (lat, lon) in enumerate(
        [(10.001, 20.0), (10.001, 20.001), (10.0, 20.001), (10.0, 20.0005), (10.002, 20.0), (10.002, 20.001),
         (10.003, 20.001), (10.003, 20.0)], 2))
    source = tmp_path / "zz.osm"
    source.write_text(
        '<?xml version="1.0" encoding="UTF-8"?><osm version="0.6" generator="test">'
        '<node id="1" version="1" lat="10.0" lon="20.0"><tag k="name" v="Livraria Azul"/><tag k="shop" v="books;stationery"/></node>'
        '<node id="20" version="1" lat="10.0" lon="20.002"><tag k="amenity" v="bench"/></node>'
        '<node id="21" version="1" lat="10.0" lon="20.003"><tag k="name" v="Escritório Cinza"/><tag k="office" v="company"/></node>'
        + nodes +
        '<way id="10" version="1"><nd ref="2"/><nd ref="3"/><nd ref="4"/><nd ref="5"/><nd ref="2"/>'
        '<tag k="name" v="Mercado Verde"/><tag k="amenity" v="marketplace"/></way>'
        '<way id="11" version="1"><nd ref="2"/><nd ref="3"/><tag k="name" v="Rua Curta"/><tag k="highway" v="residential"/></way>'
        '<way id="12" version="1"><nd ref="6"/><nd ref="7"/><nd ref="8"/><nd ref="9"/><nd ref="6"/>'
        '<tag k="name" v="Praça Redonda"/><tag k="highway" v="pedestrian"/></way>'
        '<way id="13" version="1"><nd ref="6"/><nd ref="7"/><nd ref="8"/><nd ref="9"/><nd ref="6"/></way>'
        '<relation id="30" version="1"><member type="way" ref="13" role="outer"/><tag k="type" v="multipolygon"/>'
        '<tag k="name" v="Mosteiro Alto"/><tag k="historic" v="monastery"/></relation></osm>', encoding="utf8")
    main(["zz", "--osm", str(source), "--dir", str(tmp_path / "models")])
    assert capsys.readouterr().out.strip().endswith("osm-ZZ 2 areas, 2 lines, 1 points")
    found = {f["id"]: f for f in features(folder(tmp_path / "models"), [(10.0, 20.0)])}
    assert {i: (f["name"], f["kinds"], f["shape"]) for i, f in found.items()} == {
        "n1": ("Livraria Azul", ("shop=books", "shop=stationery"), "point"),
        "w10": ("Mercado Verde", ("amenity=marketplace",), "area"),
        "w11": ("Rua Curta", ("highway=residential",), "line"),
        "w12": ("Praça Redonda", ("highway=pedestrian",), "line"),
        "r30": ("Mosteiro Alto", ("historic=monastery",), "area")}
    hall = usable([found["w10"]])[0]
    assert evidence(dict(gps=[10.0005, 20.0005], topics=dict(market=.3)), None, [hall])[0]["metres"] == 0.0
    empty = tmp_path / "empty.osm"
    empty.write_text('<?xml version="1.0" encoding="UTF-8"?><osm version="0.6" generator="test">'
                     '<node id="1" version="1" lat="10.0" lon="20.0"><tag k="amenity" v="bench"/></node></osm>', encoding="utf8")
    with pytest.raises(ValueError, match="no named feature"):
        extract(empty, "ZZ", folder(tmp_path / "models"))
    assert (folder(tmp_path / "models") / "osm-ZZ" / "100_200.tsv").is_file()
