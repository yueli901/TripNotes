"""An exhibition catalogue. Preserve each developed frame edge to edge."""
from datetime import date
from io import BytesIO

from fontTools.ttLib import TTFont as Font
from fontTools.varLib.instancer import instantiateVariableFont
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from .layout import aligned,cuts
from .themes import PRESETS
from .press import Press,W,H,FONTS,lines,length

def display_fonts():
    # Bodoni's display cut loses its hairlines below about 24 pt, so small type gets the text cut ("Bs", "Js").
    for name,postfix in [("B",""),("J","-Italic")]:
        for suffix,opsz in (("",64),("s",11)):
            font=Font(FONTS/("BodoniModa"+postfix+".ttf"),recalcTimestamp=False)
            instantiateVariableFont(font,{"opsz":opsz,"wght":460},inplace=True)
            if suffix:
                # ReportLab maps a second font with an already registered PostScript name onto the first.
                for record in font["name"].names:
                    if record.nameID==6:
                        record.string="BodoniModaText"+postfix
            buf=BytesIO()
            font.save(buf)
            buf.seek(0)
            pdfmetrics.registerFont(TTFont(name+suffix,buf))


def fit(ratio,rect,xa=.5,ya=.5):
    x,y,w,h=rect
    ww,hh=min(w,h*ratio),min(w/ratio,h)
    return x+xa*(w-ww),y+ya*(h-hh),ww,hh


def arrangement(rows,area,gap,variant):
    best=None
    aw,ah=area[2:]
    for tree in cuts(tuple(r["ratio"] for r in rows)):
        rects=aligned(tree,area,gap)
        if any(min(w,h)<36 for x,y,w,h in rects):
            continue
        weights=[w*h/(aw*ah) for x,y,w,h in rects]
        score=3.4*sum(weights)+.24*max(weights)
        score-=sum(max(0,.115-v)*3 for v in weights)
        for j,(w,r) in enumerate(zip(weights,rows)):
            score+=w*(.19 if j==variant%len(rows) else 0)
            score+=w*(.95 if r.get("feature") else .0)
            score+=w*(.72 if r.get("faces") else .0)
            score-=w*min(1.8,5*r.get("highlights",0))
            score+=w*min(.25,r.get("quality",1)/12)
        if best is None or score>best[0]:
            best=score,rects
    return best


def panorama(rows):
    best=None
    for tree in cuts(tuple(r["ratio"] for r in rows)):
        slots=aligned(tree,(0,0,2*W,H-46),10)
        x,y,w,h=slots[0]
        if not x+40<W<x+w-40 or min(w,h)<340:
            continue
        fold=(W-x)/w
        if any(a-.025<fold<b+.025 for a,_,b,_,_ in rows[0].get("people",[])):
            continue
        if any(a<W<a+c or min(c,d)<123 for a,b,c,d in slots[1:]):
            continue
        areas=[c*d for a,b,c,d in slots]
        score=sum(areas)+.35*areas[0]+min(areas)
        if best is None or score>best[0]:
            best=score,slots
    return best and best[1]


def dateline(day):
    if day=="undated":
        return ""
    d=date.fromisoformat(day)
    return d.strftime("%d   %m   %Y")


def roman(num):
    return "".join(["M"*(num//1000),("","C","CC","CCC","CD","D","DC","DCC","DCCC","CM")[num//100%10],
                    ("","X","XX","XXX","XL","L","LX","LXX","LXXX","XC")[num//10%10],
                    ("","I","II","III","IV","V","VI","VII","VIII","IX")[num%10]])


def focal(rows):
    if any(r.get("recurring") or r.get("feature") or r.get("human_share",0)>.032 for r in rows):
        return
    candidates=[]
    for r in rows:
        if r.get("faces") or r.get("highlights",0)>.16:
            continue
        kind=next(iter(r.get("topics",{})),None)
        if kind in {"road","flight","plants","screen","paper","package","food","dining","hotel","camera","portrait"}:
            continue
        if r.get("aesthetic",6)<5.55:
            continue
        score=r.get("aesthetic",0)+.15*r.get("quality",0)-.06*len(r.get("people",[]))
        candidates.append((score,r))
    if candidates:
        return max(candidates,key=lambda pair:pair[0])[1]


class Catalogue(Press):
    @property
    def palette(self):
        return getattr(self,"design",None) or PRESETS["catalogue"]

    def txt(self,x,y,text,font="S",size=12,*args,**kw):
        super().txt(x,y,text,font+"s" if font in ("B","J") and size<24 else font,size,*args,**kw)

    def cover(self,p):
        r=p["photos"][0]
        t=self.palette
        kind=t["cover"]
        self.box(0,0,W,H,t["paper"])
        if kind=="coast":
            self.box(0,0,W,217,t["dark"])
            self.txt(36,41,self.country.upper(),"B",13,t["foil"],width=180)
            self.txt(W-36,41,self.span,"B",12,t["foil"],"right",290)
            self.txt(29,162,self.city,"D",100,t["paper"],width=W-58)
            self.line(35,190,W-35,190,t["foil"],1.1)
            self.plate(r,fit(r["ratio"],(35,242,W-70,H-319)))
            self.txt(W/2,H-30,"    ".join(self.title),"S",16,t["accent"],"center",W-68)
        elif kind in ("arch","cellar"):
            self.box(0,0,W,H,t["dark"])
            self.txt(39,41,self.country.upper(),"B",13,t["foil"],width=182)
            self.txt(W-39,41,self.span,"B",12,t["foil"],"right",286)
            self.txt(W/2,171,self.city,"J" if kind=="arch" else "B",147,t["paper"],"center",W-76)
            self.plate(r,fit(r["ratio"],(45,212,W-90,H-305)))
            self.txt(W/2,H-44,"    ".join(self.title),"S",17,t["foil"],"center",W-78)
        else:
            self.txt(30,43,self.country.upper(),"B",13,t["ink"],width=195)
            self.txt(W-30,43,self.span,"B",12,t["ink"],"right",285)
            self.txt(W/2,189,self.city,"B",166,t["accent"],"center",W-42)
            self.plate(r,fit(r["ratio"],(46,217,W-92,H-292)))
            self.txt(W/2,H-31,"   ".join(self.title),"S",16,t["ink"],"center",W-76)

    def back(self,p):
        self.box(0,0,W,H,self.palette["dark"])
        x=W/2
        self.txt(x,H*.458,self.city,"J",64,self.palette["paper"],"center",W-118)
        self.txt(x,H*.52,"  ".join(self.title),"S",14,self.palette["paper"],"center",W-76)
        self.txt(x,H-55,self.span,"B",11,self.palette["paper"],"center",W-76)

    def folio(self,p,i,dark=False):
        from .itinerary import foot
        ink=self.palette["paper"] if dark else self.palette["ink"]
        self.txt(32 if i%2==0 else W-32,H-23,f"{i}","B",11,ink,"left" if i%2==0 else "right")
        foot(self,p,ink)

    def heading(self,p,ink,accent):
        chapter=roman(p["chapter"])
        label=p["title"] or self.title
        latin=p["latin"] or self.city
        self.txt(39,48,chapter,"B",15,accent)
        self.txt(90,47," ".join(label),"S",13,ink,width=W-266)
        self.txt(W-39,47,dateline(p["day"]),"B",11,ink,"right")
        style=self.palette["heading"]
        font={"italic":"J","roman":"D","smallcaps":"B"}[style]
        if style=="smallcaps":
            latin=latin.upper()
        if style!="italic":
            self.line(39,63,W-39,63,accent,1.1)
        fontsize=min(56 if style=="smallcaps" else 74,(W-80)/max(.1,length(latin,font,1)))
        self.txt(37,74+fontsize*.87,latin,font,fontsize,accent,width=W-76)
        return 94+fontsize

    def plate(self,r,slot):
        x,y,w,h=fit(r["ratio"],slot)
        self.c.drawImage(str(self.folder/r["file"]),x,H-y-h,w,h)
        r["placement"]=[round(v,3) for v in (x,y,w,h)]
        r["crop"]=0

    def body(self,p,width,size):
        blocks=[]
        top=0
        for q in p["quotes"]:
            text=lines(q["text"],width-1,size)
            blocks.append((text,top))
            top+=size*1.72*len(text)+size*.63
        return blocks,max(0,top-size*.63)

    def copy(self,x,y,blocks,size,ink):
        for rows,offset in blocks:
            for i,line in enumerate(rows):
                self.txt(x,y+offset+size*(1+i*1.72),line,"S",size,ink)

    def caption(self,slots,x,y,blocks,size,ink):
        left=min(rect[0] for rect in slots)
        right=max(r[0]+r[2] for r in slots)
        longest=max((length(line,"S",size) for rows,_ in blocks for line in rows),default=0)
        if longest<=right-left:
            x=left
        self.copy(x,y,blocks,size,ink)

    def shared(self,i):
        start=i-i%2
        left,right=self.pages[start-1:start+1]
        if (any(p["kind"]!="photos" or p.get("opener") or p.get("extension") for p in (left,right))
                or left["chapter"]!=right["chapter"]):
            return
        a,b=left["photos"],right["photos"]
        if len(a)<2 or [r["ratio"] for r in a]!=[r["ratio"] for r in b]:
            return
        caption=[]
        for p in (left,right):
            n=sum(len(q["text"]) for q in p["quotes"])
            size=17 if n<44 else 13
            blocks,height=self.body(p,W-80,size)
            caption.append((blocks,height,size))
        reserve=max(t[1] for t in caption)
        if reserve>155:
            return
        combined=[dict(r,feature=r.get("feature") or s.get("feature"),
                       faces=r.get("faces") or s.get("faces"),
                       highlights=max(r.get("highlights",0),s.get("highlights",0))) for r,s in zip(a,b)]
        margin=40 if reserve else 30
        box=(margin,42,W-2*margin,H-96-(reserve+25 if reserve else 0))
        layout=arrangement(combined,box,10,start)
        if not layout or sum(w*h for x,y,w,h in layout[1])<W*H*.38:
            return
        blocks,_,size=caption[i%2]
        return layout[1],blocks,size

    def photos(self,p,i):
        if "extension" in p:
            self.facing(p,i)
            return
        left=i%2==0
        opener=p["opener"]
        photos=p["photos"]
        n=len(photos)
        quoted=sum(len(q["text"]) for q in p["quotes"])
        dark=not opener and i%self.palette["interval"] in [4,5] and n>1 and quoted<65
        bg,ink,accent=(self.palette["dark"],self.palette["paper"],self.palette["foil"]) if dark else (self.palette["paper"],self.palette["ink"],self.palette["accent"])
        self.box(0,0,W,H,bg)
        self.folio(p,i,dark)
        top=self.heading(p,ink,accent) if opener else 42
        shared=self.shared(i)
        if shared:
            slots,blocks,size=shared
            p.update(composition="below" if quoted else "plate",gutter=10,shared_grid=True)
            for r,slot in zip(photos,slots):
                self.plate(r,slot)
            self.caption(slots,40,max(y+h for x,y,w,h in slots)+25,blocks,size,ink)
            return
        foot=H-54
        margin=40
        gap=10
        candidates=[]
        for mode in (["side","above","below"] if quoted else ["plate"]):
            side=mode=="side"
            if side and quoted<32:
                continue
            for width in ([171,216,249] if side else [W-2*margin,375]):
                if not quoted and width<450:
                    continue
                size=12.5 if side else (17 if quoted<44 else 13)
                blocks,th=self.body(p,width,size)
                if th>foot-top-(5 if side else 160):
                    continue
                tx=margin if left else W-margin-width
                if side:
                    rect=(margin+width+20 if left else margin,top,W-2*margin-width-20,foot-top)
                    ty=top+(foot-top-th)*(.13 if opener or i%3 else .75)
                else:
                    h=th+25 if th else 0
                    above=mode=="above"
                    ty=top if above else foot-th
                    rect=(margin,top+(h if above else 0),W-margin*2,foot-top-h)
                    if not quoted and (i%4==1 or i%4==2):
                        rect=(0,top if opener else 0,W,foot-(top if opener else 0)+10)
                layout=arrangement(photos,rect,gap,i)
                if not layout:
                    continue
                score,slots=layout
                coverage=sum(w*h for x,y,w,h in slots)/(W*H)
                score+=coverage*2
                if mode=="above" and opener:
                    score-=.42
                if mode==("above" if i%4==0 and not opener else "below"):
                    score+=.14
                if width==375 and quoted<=78:
                    score+=.11
                if side and n<=2:
                    score+=.14
                candidates.append((score,slots,tx,ty,blocks,size,mode,rect))
        if not candidates:
            raise ValueError(f"Shorten the passages on page {i}")
        score,slots,tx,ty,blocks,size,mode,rect=max(candidates,key=lambda r:r[0])
        p["composition"]=mode
        p["gutter"]=gap
        if mode in ("above","below"):
            if mode=="below":
                ty=min(ty,max(y+h for x,y,w,h in slots)+29)
            else:
                ty=max(top,min(y for x,y,w,h in slots)-(rect[1]-top))
        for r,s in zip(photos,slots):
            self.plate(r,s)
        if mode in ("above","below"):
            self.caption(slots,tx,ty,blocks,size,ink)
        else:
            self.copy(tx,ty,blocks,size,ink)

    def pair(self,i,left,right):
        if i>2 and self.pages[i-2].get("extension"):
            return
        if (left["kind"]!="photos" or right["kind"]!="photos" or left["chapter"]!=right["chapter"]
                or left["opener"] or left["quotes"] or right["quotes"]):
            return
        rows=left["photos"]+right["photos"]
        if len(rows) not in [5,6,7] or any(not 1.23<r["ratio"]<1.53 for r in rows):
            return
        hero=focal(rows)
        if hero is None:
            return
        others=[r for r in rows if r!=hero]
        slots=panorama([hero]+others)
        if not slots:
            return
        all_frames=list(zip([hero]+others,slots))
        for side,p in enumerate([left,right]):
            p["photos"]=[]
            p["extension"]=True
            p["frames"]=[]
            for r,(x,y,w,h) in all_frames:
                x-=side*W
                if x+w<=0 or x>=W:
                    continue
                clip=[max(0,x),y,min(W,x+w)-max(x,0),h]
                if side==0 or x>=0:
                    p["photos"].append(r)
                    r.update(placement=clip,crop=0)
                p["frames"].append(dict(number=r["number"],placement=clip,full=[x,y,w,h]))

    def facing(self,p,i):
        self.box(0,0,W,H,self.palette["paper"])
        self.folio(p,i)
        for frame in p["frames"]:
            r=self.images[frame["number"]]
            x,y,w,h=frame["full"]
            self.c.saveState()
            path=self.c.beginPath()
            path.rect(0,0,W,H)
            self.c.clipPath(path,stroke=0)
            self.c.drawImage(str(self.folder/r["file"]),x,H-y-h,w,h)
            self.c.restoreState()

    def voices(self,p,i):
        bg,ink,accent=(self.palette["dark"],self.palette["paper"],self.palette["foil"]) if i%2==0 else (self.palette["paper"],self.palette["ink"],self.palette["accent"])
        self.box(0,0,W,H,bg)
        self.folio(p,i,i%2==0)
        top=self.heading(p,ink,accent)
        width=W-123
        size=17.5
        blocks,height=self.body(p,width,size)
        while height>H-top-120 and size>10:
            size-=.5
            blocks,height=self.body(p,width,size)
        self.copy(61,top+(H-top-42-height)*.51,blocks,size,ink)

    def clippings(self,p,i):
        self.box(0,0,W,H,self.palette["paper"])
        self.folio(p,i)
        self.txt(38,78,"Recortes","J",52,self.palette["accent"])
        self.txt(W-38,73,"剪 贴","S",15,self.palette["ink"],"right")
        p["gutter"]=10
        layout=arrangement(p["photos"],(36,112,W-72,H-170),10,i)
        for r,slot in zip(p["photos"],layout[1]):
            self.plate(r,slot)

    def index(self,p,i):
        self.box(0,0,W,H,self.palette["paper"])
        self.folio(p,i)
        self.txt(38,78,"Índice","J",52,self.palette["accent"])
        self.txt(W-38,73,"目 录","S",15,self.palette["ink"],"right")
        chapters=[(j,r) for j,r in enumerate(self.pages,1) if r.get("opener")]
        for j,(num,r) in enumerate(chapters[:14]):
            y=143+j*36
            self.txt(42,y,r.get("title") or self.title,"S",12,self.palette["ink"],width=175)
            self.txt(224,y,r["latin"] or self.city,"J",18,self.palette["ink"],width=265)
            self.txt(W-42,y,str(num),"B",15,self.palette["ink"],"right")

    def run(self):
        display_fonts()
        super().run()
