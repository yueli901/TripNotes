"""Exchange only the PCM windows required for private second-pass ASR."""
import argparse
import json
from pathlib import Path
import numpy as np

from .voice import digest,sources


def extract(directory,requests,path):
    import av
    output={}
    manifest={}
    for src in sources(directory):
        sha=digest(src)
        selected={k:v for k,v in requests.items() if k.startswith(sha+".")}
        if not selected:
            continue
        chunks={k:[] for k in selected}
        with av.open(str(src)) as reader:
            converter=av.AudioResampler(format="s16",layout="mono",rate=16000)
            samples=0
            end=max(x["end"] for x in selected.values())+4
            for frame in reader.decode(audio=0):
                for block in converter.resample(frame):
                    a=samples
                    samples+=block.samples
                    for k,v in selected.items():
                        start=max(0,round((v["start"]-4)*16000))
                        stop=round((v["end"]+4)*16000)
                        if a<stop and samples>start:
                            chunks[k].append(block.to_ndarray().reshape(-1)[max(0,start-a):stop-a].copy())
                            manifest[k]=dict(v,offset=start/16000)
                if samples>=16000*end:
                    break
        for k,parts in chunks.items():
            if not parts:
                raise ValueError("Window outside source")
            output[k]=np.concatenate(parts)
    if manifest.keys()!=requests.keys():
        raise ValueError("Missing original recording")
    with path.open("xb") as f:
        np.savez_compressed(f,manifest=json.dumps(manifest,ensure_ascii=False),**output)


def locate(path,out,model,device):
    import faster_whisper as fw
    from .retime import align
    base=fw.WhisperModel(model,device=device,compute_type="float16" if device=="cuda" else "int8",
                         local_files_only=True)
    results={}
    with np.load(path,allow_pickle=False) as windows:
        for key,job in json.loads(str(windows["manifest"])).items():
            offset=job["offset"]
            data=windows[key].astype(np.float32)/32768
            item=align(base,data,dict(job,start=job["start"]-offset,end=job["end"]-offset))
            item["original"]=[job["start"],job["end"]]
            if "clip" in item:
                item["clip"]=[round(x+offset,3) for x in item["clip"]]
            results[key]=item
    out.write_text(json.dumps(results,ensure_ascii=False),encoding="utf8")


def main(argv=None):
    p=argparse.ArgumentParser(prog="tripnotes windows",description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    pack=sub.add_parser("extract",help="cut 16 kHz windows around the listed excerpts into one file")
    pack.add_argument("audio",type=Path)
    pack.add_argument("jobs",type=Path)
    pack.add_argument("file",type=Path)
    run=sub.add_parser("locate",help="time the excerpts inside the windows (run where the GPU is)")
    run.add_argument("file",type=Path)
    run.add_argument("out",type=Path)
    run.add_argument("--model",default="large-v3")
    run.add_argument("--device",default="cuda",choices=["cpu","cuda"])
    args=p.parse_args(argv)
    if args.action=="extract":
        extract(args.audio,json.loads(args.jobs.read_text(encoding="utf8")),args.file)
    else:
        locate(args.file,args.out,args.model,args.device)


if __name__ == "__main__":
    main()
