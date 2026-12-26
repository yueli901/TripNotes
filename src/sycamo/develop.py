"""Develop selected photographs from their originals. Retain per-scene proof sheets."""
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import edits,framing
from .stills import decode
from . import tone
def source(row,originals,stills):
    if originals is None:
        with Image.open(stills/row["file"]) as image:
            return image.convert("RGB"),"proof JPEG"
    path=originals/row["name"]
    if path.is_symlink() or sha256(path.read_bytes()).hexdigest()!=row["sha256"]:
        raise ValueError("Original changed while processing "+row["name"])
    with Image.open(path) as image:
        frame=decode(image,row.get("render_edge",max(row["width"],row["height"])))
        frame,name=tone.srgb(frame,image.info.get("icc_profile"))
    rotation=row.get("rotation",{}).get("ccw",0)
    if rotation:
        frame=frame.rotate(rotation,expand=True)
    if "render_edge" in row and abs(frame.width/frame.height-row["ratio"])<.005:
        row.update(width=frame.width,height=frame.height,ratio=frame.width/frame.height)
    elif frame.size!=(row["width"],row["height"]):
        raise ValueError("Inconsistent orientation for "+row["name"])
    return frame,name


def part(n,story):
    """The crop a person set for photograph n: the left, top, right and bottom of the part to print, as
    fractions of the photograph as it stands upright. None when the story sets none."""
    box=story.get("crop",{}).get(str(n))
    if box is None:
        return None
    if not (isinstance(box,list) and len(box)==4 and all(type(v) in (int,float) for v in box)
            and 0<=box[0]<box[2]<=1 and 0<=box[1]<box[3]<=1):
        raise ValueError(f"Give the crop of photograph {n} as the left, top, right and bottom of the part to print, each from 0 to 1")
    return [float(v) for v in box]


def inside(boxes,box):
    """Boxes of people or faces as fractions of the part a person kept. A box outside it goes."""
    x0,y0,x1,y1=box
    found=[]
    for b in boxes:
        a,t,c,d=max(b[0],x0),max(b[1],y0),min(b[2],x1),min(b[3],y1)
        if a<c and t<d:
            found.append([(a-x0)/(x1-x0),(t-y0)/(y1-y0),(c-x0)/(x1-x0),(d-y0)/(y1-y0),*b[4:]])
    return found


def cut(frame,row,box):
    """The part of the frame a person kept. The row takes its size and the people and faces in it."""
    x0,y0,x1,y1=box
    edges=(round(x0*frame.width),round(y0*frame.height),round(x1*frame.width),round(y1*frame.height))
    if edges[0]>=edges[2] or edges[1]>=edges[3]:
        raise ValueError(f"The crop of photograph {row['number']} keeps no pixels")
    frame=frame.crop(edges)
    row.update(width=frame.width,height=frame.height,ratio=frame.width/frame.height,
               **{k:inside(row[k],box) for k in ("people","faces") if k in row})
    return frame


def finish(frame,row,options):
    preview=frame.copy()
    preview.thumbnail((750,750))
    small=np.asarray(preview)
    tilt=framing.estimate(small) if options["level"] else (0.,0.)
    people,faces=row.get("people",[]),row.get("faces",[])
    choice=framing.plan(row["ratio"],people,faces,tilt,options["zoom"])
    matrix=np.array(choice["matrix"])
    result=framing.apply(np.asarray(frame),choice)
    settings=None
    if options["tone"]:
        settings=tone.recipe(small,row.get("reference_median"))
        result=tone.render(result,settings)
    meta=dict(framing=choice,detected=list(tilt),protected=len(people)+len(faces),
              curve=None,vibrance=0,options=options)
    if settings:
        meta.update(settings)
        meta["curve"]=settings["curve"][::15]
    for key,boxes in [("people",people),("faces",faces)]:
        if boxes:
            meta["source_"+key]=boxes
            row[key]=[framing.bounds(matrix,b) for b in boxes]
    return Image.fromarray(result),meta


def intact(row):
    info=row["development"]
    boxes=info.get("source_people",[])+info.get("source_faces",[])
    return framing.safe(np.array(info["framing"]["matrix"]),boxes)


def proof(pairs,path):
    w,h=472,337
    sheet=Image.new("RGB",(2*w+36,(h+37)*len(pairs)+15),"#f8f6f0")
    pen=ImageDraw.Draw(sheet)
    for i,(n,before,after,info) in enumerate(pairs):
        top=14+i*(h+37)
        for j,im in enumerate((before,after)):
            thumb=ImageOps.contain(im,(w,h),Image.Resampling.LANCZOS)
            sheet.paste(thumb,(12+j*(w+12)+(w-thumb.width)//2,top+(h-thumb.height)//2))
        f=info["framing"]
        pen.text((12,top+h+6),f"{n:04}     Original (sRGB)",fill="#332c26")
        pen.text((w+24,top+h+6),f"Print     {f['roll']:+.2f} deg      {f['scale']:.2f}x",fill="#332c26")
    sheet.save(path,quality=90,subsampling=0)


def match_light(rows,stills):
    from .curate import elapsed,subject
    dishes={"food","dining","fish","dessert","coffee"}
    samples=[]
    for r in rows:
        if r.get("file") and r.get("time") and subject(r) in dishes:
            with Image.open(stills/r["file"]) as im:
                im.draft("RGB",(160,160))
                im.thumbnail((160,160))
                samples.append((r,int(np.median(np.asarray(im.convert("L"))))))
    for row,mid in samples:
        nearby=[value for other,value in samples if elapsed(row,other)<=180 and 90<value<217]
        if mid>195 and nearby:
            row["reference_median"]=int(np.median(nearby))


def restore(rows,dest,scene,options,story):
    manifest=dest/"scene.private.json"
    message="Developed images unavailable or changed. Run render."
    if not manifest.is_file():
        raise ValueError(message)
    cache=json.loads(manifest.read_text(encoding="utf8"))
    if len(cache)!=len(rows):
        raise ValueError(message)
    for row,old in zip(rows,cache):
        if any(row.get(k)!=old.get(k) for k in ("sha256","number","time","rotation","render_edge",
                                                "reference_median","name","scene")) or bool(row.get("file"))!=bool(old.get("file")):
            raise ValueError(message)
        if not row.get("file"):
            continue
        n=row["number"]
        meta=old["development"]
        box=part(n,story)
        if meta["options"]!=options(n) or meta.get("crop")!=box or any(
                meta.get("source_"+key,[])!=(inside(row.get(key,[]),box) if box else row.get(key,[])) for key in ("people","faces")):
            raise ValueError(message)
        filename=f"{n:04}.jpg"
        if old["file"]!=(scene/filename).as_posix() or not (dest/filename).is_file():
            raise ValueError(message)
        if meta.get("sha256") and sha256((dest/filename).read_bytes()).hexdigest()!=meta["sha256"]:
            raise ValueError(message)
        row.update({k:old[k] for k in ("file","width","height","ratio","people","faces","development") if k in old})


LATER=("width","height","ratio","people","faces")


def develop(photos,originals,stills,work,story,disabled=(),reflow=False,store=None):
    """Develop the selected photographs of each scene. With a store, a photograph developed before from
    the same file, framing boxes, light and options takes its kept print and proof thumbnails."""
    defaults={k:k not in disabled for k in ("tone","level","zoom")}
    overrides=story.get("develop",{})
    # An edit made in Photos keeps the look given it there, unless its recipe only frames or mends it.
    looks={r["number"]:edits.look(originals/r["name"]) for r in photos} if originals is not None else {}
    shelf=None
    if store and originals is not None and not reflow:
        from . import stills as reader
        shelf=store.shelf("developed",[__file__,framing.__file__,tone.__file__,reader.__file__],("cv2","pi_heif"))
    scenes={}
    for row in photos:
        scenes.setdefault(row.get("scene",0),[]).append(row)
    for index,rows in sorted(scenes.items()):
        match_light(rows,stills)
        stamp=next((r["time"] for r in rows if r.get("time")),"undated")
        scene=Path("scenes")/f"{index:03}_{stamp[:16].replace(':','-')}"
        dest=work/scene
        def options(n):
            opts=defaults.copy() if n not in story.get("clippings",[]) else dict.fromkeys(defaults,False)
            if part(n,story):
                opts["zoom"]=False
            if (looks.get(n) or {}).get("own"):
                opts["tone"]=False
            override=overrides.get(str(n),{})
            if not all(k in opts and type(v)==bool for k,v in override.items()):
                raise ValueError(f"Invalid develop override for {n}")
            opts.update(override)
            return opts
        if reflow:
            restore(rows,dest,scene,options,story)
            continue
        dest.mkdir(mode=0o700,parents=True)
        count=0
        def process(row):
            n=row["number"]
            opts=options(n)
            box=part(n,story)
            key=shelf and shelf.key(row["sha256"],row.get("render_edge"),row["width"],row["height"],row["ratio"],
                                    row.get("rotation",{}).get("ccw",0),row.get("people",[]),row.get("faces",[]),
                                    row.get("reference_median"),opts,*([box] if box else []))
            kept=shelf and shelf.get(key)
            if kept:
                row.update(kept["row"])
                row["development"]=kept["development"]
                row["file"]=(scene/f"{n:04}.jpg").as_posix()
                shelf.place(key,"jpg",work/row["file"])
                with Image.open(shelf.path(key,".before.png")) as before, Image.open(shelf.path(key,".after.png")) as after:
                    return n,before.convert("RGB"),after.convert("RGB"),row["development"]
            frame,profile=source(row,originals,stills)
            if box:
                frame=cut(frame,row,box)
            after,meta=finish(frame,row,opts)
            meta["profile"]=profile
            if box:
                meta["crop"]=box
            if looks.get(n):
                meta["edited"]=looks[n]
            row["development"]=meta
            row["file"]=(scene/f"{n:04}.jpg").as_posix()
            after.save(work/row["file"],quality=91,subsampling=0)
            meta["sha256"]=sha256((work/row["file"]).read_bytes()).hexdigest()
            frame.thumbnail((510,510))
            after.thumbnail((510,510))
            if shelf:
                frame.save(shelf.path(key,".before.png"))
                after.save(shelf.path(key,".after.png"))
                shelf.keep(key,dict(row={k:row[k] for k in LATER if k in row},development=meta),jpg=work/row["file"])
            return n,frame,after,meta
        selected=[r for r in rows if "file" in r]
        with ThreadPoolExecutor(max_workers=2) as pool:
            for start in range(0,len(selected),5):
                pairs=list(pool.map(process,selected[start:start+5]))
                count+=len(pairs)
                proof(pairs,dest/f"compare-{start//5+1:02}.jpg")
        (dest/"scene.private.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
        print("Scene",index,"selected",count,"of",len(rows),flush=True)
