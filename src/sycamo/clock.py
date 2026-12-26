"""Give frames from a camera whose clock was unset or wrong a time, from photographs that have one.

Frames keep their order on the card. Where the camera's clock ran but was set wrong, one offset per
stretch is measured from frames that match timed photographs. Where it did not run, the frames are
laid along the timed photographs: a frame takes the time of the photographs it resembles, never
earlier than the frame before it, and frames between two firm matches are spread evenly between them.
Such a frame keeps the span it was laid in: the times of the frames before and after it on the card
that have a time of their own, or the limits of the folder and the trip.
A frame copied to another folder from the same camera takes its twin's time and span.
A frame that a person gave a time keeps it, and it bounds the frames on either side of it like a
frame with a time of its own.
"""
import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta

import numpy as np
from PIL import Image, ImageOps

from .days import START

EPOCH=datetime(2000,1,1)
TWIN=.97
FIRM=.6
SURE=.7
REACH=600
JUMP=.2
SPREAD=1800
LEAST=8
# Photographs a month apart are of different stretches of time, so a clock that far from the trip's is wrong.
MONTH=30*86400
PLACED=("offset","copy","matched","spread","aligned")
# A time a person gives holds the frames around it, but it is only as close as they remember it.
ESTIMATED=("copy","matched","spread","aligned","said")


def seconds(stamp):
    return (datetime.fromisoformat(stamp)-EPOCH).total_seconds()


def stamp(value):
    return (EPOCH+timedelta(seconds=round(float(value)))).isoformat()


def limits(roll,window=None):
    """Earliest and latest time a folder's frames may take: dates in its name, then the trip window."""
    days=[]
    for y,m,d in re.findall(r"(?<!\d)(20\d\d)(\d\d)(\d\d)(?!\d)",roll):
        try:
            days.append(datetime(int(y),int(m),int(d)))
        except ValueError:
            pass
    lo,hi=-np.inf,np.inf
    if days:
        lo,hi=seconds(min(days).isoformat()),seconds((max(days)+timedelta(days=1)+START).isoformat())
    if window:
        lo=max(lo,seconds(window[0]+"T00:00:00"))
        hi=min(hi,seconds((datetime.fromisoformat(window[1])+timedelta(days=1)+START).isoformat()))
    return lo,hi


def lay(emit,hours):
    """Monotone path through reference times; a jump of d hours forward costs JUMP*log(1+4d)."""
    jump=hours[None,:]-hours[:,None]
    cost=np.where(jump>=0,JUMP*np.log1p(4*np.maximum(jump,0)),np.inf)
    score=emit[0].copy()
    back=np.zeros(emit.shape,int)
    for i in range(1,len(emit)):
        total=score[:,None]-cost
        back[i]=total.argmax(axis=0)
        score=total[back[i],np.arange(len(hours))]+emit[i]
    path=[int(score.argmax())]
    for i in range(len(emit)-1,0,-1):
        path.append(int(back[i][path[-1]]))
    return np.array(path[::-1])


def evidence(frames,refs,vectors):
    """For each frame and each reference time, the best likeness among references taken near it."""
    rt=np.array([seconds(r["time"]) for r in refs])
    sim=np.stack([vectors[r["sha256"]] for r in frames])@np.stack([vectors[r["sha256"]] for r in refs]).T
    states=np.unique(rt)
    emit=np.empty((len(frames),len(states)))
    which=np.empty((len(frames),len(states)),int)
    for s,t in enumerate(states):
        lo,hi=np.searchsorted(rt,t-REACH),np.searchsorted(rt,t+REACH,"right")
        which[:,s]=lo+sim[:,lo:hi].argmax(axis=1)
        emit[:,s]=sim[np.arange(len(frames)),which[:,s]]
    return states,emit,which


def offsets(frames,refs,vectors):
    """Offsets of frames whose best match is close, one value per match."""
    sim=np.stack([vectors[r["sha256"]] for r in frames])@np.stack([vectors[r["sha256"]] for r in refs]).T
    best=sim.argmax(axis=1)
    keep=sim[np.arange(len(frames)),best]>=SURE
    return np.array([seconds(refs[j]["time"])-seconds(f["local_time"]) for f,j,k in zip(frames,best,keep) if k])


def stretches(group):
    """Runs of frames between clock resets: the stamp goes back in card order."""
    runs=[[]]
    for r in group:
        if runs[-1] and r["local_time"]<runs[-1][-1]["local_time"]:
            runs.append([])
        runs[-1].append(r)
    return [run for run in runs if run]


def place(part,refs,vectors,lo,hi,pinned=(False,False)):
    """Times for frames in card order between lo and hi; a pinned end is a frame with a trusted time."""
    refs=sorted((r for r in refs if lo<=seconds(r["time"])<=hi),key=lambda r:r["time"])
    n=len(part)
    times,cos,source=np.full(n,np.nan),np.zeros(n),[None]*n
    if refs:
        states,emit,which=evidence(part,refs,vectors)
        path=lay(emit,states/3600)
        times=states[path].astype(float)
        cos=emit[np.arange(n),path]
        source=[refs[which[i,path[i]]]["name"] for i in range(n)]
    firm=[i for i in range(n) if cos[i]>=FIRM]
    knots=([(-1,lo)] if pinned[0] else [])+[(i,times[i]) for i in firm]+([(n,hi)] if pinned[1] else [])
    method=["matched" if i in firm else "aligned" for i in range(n)]
    for (a,ta),(b,tb) in zip(knots,knots[1:]):
        if b-a>1 and tb>=ta:
            times[a+1:b]=np.interp(np.arange(a+1,b),[a,b],[ta,tb])
            for i in range(a+1,b):
                method[i]="spread"
    return times,cos,source,method


def stray(rows):
    """Without the trip's dates, the trip is its main stretches of photographs, a stretch ending where a month
    passes without one: those that hold a photograph from a clock that records the zone, as a phone's, set from
    the network, or else the stretch with the most photographs. A frame outside them from a clock that records
    no zone was taken with the clock reset or set wrong, and becomes an outlier, which takes its day from the
    frames beside it on its roll. A time a person gave stays."""
    stretches=[]
    for r in sorted((r for r in rows if r["time"]),key=lambda r:seconds(r["time"])):
        if not stretches or seconds(r["time"])-seconds(stretches[-1][-1]["time"])>MONTH:
            stretches.append([])
        stretches[-1].append(r)
    main=[s for s in stretches if any(r.get("offset") for r in s)] or stretches and [max(stretches,key=len)]
    for s in stretches:
        if not any(s is m for m in main):
            for r in s:
                if r.get("clock")!="said":
                    r.update(time=None,clock="outlier")


def recover(rows,lookup,window=None):
    """Fill in missing or astray times in place. lookup(rows) returns {sha256: unit vector} for at least
    the rows asked for. Only the photographs that a frame could be compared with are asked for: a stretch
    too short to reach LEAST matches, one at most for each frame, is not compared at all."""
    groups=defaultdict(list)
    for r in rows:
        if str(r.get("device") or "").strip():
            groups[r["roll"],str(r["device"]).strip()].append(r)
    spans={k:[seconds(r["time"]) for r in g if r["time"] and r.get("clock")!="said"] for k,g in groups.items()}
    # Phones set their clocks from the network and record the zone; an unset camera falls back to the past.
    trusted=[t for k,g in groups.items() if any(r.get("offset") for r in g) for t in spans[k]]
    trusted=trusted or max((v for v in spans.values() if v),key=max,default=[])
    for key,group in groups.items():
        mine=spans[key]
        if mine and trusted and (max(mine)<min(trusted)-MONTH or min(mine)>max(trusted)+MONTH):
            for r in group:
                if r["time"] and r.get("clock")!="said":
                    r.update(time=None,clock="outlier")
    todo={k:g for k,g in groups.items() if any(not r["time"] for r in g)}
    if not todo or not any(r["time"] for g in groups.values() for r in g):
        return None
    vectors,compared={},set()
    report=dict(groups=[],frames={})

    def look(some):
        missing=[r for r in some if r["sha256"] not in vectors]
        if missing:
            vectors.update(lookup(missing))
        some=[r for r in some if r["sha256"] in vectors]
        compared.update(r["sha256"] for r in some)
        return some

    def known(key):
        return look([r for k,g in groups.items() if k!=key for r in g if r["time"]])

    def note(r,how,cos=None,source=None,span=None):
        r.update(clock=how,match=None if cos is None else round(float(cos),3),span=span)
        report["frames"][r["name"]]=dict(time=r["time"],clock=how,match=r["match"],like=source,span=span)

    for key,group in sorted(todo.items(),key=lambda kv:-sum(not r["time"] for r in kv[1])):
        roll,device=key
        lo,hi=limits(roll,window)
        entry=dict(roll=roll,device=device,frames=len(group),untimed=sum(not r["time"] for r in group),
                   bounds=[stamp(v) if np.isfinite(v) else None for v in (lo,hi)])
        stamped=[r for r in group if not r["time"] and r.get("local_time")]
        entry["offsets"]=[]
        for run in stretches(look(stamped) if len(stamped)>=LEAST else stamped):
            if len(run)<LEAST:
                entry["offsets"].append(dict(frames=len(run),matches=None,seconds=None,iqr=None))
                continue
            refs=known(key)
            found=offsets(run,refs,vectors) if refs else np.array([])
            spread=float(np.subtract(*np.percentile(found,[75,25]))) if len(found) else None
            entry["offsets"].append(dict(frames=len(run),matches=len(found),
                                         seconds=float(np.median(found)) if len(found) else None,iqr=spread))
            if len(found)>=LEAST and spread<=SPREAD:
                shift=float(np.median(found))
                for r in run:
                    r["time"]=stamp(seconds(r["local_time"])+shift)
                    note(r,"offset")
        twins=look([r for k,g in groups.items() if k[1]==device and k[0]!=roll for r in g if r["time"]])
        if twins:
            look([r for r in group if not r["time"]])
            tv=np.stack([vectors[r["sha256"]] for r in twins])
            for r in group:
                if not r["time"] and r["sha256"] in vectors:
                    sim=tv@vectors[r["sha256"]]
                    j=int(sim.argmax())
                    if sim[j]>=TWIN:
                        r["time"]=twins[j]["time"]
                        note(r,"copy",sim[j],twins[j]["name"],twins[j].get("span"))
        look([r for r in group if not r["time"] and not r.get("local_time")])
        refs=None
        fixed=[i for i,r in enumerate(group) if r["time"] and r.get("clock") not in PLACED]
        edges=[(-1,lo,False)]+[(i,seconds(group[i]["time"]),True) for i in fixed]+[(len(group),hi,False)]
        for (a,ta,fa),(b,tb,fb) in zip(edges,edges[1:]):
            part=[r for r in group[a+1:b] if not r["time"] and not r.get("local_time") and r["sha256"] in vectors]
            if not part or tb<ta:
                continue
            refs=known(key) if refs is None else refs
            times,cos,source,method=place(part,refs,vectors,ta,tb,(fa,fb))
            span=[stamp(v) if np.isfinite(v) else None for v in (ta,tb)]
            for r,t,c,s,m in zip(part,times,cos,source,method):
                if np.isfinite(t):
                    r["time"]=stamp(t)
                    note(r,m,c if m!="spread" else None,s if m!="spread" else None,span)
        entry["placed"]=dict(Counter(r["clock"] for r in group if r.get("clock") in PLACED))
        entry["still_untimed"]=sum(not r["time"] for r in group)
        report["groups"].append(entry)
    report["references"]=sum(bool(r["time"]) for g in groups.values() for r in g)
    report["compared"]=len(compared)
    return report


def embed(rows,root,net):
    from .vision import scene_vector
    out={}
    for r in rows:
        try:
            with Image.open(root/r["name"]) as im:
                im.draft("RGB",(256,256))
                out[r["sha256"]]=scene_vector(net,ImageOps.exif_transpose(im).convert("RGB"))
        except (OSError,ValueError,SyntaxError,Image.DecompressionBombError):
            continue
    return out


class Recovery:
    """The clock step of the roll inventory, with its likeness vectors cached by content, in the work
    folder and, for a project, in its store."""

    def __init__(self,root,models,cache=None,window=None,store=None):
        self.root,self.models,self.window=root,models,window
        self.vectors={k:v for k,v in np.load(cache).items()} if cache and cache.is_file() else {}
        self.shelf,stored=None,{}
        if store:
            from . import vision
            self.shelf=store.shelf("clock",[__file__,vision.__file__],("onnxruntime","pi_heif"))
            if self.shelf.path("vectors",".npz").is_file():
                stored=dict(np.load(self.shelf.path("vectors",".npz")).items())
        self.stored=set(stored)
        self.vectors.update(stored)
        self.loaded,self.asked=set(self.vectors),set()
        self.report=self.net=None

    def lookup(self,rows):
        self.asked.update(r["sha256"] for r in rows)
        missing=[r for r in rows if r["sha256"] not in self.vectors]
        if missing:
            if self.net is None:
                from .vision import session,weights
                self.net=session(str(weights(self.models,"scene")))
            self.vectors.update(embed(missing,self.root,self.net))
        return {r["sha256"]:self.vectors[r["sha256"]] for r in rows if r["sha256"] in self.vectors}

    def __call__(self,rows):
        self.report=recover(rows,self.lookup,self.window)
        if self.shelf:
            self.shelf.found=len(self.asked&self.stored)
            self.shelf.kept=len(set(self.vectors)-self.loaded)
        if self.report:
            counts=Counter(r["clock"] for r in self.report["frames"].values())
            print("Clock",sum(counts.values()),"frames placed from",self.report["references"],"timed photographs",
                  dict(counts),"after comparing",self.report["compared"],flush=True)

    def save(self,folder):
        if self.shelf and set(self.vectors)-self.loaded:
            part=self.shelf.path("vectors",f".{os.getpid()}.npz")
            np.savez_compressed(part,**self.vectors)
            part.replace(self.shelf.path("vectors",".npz"))
        if self.report:
            np.savez_compressed(folder/"clock.private.npz",**self.vectors)
            (folder/"clock.private.json").write_text(json.dumps(self.report,ensure_ascii=False,indent=1),encoding="utf8")
