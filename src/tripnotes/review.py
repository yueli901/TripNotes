"""Local visual review and source reconciliation for the print pipeline."""
from collections import Counter
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw


def reject_sheet(stills, rows, path, originals):
    from PIL import ImageOps
    rejects = [r for r in rows if "duplicate" in r or "omitted" in r]
    if not rejects:
        return
    canvas = Image.new("RGB",(4*301,136*((len(rejects)+3)//4)),"#f4f1eb")
    draw = ImageDraw.Draw(canvas)
    index={r["name"]:r for r in rows}
    for i, row in enumerate(rejects):
        x,y = (i%4)*301,(i//4)*136
        keep=index.get(row.get("duplicate",{}).get("of"))
        for k,item in enumerate([row,keep]):
            if item:
                preview=stills/f"{item['number']:04}.jpg"
                with Image.open(preview if preview.exists() else originals/item["name"]) as raw:
                    raw.draft("RGB",(146,112))
                    im=ImageOps.exif_transpose(raw)
                    im.thumbnail((146,112))
                    canvas.paste(im,(x+k*148,y))
        draw.text((x,y+114),f"{row['number']:03}  -> "+str(keep["number"] if keep else "omit"),fill="#111111")
    canvas.save(path,quality=89)


def contact_sheet(folder,name="photos"):
    rows = json.loads((folder / (name+".private.json")).read_text(encoding="utf8"))
    items = [r for r in rows if r.get("file") and "error" not in r]
    w, h, cols = 113, 95, 10
    sheet = Image.new("RGB", (cols*w, ((len(items)+cols-1)//cols)*h), "#f4f1eb")
    draw = ImageDraw.Draw(sheet)
    for i, r in enumerate(items):
        x, y = i % cols * w, i//cols * h
        with Image.open(folder/r["file"]) as im:
            im.draft("RGB", (w-3, h-16))
            im.thumbnail((w-3, h-16))
            sheet.paste(im, (x+(w-im.width)//2, y))
        draw.text((x+4, y+h-14), f"{r['number']:03}   {(r['time'] or '')[11:16]}", fill="#183035")
    sheet.save(folder/("contact.jpg" if name=="photos" else name+".jpg"), quality=85)


def flush_edges(rects,gap,tolerance=.025):
    if len(rects)<2:
        return True
    rects=[(a,b,c+gap,d+gap) for a,b,c,d in rects]
    for axis in (0,1):
        limits=sorted(set(b[i] for b in rects for i in (axis,axis+2)))
        start=min(r[1-axis] for r in rects)
        end=max(r[3-axis] for r in rects)
        for lo,hi in zip(limits,limits[1:]):
            if hi-lo<tolerance:
                continue
            bands=sorted((r[1-axis],r[3-axis]) for r in rects if r[axis]<(lo+hi)/2<r[axis+2])
            if not bands or bands[0][0]-start>tolerance or end-bands[-1][1]>tolerance:
                return False
            if any(abs(b[0]-a[1])>tolerance for a,b in zip(bands,bands[1:])):
                return False
    return True


def pdf_review(path, pages, photos, tracks, folder, image_dir):
    import hashlib
    from . import pdfio
    from .passages import text_for, letters
    errors = []
    image_count, quote_count = 0, 0
    expected = Counter(p["number"] for p in photos if "file" in p and "error" not in p)
    registered = {r["number"]:r for r in photos}
    placed = Counter(r["number"] for p in pages for r in p["photos"])
    if expected != placed:
        errors.append("source-to-page reconciliation")
    if any("error" in p for p in photos):
        errors.append("unreadable photos")
    quoted_segments = set()
    book = pdfio.open_pdf(path)
    try:
        if len(book) != len(pages):
            errors.append("page count")
        boxes = []
        failed = {}
        for i, p in enumerate(pages[:len(book)]):
            known = len(errors)
            pdf = book[i]
            width, height = pdf.get_size()
            page_rect = (0, 0, width, height)
            content = pdfio.text(pdf)
            for r in p["quotes"]:
                track = tracks[r["track"]-1]
                parts = track["rows"][r["first"]:r["stop"]]
                if not parts or letters(text_for(parts)) != letters(r["text"]) or (parts[0]["start"], parts[-1]["end"]) != (r["start"], r["end"]):
                    errors.append(f"quote source {i+1}")
                refs = {(r["track"], j) for j in range(r["first"], r["stop"])}
                if refs & quoted_segments:
                    errors.append(f"quote repeated {i+1}")
                quoted_segments.update(refs)
                if "".join(r["text"].split()) not in "".join(content.split()):
                    errors.append(f"quote missing from print {i+1}")
                quote_count += 1
            imgs = pdfio.images(pdf)
            boxes.append([im["bbox"] for im in imgs])
            if p.get("gutter") and not flush_edges(boxes[-1],p["gutter"]):
                errors.append(f"uneven image edges {i+1}")
            if p.get("shared_grid") and i%2==0:
                before, after = boxes[i-1], boxes[i]
                if len(before)!=len(after) or any(abs(a-b)>.025 for l,r in zip(before,after) for a,b in zip(l,r)):
                    errors.append(f"facing grid {i} and {i+1}")
            frames = p.get("frames",p["photos"])
            if len(imgs) != len(frames):
                errors.append(f"image count {i+1}")
            actual_hashes = set()
            for im in imgs:
                actual_hashes.add(hashlib.sha256(im["data"]).digest())
                with Image.open(io.BytesIO(im["data"])) as raw:
                    if raw.getexif():
                        errors.append(f"metadata {i+1}")
                image_count += 1
            placements = []
            for photo in frames:
                x,y,w,h = photo["placement"]
                area = (x,y,x+w,y+h)
                inside = area[0]>=-1 and area[1]>=-1 and area[2]<=width+1 and area[3]<=height+1
                if not inside or any(pdfio.intersects(area, other, 0) for other in placements):
                    errors.append(f"image bounds {i+1}")
                placements.append(area)
            text_rects = pdfio.text_boxes(pdf)
            if any(pdfio.intersects(rect, area) for rect in text_rects for area in placements):
                errors.append(f"text overlaps image {i+1}")
            expected_hashes = {hashlib.sha256((image_dir / registered[r["number"]]["file"]).read_bytes()).digest() for r in frames}
            if expected_hashes != actual_hashes:
                errors.append(f"image identity {i+1}")
            if any(not (x0>=page_rect[0]-2 and y0>=page_rect[1]-2 and x1<=page_rect[2]+2 and y1<=page_rect[3]+2)
                   for x0,y0,x1,y1 in text_rects):
                errors.append(f"text bounds {i+1}")
            if "\ufffd" in content:
                errors.append(f"replacement character {i+1}")
            if p["kind"]=="diary":
                printed="".join(content.split())
                if any("".join(it["text"].split()) not in printed for column in p["sheet"]["columns"] for it in column):
                    errors.append(f"diary text missing from print {i+1}")
            page = pdfio.render(pdf, .43)
            if i % 20 == 0:
                montage = Image.new("RGB", (5*(page.width+10), 4*(page.height+20)), "#d8d8d2")
            x, y = (i%5)*(page.width+10), ((i%20)//5)*(page.height+20)
            montage.paste(page, (x+5, y))
            ImageDraw.Draw(montage).text((x+6, y+page.height+1), str(i+1), fill="#111111")
            if i%20 == 19 or i+1 == len(book):
                montage.save(folder/f"spread-{1+i//20:02d}.jpg", quality=89)
            pdf.close()
            if errors[known:]:
                failed[i+1] = errors[known:]
    finally:
        book.close()
    return dict(pages=len(pages), images=sum(placed.values()), image_frames=image_count, excerpts=quote_count,
                multi_image_pages=sum(len(p["photos"])>=2 for p in pages),
                captioned_photo_pages=sum(bool(p["photos"] and p["quotes"]) for p in pages),
                source_tracks=len(tracks), source_seconds=round(sum(t["duration"] for t in tracks)),
                segments=sum(len(t["rows"]) for t in tracks),
                duplicates=sum("duplicate" in r for r in photos), omitted=sum("omitted" in r for r in photos),
                repeated_files=sum(len(r.get("sources", [r]))-1 for r in photos)+sum(len(t.get("copies", [])) for t in tracks),
                characters=sum(len(q["text"]) for p in pages for q in p["quotes"]), errors=errors, failed_pages=failed)


def check_spreads(out,pages,report):
    from PIL import ImageChops, ImageFilter, ImageStat
    from . import pdfio
    errors=report["errors"]
    def small(page,clip=None):
        # Smoothed, so that a fine pattern such as tiles, sampled on the grids of a page and of a spread, is no difference.
        return pdfio.render(page,.42,clip).resize((234,318)).filter(ImageFilter.GaussianBlur(2))
    book=pdfio.open_pdf(out/"album.pdf")
    spreads=pdfio.open_pdf(out/"spreads.pdf")
    try:
        if len(spreads)*2!=len(pages):
            errors.append("spread count")
        diffs=[]
        for i in range(len(spreads)):
            known=len(errors)
            page=spreads[i]
            full,height=page.get_size()
            width=full/2
            if i and pages[i*2-1].get("extension"):
                rects=[]
                for im in pdfio.images(page):
                    rect=im["bbox"]
                    if not any(max(abs(a-b) for a,b in zip(rect,r))<.025 for r in rects):
                        rects.append(rect)
                if not flush_edges(rects,10):
                    errors.append(f"uneven spread edges {i+1}")
            content="".join(pdfio.text(page).split())
            for side,index in enumerate([len(book)-1,0] if i==0 else [i*2-1,i*2]):
                single=book[index]
                delta=ImageChops.difference(small(single),small(page,(side*width,0,(side+1)*width,height)))
                single.close()
                diffs.append(round(sum(ImageStat.Stat(delta).mean)/3,2))
                if diffs[-1]>6:
                    errors.append("paired page differs "+str(index+1))
            for q in [q for j in ([len(book)-1,0] if i==0 else [i*2-1,i*2]) for q in pages[j]["quotes"]]:
                if "".join(q["text"].split()) not in content:
                    errors.append("missing paired excerpt "+str(i+1))
            page.close()
            if errors[known:]:
                for index in ([len(book)-1,0] if i==0 else [i*2-1,i*2]):
                    report["failed_pages"].setdefault(index+1,[]).extend(errors[known:])
        report["spreads"]=len(spreads)
        report["max_spread_delta"]=max(diffs)
    finally:
        book.close()
        spreads.close()


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Write contact.jpg for a folder of prepared stills")
    parser.add_argument("folder", type=Path)
    contact_sheet(parser.parse_args(argv).folder)


if __name__ == "__main__":
    main()
