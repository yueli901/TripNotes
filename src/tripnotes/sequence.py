"""Turn a time-ordered contact sheet into an even sequence of illustrated chapters."""
from datetime import datetime, timedelta
from functools import lru_cache
from math import log
import re

from PIL import Image, ImageStat
import numpy as np

from .clock import ESTIMATED
from .days import HOUR, START, day as book_day
from .editor import excerpt
from .passages import assign, letters


def cover_score(r, folder):
    with Image.open(folder / r["file"]) as im:
        im.thumbnail((72, 90))
        stat = ImageStat.Stat(im.convert("HSV"))
        sat, light = stat.mean[1:]
        score=sat/90 + stat.stddev[2]/80 - abs(light-150)/150 - 4*abs(log(r["ratio"]/.74))
        if r.get("topics"):
            city={"view","bridge","church","arches","coast","sky","tram","street","water","night","square"}
            kind=next(iter(r["topics"]))
            score+=.26*(r["aesthetic"]-5)+.95*int(kind in city)
            if kind in {"screen","package","paper","food","wine","dessert","coffee","flight","road"}:
                score-=1.6
        return score


def choose_cover(index,folder):
    photos=list(index.values())
    scores=np.array([cover_score(r,folder) for r in photos])
    path=folder/"features.private.npz"
    if path.exists() and len(photos)>1:
        with np.load(path) as features:
            vectors=np.stack([features[str(r["number"])] for r in photos])
        sims=vectors@vectors.T
        scenes=np.array([r.get("scene") for r in photos])
        for j,r in enumerate(photos):
            other=sims[j,scenes!=r.get("scene")]
            if other.size:
                scores[j]+=.9*np.mean(np.sort(other)[-7:])
    return photos[int(scores.argmax())]["number"]


def when(r):
    return datetime.fromisoformat(r["time"]) if r["time"] else None


def day(r):
    t = when(r)
    return book_day(t).isoformat() if t else r["day"]


def between(a,b):
    return abs((when(a)-when(b)).total_seconds()) if when(a) and when(b) else 0


def partition(roll):
    n = len(roll)
    if n < 4:
        return [roll]
    @lru_cache(None)
    def plan(i, parity):
        if i == n:
            return (0 if parity == 0 else 100000), []
        best = float("inf"), []
        for k in range(1, min(5,n-i)+1):
            group = roll[i:i+k]
            span = between(group[0], group[-1])
            target = 4.1 if span <= 12 and i else 2.65
            if i == 0:
                target = 2.1
            cost = (k-target)**2*.65 + (1.35 if k==1 and i else 0)
            if k >= 4 and span >= 300:
                cost += 6
            for a,b in zip(group,group[1:]):
                gap = between(a,b)
                if a.get("scene")!=b.get("scene"):
                    cost+=4.5
                if gap > 120:
                    cost += min(6,log(gap/120))
            if i+k < n and between(group[-1],roll[i+k]) < 4:
                cost += 1.6
            after, groups = plan(i+k, 1-parity)
            if cost+after < best[0]:
                best = cost+after, [group]+groups
        return best
    return plan(0,0)[1]


def hosts(story):
    """For each photograph the story sets beside another, the photograph at the head of its chain."""
    moves = {int(n): int(m) for n, m in story.get("beside", {}).items()}
    found = {}
    for n in moves:
        k, seen = n, set()
        while k in moves:
            if k in seen:
                raise ValueError(f"Photographs {', '.join(map(str, sorted(seen)))} are set beside each other in a ring")
            seen.add(k)
            k = moves[k]
        found[n] = k
    return found


def beside(rows, story):
    """The rows with each photograph that the story sets beside another moved to follow it, marked with the
    number of that one under beside. It keeps its own time. Several set beside one photograph follow it in
    their own order."""
    moves = {int(n): int(m) for n, m in story.get("beside", {}).items()}
    present = {r["number"] for r in rows}
    for n in hosts(story):
        for k in (n, moves[n]):
            if k not in present:
                raise ValueError(f"Photograph {n} is set beside {moves[n]}, and {k} is not among the photographs of the pages")
    after = {}
    for r in rows:
        if r["number"] in moves:
            r["beside"] = moves[r["number"]]
            after.setdefault(moves[r["number"]], []).append(r)
    out = []

    def put(r):
        out.append(r)
        for f in after.get(r["number"], []):
            put(f)
    for r in rows:
        if r["number"] not in moves:
            put(r)
    return out


def pages(subset, story):
    """The photographs of a chapter in groups of a page. A photograph set beside another stands at the time
    and in the scene of the head of its chain, so it goes on that one's page when the page has room."""
    head = hosts(story)
    by = {r["number"]: r for r in subset}
    view = []
    for r in subset:
        lead = by.get(head.get(r["number"]))
        view.append(dict(r, time=lead["time"], scene=lead.get("scene")) if lead else r)
    groups, start = [], 0
    for g in partition(view):
        groups.append(subset[start:start + len(g)])
        start += len(g)
    return groups


def dates(rows, tracks):
    return sorted({day(r) for r in rows if day(r)!="undated"} |
                  {book_day(t["start"]).isoformat() for t in tracks if t["start"] and t["rows"]})


def chapters(rows, tracks, story):
    """The chapters with their photographs. A photograph set beside another goes in that one's chapter."""
    head = hosts(story)
    by = {r["number"]: r for r in rows}

    def host(r):
        return by.get(head.get(r["number"]), r)
    if story.get("chapters"):
        result = []
        chapters = story["chapters"]
        starts = [c["from"] for c in chapters]
        if starts != sorted(set(starts)) or min(r["number"] for r in rows) < starts[0]:
            raise ValueError("Chapter starts must be increasing and cover the entire roll")
        for i, spec in enumerate(chapters):
            subset = [r for r in rows if starts[i] <= host(r)["number"] and (i+1==len(starts) or host(r)["number"]<starts[i+1])]
            result.append((spec, subset))
        return result
    result = []
    by_day = {d:[] for d in dates(rows, tracks)}
    for r in rows:
        by_day.setdefault(day(host(r)), []).append(r)
    for d, subset in by_day.items():
        label=story.get("days",{}).get(d,{})
        result.append((dict(day=d,title=label.get("title",""),latin=label.get("latin",""),theme=label.get("theme"),city=label.get("city")), subset))
    return result


def topic_page(pages,q,choice):
    from .insight import TOPICS
    from .visits import SHOWN
    topics=choice.get("topics") or [k for k,(_,pattern) in TOPICS.items() if re.search(pattern,q["text"])]
    if set(topics)-set(TOPICS):
        raise ValueError("Unknown image topic")
    matches=[]
    for i,page in enumerate(pages):
        if len(page["quotes"])>=2 or len(q["text"])+sum(len(k["text"]) for k in page["quotes"])>160:
            continue
        for r in page["photos"]:
            evidence=r.get("topics",{})
            for rank,k in enumerate(evidence):
                if k in topics and rank<SHOWN[0] and evidence[k]>=SHOWN[1]:
                    score=evidence[k]-.016*rank-.055*len(page["quotes"])
                    matches.append((score,-i,r["number"],k))
    if matches:
        _,neg,n,k=max(matches)
        q.update(association="topic",topic=k,anchor=n)
        return pages[-neg]


def recall_hours(text):
    periods=[(r"早餐|早上|早饭|清晨",4,12),(r"午餐|午饭|中午",11,16),
             (r"下午茶|下午",12,19),(r"晚餐|晚饭|晚上|夜景|天黑",17,27)]
    intervals=[(a,b) for pattern,a,b in periods if re.search(pattern,text)]
    return range(max(a for a,b in intervals),min(b for a,b in intervals)) if intervals else range(HOUR,HOUR+24)


def recollect(pages,tracks,reserved=(),whole=None,told=None):
    """Pair what is told afterwards with the photographs it is about.

    An excerpt whose stop is known goes beside a photograph that shows its topic: on a page of that
    stop, else on a page at no stop on the way to or from it. The first one that names a stop is the
    arrival there: it stands on the first such page that shows what the name says or what the excerpt
    speaks of, else on the first page of the stop left free. The others that name the stop choose
    next, then the rest. What follows the name of the day's last stop goes only to pages after that
    stop. An excerpt that is off the thread of its day stays in the diary. Without stops, the topic
    alone decides, within the day.
    """
    from .insight import TOPICS
    from .mentions import gaps,halt,mark,turns
    from .passages import passages
    told=told or {}
    available=[p for p in pages if not p["quotes"] and any(r.get("topics") for r in p["photos"])]
    if not available and not told:
        return
    used=set(reserved)
    printed=set()
    for p in pages:
        for q in p["quotes"]:
            printed.add(q["text"])
            used.update((q["track"],k) for k in range(q["first"],q["stop"]))
    seen=set()
    taken,openers={},{}
    between=gaps(pages) if told else {}
    dull={"portrait","street","view","night","sky","paper","screen","road","store","hotel"}

    def free(stop):
        return [p for p in pages if p["kind"]=="photos" and not p["quotes"] and halt(p)==stop]

    def beside(stop,later=False):
        return [p for n,p in enumerate(pages) if not p["quotes"] and stop in between.get(n,())[:1 if later else 2]]

    def shows(groups,kinds,spent=()):
        # The words for a dish and for a table are much the same, so a picture of either answers to both.
        plate={"food","dining"}
        for group in groups:
            found=[(r["topics"][kind],-i,r["number"],kind,p) for i,p in enumerate(group) for r in p["photos"]
                   for kind in [next(iter(r.get("topics",{})),None)]
                   if (kind in kinds or (kind in plate and plate&set(kinds))) and kind not in spent and r["topics"][kind]>=.235]
            if found:
                return found
        return []

    def skipped(q):
        return (q["text"] in printed or any((q["track"],k) in used for k in range(q["first"],q["stop"]))
                or re.search("明天|上次|前天|上周|去年|工作|开会|银行卡|手机号码|尿酸|血压|身体|生病|医院|地址|身份证|护照",q["text"]))
    offered=[(q,mark(told,q) if told else None) for q in passages(tracks,whole,turns(told,tracks,whole))]
    arrival={}
    for q,known in sorted(offered,key=lambda item:item[0]["time"]):
        if known and known["named"] and not skipped(q):
            arrival.setdefault(known["stop"],q)

    def rank(item):
        q,known=item
        named=bool(known and known["named"])
        return (0 if named and arrival.get(known["stop"]) is q else 1 if named else 2,-q["score"])
    for q,known in sorted(offered,key=rank):
        if skipped(q):
            continue
        topics=[k for k,(_,pattern) in TOPICS.items() if re.search(pattern,q["text"]) and k not in dull]
        actionable=[k for k in topics if re.search(TOPICS[k][1],q["text"][:50])]
        if known:
            at,tail=(known["stop"],False) if known["stop"] is not None else (known.get("after"),True)
            if at is None:
                continue
            groups=[beside(at,True)] if tail else [free(at),beside(at)]
            called=[k for k,(_,pattern) in TOPICS.items() if k not in dull and re.search(pattern,known.get("name",""))]
            if arrival.get(at) is q:
                printed.add(q["text"])
                found=shows(groups,called) or shows(groups,actionable)
                if found:
                    _,_,n,kind,page=max(found,key=lambda c:(c[1],c[0]))
                    page["quotes"].append(dict(q,anchor=n,topic=kind,association="place",place=at,named=True))
                else:
                    openers[at]=q
                continue
            found=shows(groups,actionable+called,taken.get((at,tail),()))
            if found:
                _,_,n,kind,page=max(found,key=lambda c:c[:3])
                page["quotes"].append(dict(q,anchor=n,topic=kind,association="place",place=at,named=known["named"],
                                           **(dict(after=True) if tail else {})))
                taken.setdefault((at,tail),set()).add(kind)
                printed.add(q["text"])
            continue
        if not topics or "昨天" in q["text"][12:] or ("昨天" in q["text"] and "今天" in q["text"]):
            continue
        if not actionable or len({"meal" if k in ("food","fish","dining") else k for k in topics})>3:
            continue
        hours=recall_hours(q["text"])
        # After-midnight diaries often describe the preceding daytime outing.
        d=q["time"]-timedelta(days=1) if "昨天" in q["text"] else q["time"]-START
        candidates=[]
        for page in available:
            if page["quotes"]:
                continue
            for r in page["photos"]:
                if not r.get("time") or day(r)!=d.date().isoformat():
                    continue
                seconds=(q["time"]-when(r)).total_seconds()
                kind=next(iter(r.get("topics",{})),None)
                if ((when(r).hour-HOUR)%24+HOUR not in hours):
                    continue
                # A memo may also be spoken on arrival, up to an hour before the matching photo.
                if (kind in actionable and (day(r),kind) not in seen and r["topics"][kind]>=.235
                        and -3600<=seconds<=36*3600):
                    candidates.append((r["topics"][kind],-seconds,r["number"],kind,page))
        if candidates:
            _,gap,n,kind,target=max(candidates,key=lambda c:c[:3])
            target["quotes"].append(dict(q,anchor=n,topic=kind,association="reflection" if gap<=0 else "topic",
                                         gap=round(abs(gap))))
            seen.add((d.date().isoformat(),kind))
            printed.add(q["text"])
    for stop,q in openers.items():
        for page in free(stop)[:1]:
            page["quotes"].append(dict(q,anchor=page["photos"][0]["number"],topic=None,association="place",place=stop,named=True))


def edited(pages, spec, tracks):
    for p in pages:
        p["quotes"] = []
    for choice in spec["quotes"]:
        if isinstance(choice, str):
            choice = dict(range=choice)
        q = excerpt(tracks, choice["range"])
        if "punctuation" in choice:
            if letters(choice["punctuation"]) != letters(q["text"]):
                raise ValueError("Only punctuation can change " + choice["range"])
            q["text"] = q["punctuation"] = choice["punctuation"]
        def distance(page):
            return min((abs((q["time"]-when(r)).total_seconds()) for r in page["photos"] if r["time"] and r.get("clock") not in ESTIMATED), default=1e8)
        if "with" in choice:
            page=min(pages,key=lambda p:min((abs(r["number"]-choice["with"]) for r in p["photos"]),default=1e8))
            q["association"]="editor"
        elif choice.get("reflection") or "topics" in choice:
            page=topic_page(pages,q,choice)
            if page is None:
                if choice.get("strict",True):
                    continue
                page=min(pages,key=lambda p:len(p["quotes"]))
                q["association"]="chapter"
        else:
            page = min(pages, key=lambda p:distance(p) + 55*len(p["quotes"]))
            q["association"]="time"
        q["gap"] = round(distance(page)) if distance(page)<1e8 else None
        page["quotes"].append(q)
    for page in pages:
        page["quotes"].sort(key=lambda q:q["time"])


def sequence(photos, folder, tracks, story, minutes, engine=None, told=None):
    index = {r["number"]:r for r in photos if r.get("file") and "error" not in r}
    for repeated, keep in story.get("repeats",{}).items():
        target = index.pop(int(repeated))
        target.pop("file")
        target["duplicate"] = dict(of=index[keep]["name"],reason="reviewed burst")
    for r in photos:
        if "duplicate" in r:
            parent = next(p for p in photos if p["name"] == r["duplicate"]["of"])
            if "duplicate" in parent:
                r["duplicate"]["of"] = parent["duplicate"]["of"]
    by_num={r["number"]:r for r in photos}
    for ignored, reason in story.get("omit",{}).items():
        target = index.pop(int(ignored),by_num[int(ignored)])
        target.pop("file",None)
        target.pop("duplicate",None)
        target["omitted"] = reason
    for n in story.get("feature",[]):
        index[n]["feature"]=True
    clippings = [index.pop(n) for n in story.get("clippings",[])]
    if not index:
        raise ValueError("No photograph is left to print. Check the trip window, and omit and clippings in the story file")
    cover = index.pop(story["cover"]) if "cover" in story else index.pop(choose_cover(index,folder))
    rows = list(index.values())
    if not story.get("chapters") and all(r.get("time") for r in rows):
        rows.sort(key=lambda r:(r["time"],r["number"]))
    rows = beside(rows, story)
    spans = dates(rows+[cover],tracks)
    body = []
    auto = []
    curated = set()
    for number, (spec, subset) in enumerate(chapters(rows, tracks, story) if rows else [],1):
        if not subset and not spec.get("day"):
            continue
        d = spec.get("day") or subset[0]["day"]
        meta = dict(day=d, chapter=number, theme=spec.get("theme"), city=spec.get("city"), title=spec.get("title",""), latin=spec.get("latin",""))
        chunk = [dict(dict(meta,day=g[0]["day"]),kind="photos",photos=g,quotes=[]) for g in pages(subset, story) if g]
        if not chunk or spec.get("voices"):
            chunk.append(dict(**meta,kind="voices",photos=[],quotes=[]))
        if "quotes" in spec:
            edited(chunk,spec,tracks)
            for p in chunk:
                for q in p["quotes"]:
                    key=f'{q["track"]}.{q["first"]+1}-{q["stop"]}'
                    value=story.get("punctuation",{}).get(key)
                    if value:
                        if letters(value)!=letters(q["text"]):
                            raise ValueError("Only punctuation can change "+key)
                        q["text"]=q["punctuation"]=value
            curated.update((q["track"],k) for p in chunk for q in p["quotes"] for k in range(q["first"],q["stop"]))
        else:
            auto.extend(chunk)
        body.extend(chunk)
    whole = None
    if engine:
        from .sentences import ends
        whole = {t["id"]: ends(t["rows"], engine) for t in tracks}
    assign(auto,tracks,minutes,curated,whole,told)
    if story.get("match_reflections",True):
        recollect(auto,tracks,curated,whole,told)
    body = [p for p in body if p["photos"] or p["quotes"]]
    for i,p in enumerate(body):
        p["opener"] = i==0 or body[i-1]["chapter"]!=p["chapter"]
    leaves=(len(clippings)+5)//6
    for i in range(leaves):
        body.append(dict(kind="clippings",photos=clippings[i*len(clippings)//leaves:(i+1)*len(clippings)//leaves],quotes=[]))
    if len(body)%2:
        body.append(dict(kind="index",photos=[],quotes=[]))
    return [dict(kind="cover",photos=[cover],quotes=[],dates=spans)] + body + [
        dict(kind="back",photos=[],quotes=[],dates=spans)]
