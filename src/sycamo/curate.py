"""Group nearby exposures and select representatives without modifying the roll."""
from datetime import datetime
from math import sin,cos,asin,sqrt,radians
import json
import numpy as np

from . import measures,stills
from .clock import ESTIMATED
from .voice import digest

PORTRAIT=.025
"""The least share of a frame that a person covers in a portrait, times the detector's score."""


def metres(a,b):
    if not (a and b):
        return None
    lat1,lon1,lat2,lon2=map(radians,a+b)
    k=sin((lat2-lat1)/2)**2+cos(lat1)*cos(lat2)*sin((lon2-lon1)/2)**2
    return round(12742000*asin(sqrt(min(1,k))))


def elapsed(a,b):
    if a.get("clock")==b.get("clock")=="outlier" and a["roll"]==b["roll"]:
        return abs((datetime.fromisoformat(a["local_time"])-datetime.fromisoformat(b["local_time"])).total_seconds())
    if a["time"] and b["time"]:
        return abs((datetime.fromisoformat(a["time"])-datetime.fromisoformat(b["time"])).total_seconds())


def rough(row):
    return row.get("clock") in ESTIMATED


def subject(row):
    return next(iter(row.get("topics",{})),None)


def chosen(story):
    """The photographs a person chose: kept, featured, cut out, the cover, and both of each pair set beside."""
    pairs=[int(k) for pair in story.get("beside",{}).items() for k in pair]
    return set(story.get("keep",[])+story.get("clippings",[])+story.get("feature",[])+pairs)|(
        {story["cover"]} if story.get("cover") else set())


def reserve(photos,story):
    forced=chosen(story)
    choices=set(story.get("reserve",[]))
    for row in photos:
        n=row["number"]
        if n in forced or str(n) in story.get("omit",{}) or "file" not in row:
            continue
        aspect=max(row["ratio"],1/row["ratio"])
        screenshot=(not row.get("device") and
                    ((row["name"].lower().endswith(".png") and 1.7<=aspect<=2.35)
                    or (subject(row)=="screen" and aspect>1.6)))
        reason=("手机截图" if screenshot else "指定备选" if n in choices else
                "无拍摄时间" if row.get("roll") and row.get("day")=="undated" and row.get("clock")!="outlier" else None)
        if reason:
            row.update(backup=reason,omitted=reason)
            row.pop("file")


def cluster(photos,minutes=25,radius=320):
    index=0
    prev=anchor=timed=None
    for row in photos:
        if "error" in row:
            continue
        # A frame without a clock joins the scene before it, so it must not hide the gap after it.
        t=elapsed(row,timed if row.get("time") and timed else prev) if prev else None
        delta=metres(row.get("gps"),anchor)
        jump=metres(row.get("gps"),prev.get("gps")) if prev else None
        reason=None
        if prev is None:
            reason="first"
        elif subject(row)==subject(prev)=="flight" and t is not None and t<3*3600:
            anchor=row.get("gps")
        elif (row.get("clock")=="outlier")!=(prev.get("clock")=="outlier"):
            reason="reset"
        elif t is not None and t>minutes*60:
            reason="time"
        elif jump is not None and jump>radius or delta is not None and delta>radius*1.5:
            reason="location"
        elif t is None and prev["day"]!=row["day"]:
            reason="unplaced"
        if reason:
            index+=1
            row["boundary"]=reason
            anchor=row.get("gps")
        if anchor is None:
            anchor=row.get("gps")
        row["scene"]=index
        prev=row
        if row.get("time"):
            timed=row


def scenes(photos,vectors,story,minutes=10,like=.3,side=3,least=2):
    """Cut the scenes of cluster again where the picture changes, then where a person split or joined them.

    After a pause of ten minutes or more within a scene, a new one starts when no photograph among the
    three before the pause is like any among the three after it. Likeness is the cosine of the vectors
    of a scan with models. One photograph alone on a side, such as a close-up at the end of a walk, is
    too little to cut on, so each side needs two. A photograph under `split` starts a scene, and one
    under `join` stays in the scene of the photograph before it.
    """
    rows=[r for r in photos if "scene" in r]
    split,join=set(story.get("split",[])),set(story.get("join",[]))
    index,timed,found=0,None,[]
    for i,row in enumerate(rows):
        prev=rows[i-1] if i else None
        new=prev is None or row["scene"]!=prev["scene"]
        t=elapsed(row,timed if row.get("time") and timed else prev) if prev else None
        if not new and t is not None and t>=minutes*60:
            before=[vectors[r["number"]] for r in rows[max(0,i-side):i] if r["scene"]==row["scene"] and r["number"] in vectors]
            after=[vectors[r["number"]] for r in rows[i:i+side] if r["scene"]==row["scene"] and r["number"] in vectors]
            if len(before)>=least and len(after)>=least and max(float(a@b) for a in before for b in after)<like:
                row["boundary"],new="picture",True
        if prev and not new and row["number"] in split:
            row["boundary"],new="story",True
        elif prev and new and row["number"] in join:
            row.pop("boundary",None)
            new=False
        index+=new
        found.append(index)
        if row.get("time"):
            timed=row
    for row,n in zip(rows,found):
        row["scene"]=n


def rate(r,own):
    """A photograph's quality from what its still measures, with the largest person in it counted for it."""
    # The NumPy types they were measured in: plain floats would keep the whole sum in single precision.
    sharp,contrast,clipped=np.float32(own["sharp"]),np.float64(own["contrast"]),np.float64(own["clipped"])
    human=max(((c-a)*(d-b)*s for a,b,c,d,s in r.get("people",[])),default=0)
    r["highlights"]=own["highlights"]
    r["quality"]=round(float(np.log1p(sharp)*.18+min(1,contrast/65)-clipped*1.6+min(1.1,human*2.5)),3)
    r["human_share"]=round(human,3)


def measure(folder,r):
    """Rate one photograph by its still, and give back what a pair needs of the still."""
    own,parts=measures.still(folder/r["file"])
    rate(r,own)
    return parts


def features(folder):
    """The likeness vector of each photograph by its number, when the scan had models."""
    archive=folder/"features.private.npz"
    if not archive.exists():
        return {}
    with np.load(archive) as vec:
        return {int(k):vec[k] for k in vec.files}


def measurements(rows,folder,shelf=None):
    """Rate each photograph, and measure it with each of the twenty before it taken within five minutes,
    or at any time when a clock was read off other photographs. With a shelf of the store, the measures
    are kept by the bytes of the stills, and only a new still or a new pair is measured."""
    vectors=features(folder)
    names={r["number"]:digest(folder/r["file"]) if shelf else r["number"] for r in rows}
    kept={k:(shelf and shelf.get(shelf.key(name))) or dict(pairs={}) for k,name in names.items()}
    parts,changed={},set()
    def look(r):
        k=r["number"]
        if k not in parts:
            kept[k]["own"],parts[k]=measures.still(folder/r["file"])
        return parts[k]
    for r in rows:
        if "own" not in kept[r["number"]]:
            look(r)
            changed.add(r["number"])
        rate(r,kept[r["number"]]["own"])
    pairs=[]
    for j,b in enumerate(rows):
        for a in rows[max(0,j-20):j]:
            diff=elapsed(a,b)
            # A clock read off other photographs orders frames but cannot tell seconds apart.
            if rough(a) or rough(b):
                diff=None
            elif diff is None or diff>300:
                continue
            i,k=a["number"],b["number"]
            align=diff is None or diff<60
            found=kept[k]["pairs"].get(names[i])
            if found is None or align and "shared" not in found:
                found=kept[k]["pairs"][names[i]]=measures.pair(look(a),look(b),align)
                changed.add(k)
            shared,residual=(found["shared"],found["residual"]) if align else (0,255)
            score=round(float(vectors[i]@vectors[k]),5) if vectors else 0
            pairs.append(dict(a=i,b=k,dt=diff,cos=score,sift=found["sift"],ham=found["ham"],mad=found["mad"],rms=found["rms"],
                              shared=shared,residual=residual))
    if shelf:
        for k in changed:
            shelf.keep(shelf.key(names[k]),kept[k])
    return pairs


def similar(p):
    if p["dt"] is None:
        return (p["cos"]>.93 and not p.get("pose_change") or p["sift"]>.22
                or p["shared"]>=.85 and p["residual"]<15 or p["ham"]<12 and p["mad"]<14 and p["rms"]<25)
    if p["dt"]>130:
        return False
    if p["cos"]<.90 and (p.get("pose_change") or
            (p["sift"]<.01 and p["mad"]>64 and p["shared"]<.65 and not p.get("washed_out"))):
        return False
    return (p["cos"]>.85 and p["dt"]<=20 or p["cos"]>.70 and p["dt"]<=10
            or p["cos"]>.61 and p.get("washed_out",False) and p["dt"]<70
            or p["cos"]>.65 and p["dt"]<=9 and p["sift"]>.01
            or p["cos"]>.68 and p["dt"]<=5
            or p["sift"]>.22 or p["shared"]>=.85 and p["residual"]<15
            or p["ham"]<12 and p["mad"]<14 and p["rms"]<25)


def same_view(a,b,pair):
    if a.get("clock")==b.get("clock")=="outlier" and a.get("roll")==b.get("roll"):
        return pair["dt"]<=300 and pair["cos"]>.80 and pair["mad"]<43 and pair.get("sift",0)>.025
    known=pair["dt"] is not None
    if (a.get("topics") and b.get("topics") and a["scene"]==b["scene"] and
            abs(a["ratio"]-b["ratio"])<.03 and (not known or pair["dt"]<=175) and not pair.get("pose_change") and
            len(a.get("recurring",[]))==len(b.get("recurring",[])) and
            abs(a["human_share"]-b["human_share"])<.03 and pair["cos"]>.91 and
            pair["mad"]<29 and pair["rms"]<44):
        return True
    if ((not known or pair["dt"]<=90) and pair["cos"]>=.93 and pair["mad"]<40 and a["scene"]==b["scene"]
            and abs(a["ratio"]-b["ratio"])<.025 and not pair.get("pose_change")
            and max(a["human_share"],b["human_share"])<.015):
        return True
    return (known and 20<pair["dt"]<=90 and pair["cos"]>.92 and pair["mad"]<23 and pair["rms"]<38
            and a["scene"]==b["scene"] and abs(a["ratio"]-b["ratio"])<.025
            and max(a["human_share"],b["human_share"])<.015)


def merit(row):
    """How well a photograph is made, with the travellers in it counted for it."""
    return (row["quality"]-2.2*row["highlights"]+.19*(row.get("aesthetic",5)-5)
            +.42*min(2,len(row.get("recurring",[]))))


def representative(candidates,by_id):
    # A page at 300 dots per inch takes about eight megapixels. A smaller picture, such as a frame of a
    # video clip, gives way to one with twice its pixels.
    most=max(by_id[k].get("pixels",0) for k in candidates)
    candidates=[k for k in candidates if by_id[k].get("pixels",0)>=min(8e6,most/2)]
    def score(k):
        return merit(by_id[k]),-k
    best=max(candidates,key=score)
    if by_id[best]["human_share"]>=.01:
        return best
    # Repeated, well-contained figures are stronger evidence of a portrait than a lone passerby.
    portraits={k for k in candidates if any(
        s>=.75 and .02<a<c<.98 and .02<b<d<.98 and d-b>=.25 and (c-a)*(d-b)*s>=PORTRAIT
        for a,b,c,d,s in by_id[k].get("people",[]))}
    if len(portraits)>=2:
        portrait=max(portraits,key=score)
        if score(portrait)[0]>=score(best)[0]-.15:
            return portrait
    return best


def turned(a,b):
    """An upright frame and a wide one are two views."""
    return (a["ratio"]>=1)!=(b["ratio"]>=1)


def figures(row):
    """The people of some size in a frame: each as large as the subject of a portrait, by the share of the
    frame its box covers times the detector's score."""
    return sum((c-a)*(d-b)*s>=PORTRAIT for a,b,c,d,s in row.get("people",[]))


def others(a,b,cos):
    """Different people: another number of people of some size, unless the two frames are all but the same."""
    return cos<.965 and figures(a)!=figures(b)


def close(x):
    """Whether two frames of one group look alike enough. After a short exact gap likeness will do. Without
    one, only close likeness does, and two frames measured as a pair must also pass the rule for a pair
    themselves, so that the stages of a sunrise are not gathered one link at a time. Two frames never
    measured must be all but the same."""
    if x.get("dt") is not None:
        return x.get("cos",1)>=.68
    if "sift" in x:
        return x["cos"]>=.85 and similar(x)
    return x.get("cos",1)>=.93


def bursts(items,pairs,vectors,apart=()):
    """The groups of frames that show one view, by number. Every two frames of a group look alike, are the
    same way up and show the same people, so that groups do not chain. A frame under apart stands alone."""
    by_id={r["number"]:r for r in items}
    groups={n:{n} for n in by_id}
    evidence={(p["a"],p["b"]):p for p in pairs}
    def link(i,j):
        found=evidence.get(tuple(sorted((i,j))))
        return found or (dict(cos=float(vectors[i]@vectors[j])) if i in vectors and j in vectors else {})
    for pair in sorted(pairs,key=lambda item:-item["cos"]):
        left,right=by_id[pair["a"]],by_id[pair["b"]]
        sizes=left["human_share"],right["human_share"]
        if pair["cos"]<.965 and left.get("recurring") and right.get("recurring") and len(left["recurring"])!=len(right["recurring"]):
            pair["pose_change"]=True
            continue
        pair["pose_change"]=min(sizes)>.2 and abs(sizes[0]-sizes[1])>.13
        pair["washed_out"]=abs(left["highlights"]-right["highlights"])>.155
        if not similar(pair):
            continue
        a,b=pair["a"],pair["b"]
        links=[(i,j,link(i,j)) for i in groups[a] for j in groups[b]]
        if any(i in apart or j in apart or turned(by_id[i],by_id[j]) or others(by_id[i],by_id[j],x.get("cos",1))
               for i,j,x in links):
            continue
        if any(not close(x) or x.get("pose_change") for i,j,x in links if i!=a or j!=b):
            continue
        members=groups[a]|groups[b]
        for i in members:
            groups[i]=members
    return groups


def select(rows,folder,story,shown=(),store=None):
    """Scenes, duplicates and the photographs set aside. shown holds the identifiers of the photographs
    that posts show: like a person's own choice, such a photograph is never dropped as a duplicate. A store
    keeps the measures of the stills."""
    items=[r for r in rows if "file" in r and "error" not in r]
    ordered=sorted(items,key=lambda r:r["time"]) if all(r.get("time") for r in items) else items
    vectors=features(folder)
    cluster(ordered)
    scenes(ordered,vectors,story)
    reserve(items,story)
    items=[r for r in items if "file" in r]
    pairs=measurements(items,folder,store and store.shelf("measures",[measures.__file__,stills.__file__],("cv2",)))
    apart=set(story.get("apart",[]))
    groups=bursts(items,pairs,vectors,apart)
    by_id={r["number"]:r for r in items}
    protected=chosen(story)|{r["number"] for r in items if r["sha256"] in shown}
    for i,group in groups.items():
        if len(group)<2 or i!=min(group):
            continue
        keep=group & protected
        omitted=set(map(int,story.get("omit",{})))
        winner=representative(keep or (group-omitted) or group,by_id)
        for j in sorted(group-keep-{winner}):
            r=by_id[j]
            r["duplicate"]=dict(of=by_id[winner]["name"],reason="same view",group=sorted(group))
            r.pop("file")
    for p in sorted(pairs,key=lambda item:-item["cos"]):
        a,b=by_id[p["a"]],by_id[p["b"]]
        if ("file" not in a or "file" not in b or not same_view(a,b,p)
                or a["number"] in protected or b["number"] in protected
                or {a["number"],b["number"]}&apart or others(a,b,p["cos"])
                or any(str(r["number"]) in story.get("omit",{}) for r in (a,b))):
            continue
        winner=by_id[representative([a["number"],b["number"]],by_id)]
        other=b if winner is a else a
        for row in items:
            if row.get("duplicate",{}).get("of")==other["name"]:
                row["duplicate"]["of"]=winner["name"]
        other["duplicate"]=dict(of=winner["name"],reason="stationary view",group=[p["a"],p["b"]])
        other.pop("file")
    for r in items:
        if "file" in r and (r["human_share"]>.09 or r.get("recurring")):
            r["feature"]=True
    journeys={}
    for r in items:
        if "file" in r and subject(r)=="flight" and not r.get("recurring") and str(r["number"]) not in story.get("omit",{}):
            journeys.setdefault(r["scene"],[]).append(r)
    for group in journeys.values():
        if len(group)<=3:
            continue
        def variation(row):
            gap=min(elapsed(row,group[0]) or 0,elapsed(row,group[-1]) or 0)
            return row.get("aesthetic",0)+.2*row["quality"]+min(1.4,gap/330)
        middle=max(group[1:-1],key=variation)
        for r in group[1:-1]:
            if r!=middle and r["number"] not in protected:
                r.update(backup="同一航程",omitted="同一航程")
                r.pop("file")
    return pairs


def choose(photos,folder,story,shown=(),store=None):
    """Scenes, duplicates and the photographs set aside, as the book and a day both take them. Without
    the vectors of a scan with models, the scenes and the set-aside photographs alone."""
    if (folder/"features.private.npz").is_file():
        return select(photos,folder,story,shown,store)
    cluster(photos)
    scenes(photos,{},story)
    reserve(photos,story)
    return None


def main(argv=None):
    import argparse
    from pathlib import Path
    from .review import contact_sheet
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    args=parser.parse_args(argv)
    folder=args.folder
    rows=json.loads((folder/"photos.private.json").read_text(encoding="utf8"))
    pairs=select(rows,folder,{})
    (folder/"pairs.private.json").write_text(json.dumps(pairs),encoding="utf8")
    (folder/"candidates.private.json").write_text(json.dumps(rows),encoding="utf8")
    contact_sheet(folder,"candidates")


if __name__ == "__main__":
    main()
