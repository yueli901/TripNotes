"""Local image-text evidence, kinds, aesthetic ranking, faces with their expressions, anonymous recurring faces,
and the members of the trip from the faces a person marked."""
from collections import Counter
from functools import lru_cache
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from zipfile import ZipFile

import cv2
import numpy as np
from PIL import Image,ImageOps
from . import vision
from .vision import session
from .voice import digest


WEIGHTS={
    "aesthetic":("https://raw.githubusercontent.com/LAION-AI/aesthetic-predictor/main/sa_0_4_vit_b_32_linear.pth",
           "c7b14cead230694acc7b9447974d3cad78003c72da032e402a303b6c2429e85f"),
    "feelings":("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/facial_expression_recognition/facial_expression_recognition_mobilefacenet_2022july.onnx",
           "4f61307602fc089ce20488a31d4e4614e3c9753a7d6c41578c854858b183e1a9"),
    "image":("https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/onnx/vision_model_quantized.onnx",
           "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299"),
    "lex":("https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/tokenizer.json",
           "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd"),
    "sface":("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
           "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"),
    "text":("https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/onnx/text_model_quantized.onnx",
           "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a"),
    "yunet":("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
           "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4")}
FILES={"lex":"tokenizer.json","aesthetic":"aesthetic.pth"}
TOPICS={
 "portrait":("a close portrait of a couple smiling at the camera","合影|合照|自拍|我们俩|咱俩|两个人"),
 "view":("a beautiful panoramic view of a historic city skyline","全景|俯瞰|远处|城市|老城|屋顶"),
 "bridge":("a long bridge spanning a wide river","桥|杜罗"),
 "sunset":("sunset over the horizon in a pink orange sky","夕阳|日落|傍晚|晚霞|落日"),
 "coast":("waves crashing on tall ocean cliffs and rocks","海边|悬崖|大海|海岸|海浪|大西洋|海景|礁石|海滩|浪花"),
 "flight":("the wing of an airplane from a passenger window above clouds","飞机|降落|起飞|机翼"),
 "tram":("an old city tram on narrow streets with rails","电车|有轨|轨道"),
 "carriage":("a horse pulling a carriage on a street","马车|马蹄|马儿|骑马"),
 "water":("a river with small boats on the waterfront","河边|河畔|坐船|码头|游船|河岸"),
 "street":("a narrow historic street lined with colorful old houses","小巷|街道|街上|小路|小街|房子|巷子"),
 "church":("a cathedral with a tall bell tower and a grand facade","教堂|钟楼|主教|修道院"),
 "arches":("ornate historic palace courtyard with repeated stone arches","王宫|皇宫|宫殿|城堡|拱门|回廊"),
 "interior":("an ornate church interior with columns and vaulted ceilings","大厅|穹顶|天花板|柱子|礼拜堂"),
 "tiles":("a wall of decorative ceramic tiles with intricate patterns","瓷砖|瓷器|马赛克|花纹"),
 "plants":("a close up photograph of a tree trunk and leafy branches","树|植物"),
 "park":("a garden with palm trees and a fountain","花园|公园|喷泉|棕榈"),
 "square":("a monumental public square with a statue and buildings","广场|雕像"),
 "food":("a close photograph of a plate of delicious food on a table","点菜|这道菜|这家店|好吃|晚餐|午饭|早餐|晚饭|早饭|菜品|吃饭|餐厅"),
 "fish":("a platter of seafood with prawns clams and fish","鱼|虾|蟹|海鲜|章鱼|蛤|贝|龙虾|螃蟹"),
 "coffee":("a cup of coffee with pastries in a cafe","咖啡|拿铁|面包|蛋挞|甜点"),
 "dessert":("a bowl of ice cream and dessert","冰淇淋|冰激凌|甜品"),
 "wine":("a glass of wine on a restaurant table","喝酒|葡萄酒|红酒|啤酒|酒杯"),
 "dining":("people eating at a restaurant table","餐馆|吃饭|餐厅|餐桌|吃的"),
 "crowd":("crowds watching a procession of people on a city street","游行|人山人海|队伍|节日|围观"),
 "art":("paintings displayed in an art gallery","画家|画廊|美术|博物馆|油画"),
 "store":("shelves of souvenirs in a shop","商店|逛街|纪念品|买东西|橘子|橙子|小店"),
 "market":("a large indoor food market hall","市场|菜场"),
 "books":("an ornate library with a staircase and bookshelves","书店|图书馆|楼梯"),
 "music":("a musician playing guitar in the street","吉他|音乐|街头艺人|唱歌"),
 "lights":("christmas trees and colorful festive lights at night","圣诞|彩灯|灯光|灯饰|装饰"),
 "night":("a city skyline illuminated at night","夜景|晚上|天黑|灯火"),
 "road":("a car windshield view of traffic and asphalt on a road","开车|打车|出租车"),
 "paper":("a photograph of a printed document or menu with text","菜单|票据"),
 "screen":("a screenshot of a mobile phone app with interface buttons and text","手机截图"),
 "package":("a closeup of a product packaging box with barcode","包装"),
 "hotel":("the interior of a hotel bedroom with a bed","房间|酒店|宾馆|住宿"),
 "camera":("a person holding a camera taking a mirror selfie","相机|试机|镜子"),
 "train":("a railway station platform and a passenger train","火车|车站|高铁"),
 "sky":("a landmark tower against a dramatic blue sky","塔|地标")
}
FEELINGS=("angry","disgust","fearful","happy","neutral","sad","surprised")
# A face is a member's strictly from STRICT, the likeness at which recurring takes two faces for one person,
# and loosely from LOOSE, the cosine threshold published with SFace in the OpenCV Zoo for one identity.
STRICT,LOOSE=.48,.363
# What a travel photograph shows most, for any trip: written before any trial and for no trip's places.
KINDS={
 "scenery":("a mountain landscape with rocky peaks and pine trees","a sea of clouds below mountain peaks",
            "a forest path among tall green trees","a calm lake or river in a valley","a waterfall in the mountains",
            "a panoramic view of a city skyline","waves on a rocky ocean coast","a sunset sky over the horizon",
            "a narrow old street lined with historic houses","a grand historic building facade",
            "a traditional village with old houses","a garden with flowers and trees","a city at night with lights",
            "a bridge over a wide river","an ornate interior of a palace or church"),
 "people":("a close portrait of a person smiling at the camera","a selfie of two people",
           "a group photo of a family posing together","a person posing in front of a famous sight"),
 "food":("a plate of food on a table","a meal served at a restaurant table","drinks and glasses on a table",
         "a cup of coffee with a pastry","a platter of seafood"),
 "things":("a hotel room with a bed","a hotel lobby or reception","a printed document or menu with text",
           "a screenshot of a phone screen","a product box or package","the view from inside a car on a road",
           "shelves of goods in a shop","a person taking a selfie in a mirror","a bathroom with a sink",
           "the inside of a train station or airport")}


def models(folder,download=False):
    files={}
    for name,(url,sha) in WEIGHTS.items():
        path=folder/FILES.get(name,name+".onnx")
        if download and not path.is_file():
            folder.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                first=Path(tmp)/path.name
                subprocess.run(["curl","-fsSL","--retry","2",url,"-o",str(first)],check=True)
                if hashlib.sha256(first.read_bytes()).hexdigest()!=sha:
                    raise ValueError("Weight hash "+name)
                first.replace(path)
        if not path.is_file():
            raise FileNotFoundError(f"Missing {name} weights in {folder}. Run 'sycamo models --insights'.")
        if hashlib.sha256(path.read_bytes()).hexdigest()!=sha:
            raise ValueError("Weight hash "+name)
        files[name]=path
    return files


def tokens(path,phrases):
    # The prompt vocabulary is fixed English, with ASCII letters and spaces only.
    bpe=json.loads(path.read_text())["model"]
    ranks={tuple(m.split()):i for i,m in enumerate(bpe["merges"])}
    @lru_cache(None)
    def encode(word):
        units=list(word[:-1])+[word[-1]+"</w>"]
        while len(units)>1:
            rank,a,b=min((ranks.get((a,b),float("inf")),a,b) for a,b in zip(units,units[1:]))
            if rank==float("inf"):
                break
            new=[]
            i=0
            while i<len(units):
                if units[i:i+2]==[a,b]:
                    new.append(a+b)
                    i+=2
                else:
                    new.append(units[i])
                    i+=1
            units=new
        return [bpe["vocab"][unit] for unit in units]
    result=[]
    for phrase in phrases:
        if not re.fullmatch("[a-z ]+",phrase):
            raise ValueError("Expected a fixed lowercase English prompt")
        ids=[49406]+[k for w in phrase.split() for k in encode(w)]+[49407]
        if len(ids)>77:
            raise ValueError("Prompt too long")
        result.append(ids+[49407]*(77-len(ids)))
    return np.array(result,dtype=np.int64)


def unit(a):
    return a/np.maximum(np.linalg.norm(a,axis=-1,keepdims=True),1e-8)


def shares(scores):
    """The share of each kind in what a still shows: CLIP's softmax at its own logit scale of 100 over the
    cosine scores of every prompt of KINDS, summed over the prompts of each kind."""
    p=np.exp(100*(scores-scores.max()))
    p/=p.sum()
    out,i={},0
    for kind,prompts in KINDS.items():
        out[kind]=round(float(p[i:i+len(prompts)].sum()),3)
        i+=len(prompts)
    return out


def turn(points):
    """How far a face turns from the camera, from YuNet's five points: the nose's offset from the middle of
    the eyes over the distance between the eyes, once the tilt of the eyes is taken out. 0 faces the camera."""
    right,left,nose=np.asarray(points,float).reshape(5,2)[:3]
    a=-np.arctan2(*(left-right)[::-1])
    rot=np.array([[np.cos(a),-np.sin(a)],[np.sin(a),np.cos(a)]])
    right,left,nose=rot@right,rot@left,rot@nose
    return float((nose[0]-(left[0]+right[0])/2)/max(left[0]-right[0],1e-6))


class Judge:
    def __init__(self,folder,recognition=True):
        paths=models(folder)
        with ZipFile(paths["aesthetic"]) as archive:
            self.weights,self.bias=[np.frombuffer(archive.read("archive/data/"+i),dtype="<f4") for i in ("0","1")]
        text=session(str(paths["text"]))
        ids=tokens(paths["lex"],[v[0] for v in TOPICS.values()])
        self.keys=list(TOPICS)
        self.prompts=unit(text.run(None,{"input_ids":ids})[0])
        self.kinds=unit(text.run(None,{"input_ids":tokens(paths["lex"],[p for v in KINDS.values() for p in v])})[0])
        self.net=session(str(paths["image"]))
        self.det=cv2.FaceDetectorYN.create(str(paths["yunet"]),"",(640,640),.83,.3)
        self.rec=self.feel=None
        if recognition:
            self.rec=cv2.FaceRecognizerSF.create(str(paths["sface"]),"")
            self.feel=cv2.dnn.readNet(str(paths["feelings"]))
        cv2.setNumThreads(1)

    def __call__(self,path,image=True):
        """The topics, the aesthetic score, the share of each kind and the faces of a still, each face with its
        seven expressions and its turn, and the features of every face by its index, with whether the face is
        large and clear enough to be compared across the trip. Without image, the faces and their features alone.
        A judge made without recognition gives the faces alone, with neither their expressions nor their features."""
        with Image.open(path) as im:
            im.draft("RGB",(625,625))
            im=im.convert("RGB")
            sample=ImageOps.fit(im,(224,224),Image.Resampling.BICUBIC) if image else None
            im.thumbnail((864,864))
            frame=cv2.cvtColor(np.asarray(im),cv2.COLOR_RGB2BGR)
        found={}
        if image:
            data=np.asarray(sample,np.float32)/255
            data=((data-[.48145466,.4578275,.40821073])/[.26862954,.26130258,.27577711]).astype(np.float32)
            vec=unit(self.net.run(None,{"pixel_values":data.transpose(2,0,1)[None]})[0][0])
            scores=self.prompts@vec
            found["topics"]={self.keys[k]:round(float(scores[k]),4) for k in np.argsort(-scores)[:5]}
            found["aesthetic"]=round(float(vec@self.weights+self.bias[0]),3)
            found["kinds"]=shares(self.kinds@vec)
        h,w=frame.shape[:2]
        self.det.setInputSize((w,h))
        boxes=self.det.detect(frame)[1]
        face_boxes,looks,features=[],[],[]
        for box in [] if boxes is None else boxes:
            x,y,a,b=box[:4]
            if min(a,b)<23 or a*b/(w*h)<.001:
                continue
            rect=np.clip([x/w,y/h,(x+a)/w,(y+b)/h],0,1)
            face_boxes.append([round(float(x),5) for x in rect])
            if self.rec is None:
                continue
            aligned=self.rec.alignCrop(frame,box)
            if image:
                rgb=cv2.cvtColor(aligned,cv2.COLOR_BGR2RGB).astype(np.float32)/255
                self.feel.setInput(cv2.dnn.blobFromImage((rgb-.5)/.5))
                logits=self.feel.forward("label")[0].astype(np.float64)
                p=np.exp(logits-logits.max())
                looks.append(dict(feelings=[round(float(v),4) for v in p/p.sum()],turn=round(turn(box[4:14]),3)))
            features.append((len(face_boxes)-1,unit(self.rec.feature(aligned)[0].copy()),bool(min(a,b)>=36 and box[-1]>.88)))
        found["faces"]=face_boxes
        if image and self.rec is not None:
            found["looks"]=looks
        return found,features


def recurring(rows,results,features,apart=3600):
    # A face comes back when three photographs taken more than an hour away show it: the travellers
    # do across a trip, a stranger photographed at one spot does not. A photograph without a time
    # counts as away. Keep only per-photo face indices. Face descriptors never enter the project or the book.
    from .curate import elapsed
    if not features:
        return
    by_number={r["number"]:r for r in rows}
    vectors=np.stack([v for _,_,v in features])
    sims=vectors@vectors.T
    for i,(k,j,_) in enumerate(features):
        gaps=[elapsed(by_number[k],by_number[n]) for n in {features[t][0] for t in np.flatnonzero(sims[i]>=STRICT)}-{k}]
        if sum(g is None or g>apart for g in gaps)>=3:
            results[k].setdefault("recurring",[]).append(j)


def overlap(a,b):
    """The area two boxes share over the area of their union."""
    w=max(0.,min(a[2],b[2])-max(a[0],b[0]))
    h=max(0.,min(a[3],b[3])-max(a[1],b[1]))
    union=(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-w*h
    return w*h/union if union>0 else 0.


def faces_marked(story):
    """The marks of the story file on faces, by photograph number, each [member or null, box], checked
    against the members the story lists."""
    found=story.get("faces") or {}
    for n,given in found.items():
        for mark in given:
            if not (isinstance(mark,list) and len(mark)==2 and isinstance(mark[1],list) and len(mark[1])==4):
                raise ValueError(f"A mark on a face of photograph {n} is not [member, box]: {mark}")
            if mark[0] is not None and mark[0] not in (story.get("members") or {}):
                raise ValueError(f"Photograph {n} marks a face for {mark[0]}, who is not among the members of the story file")
    return found


def placed(marks,faces):
    """The marks of the story file on the faces they name, by photograph number and face index, and the
    marks that name no face found there. faces holds the boxes of each photograph by its number. A mark
    names the face whose box it overlaps most, when the overlap is over half their union, the rule by which
    PASCAL VOC takes a detection for its object."""
    on,off={},[]
    for n,given in marks.items():
        boxes=faces.get(int(n)) or []
        for member,box in given:
            j=max(range(len(boxes)),key=lambda i:overlap(box,boxes[i]),default=None)
            if j is None or overlap(box,boxes[j])<=.5:
                off.append([int(n),member,box])
            else:
                on[(int(n),j)]=member
    return on,off


def travellers(results,features,marks):
    """Which member of the trip each face is. A face a person marked is the member they named, or nobody of
    the trip. Any other face is the member whose mean marked face it is most like, strictly from STRICT and
    loosely from LOOSE. Each photograph keeps [face index, member, how, likeness] for the faces taken for a
    member or marked, never a vector."""
    marked,_=placed(marks,{k:v["faces"] for k,v in results.items()})
    vectors={(k,j):v for k,j,v,_ in features}
    refs={}
    for at,member in marked.items():
        if member is not None and at in vectors:
            refs.setdefault(member,[]).append(vectors[at])
    names=sorted(refs)
    means=np.stack([unit(np.mean(refs[m],0)) for m in names]) if names else None
    for (k,j),v in sorted(vectors.items()):
        if (k,j) in marked:
            entry=[j,marked[(k,j)],"marked",None]
        elif means is None:
            continue
        else:
            s=means@v
            i=int(s.argmax())
            if s[i]<LOOSE:
                continue
            entry=[j,names[i],"strict" if s[i]>=STRICT else "loose",round(float(s[i]),3)]
        results[k].setdefault("members",[]).append(entry)


def tally(photos,story):
    """How the faces of a build were taken for members of the trip, and the marks that found no face."""
    hows=Counter(m[2] for p in photos for m in p.get("members",[]))
    _,off=placed(story.get("faces") or {},{p["number"]:p.get("faces") for p in photos})
    return dict(marked=hows["marked"],strict=hows["strict"],loose=hows["loose"],unplaced=len(off)),off


def inspect(rows,folder,model_dir,cache=None,store=None,marks=None,recognition=True):
    """Topics, kinds, an aesthetic score and faces with their expressions for each photograph with a still,
    the faces that come back across the trip, and with the marks of the story file on faces, which member
    of the trip each face is. A store keeps what each still gave by the bytes of the still, with the indices
    of the faces that were described but never their features, and the result for the whole trip with its
    marks. A still kept there is looked at again only for the features of its faces, when the faces of the
    trip are compared. Without recognition the faces are found and nothing else is read of them: no
    expression, no feature, no face that comes back and no member. The store and the cache keep the results
    with recognition apart from those without, so that neither is ever taken for the other."""
    marks=marks or {}
    fingerprint=hashlib.sha256(json.dumps([[(r.get("sha256"),r.get("rotation",{}).get("ccw"),r.get("time"),r.get("clock"))
                                            for r in rows],marks,recognition],sort_keys=True).encode()).hexdigest()
    key=hashlib.sha256(Path(__file__).read_bytes()+fingerprint.encode()).hexdigest()
    if cache and cache.is_file():
        saved=json.loads(cache.read_text())
        if saved["key"]==key:
            for r in rows:
                r.pop("recurring",None)
                r.pop("members",None)
                r.update(saved["results"].get(str(r["number"]),{}))
            return
    from . import curate
    shelf=store and store.shelf("insights",[__file__,vision.__file__],("onnxruntime","cv2"),recognition=recognition)
    stills={r["number"]:digest(folder/r["file"]) for r in rows if r.get("file")} if shelf else {}
    trip=shelf and shelf.key(hashlib.sha256(Path(curate.__file__).read_bytes()).hexdigest(),
                             [(stills.get(r["number"]),r.get("time"),r.get("clock"),r.get("roll"),r.get("local_time")) for r in rows],
                             marks)
    saved=shelf and shelf.get(trip)
    if saved:
        results=saved["results"]
    else:
        judge=None
        features=[]
        results={}
        for count,r in enumerate(rows,1):
            if not r.get("file"):
                continue
            k=r["number"]
            known=shelf and shelf.get(shelf.key(stills[k]))
            faces=[]
            if known:
                item={n:known[n] for n in ("topics","aesthetic","kinds","faces","looks") if n in known}
            if not known or known["described"]:
                judge=judge or Judge(model_dir,recognition)
                found,faces=judge(folder/r["file"],image=not known)
                if not known:
                    item=found
                    if shelf:
                        shelf.keep(shelf.key(stills[k]),dict(found,described=[j for j,_,_ in faces]))
            results[k]=item
            features.extend((k,j,v,big) for j,v,big in faces)
            if count%100==0:
                print("Local photo review",count,flush=True)
        recurring(rows,results,[(k,j,v) for k,j,v,big in features if big])
        if marks:
            travellers(results,features,marks)
        results={str(k):v for k,v in results.items()}
        if shelf:
            shelf.keep(trip,dict(results=results))
    for r in rows:
        r.pop("recurring",None)
        r.pop("members",None)
        r.update(results.get(str(r["number"]),{}))
    if cache:
        cache.write_text(json.dumps(dict(key=key,results=results)))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("models",type=Path)
    p.add_argument("--download",action="store_true")
    p.add_argument("--stills",type=Path)
    p.add_argument("--ids",type=int,nargs="+")
    args=p.parse_args(argv)
    if args.download:
        models(args.models,True)
    if args.stills:
        rows=json.loads((args.stills/"photos.private.json").read_text())
        if args.ids:
            rows=[r for r in rows if r["number"] in args.ids]
        inspect(rows,args.stills,args.models,None if args.ids else args.stills/"insights.private.json")
        for r in rows:
            if r.get("topics") and (args.ids or r.get("recurring")):
                print(r["number"],r["aesthetic"],list(r["topics"])[:3],len(r.get("recurring",[])))


if __name__ == "__main__":
    main()
