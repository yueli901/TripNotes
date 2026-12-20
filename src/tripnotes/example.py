"""Build the bundled Lisbon and Porto example book: one command after installation."""
import argparse
import importlib.util
from pathlib import Path

from .paths import model_dir

NAME = "lisboa-porto"
ROLLS = ("phone-a", "phone-b", "camera")


def locate(source):
    candidates = [source] if source else [Path(__file__).resolve().parents[2] / "examples" / NAME,
                                          Path.cwd() / "examples" / NAME]
    for folder in candidates:
        if (folder / "story.json").is_file():
            return folder
    raise FileNotFoundError(f"Example not found. Run inside a clone of the repository, or pass --source examples/{NAME}")


def destination(out):
    if out:
        return out
    path, n = Path("output") / NAME, 1
    while path.exists():
        n += 1
        path = Path("output") / f"{NAME}-{n}"
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(prog="tripnotes example", description=__doc__)
    parser.add_argument("--source", type=Path, help=f"example folder (default: examples/{NAME} in this checkout)")
    parser.add_argument("--out", type=Path, help=f"new output folder (default: output/{NAME}, numbered if taken)")
    parser.add_argument("--models", type=Path, default=model_dir(),
                        help="model folder (default: $TRIPNOTES_MODELS or ~/.cache/tripnotes/models)")
    parser.add_argument("--lite", action="store_true", help="no models: heuristics only, nothing downloaded")
    args = parser.parse_args(argv)
    source = locate(args.source)
    out = destination(args.out)
    build = ["--photos", str(source / "photos"), "--audio", str(source / "voice"),
             "--cache", str(source / "transcripts"), "--story", str(source / "story.json"),
             "--zone", "Europe/Lisbon", "--out", str(out), "--city", "Lisboa · Porto",
             "--title", "里斯本与波尔图", "--country", "Portugal"]
    for roll in ROLLS:
        build += ["--roll", roll]
    if args.lite:
        build.append("--lite")
    else:
        from .cli import models

        fetch = ["--dir", str(args.models), "--insights"]
        if importlib.util.find_spec("sherpa_onnx"):
            fetch.append("--punctuation")
            build += ["--punctuation", str(args.models / "punct.onnx")]
        else:
            print("Excerpts stay unpunctuated. For punctuation: pip install -e '.[punctuation]'", flush=True)
        models(fetch)
        build += ["--models", str(args.models), "--insights", str(args.models / "extra")]
    from .book import main as book

    book(build)
    print(f"\nBook: {out / 'album.pdf'}\nReader spreads: {out / 'spreads.pdf'}\nProofs: {out / 'review.html'}")


if __name__ == "__main__":
    main()
