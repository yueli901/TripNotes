"""Build a single chronological, content-addressed index from named camera rolls."""
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image

from .clock import PLACED, stray
from .days import inside
from .edits import given, ordered, replaced, standing
from .record import merge
from .voice import digest


def normalized(stamp,offset,zone):
    if not stamp or not offset or not zone:
        return stamp
    try:
        clock=datetime.strptime(stamp+offset,"%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return stamp
    return clock.astimezone(zone).replace(tzinfo=None).isoformat()


def inventory(root,rolls,zone=None,window=None,recovery=None,said=None,hashes=digest):
    """The photographs of the rolls in order of time, each file once, and an edit made in Photos in place of
    the files it stands in for, which it lists under replaces. said holds the times a person gave, by
    identifier: they replace what the files say before the clock step. hashes gives a file's SHA-256."""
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
        files=[p for p in sorted(folder.iterdir(),key=ordered_name) if p.is_file() and not p.is_symlink() and p.suffix.lower() in FORMATS]
        edited=replaced([p.name for p in files])
        for p in ordered(files,edited):
            with Image.open(p) as f:
                stamp,kind=photograph_time(f)
                ex=f.getexif()
                offset=str(ex.get_ifd(34665).get(36881) or ex.get(36881) or "").strip("\x00 ")
                clock=normalized(stamp,offset,zone)
                batch.append(dict(roll=roll,name=p.relative_to(root).as_posix(),sha256=hashes(p),
                                  device=str(ex.get(272) or ""),time=clock,local_time=stamp,
                                  offset=offset,clock="zone" if clock!=stamp else kind))
            gone=[dict(roll=roll,name=q.relative_to(root).as_posix(),sha256=hashes(q)) for q in files if edited.get(q.name)==p.name]
            if gone:
                batch[-1]["replaces"]=gone
        if not batch:
            raise ValueError("No photographs in the roll "+roll)
        for r in batch:
            if window and r["time"] and not inside(datetime.fromisoformat(r["time"]),window):
                r.update(time=None,clock="outlier")
        batches.append((roll,batch))
    kept={id(r) for r in merge(standing([r for _,batch in batches for r in batch]))}
    batches=[(roll,[r for r in batch if id(r) in kept]) for roll,batch in batches]
    for _,batch in batches:
        for r in batch:
            if given(said,r):
                r.update(time=given(said,r),clock="said")
    if not window:
        stray([r for _,batch in batches for r in batch])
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
