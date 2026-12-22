import contextlib
from datetime import datetime
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

from PIL import Image
from tripnotes import voice
from tripnotes.book import main
from tripnotes.mentions import follow, gaps, halt, hear, mark, plain, spoken, thread, turns
from tripnotes.sequence import recollect

QUAY, CAPE = [38.7, -9.15], [38.78, -9.5]
DAY = "2025-02-09"
TOLD = ["今天早上先去了老码头", "那里的船都是蓝色的", "然后坐车到Cabo Claro", "风特别大帽子差点吹走",
        "对了在老码头还买了一袋橘子", "橘子很甜", "回到Cabo Claro那段路", "路边全是野花", "最后到了灯塔村", "我们在那里看了日落"]


def stop(name, start, end, also=()):
    return dict(day=DAY, name=name, also=list(also), start=f"{DAY}T{start}:00", end=f"{DAY}T{end}:00")


def track(number, texts, at):
    return dict(id=number, start=datetime.fromisoformat(f"{DAY}T{at}:00"),
                rows=[dict(start=k * 6.0, end=k * 6.0 + 5, text=t) for k, t in enumerate(texts)])


def telling(*tracks):
    return [dict(day=DAY, entries=[dict(track=t["id"], rows=list(range(len(t["rows"])))) for t in tracks])]


class Names(unittest.TestCase):
    def test_a_name_is_heard_whatever_its_case_accents_script_or_row_break(self):
        rows = [dict(text=t) for t in ["先到老码头", "然后去了Cabo", "claro 风很大", "Praca Nova的咖啡", "一路走到舊城門"]]
        names = [{"老码头"}, {"cabo claro", "claro"}, {plain("Praça Nova")}, {plain("旧城门")}]
        self.assertEqual(hear(rows, names), [[0, "老码头", [0]], [1, "cabo claro", [1]], [3, "praca nova", [2]], [4, "旧城门", [3]]])
        self.assertEqual(hear([dict(text="Declaro que sim")], [{"claro"}]), [])
        self.assertEqual(hear([dict(text="又回到老码头")], [{"老码头"}, set(), {"老码头"}]), [[0, "老码头", [0, 2]]])

    def test_a_stop_answers_to_its_listed_names_and_to_the_travellers_own_words(self):
        place = dict(name="Praça Nova", also=["新广场", "PN", "Nova", "场"])
        self.assertEqual(spoken(place, {"Praça Nova": ["广场"]}), {"praca nova", "新广场", "nova", "广场"})
        self.assertEqual(spoken(dict(name=""), {}), set())

    def test_the_thread_is_the_longest_run_in_the_order_of_the_stops(self):
        def found(*stops):
            return [[n, "", list(s) if isinstance(s, tuple) else [s]] for n, s in enumerate(stops)]
        self.assertEqual(thread(found(0, 0, 1, 0, 1, 2)), [0, 0, 1, None, 1, 2])
        self.assertEqual(thread(found(3, 0, 1, 1, 2)), [None, 0, 1, 1, 2])
        self.assertEqual(thread(found(0, (1, 3), 2, (1, 3))), [0, 1, 2, 3])
        self.assertEqual(thread([]), [])


class Telling(unittest.TestCase):
    stops = [stop("老码头", "10:00", "10:30"), stop("Cabo Claro", "12:00", "12:30"), stop("灯塔村", "15:00", "15:30")]

    def told(self, stops, *tracks, said=None):
        return follow(telling(*tracks), list(tracks), stops, said)

    def test_words_belong_to_the_stop_named_last_on_the_thread(self):
        told, evidence = self.told(self.stops, track(1, TOLD, "21:00"))
        self.assertEqual([(told[(1, k)]["stop"], told[(1, k)]["named"]) for k in range(10)],
                         [(0, True), (0, False), (1, True), (1, False), (0, True), (None, False),
                          (1, True), (1, False), (2, True), (None, False)])
        self.assertEqual((evidence[0]["rows"], evidence[0]["told"], evidence[0]["silent"]), (10, 8, []))
        self.assertEqual((told[(1, 2)], told[(1, 4)]), (dict(stop=1, named=True, name="cabo claro"),
                                                        dict(stop=0, named=True, name="老码头")))
        self.assertEqual([(n["row"], n["name"], n["stop"]) for n in evidence[0]["names"]],
                         [(0, "老码头", 0), (2, "cabo claro", 1), (4, "老码头", None), (6, "cabo claro", 1), (8, "灯塔村", 2)])

    def test_nothing_is_assumed_across_a_stop_that_is_never_named(self):
        unnamed = self.stops[:2] + [stop("", "15:00", "15:30")]
        told, evidence = self.told(unnamed, track(1, TOLD, "21:00"))
        self.assertEqual([told[(1, k)]["stop"] for k in range(10)], [0, 0, 1, None, 0, None, 1, None, None, None])
        self.assertEqual([s["start"][11:16] for s in evidence[0]["silent"]], ["15:00"])
        told, _ = self.told(unnamed, track(1, TOLD, "21:00"), said={"": ["灯塔村"]})
        self.assertEqual(told[(1, 9)]["stop"], None)
        named = self.stops[:2] + [stop("Vila do Farol", "15:00", "15:30")]
        told, evidence = self.told(named, track(1, TOLD, "21:00"), said={"Vila do Farol": ["灯塔村"]})
        self.assertEqual((told[(1, 8)], evidence[0]["silent"]), (dict(stop=2, named=True, name="灯塔村"), []))
        skipped = [self.stops[0], stop("", "12:00", "12:30"), self.stops[2]]
        told, _ = self.told(skipped, track(1, TOLD, "21:00"))
        self.assertEqual([told[(1, k)]["stop"] for k in range(10)], [0, None, None, None, 0, None, None, None, 2, None])

    def test_what_follows_the_name_of_the_last_stop_is_only_known_to_come_after(self):
        told, evidence = self.told(self.stops, track(1, TOLD + ["晚上回去吃了一锅海鲜饭"], "21:00"))
        self.assertEqual([told[(1, k)] for k in (7, 9, 10)],
                         [dict(stop=1, named=False), dict(stop=None, named=False, after=2), dict(stop=None, named=False, after=2)])
        self.assertEqual(evidence[0]["told"], 8)
        early = self.stops[:2] + [stop("", "15:00", "15:30")]
        told, _ = self.told(early, track(1, TOLD[:4], "21:00"))
        self.assertEqual(told[(1, 3)], dict(stop=None, named=False))

    def test_an_excerpt_ends_where_the_telling_moves_on_to_another_stop(self):
        recap = track(1, TOLD, "21:00")
        told, _ = self.told(self.stops, recap)
        self.assertEqual(turns(told, [recap]), {(1, 0), (1, 2), (1, 4), (1, 6), (1, 8)})
        self.assertEqual(turns(told, [recap], {1: {1, 4, 7}}), {(1, 0), (1, 2), (1, 5), (1, 8)})
        self.assertEqual(turns({}, [recap]), set())
        again = track(1, TOLD[:4] + ["回到Cabo Claro那段路", "路边全是野花"], "21:00")
        told, _ = self.told(self.stops[:2] + [stop("", "15:00", "15:30")], again)
        self.assertEqual(([told[(1, k)]["stop"] for k in range(6)], turns(told, [again])), ([0, 0, 1, None, 1, None], {(1, 0), (1, 2)}))

    def test_a_page_at_no_stop_lies_between_the_stops_of_its_day(self):
        def page(day, at=None):
            return dict(kind="photos", day=day, photos=[dict() if at is None else dict(stop=at)])
        pages = [page("a"), page("a", 0), page("a"), dict(kind="voices", day="a", photos=[]), page("a", 1), page("a"),
                 page("b"), page("b", 2)]
        self.assertEqual(gaps(pages), {0: [None, 0], 2: [0, 1], 5: [1, None], 6: [None, 2]})

    def test_words_spoken_at_a_stop_are_left_to_the_clock_and_a_day_without_names_has_no_thread(self):
        live = track(2, ["这里比老码头高多了", "风真大"], "12:10")
        told, evidence = self.told(self.stops, live, track(1, TOLD, "21:00"))
        self.assertFalse([key for key in told if key[0] == 2])
        self.assertEqual((len(told), evidence[0]["rows"], len(evidence[0]["names"])), (10, 12, 6))
        told, evidence = self.told(self.stops, track(1, ["今天哪里都没去", "在房间里休息"], "21:00"))
        self.assertEqual((told, evidence[0]["names"], len(evidence[0]["silent"])), ({}, [], 3))
        self.assertEqual(follow(telling(track(1, TOLD, "21:00")), [track(1, TOLD, "21:00")], []), ({}, []))

    def test_an_excerpt_takes_the_stop_it_names_and_a_page_the_stop_of_most_photographs(self):
        told = {(1, 1): dict(stop=0, named=False), (1, 2): dict(stop=1, named=True)}
        self.assertEqual(mark(told, dict(track=1, first=1, stop=3)), told[(1, 2)])
        self.assertEqual(mark(told, dict(track=1, first=1, stop=2)), told[(1, 1)])
        self.assertIsNone(mark(told, dict(track=1, first=5, stop=7)))
        self.assertEqual(halt(dict(photos=[dict(stop=2), dict(stop=1), dict(stop=2), dict()])), 2)
        self.assertIsNone(halt(dict(photos=[dict()])))


class Placing(unittest.TestCase):
    def pages(self):
        shown = [(0, "coast"), (0, "square"), (None, "food"), (1, "church"), (None, "fish")]
        return [dict(kind="photos", day=DAY, quotes=[], photos=[dict(number=n, topics={topic: .3}, **({} if at is None else dict(stop=at)))])
                for n, (at, topic) in enumerate(shown)]

    def recap(self, *texts):
        return dict(id=1, start=datetime.fromisoformat(f"{DAY}T21:00:00"),
                    rows=[dict(start=k * 20.0, end=k * 20.0 + 8, text=t) for k, t in enumerate(texts)])

    def placed(self, pages):
        return [[(q["first"], q["topic"], q["place"], q.get("after", False)) for q in p["quotes"]] for p in pages]

    def test_an_excerpt_stands_beside_what_it_tells_of_at_its_stop_or_on_the_way(self):
        recap = self.recap("上午我们先到了老广场那里有很多鸽子飞来飞去。", "后来在路边的小餐馆坐下来慢慢喝了一碗很香的炖菜汤。",
                           "下午爬到山顶看见钟楼的时候太阳已经快要落下去了。", "晚上那一锅海鲜饭里的虾和螃蟹都非常新鲜。",
                           "回去的路上还在想那家小餐馆的桌子实在是太挤了。")
        told = {(1, 0): dict(stop=0, named=True, name="老广场"), (1, 1): dict(stop=0, named=False),
                (1, 2): dict(stop=1, named=True, name="山顶"), (1, 3): dict(stop=None, named=False, after=1),
                (1, 4): dict(stop=None, named=False, after=1)}
        pages = self.pages()
        recollect(pages, [recap], told=told)
        self.assertEqual(self.placed(pages), [[], [(0, "square", 0, False)], [(1, "food", 0, False)], [(2, "church", 1, False)],
                                              [(3, "fish", 1, True)]])
        own = self.pages()
        own[0]["photos"][0]["topics"] = dict(dining=.3)
        recollect(own, [recap], told=told)
        self.assertEqual(self.placed(own)[:3], [[(1, "dining", 0, False)], [(0, "square", 0, False)], []])
        off = dict(told)
        off[(1, 1)] = off[(1, 3)] = dict(stop=None, named=False)
        pages = self.pages()
        recollect(pages, [recap], told=off)
        self.assertEqual(self.placed(pages), [[], [(0, "square", 0, False)], [], [(2, "church", 1, False)], []])
        last = self.pages()[:4]
        last[3]["photos"][0]["topics"] = dict(fish=.3)
        recollect(last, [recap], told=told)
        self.assertEqual(self.placed(last)[3], [(2, None, 1, False)])

    def test_the_first_that_names_a_stop_opens_it_and_the_others_that_name_it_choose_before_the_rest(self):
        recap = self.recap("我觉得海边的风景特别漂亮今天天气也好。", "上午我们先到了老广场那里有很多鸽子飞来飞去。",
                           "说起老广场那边的海浪声我到现在还记得。")
        told = {(1, 0): dict(stop=0, named=False), (1, 1): dict(stop=0, named=True, name="老广场"),
                (1, 2): dict(stop=0, named=True, name="老广场")}
        pages = self.pages()
        recollect(pages, [recap], told=told)
        self.assertEqual(self.placed(pages)[:2], [[(2, "coast", 0, False)], [(1, "square", 0, False)]])


class Build(unittest.TestCase):
    def test_a_recap_is_printed_beside_the_stop_it_names(self):
        quay = [(1, 6, "今天上午我们先去了老码头"), (6.5, 12, "岸边停着一排蓝色的小船"), (12.5, 18, "渔民正在把刚打上来的鱼装进木箱"),
                (18.5, 24, "海鸥就在头顶上转来转去"), (24.5, 30, "我们沿着堤岸慢慢走了很久"), (30.5, 36, "还在路口买了两个橘子"),
                (36.5, 42, "一边走一边剥着吃特别甜。")]
        cape = [(50, 55, "下午坐车到了白角"), (55.5, 61, "山顶的风大得站不稳"), (61.5, 67, "灯塔是红白两色的特别好看"),
                (67.5, 73, "我们在悬崖边坐了半个小时"), (73.5, 79, "看着海浪一层一层打上来"), (79.5, 85, "远处还有几条很小的帆船"),
                (85.5, 91, "太阳落下去以前我们才舍得走。")]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            roll, audio, cache = base / "photos", base / "audio", base / "cache"
            roll.mkdir()
            audio.mkdir()
            for n, (hour, (lat, lon)) in enumerate([(10, QUAY)] * 6 + [(13, CAPE)] * 6):
                tags = Image.Exif()
                tags[36867] = f"2025:02:09 {hour:02d}:{n % 6 * 4:02d}:00"
                if n % 3 == 0:
                    tags[34853] = {1: "N", 2: (int(lat), (lat % 1) * 60, 0.0), 3: "W", 4: (int(-lon), (-lon % 1) * 60, 0.0)}
                Image.new("RGB", (640, 480), (n * 13, 22 + n * 9, 85)).save(roll / f"photo{n:02d}.jpg", exif=tags)
            name = "2025-02-09_2025-02-09 21-00-00.wav"
            with wave.open(str(audio / name), "wb") as w:
                w.setparams((1, 2, 8000, 0, "NONE", "none"))
                w.writeframes(bytes(16000 * 95))
            voice.save(cache, voice.digest(audio / name),
                       dict(duration=95, segments=[dict(start=a, end=b, text=t) for a, b, t in quay + cape]))
            story = dict(places=[["老码头", *QUAY], ["Cabo Claro", *CAPE]], said={"Cabo Claro": ["白角"]})
            (base / "story.json").write_text(json.dumps(story), encoding="utf8")
            args = ["book.py", "--lite", "--photos", str(roll), "--audio", str(audio), "--cache", str(cache),
                    "--story", str(base / "story.json"), "--out", str(base / "out"), "--title", "海边", "--city", "Costa"]
            with patch.dict(os.environ, {"TRIPNOTES_MODELS": str(base / "models")}), patch.object(sys, "argv", args), \
                    contextlib.redirect_stdout(io.StringIO()):
                main()
                report = json.loads((base / "out" / "review.private.json").read_text())
                self.assertEqual(report["errors"], [])
                self.assertEqual(report["mentions"], dict(names=2, on_thread=2, rows=14, rows_told=8, silent_stops=0, excerpts=2))
                pages = json.loads((base / "out" / "book.private.json").read_text())["pages"]
                placed = [(q["text"][-6:], q["association"], q["named"], q["place"], {r["stop"] for r in p["photos"]})
                          for p in pages for q in p["quotes"]]
                self.assertEqual(placed, [("着吃特别甜。", "place", True, 0, {0}), ("们才舍得走。", "place", True, 1, {1})])
                heard = json.loads((base / "out" / "mentions.private.json").read_text())
                self.assertEqual([(n["row"], n["name"], n["stop"]) for n in heard[0]["names"]], [(0, "老码头", 0), (7, "白角", 1)])
                args[args.index(str(base / "out"))] = str(base / "plain")
                with patch.object(sys, "argv", args + ["--disable", "mentions"]):
                    main()
                plain_report = json.loads((base / "plain" / "review.private.json").read_text())
                self.assertEqual((plain_report["errors"], plain_report["excerpts"], "mentions" in plain_report), ([], 0, False))


if __name__ == "__main__":
    unittest.main()
