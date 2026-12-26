"""Offline selection board. Edits are saved as a new private story, never applied to originals.

The board opens with the questions of each day. A person settles one, or skips it. Once the book is
composed, the trace of the build goes into the board, and each photograph shows what decided where it
stands and the keys of the story file that change each decision."""
import json
from html import escape
from base64 import b64encode
import io
from PIL import Image
from .clock import ESTIMATED


WHY=dict(night="这台相机没有时钟，夜里落在这两张之间是按画面猜的，两边至少有一张没对上别的设备的照片。"
               "点“看这一段”列出它从这天中午到第二天中午的照片，并停在夜前那张，给当晚最后一张和第二天最早一张各写一个时间。",
         unnamed="书里这一站只印了时间，没有名字，因为附近没有足够近的地名。",
         rival="印的是「{name}」，可另一处地标也在 150 米以内。",
         town="印的是周围城镇的名字「{name}」，150 米内没有地标。",
         proposed="印的是程序找到的「{name}」，还没有人确认。",
         choice="照片对得上的地方不止一处：{choices}。书里印的是{label}。",
         district="印的是这一带的名字「{name}」，照片里没认出具体的地方。",
         street="印的是照片所在的街道「{name}」，照片里没认出具体的地方。",
         shown="印的是照片里认出的「{name}」，附近只有这一处和照片的内容对得上，还没有人确认。",
         upright="模型觉得这张照片也许该逆时针转 {suggested}°，可把握只有 {confidence:.0%}，所以没有转。")
# Every word of the trip in the board is escaped, so this sequence occurs once, where the trace goes.
PLACE="<script>const trace=null;</script>"


def thumb(folder,n,edge=320):
    with Image.open(folder/f"{n:04d}.jpg") as im:
        im.draft("RGB",(edge,edge))
        im.thumbnail((edge,edge))
        buf=io.BytesIO()
        im.save(buf,format="JPEG",quality=82)
    return b64encode(buf.getvalue()).decode()


def date(day):
    return f"{int(day[5:7])}月{int(day[8:10])}日" if day[:4].isdigit() else "无日期"


def question(i,q,folder):
    shots="".join(f'<img alt="{n}" src="data:image/jpeg;base64,{thumb(folder,n,240)}">'
                  for n in ([q["photograph"]] if q["kind"]=="upright" else q["photographs"]) if (folder/f"{n:04d}.jpg").exists())
    why=escape(WHY[q["kind"]].format(**q))
    if q["kind"]=="night":
        return (f'<article data-around="{",".join(map(str,q["around"]))}" data-evening="{q["evening"]}"><div class="shots four">{shots}</div><div>'
                f'<b>{date(q["day"])}的夜里 · #{q["evening"]:03} {q["times"][0][11:16]} 与 #{q["morning"]:03} {q["times"][1][11:16]} 之间</b><p>{why}</p>'
                f'<button data-act="look">看这一段</button><p><input class="n" value="{q["evening"]}" inputmode="numeric" aria-label="编号">'
                f'<input class="t" value="{q["times"][0][:16]}" placeholder="2026-03-12T21:30" aria-label="时间">'
                '<button data-act="time">用这个时间</button><button data-act="skip">跳过</button></p><em></em></div></article>')
    if q["kind"]=="upright":
        return (f'<article data-n="{q["photograph"]}" data-angle="{q["angle"]}" data-suggested="{q["suggested"]}"><div class="shots">{shots}</div><div>'
                f'<b>{date(q["day"])} · #{q["photograph"]:03}</b><p>{why}</p>'
                '<button data-act="right">方向没错</button><button data-act="turn">按建议转</button><button data-act="left">左转</button>'
                '<button data-act="skip">跳过</button><em></em></div></article>')
    near="、".join(f'{escape(p["name"])}（{round(p["metres"])} 米）' for p in q["proposals"])
    options="".join(f'<option value="{escape(p["name"])}">' for p in q["proposals"])
    lat,lon=q["centre"]
    return (f'<article data-lat="{lat}" data-lon="{lon}" data-reach="{q["reach"]}"><div class="shots">{shots}</div><div>'
            f'<b>{date(q["day"])} · 第 {q["order"]} 站 · {q["start"][11:16]} 至 {q["end"][11:16]} · 入册 {q["printed"]} 张</b>'
            f'<p>{why}</p>'+(f'<p>附近的地名：{near}</p>' if near else '')+
            f'<input value="{escape(q["name"])}" list="near{i}" placeholder="这一站的名字"><datalist id="near{i}">{options}</datalist>'
            '<button data-act="name">用这个名字</button><button data-act="skip">跳过</button><em></em></div></article>')


def board(rows,folder,out,story,asked=()):
    data=json.dumps(story,ensure_ascii=True).replace("<",r"\u003c")
    names={r["name"]:r["number"] for r in rows}
    tiles=[]
    # As in curate.scenes, the photograph before is the last one with a scene, shown on the board or not.
    before=None
    for row in rows:
        opens=None if before is None or "scene" not in row else row["scene"]!=before
        before=row.get("scene",before)
        if "error" in row:
            continue
        n=row["number"]
        if not (folder/f"{n:04d}.jpg").exists():
            continue
        src=thumb(folder,n)
        rotation=row.get("rotation",{})
        angle=rotation.get("ccw",0)
        status="入册"
        if row.get("duplicate"):
            status=f'近似 {names[row["duplicate"]["of"]]:03}'
        if row.get("omitted"):
            status="略过"
        if row.get("backup"):
            status="备选 · "+row["backup"]
        if row.get("number")==story.get("cover"):
            status="封面"
        after=story.get("beside",{}).get(str(n))
        detail=" · ".join(word for word in [row.get("roll",""),status, f"转正 {angle}°" if angle else "",
                "裁过" if str(n) in story.get("crop",{}) else "", f"跟在 #{int(after):03} 后" if after else "",
                "未记录拍摄时间" if not row.get("time") else "", "估计时间" if row.get("clock") in ESTIMATED else "",
                "方向待核" if rotation.get("review") else "", "有人物" if row.get("people") else "",
                "无 GPS" if not row.get("gps") else ""] if word)
        cut={None:"",True:"<button>并到上一场景</button>",False:"<button>从这张另起</button>"}[opens]
        marking=bool(story.get("members") and row.get("faces"))
        faces=(f''' data-faces="{escape(json.dumps(row["faces"]))}" data-who="{escape(json.dumps(row.get("members",[])))}"'''
               if marking else "")
        tiles.append(f'''<figure data-scene="{row.get('scene',0)}" data-reserve="{int(bool(row.get('backup')))}" data-n="{n}" data-angle="{angle}" data-used="{int('file' in row)}"{faces}>
          <img alt="{n}" src="data:image/jpeg;base64,{src}">
          <figcaption>#{n:03}　场景 {row.get("scene","—")}　{escape((row["time"] or "")[5:16].replace("T"," "))}</figcaption>
          <p>{escape(detail)}</p><div><button>同场景</button>{cut}<button>保留</button><button>略过</button><button>左转</button><button>封面</button><button>裁剪</button>{"<button>人脸</button>" if marking else ""}<button>为什么</button></div>
          <div class="after"><input inputmode="numeric" placeholder="编号" aria-label="跟在哪一张后面" value="{int(after) if after else ''}"><button>跟在后面</button></div><em></em></figure>''')
    questions=(QUESTIONS+"".join(question(i,q,folder) for i,q in enumerate(asked))+"</section>") if asked else ""
    (out/"review.html").write_text(HEAD+questions+"<main>"+"".join(tiles)+"</main>"+PLACE+"<script>const story="+data+";"+SCRIPT,
                                   encoding="utf8")


def explain(out,photos,traced):
    """Puts the trace of a build into its board: for each photograph its outcome, page, chapter, scene,
    stop, time and how it was found, turn, the photograph that stands for it, what the story file says of
    it and what changed since the last edition, with the keys of the story file that change each kind."""
    rows={r["number"]:r for r in photos}
    names={r["name"]:r["number"] for r in photos}
    found={}
    for e in traced["photographs"]:
        r,place=rows[e["number"]],e["place"]
        found[e["number"]]=dict(outcome=e["outcome"],page=place["page"],chapter=place["chapter"],scene=place["scene"],
                                stop=None if place["stop"] is None else place.get("stop_name") or "",by=place.get("stop_by"),
                                time=r.get("time"),clock=r.get("clock"),turn=r.get("rotation",{}).get("ccw",0),
                                of=names.get((r.get("duplicate") or {}).get("of")),why=r.get("omitted") or r.get("backup"),
                                said=sorted(e["story"]),changed=e["changed"],members=r.get("members",[]))
    page=out/"review.html"
    text=page.read_text(encoding="utf8")
    if text.count(PLACE)!=1:
        raise ValueError("The board holds no place for the trace")
    data=json.dumps(dict(keys=traced["keys"],photographs=found),ensure_ascii=True).replace("<",r"\u003c")
    page.write_text(text.replace(PLACE,"<script>const trace="+data+";</script>"),encoding="utf8")


HEAD="""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>选片底稿</title><style>
body{margin:0;background:#faf8f3;color:#292724;font:15px Georgia,serif}header{padding:18px;background:#282720;color:#f6ebd8;position:sticky;top:0;z-index:3}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:18px;padding:18px}
button{font-size:14px;background:#fbf7ee;color:#523a24;border:1px solid #baa996;padding:6px 10px;cursor:pointer}button:hover{background:#fcdfbc}
figure{margin:0;position:relative}figure[data-used="0"] p{color:#9b4016}img{width:100%;height:220px;object-fit:contain}
figure .kept{position:absolute;outline:2px solid #f5bb55;background:rgba(245,187,85,.14);pointer-events:none}
figure .face{position:absolute;outline:2px solid #4f8fb8;cursor:pointer;color:#fff;font-size:12px;line-height:1.2;text-shadow:0 0 3px #000;white-space:nowrap}
figure .after{margin-top:6px}figure .after input{width:4.5em;font-size:14px;padding:5px;margin-right:6px}
em{display:block;color:#864127;margin-top:8px}figcaption{margin:8px 0;font-weight:bold}
figure .why{background:#f2ece0;padding:6px 9px;margin-top:6px}figure .why p{margin:3px 0;font-size:13px;color:#3f3a33}
#questions{padding:6px 18px 0}#questions h2{font-weight:normal;color:#83371e}#questions article{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr);gap:16px;border-top:1px solid #c9b9a3;padding:14px 0}
#questions .shots{display:flex;gap:6px}#questions img{width:auto;max-width:32%;height:150px}#questions input{font-size:15px;padding:5px;width:58%;margin-right:6px}
#questions .four img{max-width:calc(25% - 5px)}#questions input.n{width:4em}#questions input.t{width:11em}
@media(max-width:700px){#questions article{display:block}}</style>
<header><button id="save">保存新的选片文件</button>　保留可恢复近似连拍。<button id="all">全部</button><button id="backups">备选</button>新选择在下一次从原片生成时生效，刷新可撤销。裁剪和“跟在后面”要等下一次 render 或 make，“从这张另起”和“并到上一场景”也一样。“为什么”列出这张照片的去向、时间和场景是怎么定的，以及改它用选片文件里的哪个键。“人脸”框出照片里的脸，点一张脸，依次标成每位旅伴、不是旅伴，再点回到自动，下一次 render 或 make 生效。</header>"""
QUESTIONS="""<section id="questions"><h2>请确认</h2><p>每天最多三个问题，都可以跳过，下一次制作会再问。确认后点上方的“保存新的选片文件”，把下载的文件放回项目根目录再制作。地名在下一次 render 或 reflow 时生效。方向的回答马上就不再问，照片要等 make 从原片重做才转过来。时间要等下一次 make 才生效。</p>"""
SCRIPT="""
const OUTCOME={printed:"入册",duplicate:"近似，没有印",omitted:"略过",backup:"备选",unreadable:"读不了","not chosen":"没选上"};
const CLOCK={original:"照片自带的拍摄时间",digitized:"照片自带的数字化时间",zone:"照片自带的时间，换算到旅行的时区",
 offset:"相机时钟不准，按对上的照片统一校正",copy:"同一张照片另一份拷贝的时间",matched:"按画面对上别的设备的照片",
 aligned:"顺着别的设备的照片排进去",spread:"在前后两张对上的照片之间均匀摊开",said:"你写的时间",
 outlier:"自带的时间在旅行以外，没有用",neighbours:"照片里没有拍摄时间，日子按前后的照片定",unplaced:"照片里没有拍摄时间"};
const CHANGED={printed:"是否入册",page:"页码",kind:"版式",chapter:"章节",scene:"场景",stop:"停留点",frame:"页面上的位置",crop:"裁切",
 outcome:"去向",story:"选片文件",posts:"投稿"};
function why(n){
 const e=trace.photographs[n];
 if(!e)return ["这张照片不在这次的履历里"];
 const keys=kind=>"改它："+((trace.keys[kind]||[]).join("、")||"还没有键");
 const no=m=>"#"+String(m).padStart(3,"0");
 const lines=["去向："+OUTCOME[e.outcome]+(e.page?" · 第 "+e.page+" 页":"")+(e.chapter?" · 第 "+e.chapter+" 章":"")+
   (e.of?" · 留下的是 "+no(e.of):"")+(e.why&&e.outcome!=="printed"?" · "+e.why:"")+" · "+keys(e.outcome==="duplicate"?"duplicate":"printed"),
  "时间："+(e.time?e.time.slice(0,16).replace("T"," "):"无")+(e.clock?" · "+(CLOCK[e.clock]||e.clock):"")+" · "+keys("time"),
  "方向："+(e.turn?"逆时针转 "+e.turn+"°":"没有转")+" · "+keys("rotation"),
  "场景："+(e.scene??"无")+" · "+keys("scene")];
 if(e.stop!==null)lines.push("停留点："+(e.stop||"没有名字")+({position:"，按位置",time:"，按时间"}[e.by]||"")+" · "+keys("stop name"));
 if(e.members&&e.members.length)lines.push("人脸："+e.members.map(m=>who(m[1])+({marked:"（你标的）",loose:"（大概）"}[m[2]]||"")).join("、")+" · "+keys("members"));
 if(e.said.length)lines.push("选片文件里写过："+e.said.join("、"));
 lines.push(e.changed==="new"?"和上一版比：这次新来的":Array.isArray(e.changed)?(e.changed.length?"和上一版比，变了："+e.changed.map(k=>CHANGED[k]||(k.startsWith("steps.")?k.slice(6)+" 步骤的结果":k)).join("、"):"和上一版比：没有变"):"和上一版比：这是第一版");
 return lines;
}
let keep=new Set(story.keep||[]);
story.omit=story.omit||{};
story.rotate=story.rotate||{};
const MEMBERS=story.members||{};
function overlap(a,b){
 const w=Math.max(0,Math.min(a[2],b[2])-Math.max(a[0],b[0])),h=Math.max(0,Math.min(a[3],b[3])-Math.max(a[1],b[1]));
 const union=(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-w*h;
 return union>0?w*h/union:0;
}
function who(m){return m===null?"不是旅伴":(MEMBERS[m]||m);}
function faces(card,show){
 card.querySelectorAll(".face").forEach(x=>x.remove());
 if(!show)return;
 const img=card.querySelector("img"),w=img.naturalWidth,h=img.naturalHeight,s=Math.min(img.clientWidth/w,img.clientHeight/h);
 const left=img.offsetLeft+(img.clientWidth-w*s)/2,top=img.offsetTop+(img.clientHeight-h*s)/2;
 const marks=(story.faces||{})[card.dataset.n]||[],found=JSON.parse(card.dataset.who);
 JSON.parse(card.dataset.faces).forEach((box,j)=>{
   const mark=marks.find(m=>overlap(m[1],box)>.5),auto=found.find(m=>m[0]===j&&m[2]!=="marked");
   const span=document.createElement("span");span.className="face";span.dataset.j=j;
   span.textContent=mark?who(mark[0])+"（你标的）":auto?who(auto[1])+(auto[2]==="loose"?"？":""):"";
   Object.assign(span.style,{left:left+box[0]*w*s+"px",top:top+box[1]*h*s+"px",width:(box[2]-box[0])*w*s+"px",height:(box[3]-box[1])*h*s+"px"});
   card.appendChild(span);
 });
}
function cycle(card,j){
 const n=card.dataset.n,box=JSON.parse(card.dataset.faces)[j],given=(story.faces||{})[n]||[];
 const mark=given.find(m=>overlap(m[1],box)>.5),order=[...Object.keys(MEMBERS),null];
 const i=mark?order.indexOf(mark[0])+1:0,marks=given.filter(m=>m!==mark);
 if(i<order.length)marks.push([order[i],box]);
 story.faces=story.faces||{};
 if(marks.length)story.faces[n]=marks;else delete story.faces[n];
 if(!Object.keys(story.faces).length)delete story.faces;
 faces(card,true);
 return i<order.length?who(order[i]):"自动";
}
function frame(card,box){
 let mark=card.querySelector(".kept");
 if(!box){if(mark)mark.remove();return;}
 const img=card.querySelector("img"),w=img.naturalWidth,h=img.naturalHeight,s=Math.min(img.clientWidth/w,img.clientHeight/h);
 const left=img.offsetLeft+(img.clientWidth-w*s)/2,top=img.offsetTop+(img.clientHeight-h*s)/2;
 if(!mark){mark=document.createElement("span");mark.className="kept";card.appendChild(mark);}
 Object.assign(mark.style,{left:left+box[0]*w*s+"px",top:top+box[1]*h*s+"px",width:(box[2]-box[0])*w*s+"px",height:(box[3]-box[1])*h*s+"px"});
}
function filterShots(show){
 document.querySelectorAll("figure").forEach(card=>card.hidden=!show(card));
 window.scrollTo(0,0);
}
document.getElementById("all").onclick=()=>filterShots(()=>true);
document.getElementById("backups").onclick=()=>filterShots(card=>card.dataset.reserve==="1");
document.querySelector("main").onclick=e=>{
 if(e.target.classList.contains("face")){
   const card=e.target.closest("figure"),msg=card.querySelector("em");
   if((story.rotate[card.dataset.n]??Number(card.dataset.angle))!==Number(card.dataset.angle)){msg.textContent='方向要等 make 转过来再标';return;}
   msg.textContent='下次 render 或 make · 这张脸：'+cycle(card,Number(e.target.dataset.j));return;
 }
 if(e.target.tagName!=="BUTTON")return;
 const card=e.target.closest('figure'),n=Number(card.dataset.n),op=e.target.textContent,msg=card.querySelector('em');
 if(op==='为什么'){
   const open=card.querySelector('.why');
   if(open){open.remove();return;}
   if(!trace){msg.textContent='这次制作没有履历，小样不记';return;}
   const box=document.createElement('div');box.className='why';
   for(const line of why(n)){const p=document.createElement('p');p.textContent=line;box.appendChild(p);}
   card.insertBefore(box,msg);return;
 }
 if(op==='人脸'){
   const shown=!!card.querySelector(".face");faces(card,!shown);
   msg.textContent=shown?'':'点一张脸，依次标成每位旅伴、不是旅伴，再点回到自动';return;
 }
 if(op==='同场景'){filterShots(other=>other.dataset.scene===card.dataset.scene);return;}
 if(op==='从这张另起'||op==='并到上一场景'){
   const [add,drop]=op==='从这张另起'?['split','join']:['join','split'];
   if(story[drop]){story[drop]=story[drop].filter(j=>j!==n);if(!story[drop].length)delete story[drop];}
   story[add]=[...new Set([...(story[add]||[]),n])];
   msg.textContent='下次 render 或 make · '+(add==='split'?'从这张另起一个场景':'和前一张同一个场景');return;
 }
 if(op==='裁剪'){
   if((story.rotate[n]??Number(card.dataset.angle))!==Number(card.dataset.angle)){msg.textContent='方向要等 make 转过来再裁';return;}
   const img=card.querySelector("img");
   if(story.crop)delete story.crop[n];
   frame(card,null);img.draggable=false;img.style.touchAction="none";msg.textContent='在照片上拖出要留下的部分';
   img.onpointerdown=start=>{
     start.preventDefault();img.setPointerCapture(start.pointerId);
     const r=img.getBoundingClientRect(),w=img.naturalWidth,h=img.naturalHeight,s=Math.min(r.width/w,r.height/h);
     const x0=r.left+(r.width-w*s)/2,y0=r.top+(r.height-h*s)/2,clamp=v=>Math.min(1,Math.max(0,v));
     const at=ev=>[clamp((ev.clientX-x0)/(w*s)),clamp((ev.clientY-y0)/(h*s))],a=at(start);
     const span=ev=>{const b=at(ev);return [Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.max(a[0],b[0]),Math.max(a[1],b[1])].map(v=>Math.round(v*1000)/1000);};
     img.onpointermove=ev=>frame(card,span(ev));
     img.onpointerup=end=>{
       img.onpointerdown=img.onpointermove=img.onpointerup=null;
       const box=span(end);
       if(!(box[2]>box[0]&&box[3]>box[1])){frame(card,null);msg.textContent='拖出一个框，不要只点一下，再点“裁剪”重来';return;}
       story.crop=story.crop||{};story.crop[n]=box;frame(card,box);
       msg.textContent='下次 render 或 make · 裁剪';
     };
   };
   return;
 }
 if(op==='跟在后面'){
   const value=card.querySelector(".after input").value.trim(),m=Number(value);
   story.beside=story.beside||{};
   if(!value){delete story.beside[n];msg.textContent='下次 render 或 make · 按自己的时间排';return;}
   if(!Number.isInteger(m)||m<1||m===n){msg.textContent='写另一张照片的编号';return;}
   story.beside[n]=m;msg.textContent='下次 render 或 make · 跟在 #'+String(m).padStart(3,"0")+' 后';return;
 }
 if(op==='左转'){
   story.rotate[n]=((story.rotate[n]??Number(card.dataset.angle))+90)%360;
   let extra=story.rotate[n]-Number(card.dataset.angle);
   card.querySelector("img").style.transform='rotate('+(-extra)+'deg) scale('+(extra%180 ? .68 : 1)+')';
   msg.textContent='逆时针 '+story.rotate[n]+'°';return;
 }
 if(op==='略过'){
   if(story.cover===n){msg.textContent='请先选另一张封面';return;}
   keep.delete(n);story.omit[n]='略过';
   for(const k of ['feature','clippings'])if(story[k])story[k]=story[k].filter(j=>j!==n);
 }else{
   delete story.omit[n];keep.add(n);
   if(op==='封面'){
    story.cover=n;if(story.clippings)story.clippings=story.clippings.filter(j=>j!==n);
   }
 }
 msg.textContent='下次生成 · '+op;
};
window.addEventListener("load",()=>document.querySelectorAll("main figure").forEach(card=>{
 const box=(story.crop||{})[card.dataset.n];if(box)frame(card,box);
}));
const asked=document.getElementById("questions");
if(asked)asked.onclick=e=>{
 if(e.target.tagName!=="BUTTON")return;
 const q=e.target.closest("article"),msg=q.querySelector("em"),op=e.target.dataset.act;
 if(op==="skip"){q.hidden=true;return;}
 if(op==="look"){
   const around=new Set(q.dataset.around.split(",").map(Number));filterShots(card=>around.has(Number(card.dataset.n)));
   const at=document.querySelector('main figure[data-n="'+q.dataset.evening+'"]');if(at)at.scrollIntoView({block:"center"});return;
 }
 if(op==="time"){
   const n=Number(q.querySelector("input.n").value),t=q.querySelector("input.t").value.trim();
   if(!Number.isInteger(n)||n<1||!/^\\d{4}-\\d\\d-\\d\\dT\\d\\d:\\d\\d(:\\d\\d)?$/.test(t)){msg.textContent="写一个编号和一个时间，比如 2026-03-12T21:30";return;}
   story.times=story.times||{};story.times[n]=t;
   q.dataset.given=(q.dataset.given?q.dataset.given+"，":"")+"#"+n+" "+t.replace("T"," ");
   msg.textContent="下次 make · "+q.dataset.given;return;
 }
 if(op==="name"){
   const name=q.querySelector("input").value.trim(),lat=Number(q.dataset.lat),lon=Number(q.dataset.lon);
   if(!name){msg.textContent="请先写一个名字";return;}
   story.places=(story.places||[]).filter(p=>!(p[1]===lat&&p[2]===lon));
   story.places.push([name,lat,lon,Number(q.dataset.reach)]);
   msg.textContent="下次生成 · "+name;return;
 }
 const n=Number(q.dataset.n),angle=Number(q.dataset.angle);
 story.rotate[n]=op==="right"?angle:op==="turn"?Number(q.dataset.suggested):((story.rotate[n]??angle)+90)%360;
 const extra=story.rotate[n]-angle;
 q.querySelector("img").style.transform='rotate('+(-extra)+'deg) scale('+(extra%180 ? .68 : 1)+')';
 msg.textContent=op==="right"?"方向没错":'逆时针 '+story.rotate[n]+'°';
};
document.getElementById('save').onclick=()=>{
 story.keep=[...keep];const a=document.createElement('a');
 a.download='story.private.json';a.href=URL.createObjectURL(new Blob([JSON.stringify(story,null,2)],{type:'application/json'}));
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
};
</script></html>"""
