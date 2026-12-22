"""The diary: every recognised word of a day in the speakers' own wording, set in two columns.

Nothing is summarised and nothing is left out. Only punctuation is added to the corrected transcript.
A person may say which day a passage describes and in what order. A recording that opens by naming
an earlier day goes to that day. Every other word goes to the day on which it was recorded.
"""
import re
from datetime import date, datetime, timedelta

from reportlab.lib.colors import HexColor

from . import press
from .days import day as book_day
from .passages import PUNCT, TO_SIMPLIFIED, letters, marks, place, punctuator, text_for, wide
from .press import H, INK, PAPER, RUST, W, length
from .recap import refer
from .words import named

NEAR = .051
DOT = "\u2024"
WEEK = "一二三四五六日"
SIZE, LEAD = 10.2, 1.78
LEFT, GUTTER, BOTTOM = 42, 22, H - 52
COLUMN = (W - 2 * LEFT - GUTTER) / 2
TAG = 8.4
NO_START = "，。！？、：；”’）》〕」,.?!:;)%"
NO_END = "“‘（《〔「("


def tidy(text):
    """One segment's text, and the letter positions of the pauses the recogniser wrote as spaces."""
    text = re.sub(r"(?<=\d)\.(?=\d)", DOT, wide(TO_SIMPLIFIED.convert(text).strip()))
    out, pauses = "", []
    for chunk in text.split():
        if out and out[-1].isascii() and out[-1].isalnum() and chunk[0].isascii() and chunk[0].isalnum():
            out += " "
        elif out and out[-1] not in PUNCT:
            pauses.append(len(letters(out)))
        out += chunk
    return out, pauses


def sentence(group, engine=None):
    # The recogniser's marks stay and the model places the rest. A boundary between two segments of
    # four letters or more always gets a mark, as does a pause written as a space.
    texts = [tidy(t) for t in group]
    full, found, n = "", {}, 0
    for i, (t, pauses) in enumerate(texts):
        size = len(letters(t))
        if full and size >= 4 and len(letters(texts[i-1][0])) >= 4:
            found[n] = "，"
        found.update({n + k: "，" for k in pauses})
        if full[-1:].isascii() and full[-1:].isalnum() and t[:1].isascii() and t[:1].isalnum():
            full += " "
        full += t
        n += size
    bare = re.sub("[" + re.escape(PUNCT) + "]", "", full)
    if engine:
        found.update(marks(engine.add_punctuation(bare)))
    found.update(marks(full))
    out = place(bare, found).rstrip("，、,；：")
    if out[-1] not in "。？！":
        out += "。"
    return out.replace(DOT, ".")


def paragraphs(rows, engine=None):
    """A new paragraph at a long pause, or at a shorter one once the paragraph is long."""
    groups, current, size, last = [], [], 0, None
    for r in rows:
        text = r["text"].strip()
        if not letters(text):
            continue
        gap = r["start"] - last if last is not None else 0
        if current and (gap >= 7 or (size > 260 and gap >= 2.5) or size > 520):
            groups.append(current)
            current, size = [], 0
        current.append(text)
        size += len(text)
        last = r["end"]
    if current:
        groups.append(current)
    return [sentence(g, engine) for g in groups]


def entry(track, picked, engine, by):
    rows = [r for _, r in picked]
    when = track["start"] + timedelta(seconds=rows[0]["start"]) if track["start"] else None
    return dict(recording=track["path"].name, track=track["id"], rows=[k for k, _ in picked], by=by,
                start=rows[0]["start"], end=rows[-1]["end"], recorded=when,
                label=f"{when.month}月{when.day}日 {when:%H:%M} 录" if when else "",
                paragraphs=paragraphs(rows, engine))


def compose(tracks, spec, engine=None, recap=True):
    """Days in order with their entries, and the faults found on the way."""
    by_name = {named(t["path"]): t for t in tracks}
    listed = spec.get("days", {})
    used, found, errors = set(), {}, []
    for d in sorted(listed):
        date.fromisoformat(d)
        for name, a, b in listed[d].get("passages", []):
            if named(name) not in by_name:
                raise ValueError("No recording named " + name)
            t = by_name[named(name)]
            picked = [(k, r) for k, r in enumerate(t["rows"])
                      if a - NEAR <= r["start"] <= b + NEAR and letters(r["text"])]
            keys = {(t["id"], k) for k, _ in picked}
            if not picked or keys & used:
                raise ValueError(f"Diary passage {name} {a}-{b} is empty or overlaps another")
            used |= keys
            found.setdefault(d, []).append(entry(t, picked, engine, "person"))
    rest = []
    for t in tracks:
        runs, run = [], []
        for k, r in enumerate(t["rows"]):
            if (t["id"], k) in used or r.get("skipped"):
                runs, run = runs + [run], []
            elif letters(r["text"]):
                run.append((k, r))
        first = next((k for k, r in enumerate(t["rows"]) if letters(r["text"]) and not r.get("skipped")), None)
        for run in runs + [run]:
            if run and not t["start"]:
                errors.append("no recording time for " + t["path"].name)
            elif run:
                e = entry(t, run, engine, "rule")
                # Only the words that open a recording can say which day all of it tells.
                told = refer(text_for([r for _, r in run[:6]]), t["start"]) if recap and run[0][0] == first else None
                if told:
                    e.update(by="recap", told=told[0].isoformat(), refers=told[1])
                rest.append(e)
    for e in sorted(rest, key=lambda e: e["recorded"]):
        found.setdefault(e.get("told") or book_day(e["recorded"]).isoformat(), []).append(e)
    for old, new in spec.get("marks", []):
        hits = [(e, k) for d in found.values() for e in d for k, text in enumerate(e["paragraphs"]) if old in text]
        if len(hits) != 1 or hits[0][0]["paragraphs"][hits[0][1]].count(old) != 1 or letters(old) != letters(new):
            raise ValueError("A diary mark must match one place and keep the words: " + old)
        e, k = hits[0]
        e["paragraphs"][k] = e["paragraphs"][k].replace(old, new)
    for d in found.values():
        for e in d:
            rows = [by_name[named(e["recording"])]["rows"][k] for k in e["rows"]]
            if letters("".join(e["paragraphs"])) != letters(text_for(rows)):
                errors.append(f'diary words differ from the transcript {e["recording"]} {e["start"]}')
    return [dict(day=d, entries=found[d]) for d in sorted(found)], errors


def chinese_date(day):
    d = date.fromisoformat(day)
    return f"{d.month}月{d.day}日　星期{WEEK[d.weekday()]}"


def tokens(text):
    return re.findall(r"[A-Za-z0-9\u00c0-\u024f\u2024.'’\-]+ ?|.", text)


def wrap(text, first, width, size):
    """Lines of one paragraph, the first indented by `first` points. Latin words stay whole, closing
    marks never start a line and opening marks never end one."""
    rows, line, room = [], [], width - first
    for tok in tokens(text):
        if line and length("".join(line) + tok.rstrip(), "S", size) > room:
            carry = []
            while tok[0] in NO_START and line and (not carry or carry[0][0] in NO_START):
                carry.insert(0, line.pop())
            while line and line[-1][-1] in NO_END:
                carry.insert(0, line.pop())
            rows.append("".join(line).rstrip())
            line, room = carry, width
        line.append(tok)
    if line:
        rows.append("".join(line).rstrip())
    return [r for r in rows if r]


def items(day, ratio):
    lead = SIZE * ratio
    out = []
    for e in day["entries"]:
        if e["label"]:
            out.append(dict(kind="tag", text=e["label"], height=lead * 1.55, before=lead * .55))
        for k, para in enumerate(e["paragraphs"]):
            rows = wrap(para, 2 * SIZE, COLUMN, SIZE)
            for j, row in enumerate(rows):
                out.append(dict(kind="line", text=row, indent=2 * SIZE if j == 0 else 0, height=lead,
                                before=lead * .28 if j == 0 and k else 0, last=j == len(rows) - 1))
    return out


def header_height(day):
    if not day["events"]:
        return 140
    x, rows = 0, 1
    for e in day["events"]:
        w = length("§ " + e, "S", 10.4) + 16
        if x and x + w > W - 2 * LEFT:
            rows, x = rows + 1, 0
        x += w
    return 140 + rows * 19 + 16


def stack(col, top):
    y, column = top, []
    for it in col:
        gap = it["before"] if column else 0
        column.append(dict(it, y=y + gap))
        y += gap + it["height"]
    return column


def flow_pages(day, ratio):
    lead = SIZE * ratio
    flow = items(day, ratio)
    pages, i, first = [], 0, True
    while i < len(flow):
        top = header_height(day) if first else 66
        columns, before = [], i
        for _ in range(2):
            y, column = top, []
            while i < len(flow):
                it = flow[i]
                gap = it["before"] if column else 0
                # A tag is never the last thing in a column: it needs two lines of its entry below it.
                need = gap + it["height"] + (2 * lead if it["kind"] == "tag" else 0)
                if y + need > BOTTOM:
                    break
                column.append(dict(it, y=y + gap))
                y += gap + it["height"]
                i += 1
            columns.append(column)
        if i == before:
            raise ValueError("No room for the diary under its heading on " + day["day"])
        pages.append(dict(first=first, top=top, columns=columns, ratio=ratio))
        first = False
    return pages


def paginate(day):
    """Leading 1.78, tightened to no less than 1.66 when that saves a last page under a third full.
    The last page's columns are balanced when it holds six lines or more."""
    pages = flow_pages(day, LEAD)

    def fill(sheet):
        used = sum(it["before"] + it["height"] for col in sheet["columns"] for it in col)
        return used / (2 * (BOTTOM - sheet["top"]))
    if len(pages) > 1 and fill(pages[-1]) < .34:
        for ratio in (1.75, 1.72, 1.69, 1.66):
            tighter = flow_pages(day, ratio)
            if len(tighter) < len(pages):
                pages = tighter
                break
    last = pages[-1]
    flat = last["columns"][0] + last["columns"][1]
    if sum(it["kind"] == "line" for it in flat) >= 6:
        total = sum(it["before"] + it["height"] for it in flat)
        acc, split = 0, len(flat)
        for k, it in enumerate(flat):
            acc += it["before"] + it["height"]
            if acc >= total / 2:
                split = k + 1
                break
        while split < len(flat) and flat[split - 1]["kind"] == "tag":
            split += 1
        last["columns"] = [stack(flat[:split], last["top"]), stack(flat[split:], last["top"])]
    else:
        last["columns"] = [stack(flat, last["top"]), []]
    return pages


def chapter_days(pages):
    """The book day of each chapter, read from its first dated page."""
    found = {}
    for p in pages:
        if p.get("chapter") and p["chapter"] not in found:
            times = [r["time"] for r in p["photos"] if r.get("time")]
            found[p["chapter"]] = book_day(datetime.fromisoformat(times[0])).isoformat() if times else p["day"]
    return found


def insert(pages, tracks, story, model=None, opened=(), recap=True):
    """Pages with each day's diary after the last page of that day, and what was placed.

    A day in opened has a day page that prints its events, so its diary leaves them out.
    """
    spec = story.get("diary")
    if spec is None:
        return pages, None
    days, errors = compose(tracks, spec, punctuator(model), recap)
    for d in days:
        d["events"] = [] if d["day"] in opened else story.get("days", {}).get(d["day"], {}).get("events", [])
    chapters = chapter_days(pages)
    if story.get("sample"):
        days = [d for d in days if d["day"] in chapters.values()]
    elif chapters:
        spoken = sum(bool(letters(r["text"])) for t in tracks for r in t["rows"])
        placed = [(e["track"], k) for d in days for e in d["entries"] for k in e["rows"]]
        if len(placed) != len(set(placed)) or len(placed) != spoken:
            errors.append(f"diary holds {len(placed)} of {spoken} spoken segments")
    text = "".join(e["label"] + "".join(e["paragraphs"]) for d in days for e in d["entries"])
    text += "".join("".join(d["events"]) + chinese_date(d["day"]) for d in days) + "§·日 记录　"
    press.fonts(text)
    out, sheets = list(pages), 0
    for d in days if chapters else []:
        earlier = [c for c, when in chapters.items() if when <= d["day"]]
        chapter = max(earlier) if earlier else min(chapters)
        at = max(i for i, p in enumerate(out) if p.get("chapter") == chapter)
        anchor = out[at]
        own = chapters[chapter] == d["day"]
        label = story.get("days", {}).get(d["day"], {})
        made = paginate(d)
        if letters("".join(it["text"] for s in made for col in s["columns"] for it in col if it["kind"] == "line")) != \
                letters("".join(p for e in d["entries"] for p in e["paragraphs"])):
            errors.append("diary lines differ from its paragraphs on " + d["day"])
        for k, sheet in enumerate(made):
            out.insert(at + 1 + k, dict(
                kind="diary", photos=[], quotes=[], day=d["day"], chapter=chapter, opener=False, sheet=sheet,
                title=anchor.get("title", "") if own else label.get("title", ""),
                latin=anchor.get("latin", "") if own else label.get("latin", ""),
                theme=anchor.get("theme"), city=anchor.get("city"), events=d["events"],
                glyphs="" if sheets + k else text))
        sheets += len(made)
    if len(out) % 2:
        if out[-2]["kind"] == "index":
            del out[-2]
        else:
            out.insert(len(out) - 1, dict(kind="index", photos=[], quotes=[]))
    counts = dict(days=len(days), pages=sheets, entries=sum(len(d["entries"]) for d in days),
                  segments=sum(len(e["rows"]) for d in days for e in d["entries"]),
                  placed_by_person=sum(len(e["rows"]) for d in days for e in d["entries"] if e["by"] == "person"),
                  placed_by_recap=sum(len(e["rows"]) for d in days for e in d["entries"] if e["by"] == "recap"),
                  characters=sum(len(letters(p)) for d in days for e in d["entries"] for p in e["paragraphs"]))
    return out, dict(days=days, counts=counts, errors=errors)


def justified(self, x, y, text, width, full, ink):
    spare = width - length(text, "S", SIZE)
    gaps = len(text) - 1
    out = self.c.beginText()
    out.setTextOrigin(x, H - y)
    out.setFont(press.SERIF, SIZE)
    out.setFillColor(HexColor(ink))
    out.setCharSpace(min(spare / gaps, SIZE * .3) if full and gaps > 0 and spare > 0 else 0)
    out.textOut(text)
    self.c.drawText(out)


def draw(self, p, i):
    """One diary page on a Press or a Catalogue."""
    from .museum import roman
    catalogue = hasattr(self, "palette")
    t = self.palette if catalogue else dict(paper=PAPER, ink=INK, accent=RUST)
    numeral, script = ("B", "J") if catalogue else ("D", "I")
    self.box(0, 0, W, H, t["paper"])
    self.folio(p, i)
    sheet = p["sheet"]
    latin = p["latin"] or self.city
    heading = chinese_date(p["day"]) + ("　·　" + p["title"] if p["title"] else "")
    if sheet["first"]:
        size = min(52, 52 * (W - 76 - 70) / max(1, length(latin, script, 52)))
        self.txt(38, 78, latin, script, size, t["accent"])
        self.txt(38 + length(latin, script, size) + 16, 73, "日 记", "S", 15, t["ink"])
        self.txt(LEFT, 108, roman(p["chapter"]), numeral, 13, t["accent"])
        self.txt(LEFT + 44, 107, heading, "S", 12, t["ink"])
        self.line(LEFT, 119, W - LEFT, 119, t["accent"], .8)
        x, y = 0, 140
        for e in p["events"]:
            w = length("§ " + e, "S", 10.4) + 16
            if x and x + w > W - 2 * LEFT:
                x, y = 0, y + 19
            self.txt(LEFT + x, y, "§", "S", 10.4, t["accent"])
            self.txt(LEFT + x + length("§ ", "S", 10.4), y, e, "S", 10.4, t["ink"])
            x += w
        if p["events"]:
            self.line(LEFT, y + 14, W - LEFT, y + 14, t["accent"], .4)
    else:
        self.txt(LEFT, 42, latin, script, 17, t["accent"], width=(W - 2 * LEFT) / 2)
        self.txt(W - LEFT, 41, heading.replace("　·　", "　"), "S", 9.2, t["ink"], "right")
        self.line(LEFT, 49, W - LEFT, 49, t["accent"], .5)
    for c, column in enumerate(sheet["columns"]):
        x = LEFT + c * (COLUMN + GUTTER)
        for it in column:
            if it["kind"] == "tag":
                y = it["y"] + SIZE * sheet["ratio"] * .3
                self.box(x, y, length(it["text"], "S", TAG) + 12, 14.5, t["accent"])
                self.txt(x + 6, y + 10.4, it["text"], "S", TAG, t["paper"])
            else:
                justified(self, x + it["indent"], it["y"] + SIZE * 1.12, it["text"], COLUMN - it["indent"],
                          not it["last"], t["ink"])
