"""Single-page and facing-page PDFs from the same ReportLab layouts."""
import io
from functools import lru_cache
from hashlib import sha256
from datetime import date
from pathlib import Path

import cv2
from fontTools import subset
from fontTools.ttLib import TTFont as Font
from fontTools.varLib.instancer import instantiateVariableFont
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab import rl_config

from .clock import ESTIMATED
from .layout import options
from .spacing import GAP, gaps, wrap

W,H = 210*mm, 285*mm
PAPER, CREAM, INK, BLUE = "#fffcf5","#f8efd9","#222627","#123f77"
NAVY, RUST, GOLD, LIGHT = "#0c304c","#b54121","#f5bb55","#d4e4e7"
rl_config.useA85 = False
FONTS = Path(__file__).parent/"fonts"
M = 36
SERIF="S"


def faces(rows, folder):
    haar = cv2.CascadeClassifier(cv2.data.haarcascades+"haarcascade_frontalface_default.xml")
    for row in rows:
        if "file" not in row or "faces" in row:
            continue
        raw = cv2.imread(str(folder / row["file"]),cv2.IMREAD_REDUCED_GRAYSCALE_4)
        h,w = raw.shape
        found = haar.detectMultiScale(raw,1.12,5,minSize=(26,26))
        row["faces"] = [[float(x/w),float(y/h),float((x+a)/w),float((y+b)/h)] for x,y,a,b in found]


def fonts(content):
    global SERIF
    for name,f in (("D","DMSerifDisplay-Regular.ttf"),("I","DMSerifDisplay-Italic.ttf"),("A","Allura-Regular.ttf")):
        pdfmetrics.registerFont(TTFont(name,str(FONTS/f)))
    # A font saved with the time of the build would make two builds of one book differ.
    f = Font(FONTS/"NotoSerifSC.ttf",recalcTimestamp=False)
    sub = subset.Subsetter()
    sub.populate(text=content+Path(__file__).read_text(encoding="utf8")+Path(__file__).with_name("museum.py").read_text(encoding="utf8")+"".join(chr(i) for i in range(32,127)))
    sub.subset(f)
    instantiateVariableFont(f,{"wght":430},inplace=True)
    buf = io.BytesIO()
    f.save(buf)
    buf.seek(0)
    # ReportLab caches by both alias and internal face. Each book has different Chinese glyphs.
    SERIF="S"+sha256(buf.getvalue()).hexdigest()[:14]
    body=TTFont(SERIF,buf)
    body.face.name+=b"-"+SERIF.encode()
    pdfmetrics.registerFont(body)


@lru_cache(maxsize=1)
def drawn():
    """The characters the body type has a letter for."""
    return frozenset(Font(FONTS/"NotoSerifSC.ttf",lazy=True).getBestCmap())


def printable(text):
    """The text without the characters the body type cannot set, such as emoji."""
    return "".join(c for c in text if c.isspace() or ord(c) in drawn())


def length(s,font,size):
    return pdfmetrics.stringWidth(s,SERIF if font=="S" else font,size)+GAP*size*len(gaps(s))


def lines(s,w,size):
    """Lines of an excerpt. A last line of three letters or fewer is avoided by setting the whole
    excerpt a little narrower, which keeps the right edge even."""
    rows=wrap(s.strip(),0,w,size,length)
    if len(rows)>1 and len(rows[-1])<=3 and len(rows[-2])>=9:
        for cut in range(1,5):
            narrow=wrap(s.strip(),0,w-cut*size,size,length)
            if len(narrow[-1])>3:
                return narrow
    return rows


def period(days):
    if not days:
        return ""
    a,b = [date.fromisoformat(d) for d in (days[0], days[-1])]
    if a==b:
        return a.strftime("%d %b %Y").upper()
    if (a.year,a.month)==(b.year,b.month):
        return f"{a.day:02d} – "+b.strftime("%d %B %Y").upper()
    return (a.strftime("%d %b %Y")+" – "+b.strftime("%d %b %Y")).upper()


def cdays(p):
    return date.fromisoformat(p["day"]).strftime("%d  %b").upper() if p["day"]!="undated" else ""


def hours(p):
    """The first and the last time of a page's photographs, of those that stand at their own place. A
    photograph set beside another keeps its own time, which may fall on another day than the page's."""
    own=[r for r in p["photos"] if not r.get("beside")] or p["photos"]
    times=[r["time"][11:16] for r in own if r["time"] and r.get("clock") not in ESTIMATED]
    return "   –   ".join(dict.fromkeys(times[::max(1,len(times)-1)]))


def crop(r,slot):
    """Where the photograph goes so that it fills the slot, or shows whole in it: whole when it shows people,
    when filling would cut too much, and when a person cropped it already."""
    x,y,w,h=slot
    ratio=r["ratio"]
    iw,ih=max(w,h*ratio),max(h,w/ratio)
    u,v=(iw-w)/2,(ih-h)/2
    for a,b,c,d in r.get("faces",[]):
        u = min(max(u,(c+.05)*iw-w),(a-.05)*iw) if a>.05 else 0
        v = min(max(v,(d+.06)*ih-h),(b-.06)*ih) if b>.06 else 0
        u,v=max(0,min(u,iw-w)),max(0,min(v,ih-h))
    if (r.get("people") or r.get("faces") or r.get("development",{}).get("crop") or min(w/iw,h/ih)<.825 or any(a*iw<u or b*ih<v or c*iw>u+w or d*ih>v+h
                                  for a,b,c,d in r.get("faces",[]))):
        iw,ih=min(w,h*ratio),min(h,w/ratio)
        u,v=(iw-w)/2,(ih-h)/2
    return x-u,y-v,iw,ih


class Press:
    def __init__(self,path,pages,folder,city,title,country):
        fonts(title+city+country+"".join(p.get("title","")+p.get("glyphs","")+"".join(q["text"] for q in p["quotes"]) for p in pages))
        self.pages,self.folder,self.city,self.title,self.country = pages,folder,city,title,country
        self.c = canvas.Canvas(str(path), pagesize=(W,H),pageCompression=1,invariant=1)
        self.c.setTitle(f"{city}  /  {title}")
        self.c.setAuthor("Tripnotes")
        self.c.setCreator("Tripnotes")
        self.span=period(pages[0]["dates"])

    def box(self,x,y,w,h,color):
        self.c.setFillColor(HexColor(color))
        self.c.rect(x,H-y-h,w,h,stroke=0,fill=1)

    def line(self,x,y,xx,yy,color,width=.65):
        self.c.setLineWidth(width)
        self.c.setStrokeColor(HexColor(color))
        self.c.line(x,H-y,xx,H-yy)

    def txt(self,x,y,text,font="S",size=12,color=INK,align="left",width=None):
        text=str(text)
        if width and text:
            size=min(size,width*size/length(text,font,size))
        name=SERIF if font=="S" else font
        self.c.setFont(name,size)
        self.c.setFillColor(HexColor(color))
        x-={"left":0,"right":1,"center":.5}[align]*length(text,font,size)
        cuts=gaps(text)
        for a,b in zip([0]+cuts,cuts+[len(text)]):
            self.c.drawString(x,H-y,text[a:b])
            x+=pdfmetrics.stringWidth(text[a:b],name,size)+GAP*size

    def star(self,x,y,r,color,bg,angle=0):
        c=self.c
        c.saveState()
        c.translate(x,H-y)
        c.rotate(angle)
        for radius,ink in [(r,color),(.74*r,bg),(.55*r,color)]:
            c.setFillColor(HexColor(ink))
            a=radius*.707
            c.rect(-a,-a,2*a,2*a,stroke=0,fill=1)
            c.rotate(45)
            c.rect(-a,-a,2*a,2*a,stroke=0,fill=1)
        c.setFillColor(HexColor(bg))
        c.circle(0,0,r*.205,stroke=0,fill=1)
        c.restoreState()

    def plate(self,r,slot):
        x,y,w,h=slot
        ix,iy,iw,ih=crop(r,slot)
        r["placement"]=[round(v,3) for v in slot]
        r["crop"]=round(1-min(1,w/iw)*min(1,h/ih),4)
        c=self.c
        c.saveState()
        path=c.beginPath()
        path.rect(x,H-y-h,w,h)
        c.clipPath(path,stroke=0)
        c.drawImage(str(self.folder/r["file"]),ix,H-iy-ih,iw,ih)
        c.restoreState()

    def cover(self,p):
        self.box(0,0,W,H,CREAM)
        self.txt(M,37,self.country.upper(),"Helvetica-Bold",10,BLUE,width=180)
        self.txt(W-M,37,self.span,"Helvetica-Bold",10,BLUE,"right",260)
        self.star(W/2,33,11,RUST,CREAM)
        self.line(M,54,W-M,54,BLUE,1)
        self.txt(W/2,181,self.city,"D",166,BLUE,"center",W-2*M)
        self.plate(p["photos"][0],(M,207,W-2*M,H-263))
        self.txt(W/2,H-21,"  ".join(self.title),"S",16,BLUE,"center",W-140)
        self.line(M,H-27,126,H-27,BLUE)
        self.line(W-126,H-27,W-M,H-27,BLUE)

    def back(self,p):
        self.box(0,0,W,H,NAVY)
        for row in range(15):
            for col in range(11):
                x,y=W/2+(col-5)*55,H/2+(row-7)*55
                self.star(x,y,26,"#245278",NAVY,22.5)
                self.star(x,y,9,GOLD if (col+row)%2==1 else LIGHT,NAVY)
        x,y=102,H/2-140
        self.box(x-6,y-6,W-2*x+12,292,NAVY)
        self.box(x,y,W-2*x,280,CREAM)
        self.box(x+5,y+5,W-2*x-10,270,NAVY)
        self.box(x+6,y+6,W-2*x-12,268,CREAM)
        self.star(W/2,y+48,21,RUST,CREAM)
        self.txt(W/2,y+140,self.city,"A",78,BLUE,"center",320)
        self.txt(W/2,y+178,"  ".join(self.title),"S",15,BLUE,"center",320)
        self.line(W/2-20,y+203,W/2+20,y+203,RUST)
        self.txt(W/2,y+235,self.span,"Helvetica-Bold",10,RUST,"center",320)

    def folio(self,p,i,dark=False):
        color=CREAM if dark else BLUE
        left=i%2==0
        self.line(M,H-39,W-M,H-39,color,.45)
        self.txt(M if left else W-M,H-16,f"{i:02d}","D",13,color,"left" if left else "right")
        self.txt(W/2,H-17,p.get("place") or self.city,"I",13,color,"center",180)
        self.txt(W-M if left else M,H-17,p.get("title") or self.title,"S",9.4,color,"right" if left else "left",178)

    def chapter(self,p,dark,accent):
        tone=PAPER if dark else BLUE
        self.txt(M,99,f'{p["chapter"]:02}',"D",90,accent,width=116)
        self.line(169,34,145,103,accent,1.1)
        self.txt(186,57,p["title"] or self.title,"S",25,tone,width=W-230)
        self.txt(185,99,p["latin"] or self.city,"I",33,tone,width=W-225)
        self.txt(W-M,29,cdays(p),"Helvetica-Bold",10,accent,"right")
        self.line(M,122,W-M,122,tone,.6)

    def blocks(self,p,width,size):
        total=0
        blocks=[]
        for q in p["quotes"]:
            rows=lines(q["text"],width-71,size)
            height=max(24,len(rows)*size*1.61)
            blocks.append((q,rows,total))
            total+=height+10
        return blocks,max(0,total-10)

    def quotes(self,p,blocks,x,y,size,accent,ink):
        for q,rows,off in blocks:
            t=q["time"]
            y0=y+off
            label=t.strftime("%H:%M")
            self.txt(x,y0+11,label,"D",13,accent)
            self.txt(x,y0+23,t.strftime("%d %b").upper(),"Helvetica",7.4,accent)
            self.line(x+56,y0+1,x+56,y0+max(23,len(rows)*size*1.61-4),accent)
            for j,row in enumerate(rows):
                self.txt(x+71,y0+size+j*size*1.61,row,"S",size,ink)

    def photos(self,p,i):
        if "panorama" in p:
            self.panorama(p,i)
            return
        opener = p["opener"]
        dark = (opener and p["chapter"]%3!=0) or (not p["quotes"] and not opener and i%7 in [0,1])
        bg = (NAVY if p["chapter"]%2 else BLUE) if dark else (CREAM if opener or i%6==0 else PAPER)
        accent=GOLD if dark else RUST
        ink=PAPER if dark else INK
        self.box(0,0,W,H,bg)
        self.folio(p,i,dark)
        if not opener and not p["quotes"] and i%4 in [0,1]:
            _,slots=options(p["photos"],(0,0,W,H-42),4,i)
            if min(r[1] for r in slots)<12:
                for r,slot in zip(p["photos"],slots):
                    self.plate(r,slot)
                return
        if opener:
            self.chapter(p,dark,accent)
        else:
            self.txt(M,31,cdays(p),"Helvetica-Bold",9.3,accent)
            self.txt(W-M,31,hours(p),"Helvetica-Bold",9.3,accent,"right")
            self.star(W/2,27,8,accent,bg)
        top=140 if opener else 49
        bottom=H-58
        gap=7 if p["quotes"] else 5
        designs=[]
        for side in ([False, True] if p["quotes"] else [False]):
            width=222 if side else W-M*2
            size=12.6 if side else 13.3
            if len(p["quotes"])==1 and len(p["quotes"][0]["text"])<=40 and not side:
                size=18.8
            blocks,height=self.blocks(p,width,size)
            if not side and height>335:
                size=11.3
                blocks,height=self.blocks(p,width,size)
            if height>bottom-top-(0 if side else 155):
                continue
            if side:
                if height<140:
                    continue
                qx=M if i%2==0 else W-M-width
                qy=top+(bottom-top-height)/2
                rect=(M if i%2 else M+width+17,top,W-2*M-width-17,bottom-top)
            else:
                above=not opener and i%5 in [0,3]
                band=height+21 if blocks else 0
                rect=(M,top+(band if above else 0),W-2*M,bottom-top-band)
                qx,qy=M,(top if above else bottom-height)
            penalty,slots=options(p["photos"],rect,gap,i)
            designs.append((penalty+(.15 if side else 0),slots,blocks,qx,qy,size,rect))
        if not designs:
            raise ValueError(f"Too much copy on page {i}")
        _,slots,blocks,x,y,size,rect=min(designs,key=lambda opt:opt[0])
        bounds=[min(s[0] for s in slots),min(s[1] for s in slots),
                max(s[0]+s[2] for s in slots),max(s[1]+s[3] for s in slots)]
        if not opener and not dark and blocks and i%3==1:
            self.box(0 if bounds[0]<60 else W-135,bounds[1]-11,135,bounds[3]-bounds[1]+22,"#f5dfc6")
        for r,slot in zip(p["photos"],slots):
            self.plate(r,slot)
        self.quotes(p,blocks,x,y,size,accent,ink)
        if rect[3]-(bounds[3]-bounds[1])>149 and not opener:
            self.txt(W/2,bounds[1]-24,p["latin"] or self.city,"A",37,accent,"center",W-90)
            self.star(W/2,bounds[3]+36,11,accent,bg)

    def voices(self,p,i):
        dark=i%2==0
        bg,accent,ink=(NAVY,GOLD,CREAM) if dark else (CREAM,RUST,INK)
        self.box(0,0,W,H,bg)
        self.folio(p,i,dark)
        self.chapter(p,dark,accent)
        size=17
        blocks,height=self.blocks(p,W-M*2,size)
        while height>430 and size>10:
            size-=.5
            blocks,height=self.blocks(p,W-M*2,size)
        if height>430:
            raise ValueError("Split long quotation chapter")
        self.txt(M,255,"“","D",150,accent)
        self.txt(W-M,226,self.city,"A",71,accent,"right",342)
        if height<350 and len(blocks)>1:
            for j,(q,rows,offset) in enumerate(blocks):
                blocks[j]=(q,rows,offset+(350-height)*j/(len(blocks)-1))
            height=350
        self.quotes(p,blocks,M,267+(435-height)/2,size,accent,ink)
        self.star(W/2,726,12,accent,bg)

    def clippings(self,p,i):
        self.box(0,0,W,H,CREAM)
        self.folio(p,i)
        self.txt(M,67,"Recortes","I",43,BLUE)
        self.txt(W-M,65,"旅 途 剪 贴","S",18,RUST,"right")
        for j,r in enumerate(p["photos"]):
            x=M+j%3*177
            y=101+j//3*330
            width=min(164,286*r["ratio"])
            height=width/r["ratio"]
            self.plate(r,(x+82-width/2,y+143-height/2,width,height))
            self.txt(x+82,y+307,(r["time"] or "")[5:10 if r.get("clock") in ESTIMATED else 16].replace("T","   /   "),"D",10,BLUE,"center")

    def index(self,p,i):
        self.box(0,0,W,H,CREAM)
        self.folio(p,i)
        self.txt(M,67,"Índice","I",43,BLUE)
        self.txt(W-M,65,"目 录","S",18,RUST,"right")
        chapters=[(j,r) for j,r in enumerate(self.pages,1) if r.get("opener")]
        for j,(num,r) in enumerate(chapters[:13]):
            y=129+j*40
            self.line(M,y-24,W-M,y-24,BLUE,.45)
            self.txt(M,y,cdays(r),"Helvetica-Bold",9.4,RUST)
            self.txt(115,y,r.get("title") or self.title,"S",13,BLUE,width=180)
            self.txt(302,y,r.get("latin") or self.city,"I",17,BLUE,width=208)
            self.txt(W-M,y,f"{num:02}","D",15,BLUE,"right")

    def diary(self,p,i):
        from .diary import draw
        draw(self,p,i)

    def day(self,p,i):
        from .itinerary import draw_day
        draw_day(self,p,i)

    def route(self,p,i):
        from .itinerary import draw_route
        draw_route(self,p,i)

    def itinerary(self,p,i):
        from .itinerary import draw_trip
        draw_trip(self,p,i)

    def overview(self,p,i):
        from .itinerary import draw_overview
        draw_overview(self,p,i)

    def pair(self,i,left,right):
        if (left["kind"]!="photos" or right["kind"]!="photos" or left["chapter"]!=right["chapter"]
                or left["opener"] or left["quotes"] or right["quotes"]):
            return
        rows=left["photos"]+right["photos"]
        n=len(rows)
        if n not in [4,7] or any(not 1.24<r["ratio"]<1.49 for r in rows):
            return
        candidates=[r for r in rows if not r["faces"]]
        if not candidates:
            return
        def highlight(r):
            raw=cv2.imread(str(self.folder/r["file"]),cv2.IMREAD_REDUCED_COLOR_8)
            hsv=cv2.cvtColor(raw,cv2.COLOR_BGR2HSV)
            return hsv[:,:,1].mean()+hsv[:,:,2].std()
        hero=max(candidates,key=highlight)
        others=[r for r in rows if r!=hero]
        flip=bool(i//2%2)
        hero_width = {4:847,7:808}[n]
        hero_height = {4:674,7:553}[n]
        gutter=5
        top=0
        split=(2*W-hero_width-gutter)
        stripe=3 if n==4 else 2
        second=(hero_height-(stripe-1)*gutter)/stripe
        hero_box=(0,top,hero_width,hero_height)
        slots=[(hero_width+gutter,top+j*(second+gutter),split,second) for j in range(stripe)]
        remainder=n-stripe-1
        if remainder:
            band=(2*W-gutter*(remainder-1))/remainder
            for j in range(remainder):
                slots.append((j*(band+gutter),hero_height+gutter,band,H-48-hero_height-gutter))
        items=[(hero,hero_box)]+list(zip(others,slots))
        if any(min(w/h/r["ratio"],r["ratio"]*h/w)<.825 for r,(x,y,w,h) in items):
            return
        for side,p in enumerate((left,right)):
            p["panorama"]=n
            p["photos"]=[]
            p["frames"]=[]
            for r,(x,y,w,h) in items:
                x=(2*W-x-w if flip else x)-side*W
                if x+w<=.01 or x>=W-.01:
                    continue
                if x>=-.01 or side==0:
                    p["photos"].append(r)
                p["frames"].append(dict(number=r["number"],full=[x,y,w,h],
                    placement=[max(x,0),y,min(W,x+w)-max(x,0),h]))

    def panorama(self,p,i):
        bg= NAVY if ((i//2)%2==0) else CREAM
        shade=GOLD if bg==NAVY else BLUE
        self.box(0,0,W,H,bg)
        for frame in p["frames"]:
            r=self.images[frame["number"]]
            self.plate(r,frame["full"])
            if r in p["photos"]:
                r["placement"]=frame["placement"]
            else:
                r["placement"]=next(f["placement"] for f in self.pages[i-2]["frames"] if f["number"]==r["number"])
        if p["panorama"]==4:
            if i%2==0:
                self.txt(M,H-50,p["latin"] or self.city,"A",68,shade,width=W-M*2)
            else:
                self.txt(W-M,H-65,p["title"] or self.title,"S",22,shade,"right")
        self.folio(p,i,bg==NAVY)

    def run(self):
        self.images={r["number"]:r for p in self.pages for r in p["photos"]}
        for i in range(1,len(self.pages)-1,2):
            self.pair(i+1,self.pages[i],self.pages[i+1])
        for i,p in enumerate(self.pages,1):
            self.design=p.get("design")
            self.c.bookmarkPage(f"p{i}")
            if p.get("opener"):
                self.c.addOutlineEntry(p.get("title") or p["day"],f"p{i}")
            if p["kind"] in ("cover","back"):
                getattr(self,p["kind"])(p)
            else:
                getattr(self,p["kind"])(p,i)
            self.c.showPage()
        self.c.save()


def spreads(src,dest,pages):
    from .pdfio import impose
    impose(src,dest,pages,W,H)
