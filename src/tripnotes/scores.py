"""Print the scorecard of a project or of one edition: every step of the build with its time and its
numbers, the budget of a small machine, the measures of the product, and anything the build did that
no step declares."""
import argparse
import json
from pathlib import Path

from .steps import BESIDE, STEPS, undeclared

BUDGET = "a machine with 4 cores, 8 GB of memory and no GPU"
CORES, MEMORY = 4, 8 * 2**30
UNMEASURED = "not measured"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def value(review, path):
    """The number at a place in the review. `a.b+c` adds two entries of a, and a tally holds 0 for a key it lacks."""
    *way, last = path.split(".")
    node = review
    for key in way:
        node = node.get(key)
        if node is None:
            return None
    tally = node is not review and all(isinstance(v, (int, float)) for v in node.values())
    found = [node[k] for k in last.split("+") if k in node]
    if "+" in last or (tally and not found):
        return sum(found)
    return found[0] if found else None


def shown(v):
    if v is None:
        return "-"
    if isinstance(v, bool):
        return "yes" if v else "no"
    return f"{len(v) if isinstance(v, (list, dict)) else v:,}"


def span(seconds):
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s" if minutes else f"{seconds:.1f} s"


def cost(build, budget=False):
    found = f'{span(build["seconds"])}, {build["peak_memory"] / 2**30:.1f} GB at peak, {build["cores"]} cores'
    return found + (", not on the budget machine" if budget and (build["cores"] > CORES or build["peak_memory"] > MEMORY) else "")


def held(edition, work, record):
    """The tables and the files of an edition, for the check against the declarations."""
    book = read(edition / "book.private.json")
    tables = dict(rows=book["photos"], tracks=book["tracks"], pages=book["pages"],
                  quotes=[q for p in book["pages"] for q in p["quotes"]])
    if (edition / "stops.private.json").is_file():
        tables["stops"] = read(edition / "stops.private.json")
    files = [p.relative_to(edition).as_posix() for p in edition.rglob("*") if p.is_file()]
    if work != edition:
        files += [p.relative_to(work).as_posix() for d in ("stills", "scenes") for p in (work / d).rglob("*") if p.is_file()]
        if not (edition / "record").is_dir():
            files += ["record/" + p.name for p in record.glob("*") if p.is_file()]
    return tables, [f for f in files if f not in BESIDE]


def card(folder):
    """The lines of the scorecard, and what the build did that no step declares."""
    project = (folder / "project.private.json").is_file()
    edition = folder / "book" if project else folder
    review = read(edition / "review.private.json")
    if "steps" not in review:
        raise ValueError("This edition was made before a build kept its steps. Build it again.")
    build = review["build"]
    lines = [f"Scorecard   {edition}",
             f'Built       {build["finished"][:16].replace("T", " ")} UTC, {build["kind"]} build, {cost(build)}',
             f'Checks      {"passed" if not review["errors"] else str(len(review["errors"])) + " failed"}']
    proofs = [review]
    if project:
        draft = folder / "draft" / "review.private.json"
        if draft.is_file():
            n = len(read(draft)["errors"])
            lines.append(f'Draft       {folder / "draft"}, a later proof with {n} failed {"check" if n == 1 else "checks"}')
        proofs += [read(p) for p in [draft, *folder.glob("book-*/review.private.json")] if p.is_file()]
    took = {s["name"]: s["seconds"] for s in review["steps"]}
    for number, step in enumerate(STEPS, 1):
        ran = f'{took[step["name"]]:.1f} s' if step["name"] in took else "not run in this build"
        lines += ["", f'{number:2}  {step["name"]}  ·  {ran}', f'    {step["does"]}']
        lines += [f"      {label:<58}{shown(value(review, path)):>10}" for path, label in step["scores"]] or ["      no score yet"]
        for label, items in (("evidence", step["files"]), ("switch", step["switch"])):
            if items:
                lines.append(f'      {label}: {", ".join(items)}')
    timed = sorted((p for p in proofs if "build" in p), key=lambda p: p["build"]["finished"])
    cold = [p for p in timed if p["build"]["kind"] == "cold"]
    # After an edit a build reads something else than the build before it, so its revision differs.
    edited = [p for before, p in zip(timed, timed[1:])
              if None not in (before["build"].get("revision"), p["build"].get("revision"))
              and p["build"]["revision"] != before["build"]["revision"]]
    again = [p for p in edited if p["build"]["kind"] in ("render", "reflow")
             or (p["build"]["kind"] == "warm" and not value(p, "store.stills.new_days"))]
    added = [p for p in timed if p["build"]["kind"] == "warm" and value(p, "store.stills.new_days") == 1]
    lines += ["", f"Budget, for {BUDGET}",
              f'      {"cold build, 60 min at most for 1,100 photographs":<58}'
              + (f'{cold[-1]["photographs"]:,} photographs, {cost(cold[-1]["build"], True)}' if cold else UNMEASURED),
              f'      {"rebuild after one edit":<58}' + (cost(again[-1]["build"], True) if again else UNMEASURED),
              f'      {"speech, minutes of work for an hour of sound":<58}{UNMEASURED}',
              f'      {"one added day, 10 min at most":<58}' + (cost(added[-1]["build"], True) if added else UNMEASURED),
              "", "Product",
              f'      {"extra effort for a travel day, 2 min at most":<58}{UNMEASURED}',
              f'      {"work by hand after the trip, 15 min at most":<58}{UNMEASURED}',
              f'      {"pages kept as they were made, 90% at least":<58}{UNMEASURED}']
    odd = undeclared(review, *held(edition, folder / "work" if project else folder, folder / "record"))
    lines += ["", "Declarations", "      every field, file and number of this build is declared by a step" if not odd
              else "      no step declares:"] + [f"        {item}" for item in odd]
    return lines, odd


def main(argv=None):
    parser = argparse.ArgumentParser(prog="tripnotes scorecard", description=__doc__)
    parser.add_argument("folder", type=Path, help="project folder, or the output folder of one build")
    lines, odd = card(parser.parse_args(argv).folder)
    print("\n".join(lines))
    if odd:
        raise ValueError(f"{len(odd)} fields, files or numbers that no step declares")


if __name__ == "__main__":
    main()
