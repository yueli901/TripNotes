"""The sycamo command. Each sub-command hands its arguments to one pipeline module."""
import argparse
import os
import sys
from importlib import import_module
from pathlib import Path

from . import __version__
from .paths import model_dir

COMMANDS = {
    "example": ("example", [], "Build the bundled example book (downloads models on first use)."),
    "build": ("book", [], "Build a book from a photo folder, optionally with transcripts."),
    "rebuild": ("book", ["rebuild"], "Replay a saved edition into a new folder."),
    "make": ("project", ["make"], "Rebuild a project from its originals."),
    "prepare": ("project", ["prepare"], "Scan and pre-select a project without composing pages."),
    "render": ("project", ["render"], "Re-select, develop and compose, reusing the prepared stills."),
    "reflow": ("project", ["reflow"], "Lay out again with a new theme or text, reusing developed photos."),
    "clean": ("project", ["clean"], "Delete a project's work cache. Editions are kept."),
    "post": ("posts", [], "Keep posts from the travellers of a project: typed words and the photos they show."),
    "serve": ("serve", [], "Serve a household's trips to its devices on a private network: photos in, days and the book out."),
    "day": ("day", [], "Make one day of a project: its moments, best photographs, posters and 3:4 pictures for a post."),
    "live": ("looks", [], "Make a made day's share in one look a set of Live Photos, as the carousel's own pictures are (extra: video)."),
    "reel": ("reels", [], "Make a made day's share one movie in its order and look, 3:4 for a post or 9:16 for a story (extra: video)."),
    "sample": ("sample", [], "Proof chosen photo ranges through the full engine."),
    "audit": ("audit", [], "Write book/audit.html: sources, swaps, similar pairs and excerpts."),
    "scorecard": ("scores", [], "Print every score of a project or an edition, step by step, with the budget and the product measures."),
    "adjustments": ("proofs", [], "Rewrite book/adjustments.html, the per-photo before/after viewer."),
    "palette": ("palette", [], "Suggest a theme from prepared stills."),
    "models": (None, [], "Download and verify model weights."),
    "places": ("places", [], "Fetch the place names of one country, used to name the stops of a day."),
    "voice": ("voice", [], "Transcribe recordings into a content-addressed cache (extra: voice)."),
    "retime": ("retime", [], "Second-pass timing of chosen excerpts (extra: voice)."),
    "windows": ("windows", [], "Extract or locate short audio windows for a remote GPU (extra: voice)."),
    "frames": ("video", [], "Save the sharpest frame of each scene of a roll's video clips as photographs (extra: video)."),
    "lines": ("editor", ["lines"], "Search transcript lines and print their range ids."),
    "detail": ("editor", ["detail"], "Contact sheet of chosen photo numbers."),
}


def models(argv):
    parser = argparse.ArgumentParser(prog="sycamo models", description="Download and verify model weights.")
    parser.add_argument("--dir", type=Path, default=model_dir(),
                        help="target folder (default: $SYCAMO_MODELS or ~/.cache/sycamo/models)")
    parser.add_argument("--insights", action="store_true", help="also fetch CLIP, LAION aesthetic, YuNet, SFace and the expression model")
    parser.add_argument("--punctuation", action="store_true", help="also fetch the CT-Transformer punctuation model")
    parser.add_argument("--all", action="store_true", help="fetch every optional model")
    args = parser.parse_args(argv)
    from .vision import WEIGHTS, weights

    for name in WEIGHTS:
        print("ok", weights(args.dir, name, True), flush=True)
    if args.insights or args.all:
        from .insight import models as extra

        for path in extra(args.dir / "extra", True).values():
            print("ok", path, flush=True)
    if args.punctuation or args.all:
        from .fetch_punctuation import fetch

        fetch(args.dir)
        print("ok", args.dir / "punct.onnx", flush=True)


def usage():
    width = max(map(len, COMMANDS))
    lines = [f"sycamo {__version__}", "", "usage: sycamo <command> [options]", "", "commands:"]
    lines += [f"  {name:<{width}}  {summary}" for name, (_, _, summary) in COMMANDS.items()]
    lines += ["", "Run 'sycamo <command> --help' for the options of one command."]
    return "\n".join(lines)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(usage())
        return
    if argv[0] in ("-V", "--version"):
        print(__version__)
        return
    name, rest = argv[0], argv[1:]
    if name not in COMMANDS:
        sys.exit(f"sycamo: unknown command '{name}'\n\n{usage()}")
    module, prefix, _ = COMMANDS[name]
    if module is None:
        models(rest)
        return
    try:
        import_module(f".{module}", __package__).main(prefix + rest)
    except (ValueError, FileNotFoundError, FileExistsError) as err:
        if os.environ.get("SYCAMO_DEBUG"):
            raise
        sys.exit(f"sycamo {name}: {err}")


if __name__ == "__main__":
    main()
