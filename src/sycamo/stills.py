"""Read stills into a local proof store and keep a reversible duplicate ledger."""
import argparse
import json
import re
from datetime import datetime
from pathlib import Path
import cv2
import numpy as np

from PIL import Image, ImageChops, ImageOps, ImageStat
from pi_heif import register_heif_opener

from .edits import ordered, replaced, standing
from .record import merge
from .voice import digest

register_heif_opener(thumbnails=False)
cv2.setNumThreads(1)
FORMATS = {".jpg", ".jpeg", ".png", ".heic", ".heif"}


def ordered_name(p):
    return [int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)", p.name)]


def photograph_time(im):
    tags = im.getexif()
    exif = tags.get_ifd(34665)
    for kind, value in (("original", exif.get(36867)), ("digitized", exif.get(36868)),
                        ("original", tags.get(36867))):
        try:
            return datetime.strptime(str(value)[:19], "%Y:%m:%d %H:%M:%S").isoformat(), kind
        except ValueError:
            continue
    return None, "unplaced"


def exposure(path):
    """What the camera says of how it took a photograph, as a poster prints it: its model, the focal
    length on a full-frame camera when it gives that and else as it gives it, the aperture, the shutter
    time and the ISO. Empty when it gives no setting, as for a screenshot or a frame of a video."""
    try:
        with Image.open(path) as im:
            tags = im.getexif()
            exif = tags.get_ifd(34665)
    except (OSError, ValueError):
        return {}
    found = {}
    try:
        focal = float(exif.get(41989) or exif.get(37386) or 0)
        if focal > 0:
            found["focal"] = f"{round(focal)}mm"
        if float(exif.get(33437) or 0) > 0:
            found["aperture"] = f"f/{round(float(exif[33437]), 1):g}"
        seconds = float(exif.get(33434) or 0)
        if seconds > 0:
            found["shutter"] = f"{seconds:g}s" if seconds >= 1 else f"1/{round(1 / seconds)}s"
        iso = exif.get(34855)
        iso = iso[0] if isinstance(iso, (tuple, list)) and iso else iso
        if iso and int(iso) > 0:
            found["iso"] = f"ISO {int(iso)}"
    except (TypeError, ValueError, ZeroDivisionError):
        return {}
    model = str(tags.get(272) or "").strip("\x00 ")
    if found and model:
        found["camera"] = model
    return found


def fingerprints(image):
    ic = image.resize((48, 48), Image.Resampling.LANCZOS)
    values = ic.convert("L").resize((10, 9)).tobytes()
    bits = sum((values[i] < values[i+1]) << i for i in range(89) if i % 10 < 9)
    return ic, bits, np.asarray(image.convert("L").resize((288, 288)), dtype=np.uint8)


def overlap(ref, cur):
    # A small camera movement can flip many hash bits, especially on a facade.
    corners = cv2.goodFeaturesToTrack(ref, 180, .014, 8)
    if corners is None or len(corners) < 25:
        return 0, 255
    moved, status, err = cv2.calcOpticalFlowPyrLK(ref, cur, corners, None, winSize=(17, 17), maxLevel=2)
    valid = (status.ravel() == 1) & (err.ravel() < 24)
    if valid.sum() < 20:
        return 0, 255
    mat, support = cv2.estimateAffinePartial2D(corners[valid], moved[valid], ransacReprojThreshold=2.5)
    if mat is None or support.sum() < len(corners) * .35 or abs(mat[0,0] - 1) > .09 or abs(mat[0,1]) > .10:
        return 0, 255
    mask = cv2.warpAffine(np.ones_like(ref), mat, (288, 288)).astype(bool)
    registered = cv2.warpAffine(ref, mat, (288, 288))
    if mask.mean() < .83:
        return 0, 255
    residual = cur.astype(np.float32)[mask] - registered.astype(np.float32)[mask]
    return round(float(mask.mean()), 3), round(float(np.mean(np.abs(residual-np.median(residual)))), 2)


def similarity(a, b):
    diff = ImageStat.Stat(ImageChops.difference(a, b))
    return round(sum(diff.mean)/3, 2), round(sum(diff.rms)/3, 2)


def duplicate(photo, known, fp, pinned):
    if photo["name"] in pinned:
        return None
    for past in reversed(known):
        if not (photo["time"] and past["time"]) or abs(past["ratio"] - photo["ratio"]) > .035:
            continue
        delta = abs((datetime.fromisoformat(photo["time"]) - datetime.fromisoformat(past["time"])).total_seconds())
        if delta > 90:
            continue
        a, b = fp[photo["name"]], fp[past["name"]]
        distance = bin(a[1] ^ b[1]).count("1")
        mad, rms = similarity(a[0], b[0])
        if (distance <= 6 and mad < 8 and rms < 17) or (distance <= 12 and delta <= 9 and mad < 12 and rms < 21):
            return dict(of=past["name"], reason="near repeat", seconds=delta,
                        hash_distance=distance, mean_difference=mad, rms=rms)
        if delta <= 16:
            shared, residual = overlap(b[2], a[2])
            if shared >= .85 and residual < 14:
                return dict(of=past["name"], reason="aligned burst", seconds=delta,
                            overlap=shared, residual=residual)
    return None


def position(im):
    try:
        tags=im.getexif().get_ifd(34853)
        def coordinate(key,ref):
            a,b,c=map(float,tags[key])
            return (a+b/60+c/3600)*(-1 if str(tags[key-1]).strip("b'")==ref else 1)
        lat,lon=coordinate(2,"S"),coordinate(4,"W")
        if abs(lat)<=90 and abs(lon)<=180 and (lat or lon):
            return [round(lat,6),round(lon,6)]
    except (AttributeError,TypeError,KeyError,ValueError,ZeroDivisionError):
        pass


def decode(src,edge):
    if src.format=="JPEG":
        # Decode large camera originals at the nearest native scale above the target.
        scale=edge/max(src.size)
        src.draft("RGB",tuple(max(1,round(v*scale)) for v in src.size))
    oriented=ImageOps.exif_transpose(src)
    oriented.thumbnail((edge,edge),Image.Resampling.LANCZOS)
    if "A" in oriented.getbands():
        bg=Image.new("RGB",oriented.size,"white")
        bg.paste(oriented,mask=oriented.getchannel("A"))
        oriented=bg
    im=oriented.convert("RGB")
    im.info.clear()
    return im


def listing(folder, hashes=digest):
    """The photographs of a folder in name order, one row for each distinct file, and an edit made in Photos
    in the place of the files it stands in for, which it lists under replaces. hashes gives a file's SHA-256."""
    files = [p for p in sorted(folder.iterdir(), key=ordered_name) if p.is_file() and not p.is_symlink() and p.suffix.lower() in FORMATS]
    edited = replaced([p.name for p in files])
    rows = []
    for p in ordered(files, edited):
        gone = [dict(name=q.name, sha256=hashes(q)) for q in files if edited.get(q.name) == p.name]
        rows.append(dict(name=p.name, sha256=hashes(p), **(dict(replaces=gone) if gone else {})))
    return [dict(r, number=n) for n, r in enumerate(merge(standing(rows)), 1)]


FOUND = ("pixels", "gps", "render_edge", "rotation", "people")


def scan(folder, dest, pinned=(), edge=1900, models=None, rotate=None, inventory=None, store=None):
    """Read every photograph into a still. With a store, a photograph read before with the same file,
    rotation and settings takes its kept still, fields and likeness vector instead."""
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    rows, known, fp, vectors, taken = [], [], {}, {}, set()
    shelf = None
    if models:
        from .vision import Upright,People,describe
        orient=detect=None
        if store:
            from . import vision
            shelf=store.shelf("stills",[__file__,vision.__file__],("onnxruntime","cv2","pi_heif"),edge=edge)
    if inventory is None:
        inventory=listing(folder)
    for record in inventory:
        p=folder/record["name"]
        row=dict(record,number=len(rows)+1)
        rows.append(row)
        override=(rotate or {}).get(row["sha256"])
        key=shelf and shelf.key(row["sha256"],override,bool(row.get("roll")))
        kept=shelf and shelf.get(key)
        if kept:
            row.update({k:kept[k] for k in FOUND if k in kept})
            row.update(time=row.get("time",kept["when"]),clock=row.get("clock",kept["origin"]),
                       width=kept["width"],height=kept["height"],ratio=kept["ratio"])
            row["file"]=f"{row['number']:04}.jpg"
            shelf.place(key,"jpg",dest/row["file"])
            taken.add(row["number"])
            if shelf.path(key,".npy").is_file():
                vectors[str(row["number"])]=np.load(shelf.path(key,".npy"))
            known.append(row)
            if len(rows)%25==0:
                print("Processed",len(rows),flush=True)
            continue
        if models and orient is None:
            orient=Upright(models)
            detect=People(models)
        try:
            with Image.open(p) as src:
                row["pixels"]=src.width*src.height
                when, origin = photograph_time(src)
                row["gps"]=position(src)
                im=decode(src,min(edge,1440) if row.get("roll") and models else edge)
                if row.get("roll") and models:
                    row["render_edge"]=edge
            if models:
                im,row["rotation"]=orient(im,override)
                row["people"]=detect(im)
            elif override:
                if override not in (90,180,270):
                    raise ValueError("Rotation is counterclockwise, in quarter turns")
                im=im.rotate(override,expand=True)
                row["rotation"]=dict(ccw=override,confidence=None,suggested=None,review=False,override=True)
            row.update(time=row.get("time",when),clock=row.get("clock",origin),width=im.width,height=im.height,ratio=im.width/im.height)
            if not models:
                fp[row["name"]]=fingerprints(im)
            repeat = None if models else duplicate(row, known, fp, pinned)
            if repeat:
                row["duplicate"] = repeat
                continue
            row["file"] = f"{row['number']:04}.jpg"
            im.save(dest / row["file"],quality=88,optimize=not row.get("roll"),subsampling=0)
            if shelf:
                shelf.keep(key,dict({k:row[k] for k in FOUND if k in row},when=when,origin=origin,width=im.width,
                                    height=im.height,ratio=im.width/im.height,sha256=row["sha256"]),jpg=dest/row["file"])
            known.append(row)
            if len(rows)%25==0:
                print("Processed",len(rows),flush=True)
        except (OSError, ValueError, TypeError, SyntaxError, KeyError, IndexError, Image.DecompressionBombError) as err:
            row["error"] = type(err).__name__
    if not known:
        raise ValueError("No readable photographs")
    if not set(pinned).issubset({r["name"] for r in known}):
        raise ValueError("Missing pinned photo")
    # A screenshot between two frames has an order, but no fabricated capture time.
    for i, row in enumerate(known):
        if row.get("clock")=="outlier":
            # The roll order survives a reset clock: date the frame by the neighbour it was filed beside.
            nearest=next((r for r in known[i+1:]+known[:i][::-1] if r.get("roll")==row.get("roll") and r["time"]),None)
            row["day"]=nearest["time"][:10] if nearest else "undated"
            continue
        if row["time"]:
            row["day"] = row["time"][:10]
            continue
        before = next((r for r in reversed(known[:i]) if r["time"]), None)
        after = next((r for r in known[i+1:] if r["time"]), None)
        row["day"] = "undated"
        if before and after and before["time"][:10] == after["time"][:10]:
            row.update(day=before["time"][:10], clock="neighbours")
    if shelf:
        old = {r["day"] for r in known if r["number"] in taken}
        shelf.notes["new_days"] = len({r["day"] for r in known} - old)
    if models:
        def keep(row,vector):
            if shelf:
                shelf.array(shelf.key(row["sha256"],(rotate or {}).get(row["sha256"]),bool(row.get("roll"))),vector)
        describe(rows,dest,models,vectors,keep)
    (dest/"photos.private.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
    print("Stills", len(rows), "kept", len(known), "duplicates", sum("duplicate" in r for r in rows),
          "unreadable", sum("error" in r for r in rows), flush=True)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--pin", action="append", default=[])
    parser.add_argument("--edge", type=int, default=1900)
    parser.add_argument("--models",type=Path)
    args = parser.parse_args(argv)
    scan(args.folder, args.dest, args.pin, args.edge,args.models)


if __name__ == "__main__":
    main()
