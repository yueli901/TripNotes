import unittest

from tripnotes import press
from tripnotes.spacing import GAP, NO_START, gaps, spans, tokens, wrap


def measure(text, font, size):
    return sum(size if "\u3400" <= ch <= "\u9fff" or ch in NO_START else size / 2 for ch in text) + GAP * size * len(gaps(text))


class Spacing(unittest.TestCase):
    def test_a_gap_stands_between_han_letters_and_latin_words_or_figures(self):
        self.assertEqual(gaps("去Blue Harbour看3点的船"), [1, 13, 14, 15])
        self.assertEqual(gaps("去“Blue Harbour”看船，走了3\u20245公里。"), [20, 23])
        self.assertEqual(gaps("Blue Harbour, 3 pm"), [])
        self.assertEqual(gaps("我们慢慢走回去。"), [])

    def test_a_line_is_spread_between_letters_and_words_and_never_inside_a_word(self):
        text = "去Blue Harbour看船"
        self.assertEqual(tokens(text), ["去", "Blue ", "Harbour", "看", "船"])
        self.assertEqual(spans(text, 1, 10, measure),
                         [[0, "去", True], [13.5, "Blue ", False], [39.5, "Harbour", False], [78.0, "看船", True]])
        self.assertEqual(spans(text, 1, 10, measure)[-1][0] + 21, measure(text, "S", 10) + 4)
        self.assertEqual(spans("慢慢走回去", 2, 10, measure), [[0, "慢慢走回去", True]])

    def test_wrapped_lines_fit_the_measure_with_their_gaps(self):
        text = "我们在Blue Harbour吃了午饭，3点才走到Old Quay，路上很慢。"
        for width in (70, 95, 130):
            rows = wrap(text, 0, width, 10, measure)
            self.assertEqual("".join(rows).replace(" ", ""), text.replace(" ", ""))
            self.assertFalse([r for r in rows if measure(r, "S", 10) > width and len(tokens(r)) > 1])
            self.assertFalse([r for r in rows if r[0] in NO_START])
            self.assertEqual(sum(r.count("Harbour") + r.count("Quay") for r in rows), 2)

    def test_an_excerpt_never_ends_on_a_line_of_three_letters(self):
        text = "早上的海很安静我们沿着堤岸慢慢走了很久才看见那条蓝色的小船停在码头"
        press.fonts(text)
        plain = wrap(text, 0, 101, 10, press.length)
        self.assertEqual([len(r) for r in plain], [10, 10, 10, 3])
        rows = press.lines(text, 101, 10)
        self.assertEqual("".join(rows), text)
        self.assertEqual([len(r) for r in rows], [9, 9, 9, 6])
        self.assertEqual(press.lines(text[:30], 101, 10), plain[:3])


if __name__ == "__main__":
    unittest.main()
