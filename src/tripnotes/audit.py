"""Compare a proof against the camera rolls and flag similar survivors across the book."""
import argparse
from base64 import b64encode
from html import escape
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image
from .clock import ESTIMATED


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def candidates(kept,features,skip):
    rows=[r for r in kept if r["number"] not in skip]
    if not features.exists() or len(rows)<2:
        return []
    with np.load(features) as f:
        vectors=np.stack([f[str(r["number"])] for r in rows])
    sim=np.triu(vectors@vectors.T,1)
    result=[]
    used=set()
    for k in np.argsort(-sim,axis=None):
        i,j=np.unravel_index(k,sim.shape)
        if sim[i,j]<.8 or len(result)>=12:
            break
        if i in used or j in used:
            continue
        a,b=rows[i],rows[j]
        result.append(dict(a=a["number"],b=b["number"],cosine=round(float(sim[i,j]),3)))
        used.update((i,j))
    return result


def metrics(data,work,baseline=None):
    kept=[r for r in data["photos"] if r.get("file")]
    pages=data["pages"]
    order={r["number"]:i for i,p in enumerate(pages,1) for r in p["photos"]}
    clips=data["story"].get("clippings",[])
    result=dict(photos=len(kept),pages=len(pages),cover=pages[0]["photos"][0]["number"],
                similar=candidates(kept,work/"stills/features.private.npz",clips),
                chapters=[],rolls={},swaps=[],panoramas=[])
    for name in sorted({r.get("roll","") for r in data["photos"]}):
        result["rolls"][name]=dict(input=sum(r.get("roll","")==name for r in data["photos"]),
                                  used=sum(r.get("roll","")==name for r in kept))
    if baseline:
        prior={r["sha256"] for r in baseline["photos"] if r.get("file")}
        pool={r["sha256"] for r in baseline["photos"]}
        now={r["sha256"] for r in kept}
        result["comparison"]=dict(old=len(prior),retained=len(prior&now),new=len(now-pool),
                                  restored=len((now&pool)-prior),replaced=len(prior-now))
        previous={r["sha256"]:i for i,p in enumerate(baseline["pages"],1) for r in p["photos"]}
        by_name={r["name"]:r for r in kept}
        for r in data["photos"]:
            replacement=by_name.get(r.get("duplicate",{}).get("of"))
            if replacement and r["sha256"] in prior-now and r["sha256"] in previous:
                result["swaps"].append(dict(old=r["number"],old_page=previous[r["sha256"]],
                                            new=replacement["number"],new_page=order[replacement["number"]]))
    for i,p in enumerate(pages,1):
        if i%2==0 and p.get("extension"):
            frames=p["frames"]+pages[i]["frames"]
            hero=max(frames,key=lambda f:f["full"][2]*f["full"][3])
            result["panoramas"].append(dict(page=i,number=hero["number"],spread=i//2+1))
        if p.get("opener"):
            result["chapters"].append(dict(title=p["title"] or p["day"],start=i,photos=0,quotes=0,with_voice=0,leaves=0))
        if p["kind"] in ("photos","voices"):
            ch=result["chapters"][-1]
            ch["photos"]+=len(p["photos"])
            ch["quotes"]+=len(p["quotes"])
            ch["leaves"]+=1
            ch["with_voice"]+=int(bool(p["quotes"]))
    return result,order


def encoded(im):
    binary=BytesIO()
    im.save(binary,"JPEG",quality=87)
    return "data:image/jpeg;base64,"+b64encode(binary.getvalue()).decode()


def panorama_proofs(path,panoramas):
    from . import pdfio
    pdf=pdfio.open_pdf(path)
    try:
        for view in panoramas:
            n,i=view["spread"],view["page"]
            page=pdf[n-1]
            uri=encoded(pdfio.render(page,760/page.get_width()))
            page.close()
            yield f'<figure><a href="spreads.pdf#page={n}"><img alt="{i}" src="{uri}"></a><figcaption>第 {i}–{i+1} 页　主图 {view["number"]:03}</figcaption></figure>'
    finally:
        pdf.close()


def associations(data):
    anchors={entry["range"]:entry["with"] for chapter in data["story"].get("chapters",[])
             for entry in chapter.get("quotes",[]) if isinstance(entry,dict) and "with" in entry}
    for i,page in enumerate(data["pages"],1):
        for q in page.get("quotes",[]):
            selected=f'{q["track"]}.{q["first"]+1}-{q["stop"]}'
            n=q.get("anchor",anchors.get(selected))
            if n and not any(r["number"]==n for r in page["photos"]):
                n=None
            yield dict(page=i,anchor=n,range=selected,method=q.get("association","time"),
                       topic=q.get("topic"),recorded=str(q["time"])[:19],text=q["text"])


def audit(root,prior=None):
    book=root/"book"
    data=read(book/"book.private.json")
    work=root/"work"
    report,order=metrics(data,work,read(prior/"book.private.json") if prior else None)
    lookup={r["number"]:r for r in data["photos"]}
    report["associations"]=list(associations(data))
    def photo(n,old_page=None):
        r=lookup[n]
        path=work/"stills"/f"{n:04}.jpg" if old_page else work/r["file"]
        label=f"上版第 {old_page} 页" if old_page else f"第 {order[n]} 页"
        if not path.is_file() and old_page:
            return f'<p>{label} · {n:03}　缺少底稿</p>'
        with Image.open(path) as im:
            im.draft("RGB",(420,380))
            im.thumbnail((485,370))
            img=f'<img alt="{n}" src="{encoded(im)}">'
        if not old_page:
            img=f'<a href="album.pdf#page={order[n]}">{img}</a>'
        stamp=(r.get("time") or "")[5:19].replace("T"," ")+("　估计" if r.get("clock") in ESTIMATED else "")
        return f'<figure>{img}<figcaption>{label} · {n:03}　{escape(r.get("roll",""))}　{stamp}</figcaption></figure>'
    html=HEAD+"<h1>印后复看</h1>"
    html+=f'<p>{report["pages"]} 页　{report["photos"]} 张　<a href="spreads.pdf">跨页版</a>　<a href="review.html">选片底稿</a>　<a href="adjustments.html">调整对照</a></p>'
    html+="<p>"+"　　 ".join(f'{escape(k)}　{v["input"]} 张入选 {v["used"]} 张' for k,v in report["rolls"].items())+"</p>"
    if prior:
        c=report["comparison"]
        html+=f'<p>上版 {c["old"]} 张，保留 {c["retained"]} 张，落选 {c["replaced"]} 张，新来源增加 {c["new"]} 张，原相机卷另选 {c["restored"]} 张。</p>'
    html+="　".join(f'<a href="#{k}">{label} · {len(report[k])}</a>' for k,label in
                   [("swaps","换片"),("panoramas","跨页主图"),("similar","相似照片"),("associations","原话与画面")] if report[k])
    html+='<section>'+photo(report["cover"])+'<table><tr><th>章</th><th>起页</th><th>照片</th><th>引文</th><th>配文页</th></tr>'
    for c in report["chapters"]:
        html+=f'<tr><td><a href="album.pdf#page={c["start"]}">{escape(c["title"])}</a></td><td>{c["start"]}</td><td>{c["photos"]}</td><td>{c["quotes"]}</td><td>{c["with_voice"]} / {c["leaves"]}</td></tr>'
    html+="</table></section>"
    if report["swaps"]:
        html+='<h2 id="swaps">换片对照</h2><p>左边为上版入选照片的底稿，右边为本次成书效果。照片编号按本次合并后的顺序显示。</p>'
        for pair in report["swaps"]:
            html+="<section>"+photo(pair["old"],pair["old_page"])+photo(pair["new"])+"</section>"
    if report["panoramas"]:
        html+='<h2 id="panoramas">跨页主图</h2><section>'+"".join(panorama_proofs(book/"spreads.pdf",report["panoramas"]))+"</section>"
    if report["similar"]:
        html+='<h2 id="similar">值得并排看的照片</h2><p>按画面相似度排列，每张只出现一次。点击照片查看成书页。表情和动作不同的照片可能值得同时保留。</p>'
    for p in report["similar"]:
        html+="<section>"+photo(p["a"])+photo(p["b"])+"</section>"
    if report["associations"]:
        html+='<h2 id="associations">原话与画面</h2><p>左边是这句话对应的照片。没有可靠的单张对应时，只标注所在页面。点击页码核对 PDF。</p>'
        names={"topic":"章内话题","reflection":"回顾匹配","place":"讲到此地","time":"时间相近","editor":"指定关联","chapter":"章节"}
        for item in report["associations"]:
            n,i=item["anchor"],item["page"]
            image=photo(n) if n else f'<a href="album.pdf#page={i}">第 {i} 页 · 整页关联</a>'
            method=names.get(item["method"],"章节")
            if item["topic"]:
                method+=" · "+escape(item["topic"])
            link=f'<a href="album.pdf#page={i}">查看第 {i} 页</a>'
            html+=(f'<section>{image}<div>{method}<p>{escape(item["text"])}</p>'
                   f'<small>{escape(item["recorded"])}　段落 {escape(item["range"])}</small><p>{link}</p></div></section>')
    (book/"audit.private.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    (book/"audit.html").write_text(html+"</main></html>",encoding="utf8")
    print("Reviewed",len(order),"photos and",len(report["similar"]),"candidate pairs")


HEAD="""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>印后复看</title><style>body{background:#faf7f1;color:#312920;font:16px Georgia,serif}
main{max-width:1050px;margin:60px auto;padding:0 12px}section{display:grid;grid-template-columns:1fr 1fr;align-items:center;gap:14px;padding:26px 0;border-top:1px solid #c1af97}
figure{margin:0}img{width:100%;height:min(36vw,370px);object-fit:contain}figcaption{text-align:center;margin-top:9px}
p,td,th{line-height:1.8}td,th{border-bottom:1px solid #d6c9b7;text-align:right}th:first-child,td:first-child{text-align:left}
a,h2,h1{color:#83371e}h1,h2{font-weight:normal}@media(max-width:700px){section{display:block}img{height:auto}figure{margin:20px 0}table{width:100%}}</style><main>"""


def main(argv=None):
    parser=argparse.ArgumentParser(prog="tripnotes audit",description=__doc__)
    parser.add_argument("project",type=Path,help="project folder")
    parser.add_argument("--prior",type=Path,help="earlier edition to compare against")
    args=parser.parse_args(argv)
    from .project import locked
    with locked(args.project.resolve()):
        audit(args.project,args.prior)


if __name__ == "__main__":
    main()
