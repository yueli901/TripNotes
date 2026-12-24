"""Repeatable local production with a separate disposable work directory."""
import argparse
from contextlib import contextmanager, suppress
from datetime import datetime
import json
from pathlib import Path
import re
import shlex
import shutil
import sys
from uuid import uuid4


ACTIONS=("make","clean","prepare","render","reflow")
PATHS=("photos","audio","cache","models","punctuation","alignment","stills","insights","theme")


def settings(root):
    """A project's settings, with its paths as paths."""
    found=json.loads((root/"project.private.json").read_text(encoding="utf8"))["settings"]
    for key in PATHS:
        if found.get(key):
            found[key]=Path(found[key])
    return found


def latest(root):
    """The story a build from the prepared stills starts from: the one the last prepare wrote, when it is newer."""
    prepared,current=root/"work/stills/selection.private.json",root/"story.private.json"
    return prepared if prepared.exists() and prepared.stat().st_mtime_ns>current.stat().st_mtime_ns else current


def create(root,args):
    if not args.photos:
        raise ValueError("A reusable project needs --photos")
    root=root.resolve()
    settings={k:str(v.resolve()) if isinstance(v,Path) else v for k,v in vars(args).items()
              if k not in ("story","project","out","trip")}
    story=args.story.read_text(encoding="utf8") if args.story else "{}"
    json.loads(story)
    root.mkdir(mode=0o700,parents=True,exist_ok=False)
    (root/"project.private.json").write_text(json.dumps(dict(id=uuid4().hex,settings=settings),
                                             ensure_ascii=False,indent=2),encoding="utf8")
    (root/"story.private.json").write_text(story,encoding="utf8")
    for cmd in ("make","clean"):
        launcher=root/(cmd+".command")
        launch=shlex.join([sys.executable,"-B","-m","tripnotes",cmd])
        launcher.write_text('#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\nexec '+launch+' .\n',encoding="utf8")
        with suppress(OSError):
            # A Windows drive seen from WSL refuses permissions, and a project there is made from the command line.
            launcher.chmod(0o700)


@contextmanager
def locked(root):
    file=root/".running"
    with file.open("x"):
        try:
            yield
        finally:
            file.unlink()


def clear(work,token,only_scenes=False,validate_only=False):
    marker=work/".tripnotes"
    if work.is_symlink() or marker.is_symlink():
        raise ValueError("Refusing a linked workspace")
    if not work.exists():
        return
    if not marker.is_file() or marker.read_text()!=token:
        raise ValueError("Unrecognized workspace")
    for path in work.rglob("*"):
        name=path.relative_to(work).as_posix()
        if path.is_symlink():
            raise ValueError("Linked cache entry "+name)
        if path.name==".DS_Store" or name==".tripnotes":
            continue
        if path.is_dir() and (name in ("stills","scenes") or re.fullmatch(r"scenes/\d+_[\dT-]+|scenes/\d+_undated",name)):
            continue
        if path.is_file() and re.fullmatch(
                r"stills/(\d+\.jpg|photos\.private\.json|steps\.private\.json|features\.private\.npz|insights\.private\.json|contact\.jpg|selection\.private\.json"
                r"|clock\.private\.json|clock\.private\.npz)"
                r"|scenes/[^/]+/(\d+\.jpg|compare-\d+\.jpg|scene\.private\.json)",name):
            continue
        raise ValueError("Unexpected file in cache "+name)
    if validate_only:
        return
    if only_scenes:
        if (work/"scenes").exists():
            shutil.rmtree(work/"scenes")
    else:
        shutil.rmtree(work)


def tied(path):
    return json.loads(path.read_text(encoding="utf8")).get("sources")


def failures(proof):
    path=proof/"review.private.json"
    return json.loads(path.read_text(encoding="utf8"))["errors"] if path.is_file() else []


def adopt(story,edition):
    updated=story.with_name(".story-"+uuid4().hex[:10]+".private.json")
    shutil.copyfile(edition,updated)
    updated.replace(story)


def run(root,cmd,selection=None):
    root=root.resolve()
    info=json.loads((root/"project.private.json").read_text(encoding="utf8"))
    token=info["id"]
    if not re.fullmatch(r"[0-9a-f]{32}",token):
        raise ValueError("Invalid project identifier")
    work=root/"work"
    book=root/"book"
    kept=root/"draft"
    if selection and (cmd not in ("make","render","reflow") or work in selection.resolve().parents):
        raise ValueError("Use an external story file with make, render or reflow")
    settings=info["settings"]
    if not settings.get("photos") or settings.get("stills"):
        raise ValueError("Use original photographs for project builds")
    if any(d.is_symlink() or (d.exists() and not (d/"review.private.json").is_file()) for d in (book,kept)):
        raise ValueError("Unexpected output directory")
    for key in PATHS:
        if settings.get(key):
            value=Path(settings[key]).resolve()
            if value in (work,book) or work in value.parents or book in value.parents:
                raise ValueError("Keep source data outside work and book")
            settings[key]=value
    with locked(root):
        if cmd not in ACTIONS:
            raise ValueError("Unknown project command")
        if cmd in ("render","reflow"):
            if work.is_symlink() or (work/".tripnotes").read_text()!=token or not (work/"stills"/"photos.private.json").is_file():
                raise ValueError("Run prepare or make first")
            clear(work,token,only_scenes=True,validate_only=cmd=="reflow")
        else:
            clear(work,token)
            print("Work cache cleared. Transcripts, models and editions retained.",flush=True)
        if cmd=="clean":
            if (root/"store").is_dir():
                shutil.rmtree(root/"store")
            return
        from .book import build,prepare,write
        from .steps import Watch
        if cmd not in ("render","reflow"):
            work.mkdir(mode=0o700)
            (work/".tripnotes").write_text(token)
        draft=root/(".proof-"+uuid4().hex[:10])
        story=root/"story.private.json"
        last=next((d for d in (book/"record",root/"record") if (d/"assets.private.json").is_file()),None)
        args=argparse.Namespace(**settings,story=selection or story,out=draft,previous=last,store=root/"store",trip=root/"trip")
        if cmd=="prepare":
            edition=work/"stills"/"selection.private.json"
            from .store import Store
            write(edition,prepare(args,work/"stills",json.loads(story.read_text(encoding="utf8")),Watch(),store=Store(args.store))[1])
            if tied(edition)!=tied(story):
                adopt(story,edition)
            return
        edition=draft/"story.private.json"
        passed=False
        try:
            build(args,work=work,cached=cmd in ("render","reflow"),reflow=cmd=="reflow")
            passed=True
        finally:
            # The work cache counts the photographs anew, and a number read from its contact sheet has
            # to name the same photograph in the project's story, also when the proof did not pass.
            if edition.is_file() and (passed if selection else tied(edition)!=tied(story)):
                adopt(story,edition)
            if (passed or failures(draft)) and kept.exists():
                shutil.rmtree(kept)
            if failures(draft):
                draft.rename(kept)
                print("Draft with its failed checks marked",kept/"spreads.pdf",flush=True)
        previous=root/("book-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        if book.exists():
            book.rename(previous)
        try:
            draft.rename(book)
        except OSError:
            if previous.exists():
                previous.rename(book)
            raise
        if (root/"record").is_dir():
            # Earlier builds wrote the record beside the editions. Each edition now holds its own.
            shutil.rmtree(root/"record")
        print("Ready",book/"spreads.pdf",flush=True)


def main(argv=None):
    from .cli import COMMANDS
    argv=sys.argv[1:] if argv is None else list(argv)
    action=argv[0] if argv and argv[0] in ACTIONS else "make"
    parser=argparse.ArgumentParser(prog=f"tripnotes {action}",usage="%(prog)s [-h] PROJECT [--story STORY]",
                                   description=COMMANDS[action][2])
    parser.add_argument("action",choices=ACTIONS,help=argparse.SUPPRESS)
    parser.add_argument("project",type=Path,help="project folder created by 'tripnotes build --project'")
    parser.add_argument("--story",type=Path,help="edited story JSON to import (make, render and reflow)")
    args=parser.parse_args(argv)
    run(args.project,args.action,args.story)


if __name__ == "__main__":
    main()
