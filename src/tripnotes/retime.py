"""Refine clip boundaries by re-recognizing uncompressed time windows with no VAD."""
import argparse
from datetime import timedelta
from difflib import SequenceMatcher
import json
import re
from pathlib import Path

from opencc import OpenCC
from .voice import digest,sources

cc=OpenCC("t2s")


def norm(s):
    return re.sub(r"\W","",cc.convert(s).lower())


def key(sha,q):
    return f"{sha}.{q['first']}.{q['stop']}"


def jobs(book):
    return {key(book["tracks"][q["track"]-1]["sha"],q):dict(start=q["start"],end=q["end"],text=q["text"])
            for p in book["pages"] for q in p["quotes"]}


def align(model,audio,job):
    target=norm(job["text"])
    a,b=job["start"],job["end"]
    result=dict(original=[a,b],source=target)
    letters=[]
    raw=[]
    t=max(0,a-3)
    while t<b+2:
        limit=min(b+3,t+26)
        segments,_=model.transcribe(audio[round(t*16000):round(limit*16000)],language="zh",vad_filter=False,
                                    word_timestamps=True,condition_on_previous_text=False,beam_size=3)
        for s in segments:
            for w in s.words:
                raw.append(w.word)
                for c in norm(w.word):
                    letters.append((c,t+w.start,t+w.end))
        if limit>=b+3:
            break
        t=limit-2
    recognized="".join(c for c,start,end in letters)
    match=SequenceMatcher(None,target,recognized,autojunk=False)
    pairs=[(i+off,j+off) for i,j,n in match.get_matching_blocks() for off in range(n)]
    result.update(matched=round(len(pairs)/max(1,len(target)),3),heard="".join(raw))
    if not pairs:
        return result
    first,lo=pairs[0]
    last,hi=pairs[-1]
    left,right=letters[lo][1],letters[hi][2]
    if first<=2 and len(pairs)>=min(4,len(target)) and result["matched"]>=.55:
        a=max(0,left-.48-.4*first)
    if len(target)-last<=3 and result["matched"]>=.55:
        b=min(len(audio)/16000,right+.4+(len(target)-last-1)*.4)
    if a<b:
        result.update(clip=[round(a,3),round(b,3)])
    return result


def align_jobs(folder,jobs,dest,model,device):
    import faster_whisper as fw
    base=fw.WhisperModel(model,device=device,compute_type="float16" if device=="cuda" else "int8",
                         local_files_only=True)
    results=json.loads(dest.read_text(encoding="utf8")) if dest.exists() else {}
    for path in sources(folder):
        sha=digest(path)
        todo={k:v for k,v in jobs.items() if k.startswith(sha+".") and k not in results}
        if todo:
            audio=fw.decode_audio(str(path))
            for k,v in todo.items():
                results[k]=align(base,audio,v)
            del audio
            print("Located",len(results),"of",len(jobs),flush=True)
            tmp=dest.with_suffix(".partial")
            tmp.write_text(json.dumps(results,ensure_ascii=False),encoding="utf8")
            tmp.replace(dest)
    if set(jobs)-results.keys():
        raise ValueError("Missing original audio")


def apply_alignment(pages,tracks,path):
    result=json.loads(path.read_text(encoding="utf8")) if path else {}
    for page in pages:
        accepted=[]
        for q in page["quotes"]:
            t=tracks[q["track"]-1]
            data=result.get(key(t["sha"],q))
            if data and data["source"]==norm(q["text"]) and data["original"]==[q["start"],q["end"]]:
                q["match"]=data["matched"]
                if "clip" in data:
                    a,b=data["clip"]
                    if not 0<=a<b<=t["duration"]+1 or a<q["start"]-5 or b>q["end"]+5:
                        raise ValueError("Invalid aligned range")
                    q["clip"]=[a,b]
                    q["time"]+=timedelta(seconds=a-q["start"])
            start,end=q.get("clip",(q["start"],q["end"]))
            if q.get("match",1)<.55 or end-start>75:
                page.setdefault("rejected_quotes",[]).append(q)
            else:
                accepted.append(q)
        page["quotes"]=accepted


def main(argv=None):
    p=argparse.ArgumentParser(prog="tripnotes retime",description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    prepare=sub.add_parser("prepare",help="list the printed excerpts of a book.private.json")
    prepare.add_argument("book",type=Path)
    prepare.add_argument("jobs",type=Path)
    selected=sub.add_parser("story",help="list the hand-picked quotes of a story JSON")
    selected.add_argument("story",type=Path)
    selected.add_argument("audio",type=Path)
    selected.add_argument("cache",type=Path)
    selected.add_argument("jobs",type=Path)
    selected.add_argument("--zone")
    selected.add_argument("--shift",type=float,default=0)
    run=sub.add_parser("run",help="re-time the listed excerpts with a second recognition pass")
    run.add_argument("audio",type=Path)
    run.add_argument("jobs",type=Path)
    run.add_argument("out",type=Path)
    run.add_argument("--model",default="large-v3")
    run.add_argument("--device",choices=["cpu","cuda"],default="cuda")
    args=p.parse_args(argv)
    if args.mode=="story":
        from .passages import load_tracks,trip_tracks
        from .editor import excerpt
        tracks=load_tracks(args.audio,args.cache,shift=args.shift,zone=args.zone)
        story=json.loads(args.story.read_text(encoding="utf8"))
        tracks=trip_tracks(tracks,story.get("window"))
        if story.get("sources",{}).get("audio",[t["sha"] for t in tracks])!=[t["sha"] for t in tracks]:
            raise ValueError("Original recording list changed")
        quotes=[excerpt(tracks,c if isinstance(c,str) else c["range"]) for ch in story["chapters"] for c in ch.get("quotes",[])]
        data=jobs(dict(tracks=tracks,pages=[dict(quotes=quotes)]))
        args.jobs.write_text(json.dumps(data,ensure_ascii=False),encoding="utf8")
    elif args.mode=="prepare":
        args.jobs.write_text(json.dumps(jobs(json.loads(args.book.read_text(encoding="utf8"))),
                                         ensure_ascii=False),encoding="utf8")
    else:
        align_jobs(args.audio,json.loads(args.jobs.read_text(encoding="utf8")),args.out,args.model,args.device)


if __name__ == "__main__":
    main()
