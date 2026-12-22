from datetime import date, datetime
from pathlib import Path
import unittest

from tripnotes.diary import compose
from tripnotes.recap import refer

MADE = datetime(2026, 6, 5, 19, 0)


def spoken(name, start, rows, number=1):
    return dict(id=number, path=Path(name), sha=name, start=start, duration=60,
                rows=[dict(start=a, end=b, text=t) for a, b, t in rows])


class Recap(unittest.TestCase):
    def test_an_opening_that_names_an_earlier_day_says_which_day_is_told(self):
        self.assertEqual(refer("昨天我们起得很早，去了湖边", MADE), (date(2026, 6, 4), "昨天"))
        self.assertEqual(refer("OK 前天的事情还没有讲", MADE), (date(2026, 6, 3), "前天"))
        self.assertEqual(refer("补一下6月3号的日记，那天下了一整天雨", MADE), (date(2026, 6, 3), "6月3号"))
        self.assertEqual(refer("昨天，也就是四号，我们去爬山了", MADE), (date(2026, 6, 4), "昨天"))
        self.assertEqual(refer("三十号我们刚到的时候下着雨", datetime(2026, 6, 2, 20)), (date(2026, 5, 30), "三十号"))
        self.assertEqual(refer("十二月三十一日的晚上", datetime(2027, 1, 2, 20)), (date(2026, 12, 31), "十二月三十一日"))
        self.assertEqual(refer("6月4号的日记", datetime(2026, 6, 6, 1, 30)), (date(2026, 6, 4), "6月4号"))

    def test_a_passing_mention_today_or_an_unclear_opening_moves_nothing(self):
        for text in ("今天是6月5号，早上去了市场", "OK，我们先去了码头，那里比昨天热闹", "今天比昨天冷多了",
                     "我们坐1号线去了市中心", "昨天是3号，我们去了湖边", "6月5号的晚饭很好吃", "5月20号的事情还记得",
                     "这家店比昨天那家便宜", "然后我们就上了山"):
            self.assertIsNone(refer(text, MADE), text)
        self.assertIsNone(refer("昨天我们起得很早", datetime(2026, 6, 5, 1, 30)))

    def test_a_recap_goes_under_its_day_unless_a_person_placed_it_or_the_rule_is_off(self):
        tracks = [spoken("day.m4a", datetime(2026, 6, 4, 21), [(0, 3, "今天我们去了湖边")]),
                  spoken("late.m4a", MADE, [(0, 3, "昨天我们起得很早"), (3.2, 6, "中午吃了面条"), (30, 33, "昨天的咖啡也很好")], 2)]
        days, errors = compose(tracks, {})
        self.assertEqual(errors, [])
        self.assertEqual([(d["day"], [(e["by"], e["label"], e.get("refers")) for e in d["entries"]]) for d in days],
                         [("2026-06-04", [("rule", "6月4日 21:00 录", None), ("recap", "6月5日 19:00 录", "昨天")])])
        self.assertEqual([d["day"] for d in compose(tracks, {}, recap=False)[0]], ["2026-06-04", "2026-06-05"])
        mine = dict(days={"2026-06-05": dict(passages=[["late.m4a", 0, 3]])})
        self.assertEqual([(d["day"], [(e["by"], e["rows"]) for e in d["entries"]]) for d in compose(tracks, mine)[0]],
                         [("2026-06-04", [("rule", [0])]), ("2026-06-05", [("person", [0]), ("rule", [1, 2])])])


if __name__ == "__main__":
    unittest.main()
