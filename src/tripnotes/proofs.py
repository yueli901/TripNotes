"""Build a self-contained, page-ordered before/after viewer from the scene proofs."""
import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
from io import BytesIO
import json
from pathlib import Path
from PIL import Image


def compare(work,book,out):
    pages=json.loads((book/"book.private.json").read_text(encoding="utf8"))["pages"]
    story=json.loads((book/"story.private.json").read_text(encoding="utf8"))
    order={r["number"]:i for i,p in enumerate(pages,1) for r in p["photos"]}
    blocks=[]
    for path in sorted((work/"scenes").glob("*/scene.private.json")):
        rows=json.loads(path.read_text(encoding="utf8"))
        chosen=[r for r in rows if r.get("file")]
        for start in range(0,len(chosen),5):
            group=chosen[start:start+5]
            with Image.open(path.parent/f"compare-{start//5+1:02}.jpg") as sheet:
                dy=(sheet.height-15)//len(group)
                for j,row in enumerate(group):
                    n=row["number"]
                    if row["sha256"]!=story["sources"]["photos"][n-1]:
                        raise ValueError("Scene and book sources differ")
                    frame=sheet.crop((0,8+j*dy,sheet.width,8+j*dy+dy-30))
                    buf=BytesIO()
                    frame.save(buf,format="JPEG",quality=91,subsampling=0)
                    image=b64encode(buf.getvalue()).decode()
                    info=row["development"]
                    f=info["framing"]
                    changed=bool(f["roll"] or f["convergence"] or f["subject"])
                    flags="".join(f'<label><input type="checkbox" data-key="{k}"'+
                                  (" checked" if info["options"][k] else "")+f'>{label}</label>'
                                  for k,label in zip(("tone","level","zoom"),("调色","找正","突出人物")))
                    summary=[]
                    if f["roll"]:
                        summary.append(f'旋转 {f["roll"]:+.2f}°')
                    if f["convergence"]:
                        summary.append('校正透视')
                    if f["scale"]>1:
                        summary.append(f'放大 {f["scale"]:.2f} 倍')
                    if not summary and not info["curve"]:
                        summary.append("保留原样")
                    blocks.append((order[n],n,f'''<article id="photo-{n}" data-page="{order[n]}" data-n="{n}" data-frame="{int(changed)}">
<div><b>第 {order[n]} 页　·　{n:03}</b>　场景 {row["scene"]:02}　{escape("　".join(summary))}</div>
<img alt="左为原片，右为成书效果" loading="lazy" width="{frame.width}" height="{frame.height}" src="data:image/jpeg;base64,{image}">
<footer>{flags}<span></span></footer></article>'''))
    if len(blocks)!=len(order):
        raise ValueError("Incomplete proofs")
    nav="".join(f'<option value="{i}">第 {i} 页</option>' for i in sorted(set(order.values())))
    html=HEADER.replace("PAGES",nav)+"".join(b[2] for b in sorted(blocks))
    html+="</main><script>const story="+json.dumps(story,ensure_ascii=True).replace("<",r"\u003c")+";\n"+SCRIPT
    temp=out.with_suffix(".html.tmp")
    temp.write_text(html,encoding="utf8")
    temp.replace(out)
    print("Proofs",len(blocks),flush=True)


HEADER="""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>印前对照</title><style>
body{margin:0;background:#f8f6f0;color:#2e2721;font:16px Georgia,serif}
header{position:sticky;top:0;background:#302821;color:#fcf7ef;padding:11px;text-align:center}
button,select{font-size:15px;padding:7px 12px;color:#421f11;background:#f8f6f0;border:0}
main{max-width:980px;margin:auto;padding:12px}article{scroll-margin-top:110px;border-top:1px solid #c0af9b;margin-bottom:36px;padding-top:16px}
article div,footer{padding:0 16px}img{width:100%;height:auto;margin:6px 0}label{margin-right:16px;white-space:nowrap}
input{accent-color:#783318}span,b{color:#823616}p{line-height:1.7}p,h2{margin:12px 16px}
</style><header>原片　／　成书　<select id="view"><option value="">全部页码</option><option value="frame">仅校正或放大</option>PAGES</select>　
<button id="save">保存调整</button></header><main>
<h2>印前对照</h2><p>左边为转正后的原片，右边为本次成书效果。勾选项决定下一次制作允许哪些调整。保存后，将下载的 story.private.json 放回项目根目录，再双击“一键制作”。</p>"""
SCRIPT="""
const entries=[...document.querySelectorAll("article")];
document.getElementById("view").onchange=e=>{
 const v=e.target.value;
 for(const el of entries)el.hidden=v==='frame'?el.dataset.frame!=='1':!!v&&el.dataset.page!==v;
 window.scrollTo(0,0);
};
document.querySelector("main").onchange=e=>{
 const card=e.target.closest("article"),n=card.dataset.n;
 story.develop=story.develop||{};
 const config=story.develop[n]||{};
 config[e.target.dataset.key]=e.target.checked;
 story.develop[n]=config;
 card.querySelector("span").textContent="下次制作生效";
};
document.getElementById("save").onclick=()=>{
 const a=document.createElement("a");
 a.download="story.private.json";
 a.href=URL.createObjectURL(new Blob([JSON.stringify(story,null,2)],{type:"application/json"}));
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
};
</script></html>"""


def mark(book,review):
    """Stamp both PDFs of a proof that did not pass: every page says so, the first lists the failures,
    and each failure stands on the page it concerns."""
    from . import pdfio
    errors=review["errors"]
    notes={0:errors[:24]+([f"and {len(errors)-24} more"] if len(errors)>24 else [])}
    for n,found in review.get("failed_pages",{}).items():
        if int(n)>1:
            notes[int(n)-1]=found
    tag="Draft. The checks did not pass."
    pdfio.stamp(book/"album.pdf",tag,notes)
    # The first spread holds the back and the front cover, and every other one the two pages that face each other.
    sheets={0:notes[0]}
    for index,found in notes.items():
        if 0<index<review["pages"]-1:
            sheets.setdefault((index+1)//2,[]).extend(found)
    pdfio.stamp(book/"spreads.pdf",tag,sheets)


def publish(work,book):
    path=book/"review.private.json"
    review=json.loads(path.read_text(encoding="utf8"))
    if review["errors"]:
        raise ValueError("Proof did not pass preflight")
    out=book/"adjustments.html"
    compare(work,book,out)
    review["files"][out.name]=sha256(out.read_bytes()).hexdigest()
    path.write_text(json.dumps(review,indent=2,ensure_ascii=False),encoding="utf8")


def main(argv=None):
    parser=argparse.ArgumentParser(prog="tripnotes adjustments",description=__doc__)
    parser.add_argument("project",type=Path,help="project folder")
    root=parser.parse_args(argv).project
    from .project import locked
    with locked(root):
        publish(root/"work",root/"book")


if __name__ == "__main__":
    main()
