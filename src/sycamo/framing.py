"""Estimate small camera roll and vertical convergence, then choose one safe crop."""
from math import radians, tan

import cv2
import numpy as np

MARGIN=.052


def estimate(preview):
    gray=cv2.cvtColor(preview,cv2.COLOR_RGB2GRAY)
    h,w=gray.shape
    if min(w,h)<96:
        return 0.,0.
    segments=cv2.createLineSegmentDetector().detect(gray)[0]
    if segments is None:
        return 0.,0.
    x,y,u,v=segments.reshape(-1,4).astype(float).T
    angle=(np.degrees(np.arctan2(v-y,u-x))%180)-90
    length=np.hypot(v-y,u-x)
    good=(abs(angle)<11)&(length>max(32,h*.085))
    if np.count_nonzero(good)<4:
        return 0.,0.
    # Intersect lines at mid-height. Cap votes per strip so one grille cannot win.
    pos=((x+u)/2+(h-y-v)*.5*(u-x)/np.where(v==y,1,v-y))/w-.5
    pos,angle,weight=pos[good],angle[good],(length[good]/h)**1.5
    bins=np.clip(((pos+.5)*12).astype(int),0,11)
    weight/=np.maximum(1,np.bincount(bins,weights=weight)[bins]/.45)
    best=None
    for slope in np.arange(-12,12.1,.5):
        intercept=angle-slope*pos
        votes=np.bincount(np.clip(np.rint((intercept+18)*4).astype(int),0,144),weights=weight,minlength=145)
        smooth=np.convolve(votes,[.15,.48,.82,1,.82,.48,.15],mode="same")
        index=smooth.argmax()
        score=smooth[index]/(1+abs(slope)*.012)
        if best is None or score>best[0]:
            best=(score,index/4-18,slope)
    _,roll,slope=best
    use=abs(angle-roll-slope*pos)<1.1
    if (use.sum()<4 or weight[use].sum()<max(.28,.57*weight.sum())
            or len(set(bins[use]))<3 or np.ptp(pos[use])<.22):
        return 0.,0.
    if np.ptp(pos[use])>.42 and min(pos[use])<-.08 and max(pos[use])>.08:
        slope,roll=np.polyfit(pos[use],angle[use],1,w=np.sqrt(weight[use]))
    else:
        slope,roll=0,np.average(angle[use],weights=weight[use])
    if abs(roll)>4.6 or abs(slope)>12:
        return 0.,0.
    return (round(float(roll),2) if abs(roll)>=.38 else 0.,
            round(float(slope),2) if abs(slope)>=1.6 else 0.)


def focus(people):
    main=[p for p in people if p[4]>=.67]
    if len(main)!=1:
        return 1.,.5,.5
    a,b,c,d,_=main[0]
    x,y=(a+c)/2,(b+d)/2
    if not (.26<x<.74 and .24<y<.73 and .15<d-b<.49 and .012<(c-a)*(d-b)<.12):
        return 1.,.5,.5
    return min(1.30,.55/(d-b)),.5+(x-.5)*.72,.5+(y-.5)*.58


def corners(box):
    a,b,c,d=box[:4]
    return [(a,b),(c,b),(c,d),(a,d)]


def project(m,points):
    return cv2.perspectiveTransform(np.array([points],dtype=np.float64),m)[0]


def bounds(m,box):
    p=project(m,corners(box))
    return [*map(float,p.min(axis=0)),*map(float,p.max(axis=0)),*box[4:]]


def safe(m,boxes):
    for box in boxes:
        a,b,c,d=bounds(m,box)[:4]
        for after,before in zip((a,b,1-c,1-d),(box[0],box[1],1-box[2],1-box[3])):
            if after+1e-6<min(before,MARGIN):
                return False
    return True


def plan(ratio,people,faces,tilt,zoom=True):
    boxes=people+faces
    magnification,cx,cy=focus(people) if zoom else (1.,.5,.5)
    for strength in (1.,.75,.5,0.):
        roll,slope=(a*strength for a in tilt)
        t=tan(radians(roll))
        g=radians(slope)/ratio
        centre=np.array([[1.,0,-.5],[0,1,-.5],[0,0,1]])
        rectify=np.array([[1,t/ratio,0],[-t*ratio,1,0],[0,-g,1]])@centre
        projected=[bounds(rectify,b) for b in boxes]
        for scale in ([magnification,1.18,1.10] if magnification>1 else [])+[1.]:
            if scale>magnification:
                continue
            for trim in ([1.] if not roll and not slope else np.arange(1.005,1.101,.005)):
                z=max(scale,trim)
                shift=np.array([.5-z*(cx-.5),.5-z*(cy-.5)]) if scale>1 else np.array([.5,.5])
                # Keep all detections, even low-confidence figures at the edge.
                for b,p in zip(boxes,projected):
                    shift=np.maximum(shift,np.minimum(b[:2],MARGIN)-z*np.array(p[:2]))
                    shift=np.minimum(shift,1-np.minimum(1-np.array(b[2:4]),MARGIN)-z*np.array(p[2:4]))
                if not roll and not slope:
                    shift=np.clip(shift,1-z/2,z/2)
                m=np.array([[z,0,shift[0]],[0,z,shift[1]],[0,0,1]])@rectify
                if not safe(m,boxes):
                    continue
                src=project(np.linalg.inv(m),corners([0,0,1,1]))
                if src.min()>=-1e-7 and src.max()<=1.0000001:
                    return dict(roll=round(roll,3),convergence=round(slope,3),scale=round(float(z),4),
                                subject=bool(scale>1),matrix=m.tolist())
    raise ValueError("No safe crop, including identity")


def apply(rgb,choice):
    if choice["scale"]==1:
        return rgb
    h,w=rgb.shape[:2]
    grid=np.array([[w,0,-.5],[0,h,-.5],[0,0,1.]])
    m=grid@np.array(choice["matrix"])@np.linalg.inv(grid)
    return cv2.warpPerspective(rgb,m,(w,h),flags=cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE)
