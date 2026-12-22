"""Offline ASR. One content-addressed private transcript per source recording."""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime,timedelta,timezone
import struct
from pathlib import Path


def atom(stream, end, kind):
    while stream.tell() + 8 <= end:
        start = stream.tell()
        n, name = struct.unpack(">I4s", stream.read(8))
        if n == 1:
            n, = struct.unpack(">Q", stream.read(8))
        if n == 0:
            n = end - start
        if start + n < stream.tell() or start + n > end:
            break
        if name == kind:
            return start + n
        stream.seek(start + n)
    raise ValueError("missing or truncated atom")


def audio_clock(path):
    with path.open("rb") as f:
        end = atom(f, path.stat().st_size, b"moov")
        end = atom(f, end, b"mvhd")
        version = f.read(4)[0]
        fmt = {0: ">IIII", 1: ">QQIQ"}[version]
        if f.tell() + struct.calcsize(fmt) > end:
            raise ValueError("short header")
        created, _, rate, duration = struct.unpack(fmt, f.read(struct.calcsize(fmt)))
        if not created or not rate or not duration:
            raise ValueError("unknown clock or duration")
        return datetime(1904, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=created), duration / rate


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(2**20), b""):
            h.update(chunk)
    return h.hexdigest()


def sources(directory):
    return sorted(p for p in directory.iterdir()
                  if p.suffix.lower() in (".mp3", ".m4a", ".wav") and p.is_file() and not p.is_symlink())


def recognizer(model, device, batch, language):
    from faster_whisper import BatchedInferencePipeline, WhisperModel
    base = WhisperModel(model, device=device, compute_type="float16" if device == "cuda" else "int8",
                        local_files_only=True)
    pipeline = BatchedInferencePipeline(model=base)

    def run(path):
        segments, info = pipeline.transcribe(
            str(path), language=language, beam_size=3, batch_size=batch,
            vad_filter=True, vad_parameters={"min_silence_duration_ms": 550, "speech_pad_ms": 250},
            without_timestamps=False, word_timestamps=True, condition_on_previous_text=False,
        )
        rows = []
        for s in segments:
            if not s.text.strip() or s.end <= s.start:
                continue
            scores = [w.probability for w in (s.words or []) if w.word.strip()]
            rows.append({"start": round(s.start, 3), "end": round(s.end, 3),
                         "text": s.text.strip(), "logp": round(s.avg_logprob, 3),
                         "no_speech": round(s.no_speech_prob, 3),
                         "confidence": round(sum(scores)/len(scores), 3) if scores else None})
        return {"engine": "faster-whisper", "model": Path(model).name, "language": info.language,
                "duration": round(info.duration, 3), "segments": rows}
    return run


def save(folder, sha, result):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / (sha + ".private.json")
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False, encoding="utf-8") as f:
        json.dump(dict(result, sha256=sha), f, ensure_ascii=False)
    os.replace(f.name, path)


def shelve(path, meta):
    """Corrections are tied to one recogniser's text, so another recogniser never overwrites it."""
    label = re.sub(r"[^A-Za-z0-9.]+", "-", f'{meta.get("model", "unknown")}-{meta.get("language", "")}').strip("-")
    sha, n = path.name.split(".")[0], 1
    target = path.with_name(f"{sha}.{label}.private.json")
    while target.exists():
        n += 1
        target = path.with_name(f"{sha}.{label}-{n}.private.json")
    path.replace(target)
    return target


def process(directory, cache, model, device, batch, language):
    run = None
    for i, path in enumerate(sources(directory), 1):
        sha = digest(path)
        dest = cache / (sha + ".private.json")
        if dest.is_file():
            meta = json.loads(dest.read_text(encoding="utf-8"))
            if (meta["sha256"], meta["model"], meta["language"]) == (sha, Path(model).name, language):
                continue
            print(f"ASR {i:02}  earlier transcript kept as {shelve(dest, meta).name}", file=sys.stderr, flush=True)
        if not run:
            run = recognizer(model, device, batch, language)
        print(f"ASR {i:02}  {sha[:10]}  start", file=sys.stderr, flush=True)
        result = run(path)
        save(cache, sha, result)
        print(f"ASR {i:02}  {result['duration']}s  {len(result['segments'])} segments", file=sys.stderr, flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="tripnotes voice", description=__doc__)
    parser.add_argument("audio", type=Path, help="folder of recordings: MP3, M4A or WAV")
    parser.add_argument("cache", type=Path, help="transcript cache folder, keyed by each recording's SHA-256")
    parser.add_argument("--model", default="large-v3", help="faster-whisper model (default: large-v3)")
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cuda", help="default: cuda")
    parser.add_argument("--batch", type=int, default=16, help="batch size on cuda (default: 16)")
    parser.add_argument("--language", default="zh", help="spoken language code (default: zh)")
    args = parser.parse_args(argv)
    os.umask(0o077)
    process(args.audio, args.cache, args.model, args.device, args.batch, args.language)


if __name__ == "__main__":
    main()
