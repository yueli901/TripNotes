"""Build an illustrated book and its local source map."""
import argparse
from collections import Counter
import json
from pathlib import Path

from .passages import load_tracks,punctuate,trip_tracks
from .press import Press, faces, spreads
from .curate import choose
from .contact import board,explain
from .develop import develop, intact
from .edits import given
from .retime import apply_alignment
from .review import pdf_review, contact_sheet, reject_sheet, check_spreads
from . import record
from .record import carry, turns
from .sequence import sequence
from .steps import Watch
from .stills import listing, scan
from .store import Hashes, Store
from .voice import digest
from .paths import model_dir


def write(path,data):
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False,default=str),encoding="utf8")


def prepare(args,folder,story,watch,cached=False,tracks=None,store=None):
    """The photographs of a build, and the story in their numbering."""
    index=recovery=None
    hashes=Hashes(store)
    if getattr(args,"theme",None):
        from .themes import resolve
        story["theme"]=resolve(json.loads(args.theme.read_text(encoding="utf8")))
    if getattr(args,"roll",None) and not args.stills:
        from .rolls import inventory
        if args.models and "clock" not in getattr(args,"disable",[]):
            from .clock import Recovery
            recovery=Recovery(args.photos,args.models,folder/"clock.private.npz" if cached else None,story.get("window"),store)
        def placed(rows):
            watch.lap("inventory",rows=rows)
            recovery(rows)
            watch.lap("clock",rows=rows)
        index=inventory(args.photos,args.roll,args.zone,story.get("window"),recovery and placed,record.times(story),hashes)
        hashes.save()
        watch.lap("inventory",rows=index)
        print("Merged",len(index),"photographs from",len(args.roll),"rolls",flush=True)
    if cached:
        photos=json.loads((folder/"photos.private.json").read_text(encoding="utf8"))
        watch.load(rows=photos)
        if (folder/"steps.private.json").is_file():
            watch.states.update(json.loads((folder/"steps.private.json").read_text(encoding="utf8")))
        def keys(rows):
            return [(r["name"],r["time"],r["sha256"]) for r in rows]
        if record.times(story,photos)!={r["sha256"]:r["time"] for r in photos if r.get("clock")=="said"}:
            raise ValueError("Times changed. Run make.")
        if index and keys(index)!=keys(photos):
            raise ValueError("Source rolls changed. Run make.")
        if len({r.get("sha256") for r in photos})!=len(photos):
            raise ValueError("The stills count one file twice. Run make.")
        if cached and not args.stills:
            if any(not r.get("sha256") or (not index and hashes(args.photos/r["name"])!=r["sha256"]) for r in photos):
                raise ValueError("Source changed. Run make.")
            hashes.save()
            if not index:
                from .stills import FORMATS
                names={p.name for p in args.photos.iterdir() if p.suffix.lower() in FORMATS and p.is_file() and not p.is_symlink()}
                if names!={s["name"] for r in photos for s in [*r.get("sources",[r]),*r.get("replaces",[])]}:
                    raise ValueError("Source files changed. Run make.")
        watch.lap("scan")
        story=carry(story,photos,tracks)
        if any(photos[int(n)-1].get("rotation",{}).get("ccw")!=angle for n,angle in story.get("rotate",{}).items()):
            raise ValueError("Rebuild new rotation choices from the original --photos")
    else:
        if index is None:
            index=listing(args.photos,hashes)
            hashes.save()
            said=record.times(story,index)
            index=[dict(r,time=given(said,r),clock="said") if given(said,r) else r for r in index]
            watch.lap("inventory",rows=index)
        photos=scan(args.photos,folder,story.get("pin",[]),args.edge,args.models,turns(story,index),index,store)
        watch.lap("scan",rows=photos)
        if recovery:
            recovery.save(folder)
            watch.lap("clock")
        contact_sheet(folder)
        watch.lap("scan")
        write(folder/"steps.private.json",watch.states)
        story=carry(story,photos,tracks)
    watch.lap("record")
    if getattr(args,"insights",None):
        from .insight import faces_marked, inspect
        inspect(photos,folder,args.insights,folder/"insights.private.json",store,faces_marked(story),
                "recognition" not in getattr(args,"disable",[]))
        watch.lap("insights",rows=photos)
    return photos,story


def build(args,work=None,cached=False,sample=None,reflow=False):
    out=args.out
    work=work or out
    out.mkdir(parents=True,mode=0o700,exist_ok=False)
    watch=Watch()
    photos=halts=pages=[]
    def lap(name):
        watch.lap(name,rows=photos,tracks=tracks,stops=halts,pages=pages,quotes=[q for p in pages for q in p["quotes"]])
    story=json.loads(args.story.read_text(encoding="utf8")) if args.story else {}
    tracks=load_tracks(args.audio,args.cache,args.shift,getattr(args,"zone",None)) if args.audio else []
    tracks=trip_tracks(tracks,story.get("window"))
    from .words import correct
    tracks,amended=correct(tracks,story.get("words"))
    lap("words")
    from . import posts as sent
    members=sent.members(story)
    accepted=sent.read(getattr(args,"trip",None))
    folder=args.stills or work/"stills"
    store=Store(args.store) if getattr(args,"store",None) else None
    photos,story=prepare(args,folder,story,watch,cached or bool(args.stills),tracks,store)
    kept=out/"record"
    known=record.names(getattr(args,"previous",None) or kept)
    for entry in story.get("lost",[]):
        if entry["sha256"] in known:
            entry.setdefault("name",known[entry["sha256"]])
    if sample:
        from .sample import subset
        photos,story=subset(photos,story,sample)
        for r in photos:
            if "render_edge" in r:
                r["render_edge"]=min(1440,r["render_edge"])
    options={k:v for k,v in vars(args).items() if k not in ("out","story","project","previous","store","embed_audio")}
    revision=record.fingerprint(photos,tracks,story,{k:True if isinstance(v,Path) else v for k,v in options.items() if k!="trip"}
                             |dict(alignment=getattr(args,"alignment",None) and digest(args.alignment)),accepted)
    surveyed=None
    if not sample:
        surveyed=record.survey(photos,tracks,story.get("window"),getattr(args,"zone",None),story.get("carriers"),revision,members)
        record.save(kept,surveyed)
    write(out/"story.private.json",story)
    write(out/"rebuild.private.json",{k:(str(v.resolve()) if isinstance(v,Path) else v) for k,v in options.items()})
    lap("record")
    notes,fates=sent.place(sent.state(accepted),members,photos,getattr(args,"zone",None),"recap" not in getattr(args,"disable",[]))
    if accepted and not sample:
        record.save(kept,dict(posts=fates))
    lap("posts")
    pairs=choose(photos,folder,story,sent.shown([f for f in fates if f["visible"]=="trip"]),store)
    if pairs is not None:
        write(out/"pairs.private.json",pairs)
    lap("selection")
    from .passages import punctuator
    from .itinerary import insert as open_days,survey
    halts,named=survey(photos,story,args.models,args.photos,getattr(args,"disable",[]))
    lap("stops")
    told,heard={},[]
    if halts and "mentions" not in getattr(args,"disable",[]):
        from .diary import compose
        from .mentions import follow
        order=dict(days=(story.get("diary") or {}).get("days",{}))
        told,heard=follow(compose(tracks,order,None,"recap" not in getattr(args,"disable",[]))[0],tracks,halts,story.get("said"))
    lap("mentions")
    pages=sequence(photos,folder,tracks,story,args.minutes,punctuator(args.punctuation),told)
    lap("sequence")
    opened={}
    if "route" not in getattr(args,"disable",[]):
        pages,opened=open_days(pages,halts,story)
    lap("itinerary")
    from .diary import insert
    pages,journal=insert(pages,tracks,story,args.punctuation,opened,"recap" not in getattr(args,"disable",[]),notes)
    lap("diary")
    from .themes import attach
    attach(pages,story,folder,automatic=bool(getattr(args,'insights',None)))
    lap("themes")
    from . import doubts
    found=doubts.questions(photos,halts,pages,story)
    if not sample:
        record.save(kept,dict(doubts=found))
    lap("doubts")
    board(photos,folder,out,story,[d for d in found if d["asked"]])
    lap("board")
    punctuate(pages,tracks,args.punctuation)
    lap("punctuation")
    apply_alignment(pages,tracks,args.alignment)
    lap("retime")
    faces(photos,folder)
    develop(photos,args.photos,folder,work,story,getattr(args,"disable",[]),reflow=reflow,store=store)
    lap("develop")
    print("Composing",len(pages),"pages",flush=True)
    single=out/"album.pdf"
    from .museum import Catalogue
    renderer=Catalogue if args.style=="catalogue" else Press
    renderer(single,pages,work,args.city,args.title,args.country).run()
    spreads(single,out/"spreads.pdf",pages)
    lap("render")
    traced=None
    if surveyed:
        from .trace import trace
        last=getattr(args,"previous",None)
        last=json.loads((last/"trace.private.json").read_text(encoding="utf8")) if last and (last/"trace.private.json").is_file() else None
        traced=trace(photos,pages,halts,story,watch.states,{d["id"]:d["carrier"] for d in surveyed["devices"]},revision,last,
                     sent.shown(fates))
        record.save(kept,dict(trace=traced))
        explain(out,photos,traced)
    lap("trace")
    write(out/"book.private.json",dict(photos=photos,pages=pages,story=story,tracks=[
        {k:v for k,v in t.items() if k!="rows"} for t in tracks]))
    report=pdf_review(single,pages,photos,tracks,out,work)
    kept=[r for r in photos if "file" in r]
    report["developed"]=sum(bool(r["development"]["curve"]) for r in kept)
    report["leveled"]=[r["number"] for r in kept if any(r["development"]["framing"][k] for k in ("roll","convergence"))]
    report["enlarged"]=[r["number"] for r in kept if r["development"]["framing"]["subject"]]
    report["protected_boxes"]=sum(r["development"]["protected"] for r in kept)
    report["profile_warnings"]=[r["number"] for r in kept if r["development"]["profile"]=="unreadable profile"]
    report["scenes"]=len({p.get("scene") for p in photos})
    report["backup"]=[p["number"] for p in photos if p.get("backup")]
    report["recurring_photos"]=sum(bool(p.get("recurring")) for p in kept)
    if story.get("faces"):
        from .insight import tally
        report["members"],off=tally(photos,story)
        if off:
            print("Faces marked where no face was found, by photograph:",", ".join(sorted({f"#{n:03}" for n,_,_ in off})),flush=True)
    report["geotagged"]=sum(bool(p.get("gps")) for p in photos)
    report["photographs"]=len(photos)
    report["times"]=dict(Counter(r.get("clock") or "unreadable" for r in photos))
    if getattr(args,"roll",None):
        from .rolls import contributions
        report["rolls"]=contributions(photos,pages)
    report["rotations"]=sum(bool(r.get("rotation",{}).get("ccw")) for r in photos)
    report["orientation_review"]=[r["number"] for r in photos if "file" in r and r.get("rotation",{}).get("review")]
    report["people_in_print"]=sum("file" in r and bool(r.get("people")) for r in photos)
    report["cropped_people"]=[r["number"] for r in kept if not intact(r) or
                              ((r.get("people") or r.get("faces")) and r["crop"]>0)]
    if report["cropped_people"]:
        report["errors"].append("person frame cropped")
    report["rechecked"]=sum("match" in q for p in pages for q in p["quotes"])
    report["rejected_excerpts"]=sum(len(p.get("rejected_quotes",[])) for p in pages)
    report["excluded_tracks"]=[t["id"] for t in tracks if t.get("excluded")]
    if heard:
        write(out/"mentions.private.json",heard)
        report["mentions"]=dict(names=sum(len(d["names"]) for d in heard),on_thread=sum(n["stop"] is not None for d in heard for n in d["names"]),
                                rows=sum(d["rows"] for d in heard),rows_told=sum(d["told"] for d in heard),
                                silent_stops=sum(len(d["silent"]) for d in heard),
                                excerpts=sum(q.get("association")=="place" for p in pages for q in p["quotes"]))
    if halts:
        write(out/"stops.private.json",halts)
        report["stops"]=dict(stops=len(halts),days_opened=len(opened),trip_opened=any(p["kind"]=="overview" for p in pages),names=named,
                             photos_by_position=sum(len(s["located"]) for s in halts),
                             photos_by_time=sum(len(s["timed"]) for s in halts))
    if journal:
        write(out/"diary.private.json",journal["days"])
        report["diary"]=journal["counts"]
        report["errors"]+=journal["errors"]
    report["doubts"]=doubts.counts(found)
    if traced:
        from .trace import counts
        report["traced"]=counts(traced)
    if accepted:
        report["posts"]=sent.counts(accepted,fates)
    if store and store.shelves:
        report["store"]=store.counts()
    report["lost_choices"]=story.get("lost",[])
    if report["lost_choices"]:
        report["errors"].append(f'{len(story["lost"])} choices without their photograph or recording, listed under lost in the story file')
    if amended:
        report["words"]=amended
        if amended["conflicts"]:
            report["errors"].append("word corrections without a place")
    check_spreads(out,pages,report)
    if args.photos:
        reject_sheet(folder,photos,out/"rejected.jpg",args.photos)
    lap("checks")
    from .proofs import compare,mark
    if report["errors"]:
        mark(out,report)
    else:
        compare(work,out,out/"adjustments.html")
    report["files"]={p.name:digest(p) for p in out.iterdir() if p.suffix in (".pdf",".html")}
    lap("proofs")
    # Hashes alone make no build warm: reading the originals is the least of what a cold build does.
    warm=store and any(s.found for kind,s in store.shelves.items() if kind!="hashes")
    report["build"],report["steps"]=watch.report("sample" if sample else "reflow" if reflow else "render" if cached or args.stills
                                                 else "warm" if warm else "cold")
    report["build"]["revision"]=revision
    write(out/"review.private.json",report)
    print(report,flush=True)
    if report["errors"]:
        raise ValueError("Proof did not pass preflight: "+", ".join(report["errors"][:6]))


def main(argv=None):
    import sys
    argv=sys.argv[1:] if argv is None else list(argv)
    if argv[:1]==["rebuild"]:
        parser=argparse.ArgumentParser(prog="sycamo rebuild",usage="%(prog)s [-h] EDITION OUT",
                                       description="Replay a saved edition with its own settings and story.")
        parser.add_argument("rebuild",help=argparse.SUPPRESS)
        parser.add_argument("edition",type=Path,help="output folder of an earlier build (holds rebuild.private.json)")
        parser.add_argument("out",type=Path,help="new output folder")
        args=parser.parse_args(argv)
        options=json.loads((args.edition/"rebuild.private.json").read_text(encoding="utf8"))
        for k in ("photos","stills","audio","cache","alignment","punctuation","models","insights","theme","trip"):
            if options.get(k):
                options[k]=Path(options[k])
        build(argparse.Namespace(**options,out=args.out,story=args.edition/"story.private.json"))
        return
    parser=argparse.ArgumentParser(prog="sycamo build",description=__doc__,epilog=(
        "example: sycamo build --photos trip/ --zone Europe/Lisbon --out trip-book "
        "--city Lisboa --title 'December in Lisbon'"))
    source=parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--photos",type=Path,help="folder of original photos: JPEG, HEIC, HEIF or PNG")
    source.add_argument("--stills",type=Path,help="reuse the stills folder of an earlier build instead of scanning")
    parser.add_argument("--audio",type=Path,help="folder of voice memos (needs --cache)")
    parser.add_argument("--cache",type=Path,help="transcript cache written by 'sycamo voice'")
    parser.add_argument("--punctuation",type=Path,help="punct.onnx from 'sycamo models --punctuation'")
    parser.add_argument("--alignment",type=Path,help="second-pass timings from 'sycamo retime run'")
    vision=parser.add_mutually_exclusive_group()
    vision.add_argument("--models",type=Path,default=model_dir(),
                        help="model folder (default: $SYCAMO_MODELS or ~/.cache/sycamo/models)")
    vision.add_argument("--lite",dest="models",action="store_const",const=None,
                        help="no models: heuristic orientation and pixel-level duplicate checks")
    parser.add_argument("--style",choices=["catalogue","tiles"],default="catalogue",help="page style (default: catalogue)")
    parser.add_argument("--story",type=Path,help="story JSON: trip window, day titles, chapters, cover, keep, omit, quotes")
    parser.add_argument("--trip",type=Path,help="trip folder holding the travellers' posts (a project keeps its own)")
    parser.add_argument("--roll",action="append",default=[],
                        help="sub-folder of --photos holding one device's photos; repeat for each device")
    parser.add_argument("--zone",help="IANA time zone of the trip, such as Europe/Lisbon")
    parser.add_argument("--insights",type=Path,help="folder of the optional CLIP, aesthetic and face models")
    parser.add_argument("--theme",type=Path,
                        help="theme JSON: a preset name or an object with base and overrides (see themes.json)")
    parser.add_argument("--prepare",action="store_true",help="with --project: scan and pre-select, compose nothing")
    dest=parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("--out",type=Path,help="new output folder")
    dest.add_argument("--project",type=Path,help="new project folder, rebuilt later with make, render and reflow")
    parser.add_argument("--disable",action="append",
                        choices=["tone","level","zoom","clock","route","recap","mentions","visits","recognition"],
                        default=[],help="switch off one photo adjustment, clock recovery, the trip, day and route pages, "
                             "the move of a recap recording to the day it tells, the following of places a recording names, "
                             "the visits within a stop, or the recognition of faces and their expressions, which leaves "
                             "only where each face is. Repeatable")
    parser.add_argument("--city",required=True,help="large place name on the cover")
    parser.add_argument("--title",required=True,help="book title, set under the place name")
    parser.add_argument("--country",default="",help="small line at the top of the cover")
    parser.add_argument("--shift",type=float,default=0,help="minutes added to every recording time")
    parser.add_argument("--minutes",type=float,default=12,
                        help="largest gap in minutes for pairing a memo with a photo by time (default: 12)")
    parser.add_argument("--edge",type=int,default=3000,help="long edge of the analysis stills in pixels (default: 3000)")
    args=parser.parse_args(argv)
    if (args.roll and not args.photos) or (args.prepare and not args.project):
        parser.error("--roll requires --photos and --prepare requires --project")
    if args.trip and args.project:
        parser.error("a project keeps its posts in its own trip folder: send them with 'sycamo post'")
    stage=vars(args).pop("prepare")
    if args.audio and not args.cache:
        parser.error("Use voice.py first and supply --cache with --audio")
    if args.project:
        from . import project
        project.create(args.project,args)
        project.run(args.project,"prepare" if stage else "make")
    else:
        build(args)


if __name__=="__main__":
    main()
