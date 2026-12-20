"""Colour management and a bounded, image-dependent print curve. RGB in and out."""
from functools import lru_cache
from io import BytesIO

import cv2
import numpy as np
from PIL import ImageCms


@lru_cache(maxsize=6)
def profile(data):
    source=ImageCms.ImageCmsProfile(BytesIO(data))
    return (ImageCms.getProfileDescription(source).strip(),
            ImageCms.buildTransform(source,ImageCms.createProfile("sRGB"),"RGB","RGB"))


def srgb(image,icc):
    if not icc:
        return image,"assumed sRGB"
    try:
        name,transform=profile(icc)
        return ImageCms.applyTransform(image,transform),name
    except (ImageCms.PyCMSError, OSError, ValueError):
        return image,"unreadable profile"


def unit(t):
    return min(1.,max(0.,float(t)))


def recipe(preview,reference=None):
    y=cv2.cvtColor(preview,cv2.COLOR_RGB2GRAY)
    lo,mid,white,peak=np.percentile(y,[2,50,97,99.7])
    flat=unit((64-y.std())/38)
    glare=unit((mid-203)/38)*unit((white-232)/16)
    dim=unit((229-white)/47)*unit((220-peak)/22)
    lift=unit((122-mid)/54)*unit(mid/60)
    chroma=np.ptp(preview,axis=2)
    muted=unit((61-np.percentile(chroma,80))/49)
    x=np.array([0,16,48,88,128,164,198,223,240,250,255])
    delta=np.array([0,-1,-3,-1,2,4,4,2,1,0,0])*(.68+.8*flat)
    delta+=dim*np.array([0,1,5,12,21,27,27,17,8,2,0])
    delta+=lift*np.array([0,5,14,17,14,10,5,2,0,0,0])
    delta-=glare*np.array([0,5,17,31,44,54,54,43,23,9,3])
    if reference is not None:
        excess=unit((mid-reference-18)/55)*unit((mid-171)/50)
        delta-=excess*np.array([0,1,3,5,8,11,14,23,28,24,3])
    curve=np.interp(np.arange(256),x,x+delta)
    return dict(curve=np.round(curve,2).tolist(),vibrance=round(.075+.14*muted+.19*glare,3),
                detail=round(.055+.085*flat+.075*glare,3),
                exposure=dict(reference=reference,median=round(float(mid),1),white=round(float(white),1),
                              high_key=round(glare,3),dim=round(dim,3),shadow=round(lift,3)))


def render(rgb,settings):
    y=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    h,w=y.shape
    small=cv2.resize(y,(max(1,w//5),max(1,h//5)),interpolation=cv2.INTER_AREA)
    base=cv2.resize(cv2.GaussianBlur(small,(0,0),max(.8,max(h,w)/740)),(w,h))
    lut=np.array(settings["curve"],np.float32)
    result=np.empty_like(rgb)
    for j in range(0,h,192):
        s=slice(j,j+192)
        luma=y[s].astype(np.float32)
        target=lut[y[s]]+np.clip((luma-base[s])*settings["detail"],-6,6)
        target=np.clip(target,0,255)
        frame=rgb[s].astype(np.float32)
        low,high=frame.min(axis=2),frame.max(axis=2)
        # Leave neutral surfaces neutral and taper the boost on already vivid pigments.
        chroma=high-low
        weight=np.clip((chroma-3)/14,0,1)*np.clip((162-chroma)/92,0,1)
        gain=1+settings["vibrance"]*weight
        # Bound all channels together to preserve hue at the gamut boundary.
        gain=np.minimum(gain,np.minimum((255-target)/np.maximum(high-luma,.01),
                                         target/np.maximum(luma-low,.01)))
        for k in range(3):
            result[s,:,k]=np.rint(target+(frame[:,:,k]-luma)*gain).clip(0,255)
    return result
