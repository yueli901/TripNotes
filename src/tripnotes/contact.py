"""Offline selection board. Edits are saved as a new private story, never applied to originals."""
import json
from html import escape
from base64 import b64encode
import io
from PIL import Image
from .clock import ESTIMATED


def board(rows,folder,out,story):
    data=json.dumps(story,ensure_ascii=True).replace("<",r"\u003c")
    names={r["name"]:r["number"] for r in rows}
    tiles=[]
    for row in rows:
        if "error" in row:
            continue
        n=row["number"]
        thumbnail=folder/f"{n:04d}.jpg"
        if not thumbnail.exists():
            continue
        with Image.open(thumbnail) as im:
            im.draft("RGB",(320,320))
            im.thumbnail((320,320))
            buf=io.BytesIO()
            im.save(buf,format="JPEG",quality=82)
        src=b64encode(buf.getvalue()).decode()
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
        detail=" · ".join(word for word in [row.get("roll",""),status, f"转正 {angle}°" if angle else "",
                "未记录拍摄时间" if not row.get("time") else "", "估计时间" if row.get("clock") in ESTIMATED else "",
                "方向待核" if rotation.get("review") else "", "有人物" if row.get("people") else "",
                "无 GPS" if not row.get("gps") else ""] if word)
        tiles.append(f'''<figure data-scene="{row.get('scene',0)}" data-reserve="{int(bool(row.get('backup')))}" data-n="{n}" data-angle="{angle}" data-used="{int('file' in row)}">
          <img alt="{n}" src="data:image/jpeg;base64,{src}">
          <figcaption>#{n:03}　场景 {row.get("scene","—")}　{escape((row["time"] or "")[5:16].replace("T"," "))}</figcaption>
          <p>{escape(detail)}</p><div><button>同场景</button><button>保留</button><button>略过</button><button>左转</button><button>封面</button></div><em></em></figure>''')
    (out/"review.html").write_text(HEAD+"".join(tiles)+"</main><script>const story="+data+";"+SCRIPT,encoding="utf8")


HEAD="""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>选片底稿</title><style>
body{margin:0;background:#faf8f3;color:#292724;font:15px Georgia,serif}header{padding:18px;background:#282720;color:#f6ebd8;position:sticky;top:0;z-index:3}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:18px;padding:18px}
button{font-size:14px;background:#fbf7ee;color:#523a24;border:1px solid #baa996;padding:6px 10px;cursor:pointer}button:hover{background:#fcdfbc}
figure{margin:0}figure[data-used="0"] p{color:#9b4016}img{width:100%;height:220px;object-fit:contain}
em{display:block;color:#864127;margin-top:8px}figcaption{margin:8px 0;font-weight:bold}</style>
<header><button id="save">保存新的选片文件</button>　保留可恢复近似连拍。<button id="all">全部</button><button id="backups">备选</button>新选择在下一次从原片生成时生效，刷新可撤销。</header><main>"""
SCRIPT="""
let keep=new Set(story.keep||[]);
story.omit=story.omit||{};
story.rotate=story.rotate||{};
function filterShots(show){
 document.querySelectorAll("figure").forEach(card=>card.hidden=!show(card));
 window.scrollTo(0,0);
}
document.getElementById("all").onclick=()=>filterShots(()=>true);
document.getElementById("backups").onclick=()=>filterShots(card=>card.dataset.reserve==="1");
document.querySelector("main").onclick=e=>{
 if(e.target.tagName!=="BUTTON")return;
 const card=e.target.closest('figure'),n=Number(card.dataset.n),op=e.target.textContent,msg=card.querySelector('em');
 if(op==='同场景'){filterShots(other=>other.dataset.scene===card.dataset.scene);return;}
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
document.getElementById('save').onclick=()=>{
 story.keep=[...keep];const a=document.createElement('a');
 a.download='story.private.json';a.href=URL.createObjectURL(new Blob([JSON.stringify(story,null,2)],{type:'application/json'}));
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
};
</script></html>"""
