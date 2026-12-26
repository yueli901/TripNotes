"""Align timestamped ASR segments without generating new prose."""
import json
import math
import re
from collections import Counter
from functools import lru_cache
from datetime import datetime, timedelta

from opencc import OpenCC
from .clock import ESTIMATED
from .days import day, inside
from .record import pieces
from .voice import digest, sources, audio_clock
from zoneinfo import ZoneInfo
import struct

TO_SIMPLIFIED = OpenCC("t2s")
ANCHOR = re.compile(r"(?=(20\d\d)[_-]?(\d\d)[_-]?(\d\d)[ T_](\d\d)[:-]?(\d\d)[:-]?(\d\d)(?!\d))")
NOISE = re.compile(r"字幕|点赞|转发|订阅|关注我们|谢谢观看|感谢收看|明镜|点点栏目|优优独播|密码|账号|验证码|银行卡|telegram|context|远程操作|执行任务|[0-9]{7,}|(.{1,8})\1{3,}", re.I)
CUES = re.compile(r"今天|昨天|明天|刚刚|刚才|记得|终于|第一次|来到|那时候|原来|发现|感觉|觉得|喜欢|漂亮|好看|好吃|好玩|天气|好热|风景|建筑|广场|教堂|花园|王宫|城堡|火车|河边|酒店|街道|小巷|房子|屋顶|博物馆|早餐|午饭|晚餐|咖啡|西班牙|照片|拍照|路上|好像|特别|逛|走路|旅行|出发|景色|门票|清真寺|橘子|橙子|夕阳|日落|阳光|早上|下午|晚上|城里|城市|机场|好美|瓷砖|阳台|公园|好香|这边|这里")


def track_clock(path, shift=0, zone=None):
    matches = list(ANCHOR.finditer(path.stem))
    if not matches and path.suffix.lower()==".m4a" and zone:
        try:
            created,_=audio_clock(path)
            return created.astimezone(ZoneInfo(zone)).replace(tzinfo=None)+timedelta(minutes=shift)
        except (ValueError,IndexError,KeyError,struct.error,OverflowError):
            return None
    if not matches:
        return None
    return datetime(*map(int, matches[-1].groups())) + timedelta(minutes=shift)


def stamp(sec):
    h, rem = divmod(max(0, int(sec)), 3600)
    return f"{h:02d}:{rem//60:02d}:{rem%60:02d}"


def letters(s):
    return re.sub(r"[\s，。！？、,．.?!：:；;]+", "", s)


PUNCT = "，。！？、,．.?!：:；;"
WIDE = {",": "，", "?": "？", "!": "！", ";": "；", ":": "："}


def wide(text):
    text = re.sub(r"(?<=[\u3400-\u9fff])[,?!;:]|[,?!;:](?=[\u3400-\u9fff])", lambda m: WIDE[m.group()], text)
    return re.sub(r"(?<=[\u3400-\u9fff])\.(?!\d)", "。", text)


def marks(text):
    found, n = {}, 0
    for ch in text:
        if ch in PUNCT:
            found[n] = ch
        elif not ch.isspace():
            n += 1
    return found


def place(text, found):
    out, n = "", 0
    for ch in text:
        out += ch
        if not ch.isspace():
            n += 1
            out += found.get(n, "")
    return out


def restore(parts, engine=None):
    """Recognizer punctuation heard the voice, so it stays. Every pause between segments gets a mark,
    and the text-only model only chooses that mark and fills segments the recognizer left bare."""
    parts = [wide(p) for p in parts if letters(p)]
    if not parts:
        return ""
    def bare(t):
        return re.sub("[" + re.escape(PUNCT) + "]", "", t)
    guess = marks(engine.add_punctuation(bare("".join(parts)))) if engine else {}
    out, n = "", 0
    for part in parts:
        size = len(letters(part))
        if engine and not any(c in PUNCT for c in part):
            part = place(part, {k: m for k, m in marks(engine.add_punctuation(part)).items() if k < size})
        n += size
        if part[-1] not in PUNCT:
            part += guess.get(n, "，")
        out += part
    return out[:-1] + "。" if out[-1] in "，、,；：" else out


@lru_cache(maxsize=1)
def punctuator(model):
    if not model:
        return None
    import sherpa_onnx as so
    conf = so.OfflinePunctuationModelConfig(ct_transformer=str(model), num_threads=2)
    return so.OfflinePunctuation(so.OfflinePunctuationConfig(model=conf))


def punctuate(pages, tracks, model=None):
    engine = punctuator(model)
    for page in pages:
        for q in page["quotes"]:
            if q.get("punctuation"):
                if letters(q["text"]) != letters(q["punctuation"]):
                    raise ValueError("Punctuation changed transcript")
                q["text"] = q["punctuation"]
                continue
            parts = [text_for([r]) for r in tracks[q["track"]-1]["rows"][q["first"]:q["stop"]]]
            for proposal in (restore(parts, engine), restore(parts)):
                if letters(proposal) == letters(q["text"]):
                    q["text"] = proposal
                    break


def readable(row):
    # The recogniser's silence figure is left out. It runs high on a quiet voice that is transcribed well,
    # and the recogniser itself drops a segment only when its words are unsure too.
    t = row["text"].strip()
    return (0 < row["end"] - row["start"] <= 45 and not NOISE.search(t)
            and row.get("logp", 0) >= -0.96
            and (row.get("confidence") is None or row["confidence"] >= .48)
            and 0 < len(t) <= 180)


def load_tracks(directory, cache, shift=0, zone=None):
    """One track for each distinct recording, numbered from 1 in name order. A file found again is a copy of the first."""
    tracks = {}
    for p in sources(directory):
        sha = digest(p)
        clock = track_clock(p, shift, zone)
        timed = clock and ("file name" if ANCHOR.search(p.stem) else "recording")
        if sha in tracks:
            seen = tracks[sha]
            seen.setdefault("copies", []).append(p)
            if not seen["start"]:
                seen.update(start=clock, timed=timed)
            continue
        doc = json.loads((cache/(sha+".private.json")).read_text(encoding="utf8"))
        if doc["sha256"] != sha:
            raise ValueError("Transcript source mismatch")
        rows = doc["segments"]
        for r in rows:
            if not (0 <= r["start"] <= r["end"] <= doc["duration"]+2):
                raise ValueError("Segment outside recording")
        tracks[sha] = dict(id=len(tracks)+1, path=p, sha=sha, start=clock, timed=timed, duration=doc["duration"], rows=rows, cut=pieces(rows))
    return list(tracks.values())


def trip_tracks(tracks,window):
    if not window:
        return tracks
    from datetime import date
    lo,hi=map(date.fromisoformat,window)
    if lo>hi:
        raise ValueError("Invalid trip window")
    # Preserve track IDs for saved excerpt ranges and alignment keys.
    return [dict(t,rows=[],excluded=True) if t["start"] and not inside(t["start"],window) else t
            for t in tracks]


def text_for(rows):
    s = ""
    for row in rows:
        part = row["text"].strip()
        if s and part and s[-1].isascii() and part[0].isascii():
            s += " "
        s += part
    return TO_SIMPLIFIED.convert(re.sub(r"\s+", " ", s).strip())


def passages(tracks, whole=None, turns=()):
    """Stretches of speech fit to print beside photographs.

    With whole, the rows of each track after which a sentence ends, a stretch begins where a sentence
    begins and ends where one ends. Speech that offers no such stretch is left to the diary. A stretch
    also ends before a row in turns, given as (track, row), and one that begins at such a row may be a
    single short sentence. Fewer than four letters at the end of a recording are a start that was cut
    off, and are left out.
    """
    freq = Counter(re.sub(r"\W", "", r["text"]) for track in tracks for r in track["rows"])
    for track in tracks:
        rows = track["rows"]
        if not track["start"]:
            continue
        closed = whole.get(track["id"], set()) if whole is not None else None
        i = 0
        while i < len(rows):
            if closed is not None and i and i - 1 not in closed:
                i += 1
                continue
            j = i
            text = ""
            while j < len(rows):
                row = rows[j]
                key = re.sub(r"\W", "", row["text"])
                if (not readable(row) or (len(key) > 8 and freq[key] >= 5)
                        or (j > i and (row["start"] - rows[j-1]["end"] > 5
                                      or row["start"] < rows[j-1]["start"]
                                      or (track["id"], j) in turns))):
                    break
                longer = text_for(rows[i:j+1])
                if len(longer) > 165 or row["end"]-rows[i]["start"] > 50:
                    break
                text = longer
                j += 1
                if len(text) >= 74 and (text[-1] in "。！？.!?" or (j - 1 in closed if closed is not None else len(text) >= 106)):
                    break
            if closed is not None and j > i and j - 1 not in closed:
                least = 10 if (track["id"], i) in turns else 40
                j = next((e for e in range(j - 1, i, -1) if e - 1 in closed and len(text_for(rows[i:e])) >= least), i)
                text = text_for(rows[i:j])
            if closed is not None and j == len(rows):
                cut = next((e for e in range(j - 1, i, -1) if e - 1 in closed), i)
                if cut > i and len(re.findall(r"[\u3400-\u9fffA-Za-z]", text_for(rows[cut:j]))) < 4:
                    j = cut
                    text = text_for(rows[i:j])
            han = re.findall(r"[\u3400-\u9fff]", text)
            if len(han) >= 10 and len(set(han)) >= min(18, len(han)*.55) and not NOISE.search(text):
                start = rows[i]["start"]
                end = rows[j-1]["end"]
                moment = track["start"] + timedelta(seconds=start)
                cues = len(set(CUES.findall(text)))
                confidence = sum(r.get("confidence") or .65 for r in rows[i:j])/(j-i)
                score = min(cues, 5)*1.5 + min(1.0, len(text)/65)*2 + 2*confidence
                if text[-1] in "。？！.!?":
                    score += .6
                if len(han) / max(.1, end - start) < 8.5:
                    yield dict(time=moment, track=track["id"], start=start, end=end, text=text,
                               first=i, stop=j, score=score, cues=cues)
            i = max(i+1, j)


def assign(pages, tracks, minutes, reserved=(), whole=None, told=None):
    """Pair excerpts with the photographs taken while they were spoken. One that is known to tell of
    another stop is never set beside them."""
    if not pages:
        return []
    from .mentions import halt, mark, turns
    items = [q for q in passages(tracks, whole, turns(told or {}, tracks, whole))
             if not any((q["track"],i) in reserved for i in range(q["first"],q["stop"]))]
    known = [mark(told, q) if told else None for q in items]
    used, printed = set(), set()
    for page in pages:
        page["quotes"] = []
    for turn in range(2):
        choices = []
        for i, page in enumerate(pages):
            if page["kind"] != "photos" or len(page["quotes"]) != turn:
                continue
            times = [datetime.fromisoformat(r["time"]) for r in page["photos"] if r["time"] and r.get("clock") not in ESTIMATED]
            if not times:
                continue
            for j, item in enumerate(items):
                if j in used or item["text"] in printed:
                    continue
                if known[j] and known[j]["stop"] not in (None, halt(page)):
                    continue
                gap = min(abs((item["time"]-t).total_seconds()) for t in times)
                if gap > minutes*60 or (gap > 240 and not item["cues"]):
                    continue
                if turn and (gap > 240 or len(item["text"])+len(page["quotes"][0]["text"]) > 155):
                    continue
                choices.append((item["score"]-2.4*math.log1p(gap/120), i, j, gap))
        for _, i, j, gap in sorted(choices, reverse=True):
            q = pages[i]["quotes"]
            item = items[j]
            if len(q) != turn or j in used or item["text"] in printed:
                continue
            q.append(dict(item, gap=round(gap)))
            q.sort(key=lambda r: r["time"])
            printed.add(item["text"])
            used.add(j)
    for page in pages:
        if page["kind"] != "voices":
            continue
        pool = [(i, it) for i, it in enumerate(items) if i not in used and it["cues"]
                and day(it["time"]).isoformat() == page["day"] and it["text"] not in printed]
        for _ in range(4):
            seen = {q["track"] for q in page["quotes"]}
            eligible = [(it["score"]+3*(it["track"] not in seen), i, it) for i, it in pool
                        if it["text"] not in printed and len(it["text"]) >= 35 and
                        all(abs((it["time"]-q["time"]).total_seconds()) > 120 for q in page["quotes"])]
            if not eligible:
                break
            _, i, item = max(eligible)
            page["quotes"].append(item)
            used.add(i)
            printed.add(item["text"])
        page["quotes"].sort(key=lambda r: r["time"])
    return [p for p in pages if p["kind"] != "voices" or p["quotes"]]
