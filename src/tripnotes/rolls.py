"""Build a single chronological, content-addressed index from named camera rolls."""
from collections import defaultdict
from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image

from .clock import PLACED
from .days import day, inside, opening
from .voice import digest


def normalized(stamp,offset,zone):
    if not stamp or not offset or not zone:
        return stamp
    try:
        clock=datetime.strptime(stamp+offset,"%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return stamp
    return clock.astimezone(zone).replace(tzinfo=None).isoformat()


def inventory(root,rolls,zone=None,window=None,recovery=None):
    from .stills import FORMATS, ordered_name, photograph_time
    if len(set(rolls))!=len(rolls):
        raise ValueError("Repeated roll")
    zone=ZoneInfo(zone) if zone else None
    if window:
        start,end=(datetime.strptime(v,"%Y-%m-%d").date().isoformat() for v in window)
        if start>end:
            raise ValueError("Invalid trip window")
    batches=[]
    for roll in rolls:
        folder=root/roll
        if Path(roll).name!=roll or roll in ("",".","..") or folder.is_symlink() or not folder.is_dir():
            raise ValueError("Expected a direct photo subdirectory")
        batch=[]
        for p in sorted(folder.iterdir(),key=ordered_name):
            if not p.is_file() or p.is_symlink() or p.suffix.lower() not in FORMATS:
                continue
            with Image.open(p) as f:
                stamp,kind=photograph_time(f)
                ex=f.getexif()
                offset=str(ex.get_ifd(34665).get(36881) or ex.get(36881) or "").strip("\x00 ")
                clock=normalized(stamp,offset,zone)
                batch.append(dict(roll=roll,name=p.relative_to(root).as_posix(),sha256=digest(p),
                                  device=str(ex.get(272) or ""),time=clock,local_time=stamp,
                                  offset=offset,clock="zone" if clock!=stamp else kind))
        if not batch:
            raise ValueError("No photographs in the roll "+roll)
        for r in batch:
            if window and r["time"] and not inside(datetime.fromisoformat(r["time"]),window):
                r.update(time=None,clock="outlier")
        batches.append((roll,batch))
    if recovery:
        recovery([r for _,batch in batches for r in batch])
    result=[]
    for roll,batch in batches:
        for i,r in enumerate(batch):
            key=r["time"]
            if not key:
                left=next((q["time"] for q in reversed(batch[:i]) if q["time"]),None)
                right=next((q["time"] for q in batch[i+1:] if q["time"]),None)
                if r["clock"]=="outlier":
                    key=right or left
                elif left and right and left[:10]==right[:10] and left<=right:
                    key=left
                    r.update(clock="neighbours",day=left[:10])
            result.append(((key or "9999",roll,i),r))
    rows=[r for _,r in sorted(result,key=lambda entry:entry[0])]
    for n,row in enumerate(rows,1):
        row["number"]=n
    return rows


def extend(source,rows):
    story=deepcopy(source)
    old=story["sources"]["photos"]
    ids=defaultdict(list)
    for row in rows:
        ids[row["sha256"]].append(row["number"])
    if len(set(old))!=len(old) or any(len(ids[h])!=1 for h in old):
        raise ValueError("Original photo missing or ambiguous. Keep the earlier project unchanged.")
    mapping={i:ids[h][0] for i,h in enumerate(old,1)}
    def move(n):
        return mapping[int(n)]
    for key in ("keep","feature","clippings","reserve","portraits"):
        if key in story:
            story[key]=[move(n) for n in story[key]]
    if "cover" in story:
        story["cover"]=move(story["cover"])
    for key in ("omit","rotate","develop","repeats"):
        if key in story:
            story[key]={str(move(k)):move(v) if key=="repeats" else v for k,v in story[key].items()}
    last=max(mapping.values(),default=0)
    starts=[]
    for i,ch in enumerate(story.get("chapters",[])):
        oldstart=ch["from"]
        if i==0:
            start=1
        elif oldstart<=len(old):
            start=move(oldstart)
            current=rows[start-1].get("time")
            previous=rows[move(oldstart-1)-1].get("time")
            if current and previous:
                a,b=map(datetime.fromisoformat,(previous,current))
                if day(b)>day(a):
                    cutoff=opening(day(b)).isoformat()
                    start=next((r["number"] for r in rows if r["time"] and r["time"]>=cutoff),start)
                elif b-a>timedelta(minutes=25):
                    gap=timedelta(minutes=25)
                    last_known=a
                    for r in rows[move(oldstart-1):start]:
                        if r.get("time"):
                            t=datetime.fromisoformat(r["time"])
                            if t-last_known>gap:
                                gap,start=t-last_known,r["number"]
                            last_known=t
        else:
            cutoff=opening(date.fromisoformat(ch["day"])).isoformat()
            start=next((r["number"] for r in rows if r["number"]>last and r["time"] and
                        r["time"]>=cutoff),len(rows)+1)
            if starts and start<=starts[-1]:
                if start<=len(rows):
                    raise ValueError("Two voice chapters need a distinct time anchor")
                start=starts[-1]+1
        starts.append(start)
        ch["from"]=start
        for q in ch.get("quotes",[]):
            if isinstance(q,dict) and "with" in q:
                q["with"]=move(q["with"])
    if starts!=sorted(set(starts)):
        raise ValueError("Reordered chapters need review")
    story["sources"]["photos"]=[r["sha256"] for r in rows]
    return story


def contributions(rows,pages):
    names={r["name"]:r["roll"] for r in rows}
    stats={}
    for name in sorted(set(names.values())):
        batch=[r for r in rows if r["roll"]==name]
        kept=[r for r in batch if r.get("file")]
        stats[name]=dict(total=len(batch),kept=len(kept),duplicates=sum("duplicate" in r for r in batch),
                         cross_roll_duplicates=sum("duplicate" in r and names[r["duplicate"]["of"]]!=name for r in batch),
                         omitted=sum("omitted" in r for r in batch),zone_changes=sum(r["clock"]=="zone" for r in batch),
                         missing_clock=[r["number"] for r in batch if not r.get("time")],
                         recovered_clock=sum(r.get("clock") in PLACED for r in batch),
                         people=sum(bool(r.get("people")) for r in kept),
                         unique_scenes=len({r["scene"] for r in kept}-{r["scene"] for r in rows if r.get("file") and r["roll"]!=name}))
    return dict(cameras=stats,mixed_pages=sum(len({r["roll"] for r in p["photos"]})>1 for p in pages))
