"""The day a recording talks about, when its opening says so.

People often record a day's diary on a later evening and open with "昨天" or with the date. Such a
recording belongs under the day it tells, not the day it was made. Only the opening counts, and only
a plain statement: a day word further in is usually a passing mention.
"""
import re
from datetime import date, timedelta

from .days import HOUR, day as book_day

HEAD = 22
LEAD = 2
BACK = 7
NUMBER = r"(\d{1,2}|[一二三四五六七八九十]{1,3})"
DATED = re.compile(NUMBER + "月" + NUMBER + "[号日]")
NUMBERED = re.compile(r"(?<![\d一二三四五六七八九十月第几])" + NUMBER + r"号(?![线门楼口站桌房车厅馆院店航公位台窗柜码])")
RELATIVE = re.compile("大前天|前天|昨天")
AGO = {"昨天": 1, "前天": 2, "大前天": 3}
DIGITS = "〇一二三四五六七八九"


def number(text):
    if text.isdigit():
        return int(text)
    tens, ten, ones = text.rpartition("十")
    return ((DIGITS.index(tens) if tens else 1) * 10 if ten else 0) + (DIGITS.index(ones) if ones else 0)


def refer(opening, recorded):
    """The earlier day that the opening words of a recording name, with the words that say so, or None.

    A date may stand anywhere in the first 22 letters. "昨天" and its kin must open the recording, and
    they are not trusted in the small hours, when "yesterday" may mean either side of midnight. A
    "今天" in front, two days that disagree, or a day more than a week back leave the recording alone.
    """
    made = book_day(recorded)
    head = re.sub(r"[\W_]+", "", opening)[:HEAD]
    today = head.find("今天")
    found = {}
    lead = re.sub(r"^[A-Za-z0-9]+", "", head)
    word = RELATIVE.search(lead)
    if word and word.start() <= LEAD and not 0 <= lead.find("今天") < word.start() and recorded.hour >= HOUR:
        found[made - timedelta(days=AGO[word.group(0)])] = word.group(0)
    for match, month, day in [(m, m.group(1), m.group(2)) for m in DATED.finditer(head)] + \
                             [(m, None, m.group(1)) for m in NUMBERED.finditer(head)]:
        if 0 <= today < match.start():
            continue
        earlier = (made.year - (made.month == 1), (made.month - 2) % 12 + 1)
        for year, m in ((made.year, month), (made.year - 1, month)) if month else ((made.year, made.month), earlier):
            try:
                told = date(year, number(str(m)), number(day))
            except ValueError:
                continue
            if told <= made:
                found.setdefault(told, match.group(0))
                break
    if len(found) == 1:
        told, words = next(iter(found.items()))
        if timedelta(0) < made - told <= timedelta(days=BACK):
            return told, words
    return None
