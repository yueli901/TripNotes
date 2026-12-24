"""Local image-text evidence, aesthetic ranking and anonymous recurring faces."""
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
            raise FileNotFoundError(f"Missing {name} weights in {folder}. Run 'tripnotes models --insights'.")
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


class Judge:
    def __init__(self,folder):
        paths=models(folder)
        with ZipFile(paths["aesthetic"]) as archive:
            self.weights,self.bias=[np.frombuffer(archive.read("archive/data/"+i),dtype="<f4") for i in ("0","1")]
        text=session(str(paths["text"]))
        ids=tokens(paths["lex"],[v[0] for v in TOPICS.values()])
        self.keys=list(TOPICS)
        self.prompts=unit(text.run(None,{"input_ids":ids})[0])
        self.net=session(str(paths["image"]))
        self.det=cv2.FaceDetectorYN.create(str(paths["yunet"]),"",(640,640),.83,.3)
        self.rec=cv2.FaceRecognizerSF.create(str(paths["sface"]),"")
        cv2.setNumThreads(1)

    def __call__(self,path,image=True):
        """The topics, the aesthetic score and the faces of a still, with the features of the faces of some
        size by their index. Without image, the faces and their features alone."""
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
        h,w=frame.shape[:2]
        self.det.setInputSize((w,h))
        boxes=self.det.detect(frame)[1]
        face_boxes,features=[],[]
        for box in [] if boxes is None else boxes:
            x,y,a,b=box[:4]
            if min(a,b)<23 or a*b/(w*h)<.001:
                continue
            rect=np.clip([x/w,y/h,(x+a)/w,(y+b)/h],0,1)
            face_boxes.append([round(float(x),5) for x in rect])
            if min(a,b)>=36 and box[-1]>.88:
                aligned=self.rec.alignCrop(frame,box)
                features.append((len(face_boxes)-1,unit(self.rec.feature(aligned)[0].copy())))
        found["faces"]=face_boxes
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
        gaps=[elapsed(by_number[k],by_number[n]) for n in {features[t][0] for t in np.flatnonzero(sims[i]>=.48)}-{k}]
        if sum(g is None or g>apart for g in gaps)>=3:
            results[k].setdefault("recurring",[]).append(j)


def inspect(rows,folder,model_dir,cache=None,store=None):
    """Topics, an aesthetic score and faces for each photograph with a still, and the faces that come back
    across the trip. A store keeps what each still gave by the bytes of the still, with the indices of the
    faces that were described but never their features, and the result for the whole trip. A still kept
    there is looked at again only for the features of its faces, when the faces of the trip are compared."""
    fingerprint=hashlib.sha256(json.dumps([(r.get("sha256"),r.get("rotation",{}).get("ccw"),r.get("time"),r.get("clock"))
                                           for r in rows]).encode()).hexdigest()
    key=hashlib.sha256(Path(__file__).read_bytes()+fingerprint.encode()).hexdigest()
    if cache and cache.is_file():
        saved=json.loads(cache.read_text())
        if saved["key"]==key:
            for r in rows:
                r.pop("recurring",None)
                r.update(saved["results"].get(str(r["number"]),{}))
            return
    from . import curate
    shelf=store and store.shelf("insights",[__file__,vision.__file__],("onnxruntime","cv2"))
    stills={r["number"]:digest(folder/r["file"]) for r in rows if r.get("file")} if shelf else {}
    trip=shelf and shelf.key(hashlib.sha256(Path(curate.__file__).read_bytes()).hexdigest(),
                             [(stills.get(r["number"]),r.get("time"),r.get("clock"),r.get("roll"),r.get("local_time")) for r in rows])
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
                item={n:known[n] for n in ("topics","aesthetic","faces")}
            if not known or known["described"]:
                judge=judge or Judge(model_dir)
                found,faces=judge(folder/r["file"],image=not known)
                if not known:
                    item=found
                    if shelf:
                        shelf.keep(shelf.key(stills[k]),dict(found,described=[j for j,_ in faces]))
            results[k]=item
            features.extend((k,j,v) for j,v in faces)
            if count%100==0:
                print("Local photo review",count,flush=True)
        recurring(rows,results,features)
        results={str(k):v for k,v in results.items()}
        if shelf:
            shelf.keep(trip,dict(results=results))
    for r in rows:
        r.pop("recurring",None)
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
