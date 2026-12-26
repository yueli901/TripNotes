"""Validate a declarative palette before sending it to the catalogue renderer."""
import json
from pathlib import Path
import re


PRESETS=json.loads(Path(__file__).with_name("themes.json").read_text(encoding="utf8"))


def luminance(hexcode):
    rgb=[int(hexcode[i:i+2],16)/255 for i in (1,3,5)]
    return sum(k*(c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4)
               for k,c in zip((.2126,.7152,.0722),rgb))


def resolve(spec):
    if isinstance(spec,str):
        spec={"base":spec}
    if not isinstance(spec,dict):
        raise ValueError("Expected a theme name or object")
    base=spec.get("base","catalogue")
    if not isinstance(base,str) or base not in PRESETS or set(spec)-set(PRESETS["catalogue"])-{"base"}:
        raise ValueError("Unknown theme or property")
    t={**PRESETS[base],**{k:v for k,v in spec.items() if k!="base"}}
    if t["cover"] not in ("classic","arch","coast","cellar") or t["heading"] not in ("italic","roman","smallcaps"):
        raise ValueError("Unknown cover or heading")
    if type(t["interval"])!=int or not 6<=t["interval"]<=32 or t["interval"]%2:
        raise ValueError("Expected even dark spread interval between 6 and 32")
    for k in ("paper","ink","accent","dark","foil"):
        if not isinstance(t[k],str) or not re.fullmatch(r"#[a-fA-F0-9]{6}",t[k]):
            raise ValueError("Expected six-digit RGB colour")
    for light,dark,ratio in [("paper","ink",4.5),("paper","accent",3),("paper","dark",4.5),("foil","dark",3)]:
        if (luminance(t[light])+.05)/(luminance(t[dark])+.05)<ratio:
            raise ValueError("Insufficient contrast "+light+"/"+dark)
    return t


def attach(pages,story,folder=None,automatic=False):
    spec=story.get("theme","auto" if automatic else "catalogue")
    groups={}
    for page in pages:
        if page.get("chapter") and (page.get("theme") or spec)=="auto":
            groups.setdefault(page.get("city"),set()).update(r["number"] for r in page["photos"])
    cache={}
    def design(choice,city):
        if choice!="auto":
            return resolve(choice)
        if city not in cache:
            from .palette import derive
            cache[city]=derive(folder,selected=groups.get(city) or None)[0]
        return cache[city]
    first=next((p.get("city") for p in pages if p.get("chapter")),None)
    for page in pages:
        page["design"]=design(page.get("theme") or spec,page.get("city",first))
    if len(pages)>2:
        pages[-1]["design"]=next((p["design"] for p in reversed(pages) if p.get("chapter")),pages[0]["design"])
