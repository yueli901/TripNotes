"""Local rotation, whole-person detection and repeatable model acquisition."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import cv2
import numpy as np
from PIL import Image

WEIGHTS = {
    "scene":("https://huggingface.co/Xenova/dinov2-small/resolve/main/onnx/model.onnx",
             "83141175ec78b4ff9a2bb58a4c7c264ba0054d1c2e122e5a8114b79a8d4179ea"),
    "orientation":("https://huggingface.co/tinylens/image-orientation-small/resolve/main/onnx/model_quantized.onnx",
                   "df53b42101d5b9eaf9acbfb88b82aed9ea491118c2f81b981571f971ceb0ee3c"),
    "people":("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/object_detection_yolox/object_detection_yolox_2022nov.onnx",
              "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063")}


def weights(folder,name,fetch=False):
    url,sha=WEIGHTS[name]
    path=folder/(name+".onnx")
    if fetch and not path.exists():
        folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            target=Path(tmp)/path.name
            subprocess.run(["curl","-fsSL","--retry","2","-o",str(target),url],check=True)
            weights(target.parent,name)
            target.replace(path)
    if not path.is_file():
        raise FileNotFoundError(f"Missing {name} weights in {folder}. Run 'tripnotes models', or pass --lite.")
    if hashlib.sha256(path.read_bytes()).hexdigest()!=sha:
        raise ValueError("Unexpected weights "+name)
    return path


def session(data):
    import onnxruntime as ort
    opts=ort.SessionOptions()
    opts.inter_op_num_threads=1
    opts.intra_op_num_threads=3
    return ort.InferenceSession(data,opts,providers=["CPUExecutionProvider"])


class Upright:
    def __init__(self,folder):
        self.net=session(str(weights(folder,"orientation")))

    def __call__(self,image,override=None):
        side=224
        factor=side/max(image.size)
        thumb=image.resize(tuple(max(1,round(v*factor)) for v in image.size),Image.Resampling.BICUBIC)
        pad=Image.new("RGB",(side,side),(128,128,128))
        pad.paste(thumb,((side-thumb.width)//2,(side-thumb.height)//2))
        a=np.asarray(pad,np.float32).transpose(2,0,1)/255
        inputs=np.stack([np.rot90(a,j,axes=(1,2)) for j in range(4)])
        preds=self.net.run(None,{"pixel_values":inputs})[0]
        prob=np.mean([np.roll(pred,j) for j,pred in enumerate(preds)],axis=0)
        vote=int(prob.argmax())
        angle=90*vote if prob[vote]>=.80 else 0
        if override is not None:
            if override not in (0,90,180,270):
                raise ValueError("Rotation is counterclockwise, in quarter turns")
            angle=override
        return image.rotate(angle,expand=True) if angle else image, dict(
            ccw=angle,confidence=round(float(prob[vote]),3),suggested=90*vote,
            review=bool(override is None and prob[vote]<.80),override=override is not None)


def scene_vector(net,image):
    data=np.asarray(image.resize((224,224),Image.Resampling.BICUBIC),np.float32)/255.
    data=((data-[.485,.456,.406])/[.229,.224,.225]).astype(np.float32)
    vec=net.run(None,{"pixel_values":data.transpose(2,0,1)[None]})[0][0,0]
    return vec/max(1e-7,np.linalg.norm(vec))


def describe(rows,folder,models,known=None,keep=None):
    """Likeness vectors of the stills. Those in known are taken as they are, and keep(row,vector) is told
    of every one computed."""
    net=None
    vectors={}
    for row in rows:
        if not row.get("file"):
            continue
        n=str(row["number"])
        if known and n in known:
            vectors[n]=known[n]
            continue
        net=net or session(str(weights(models,"scene")))
        with Image.open(folder/row["file"]) as image:
            image.draft("RGB",(256,256))
            vectors[n]=scene_vector(net,image)
        if keep:
            keep(row,vectors[n])
    np.savez_compressed(folder/"features.private.npz",**vectors)


class People:
    def __init__(self,folder):
        self.net=session(str(weights(folder,"people")))
        self.input=self.net.get_inputs()[0].name
        grids=[]
        strides=[]
        for size in (8,16,32):
            side=640//size
            grids.append(np.stack(np.meshgrid(np.arange(side),np.arange(side)),axis=2).reshape(-1,2))
            strides.append(np.full((side*side,1),size))
        self.grid,self.stride=map(np.concatenate,(grids,strides))

    def __call__(self,image):
        side=640
        factor=side/max(image.size)
        w,h=[max(1,round(v*factor)) for v in image.size]
        data=np.full((side,side,3),114,np.float32)
        data[:h,:w]=np.asarray(image.resize((w,h),Image.Resampling.BILINEAR))
        result=self.net.run(None,{self.input:data.transpose(2,0,1)[None]})[0][0]
        score=result[:,4]*result[:,5]
        idx=score>.23
        if not idx.any():
            return []
        halfsize=np.exp(result[idx,2:4])*self.stride[idx]/2
        center=(result[idx,:2]+self.grid[idx])*self.stride[idx]
        boxes=np.concatenate([center-halfsize,halfsize*2],axis=1)
        ids=cv2.dnn.NMSBoxes(boxes.tolist(),score[idx].tolist(),.23,.48)
        humans=[]
        for i in np.asarray(ids).reshape(-1):
            x,y,bw,bh=boxes[i]
            x1,y1,x2,y2=max(0,x/w),max(0,y/h),min(1,(x+bw)/w),min(1,(y+bh)/h)
            if x2>x1 and y2>y1:
                humans.append([round(float(v),4) for v in (x1,y1,x2,y2,score[idx][i])])
        return humans


def main(argv=None):
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--describe",type=Path)
    args=parser.parse_args(argv)
    for name in WEIGHTS:
        print(weights(args.folder,name,True))
    if args.describe:
        import json
        rows=json.loads((args.describe/"photos.private.json").read_text(encoding="utf8"))
        describe(rows,args.describe,args.folder)


if __name__ == "__main__":
    main()
