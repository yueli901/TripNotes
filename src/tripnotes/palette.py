"""Suggest a theme from a prepared roll, without sending or saving any pictures."""
from argparse import ArgumentParser
import colorsys
from collections import Counter
import json
from pathlib import Path

import numpy as np
from PIL import Image
from .themes import resolve


def rgb(hue,saturation,value):
    return "#%02x%02x%02x"%tuple(round(c*255) for c in colorsys.hsv_to_rgb(hue,saturation,value))


def derive(folder,lo=1,hi=None,selected=None):
    rows=json.loads((folder/"photos.private.json").read_text(encoding="utf8"))
    if lo<1 or (hi is not None and hi<lo):
        raise ValueError("Expected a one-based range")
    rows=[r for r in rows[lo-1:hi] if r.get("file") and (selected is None or r["number"] in selected)]
    rows=[r for r in rows if not r["name"].lower().endswith(".png")] or rows
    if not rows:
        raise ValueError("No photographs")
    hist=np.zeros(24)
    samples=0
    topics=Counter()
    cache=folder/"insights.private.json"
    evidence=json.loads(cache.read_text())["results"] if cache.exists() else {}
    for r in rows[::max(1,(len(rows)+95)//96)]:
        item=evidence.get(str(r["number"]),{})
        if item.get("topics"):
            topics[next(iter(item["topics"]))]+=1
        with Image.open(folder/r["file"]) as im:
            im.draft("RGB",(90,90))
            im.thumbnail((90,90))
            h,s,v=np.asarray(im.convert("HSV"),float).reshape(-1,3).T
        mask=(s>48)&(v>45)&(v<245)
        counts=np.histogram(h[mask],range=(0,256),bins=len(hist),weights=s[mask])[0]
        hist+=counts/max(1.,counts.sum())
        samples+=1
    k=int(np.argmax(hist+np.roll(hist,1)*.45+np.roll(hist,-1)*.45))
    hue=(k+.5)/len(hist) if hist.sum() else .58
    base="lisboa" if .42<=hue<=.72 else "porto" if hue>.75 else "sevilla"
    # A raw colour histogram overweights warm skin, indoor light and sunset.
    if topics["coast"]>=.16*samples:
        base="lisboa"
        hue=(12+np.argmax(hist[12:16])+.5)/24 if hist[12:16].sum() else .60
    elif topics["bridge"]+topics["water"]>=.12*samples:
        base="porto"
        hue=(21+np.argmax(hist[21:24])+.5)/24 if hist[21:24].sum() else .94
    elif topics["arches"]+topics["park"]>=.12*samples:
        base="sevilla"
        hue=(np.argmax(hist[:3])+.5)/24
    theme=resolve(dict(base=base,paper=rgb(hue,.038,.99),ink=rgb(hue,.37,.18),
                       dark=rgb(hue,.72,.305),accent=rgb(hue,.78,.49),
                       foil=rgb(.115,.30,.98)))
    return theme,dict(samples=samples,topics=topics.most_common(8))


def main(argv=None):
    p=ArgumentParser(prog="tripnotes palette",description=__doc__)
    p.add_argument("stills",type=Path,help="stills folder of a build or project (work/stills)")
    p.add_argument("out",type=Path,help="new theme JSON file")
    p.add_argument("--first",type=int,default=1,help="first photo number to sample (default: 1)")
    p.add_argument("--last",type=int,help="last photo number to sample (default: all)")
    p.add_argument("--brief",type=Path,help="also write a design brief with colour counts")
    args=p.parse_args(argv)
    theme,counts=derive(args.stills,args.first,args.last)
    with args.out.open("x",encoding="utf8") as out:
        json.dump(theme,out,indent=2)
    if args.brief:
        with args.brief.open("x",encoding="utf8") as out:
            out.write("为旅行摄影书设计一套主题。只返回符合样例字段的 JSON。保留自然照片颜色。"
                      "paper 是纸色，ink 是正文，accent 是章名，dark 是深色底，foil 是深底上的字。"
                      "颜色限六位 RGB。正文对比度至少 4.5，标题至少 3。"
                      "cover 可取 classic、arch、coast、cellar。heading 可取 italic、roman、smallcaps。"
                      "interval 指深色跨页的间隔，取 6 至 32 之间的偶数。\n")
            json.dump(dict(example=theme,summary=counts),out,indent=2)


if __name__ == "__main__":
    main()
