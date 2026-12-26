"""Deterministic slicing floorplans for small photographic sequences."""
from functools import lru_cache
from math import log


@lru_cache(maxsize=512)
def cuts(ratios):
    if len(ratios)==1:
        return [(ratios[0], None, None, None)]
    out = []
    for j in range(1,len(ratios)):
        for a in cuts(ratios[:j]):
            for b in cuts(ratios[j:]):
                out.append((a[0]+b[0],"x",a,b))
                out.append((1/(1/a[0]+1/b[0]),"y",a,b))
    return out


@lru_cache(maxsize=2048)
def offset(node,gap):
    # For any subtree, width = aspect * height + a constant from its gutters.
    ratio,axis,a,b=node
    if not axis:
        return 0.
    if axis=="x":
        return offset(a,gap)+offset(b,gap)+gap
    return ratio*(offset(a,gap)/a[0]+offset(b,gap)/b[0]-gap)


def aligned(node,viewport,gap):
    x,y,w,h=viewport
    bias=offset(node,gap)
    height=min(h,(w-bias)/node[0])
    width=node[0]*height+bias
    return boxes(node,(x+(w-width)/2,y+(h-height)/2,width,height),gap,True)


def boxes(node, box, gap, exact=False):
    x,y,w,h = box
    ratio,axis,a,b = node
    if not axis:
        return [box]
    if axis=="x":
        v = h*a[0]+offset(a,gap) if exact else (w-gap)*a[0]/ratio
        l,r = (x,y,v,h),(x+v+gap,y,w-gap-v,h)
    else:
        v = (w-offset(a,gap))/a[0] if exact else (h-gap)*ratio/a[0]
        l,r = (x,y,w,v),(x,y+v+gap,w,h-gap-v)
    return boxes(a,l,gap,exact)+boxes(b,r,gap,exact)


def options(rows, viewport, gap, variant):
    x,y,w,h = viewport
    aspect = tuple(row["ratio"] for row in rows)
    best = None
    for cut in cuts(aspect):
        ratio = cut[0]
        width,height = min(w,h*ratio*1.12),min(h,w/ratio*1.12)
        if min(width,height)<40:
            continue
        rect = (x+(w-width)/2,y+(h-height)*.5,width,height)
        slots = boxes(cut,rect,gap)
        if min(min(sw,sh) for _,_,sw,sh in slots)<35:
            continue
        area = [sw*sh/(w*h) for _,_,sw,sh in slots]
        penalty = 3*(1-sum(area)) + sum(max(0,.115-v) for v in area)*6
        penalty += sum(abs(log(sw/sh/a)) for a,(_,_,sw,sh) in zip(aspect,slots))/len(rows)
        focus = [i for i,r in enumerate(rows) if r.get("faces")]
        if focus:
            penalty -= .32*max(area[i] for i in focus)
        penalty -= sum(2.2*area[i] for i,r in enumerate(rows) if r.get("feature"))
        penalty -= .11*area[variant%len(rows)]
        if best is None or penalty < best[0]:
            best = penalty, slots
    if not best:
        raise ValueError("Insufficient space. Reduce the number of excerpts on this page.")
    return best
