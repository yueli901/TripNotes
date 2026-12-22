from datetime import datetime
from pathlib import Path
import unittest

from tripnotes.passages import passages
from tripnotes.sentences import ends

SPOKEN = ["今天早上我们沿着河边慢慢散步路过一家门面很小的面包店就进去看了看",
          "买了两个刚出炉的牛角包和一杯热牛奶坐在窗边吃完味道真的非常好",
          "然后我们坐上了去山顶的红色缆车车厢里只有我们两个人还有一位老先生",
          "山顶的风特别大帽子差点被吹走但是能看到整个海湾和远处的灯塔",
          "下山以后我们又去了旧城的那个露天市场里面卖什么的都有人也很多",
          "我们挑了一些当地的水果和奶酪还尝了几种没有见过的橄榄和腌菜",
          "回到旅馆的时候天已经全黑了洗完澡躺在床上才觉得两条腿都酸了"]


class Engine:
    def add_punctuation(self, text):
        return text.replace("味道真的非常好", "味道真的非常好。").replace("帽子差点被吹走", "帽子差点被吹走。")


def rows():
    return [dict(start=5 * k, end=5 * k + 5, text=text) for k, text in enumerate(SPOKEN)]


class Sentences(unittest.TestCase):
    def test_a_sentence_ends_at_a_full_stop_between_segments_or_at_a_long_pause(self):
        self.assertEqual(ends(rows(), Engine()), {1, 6})
        late = rows() + [dict(start=44, end=47, text="第二天又下雨了"), dict(start=47, end=48, text=" ")]
        self.assertEqual(ends(late, Engine()), {1, 6, 7})
        heard = rows()
        heard[3]["text"] += "。"
        self.assertEqual(ends(heard, Engine()), {1, 3, 6})
        broken = rows() + [dict(start=35, end=37, text="后来我们又")]
        self.assertEqual(ends(broken, Engine()), {1})

    def test_an_excerpt_begins_and_ends_with_a_sentence_when_the_ends_are_known(self):
        tracks = [dict(id=1, path=Path("walk.m4a"), start=datetime(2026, 6, 3, 21), rows=rows())]
        self.assertEqual([(q["first"], q["stop"]) for q in passages(tracks)], [(0, 4), (4, 7)])
        whole = [(q["first"], q["stop"], q["text"][-7:]) for q in passages(tracks, {1: ends(rows(), Engine())})]
        self.assertEqual(whole, [(0, 2, "味道真的非常好"), (2, 7, "得两条腿都酸了")])
        self.assertEqual(list(passages(tracks, {1: set()})), [])
        self.assertEqual([(q["first"], q["stop"]) for q in passages(tracks, turns={(1, 2)})], [(0, 2), (2, 6), (6, 7)])

    def test_a_short_sentence_that_moves_on_is_kept_and_a_start_cut_off_at_the_end_is_not(self):
        def track(*texts, pause=()):
            starts = [5 * k + 6 * sum(p <= k for p in pause) for k in range(len(texts))]
            return [dict(id=1, start=datetime(2026, 6, 3, 21), rows=[dict(start=s, end=s + 5, text=t) for s, t in zip(starts, texts)])]
        moved = track(SPOKEN[3], "然后我们坐缆车下山去了旧城的露天市场", "那里卖什么的都有", SPOKEN[5], pause=[3])
        self.assertEqual([(q["first"], q["stop"]) for q in passages(moved, {1: {0, 1, 3}})], [(0, 2)])
        self.assertEqual([(q["first"], q["stop"]) for q in passages(moved, {1: {0, 1, 3}}, {(1, 1)})], [(0, 1), (1, 2)])
        self.assertEqual([(q["first"], q["stop"]) for q in passages(track(SPOKEN[3], SPOKEN[5], "后来我"), {1: {0, 1, 2}})], [(0, 2)])
        self.assertEqual([(q["first"], q["stop"]) for q in passages(track(SPOKEN[3], SPOKEN[5], "真的很好"), {1: {0, 1, 2}})], [(0, 3)])

    def test_a_quiet_voice_that_is_transcribed_well_may_be_printed(self):
        quiet = [dict(r, no_speech=.97, logp=-.09, confidence=.96) for r in rows()]
        night = dict(id=1, path=Path("night.m4a"), start=datetime(2026, 6, 3, 23))
        self.assertEqual([(q["first"], q["stop"]) for q in passages([dict(night, rows=quiet)])], [(0, 4), (4, 7)])
        unsure = [dict(r, logp=-1.2) for r in quiet]
        self.assertEqual(list(passages([dict(night, rows=unsure)])), [])


if __name__ == "__main__":
    unittest.main()
