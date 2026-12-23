"""Render a proof of selected ranges through the production engine, leaving the book alone."""
import argparse
import json
from pathlib import Path
from .project import PATHS,locked


def numbers(ranges):
    ids=set()
    for token in ranges:
        a,_,b=token.partition("-")
        lo,hi=int(a),int(b or a)
        if not 1<=lo<=hi<=1000000:
            raise ValueError("Expected one-based ranges")
        ids.update(range(lo,hi+1))
    return ids


def subset(rows,story,ids):
    photos=[r for r in rows if r["number"] in ids]
    if len(photos)!=len(ids):
        raise ValueError("Unknown photo in proof")
    for key in ("keep","feature","reserve","clippings"):
        if key in story:
            story[key]=[n for n in story[key] if n in ids]
    if story.get("cover") not in ids:
        story.pop("cover",None)
    for key in ("omit","rotate","develop","repeats"):
        if key in story:
            story[key]={n:v for n,v in story[key].items() if int(n) in ids and (key!="repeats" or v in ids)}
    chapters=story.get("chapters",[])
    if chapters:
        selected=[]
        for i,c in enumerate(chapters):
            end=chapters[i+1]["from"] if i+1<len(chapters) else len(rows)+1
            chosen=sorted(n for n in ids if c["from"]<=n<end)
            if not chosen:
                continue
            complete=len(chosen)==end-c["from"]
            c["from"]=chosen[0]
            if "quotes" in c:
                c["quotes"]=[q for q in c["quotes"] if complete or
                             (isinstance(q,dict) and (q.get("with") in ids or q.get("reflection")))]
            selected.append(c)
        story["chapters"]=selected
    story["sample"]=sorted(ids)
    return photos,story


def proof(root,out,ids,selection=None):
    from .book import build
    settings=json.loads((root/"project.private.json").read_text())["settings"]
    for key in PATHS:
        if settings.get(key):
            settings[key]=Path(settings[key])
    if settings.get("alignment") and not settings["alignment"].exists():
        settings["alignment"]=None
    prepared=root/"work/stills/selection.private.json"
    with locked(root):
        current=root/"story.private.json"
        default=prepared if prepared.exists() and prepared.stat().st_mtime_ns>current.stat().st_mtime_ns else current
        settings.update(story=selection or default,out=out,stills=root/"work/stills",trip=root/"trip")
        build(argparse.Namespace(**settings),work=out,cached=True,sample=ids)


def main(argv=None):
    p=argparse.ArgumentParser(prog="tripnotes sample",description=__doc__)
    p.add_argument("project",type=Path,help="project folder")
    p.add_argument("out",type=Path,help="new output folder for the proof")
    p.add_argument("ids",nargs="+",help="photo numbers or ranges, such as 12 40-58")
    p.add_argument("--story",type=Path,help="story JSON to try instead of the project's own")
    args=p.parse_args(argv)
    proof(args.project,args.out,numbers(args.ids),args.story)


if __name__ == "__main__":
    main()
