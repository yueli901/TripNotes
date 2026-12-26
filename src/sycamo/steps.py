"""The steps of a build in the order they run, and the watch that times them.

Each step names the functions that do its work, what it reads, the fields it adds to the tables that
the steps pass on, the files that keep the evidence for its decisions, the numbers of the review that
score it, and the settings that switch it off or choose another way. A build notes for every step how
long it took and which fields it added, so that a declaration can be held against what a build did.

The tables are the rows (one for each photograph), the tracks (one for each recording), the stops,
the pages and the quotes (the excerpts on the pages). A file is named from the folder that holds it:
the edition, `stills/` and `scenes/` of the work folder, or `record/`. A run of digits is written #,
and the folder of one scene *. A score is a place in the review and the words that say what the number
counts.
"""
import json
import os
import re
import resource
import sys
from datetime import datetime, timezone
from time import perf_counter

STEPS = (
    dict(name="words", does="Reads the transcripts of the recordings and applies the corrections a person made",
         calls=("passages.load_tracks", "passages.trip_tracks", "words.correct"),
         reads=("recordings", "transcripts", "story"),
         adds=dict(tracks=("id", "path", "copies", "sha", "start", "timed", "duration", "rows", "cut", "excluded", "reason")),
         files=(), switch=(),
         scores=(("source_tracks", "recordings"), ("source_seconds", "seconds of sound"), ("segments", "pieces of transcript"),
                 ("excluded_tracks", "recordings left out of the book"), ("words.applied", "corrections applied"),
                 ("words.satisfied", "corrections the text already holds"), ("words.conflicts", "corrections without a place"),
                 ("words.unused", "corrections for a recording that is left out"), ("words.skipped", "pieces a person took out"))),
    dict(name="inventory", does="Lists the photographs of every device once, and puts them in the order of their times",
         calls=("rolls.inventory", "stills.listing", "store.Hashes"),
         reads=("photographs", "story"),
         adds=dict(rows=("roll", "name", "sha256", "sources", "device", "time", "local_time", "offset", "clock", "day", "number")),
         files=(), switch=("--roll", "--zone"),
         scores=(("photographs", "photographs"), ("repeated_files", "files found twice"),
                 ("times.original+digitized+zone", "with the time their device wrote"),
                 ("times.said", "with a time a person gave"), ("times.neighbours", "dated by the frames beside them"),
                 ("times.outlier", "with a time outside the trip"),
                 ("times.unplaced", "without a time"), ("times.unreadable", "unreadable"), ("geotagged", "with a position"),
                 ("store.hashes.found", "originals whose hash the project's store held"),
                 ("store.hashes.kept", "originals read and their hash kept in it"))),
    dict(name="clock", does="Gives a time to the frames of a camera whose clock was unset or wrong",
         calls=("clock.Recovery",),
         reads=("rows", "photographs", "models"),
         adds=dict(rows=("match", "span")),
         files=("stills/clock.private.json", "stills/clock.private.npz"), switch=("--disable clock", "--lite"),
         scores=(("times.offset", "times corrected by one clock error"),
                 ("times.copy+matched+spread+aligned", "times estimated from other photographs"),
                 ("store.clock.found", "likeness vectors taken from the project's store"),
                 ("store.clock.kept", "likeness vectors computed and kept in it"))),
    dict(name="scan", does="Reads every photograph, turns it upright, finds the people in it and saves a still",
         calls=("stills.scan", "review.contact_sheet"),
         reads=("photographs", "rows", "models", "story"),
         adds=dict(rows=("time", "clock", "day", "pixels", "gps", "rotation", "people", "width", "height", "ratio", "file",
                         "duplicate", "render_edge", "error")),
         files=("stills/#.jpg", "stills/photos.private.json", "stills/steps.private.json", "stills/features.private.npz", "stills/contact.jpg"),
         switch=("--lite", "--edge"),
         scores=(("rotations", "turned upright"), ("orientation_review", "orientations to check by eye"),
                 ("store.stills.found", "stills taken from the project's store"),
                 ("store.stills.kept", "stills made and kept in it"),
                 ("store.stills.new_days", "days with no still from the store"))),
    dict(name="record", does="Carries the choices of a person to the present numbering, and writes the trip record",
         calls=("record.carry", "record.fingerprint", "record.survey", "record.save"),
         reads=("story", "rows", "tracks"),
         adds={},
         files=("record/trip.private.json", "record/devices.private.json", "record/assets.private.json",
                "record/trails.private.json", "story.private.json", "rebuild.private.json"),
         switch=(),
         scores=(("lost_choices", "choices without their photograph or recording"),)),
    dict(name="posts", does="Reads what the travellers posted, and finds the day and the moment each post tells of",
         calls=("posts.read", "posts.state", "posts.place"),
         reads=("posts", "story", "rows"),
         adds={},
         files=("record/posts.private.json",),
         switch=("--disable recap",),
         scores=(("posts.received", "posts received"), ("posts.corrections", "of them corrections"),
                 ("posts.withdrawn", "posts withdrawn by their author"), ("posts.memos", "posts kept out of the book"),
                 ("posts.book", "posts with words for the book"), ("posts.photos", "photographs shown in posts"),
                 ("posts.missing", "of them not held by this build"))),
    dict(name="insights", does="Says what each photograph shows, how well it is made, how each face looks, which faces come back "
                               "and which member of the trip each face is",
         calls=("insight.inspect",),
         reads=("stills", "rows", "models", "story"),
         adds=dict(rows=("topics", "aesthetic", "kinds", "faces", "looks", "recurring", "members")),
         files=("stills/insights.private.json",), switch=("--insights", "--disable recognition"),
         scores=(("recurring_photos", "photographs in print with a face that comes back"),
                 ("members.marked", "faces a person marked"), ("members.strict", "faces taken for a member"),
                 ("members.loose", "faces taken loosely for a member"), ("members.unplaced", "marks on no face found"))),
    dict(name="selection", does="Groups the photographs into scenes and keeps one frame of each view",
         calls=("curate.select", "curate.cluster", "curate.reserve"),
         reads=("rows", "stills", "story"),
         adds=dict(rows=("scene", "boundary", "quality", "highlights", "human_share", "duplicate", "omitted", "backup", "feature")),
         files=("pairs.private.json",), switch=("--lite",),
         scores=(("scenes", "scenes"), ("duplicates", "set aside as a second frame of one view"),
                 ("omitted", "left out"), ("backup", "of them kept in reserve"))),
    dict(name="stops", does=("Finds the stops of each day from the photographs with a position, cuts each into the visits "
                             "its photographs show when an OpenStreetMap extract is at hand, and names them"),
         calls=("itinerary.survey", "visits.cut"),
         reads=("rows", "story", "place names", "OpenStreetMap extract", "originals"),
         adds=dict(rows=("stop",), stops=("day", "start", "end", "centre", "reach", "located", "timed", "proposals", "also",
                                          "name", "named", "choices", "evidence")),
         files=("stops.private.json",), switch=("--disable visits",),
         scores=(("stops.stops", "stops"), ("stops.names.person", "named by a person"),
                 ("stops.names.proposed", "named from the place names"),
                 ("stops.names.shown", "named by the place their photographs show"),
                 ("stops.names.street", "named by their street"), ("stops.names.district", "named by their district"),
                 ("stops.names.unnamed", "without a name"),
                 ("stops.photos_by_position", "photographs placed by position"),
                 ("stops.photos_by_time", "photographs placed by time"))),
    dict(name="mentions", does="Follows the places a recording names along the stops of its day",
         calls=("diary.compose", "mentions.follow"),
         reads=("tracks", "stops", "story"),
         adds={},
         files=("mentions.private.json",), switch=("--disable mentions",),
         scores=(("mentions.rows", "pieces of speech heard"), ("mentions.rows_told", "of them told at a stop"),
                 ("mentions.names", "place names heard"), ("mentions.on_thread", "of them on the route of the day"),
                 ("mentions.silent_stops", "stops nobody speaks of"),
                 ("mentions.excerpts", "excerpts beside a photograph of the stop they name"))),
    dict(name="sequence", does="Lays the photographs out as pages, and sets excerpts beside the photographs they belong to",
         calls=("sequence.sequence",),
         reads=("rows", "stills", "tracks", "story"),
         adds=dict(rows=("duplicate", "omitted", "feature", "beside"),
                   pages=("kind", "photos", "quotes", "day", "chapter", "theme", "city", "title", "latin", "opener", "dates"),
                   quotes=("time", "track", "start", "end", "text", "first", "stop", "score", "cues", "gap", "anchor", "topic",
                           "association", "place", "named", "after", "punctuation")),
         files=(), switch=("--minutes",),
         scores=(("pages", "pages"), ("images", "photographs in print"), ("people_in_print", "of them with people"),
                 ("multi_image_pages", "pages with several photographs"), ("excerpts", "excerpts beside photographs"),
                 ("characters", "characters in the excerpts"), ("captioned_photo_pages", "pages with photographs and an excerpt"),
                 ("rolls.mixed_pages", "pages with photographs of several devices"))),
    dict(name="itinerary", does="Opens the trip with its days and its map, and each day with a day page and its stops",
         calls=("itinerary.insert",),
         reads=("pages", "stops", "story"),
         adds=dict(pages=("rows", "stops", "elsewhere", "events", "place", "glyphs"), stops=("chapter", "order", "city")),
         files=(), switch=("--disable route",),
         scores=(("stops.trip_opened", "the trip has its opening pages"), ("stops.days_opened", "days with a day page"))),
    dict(name="diary", does="Prints every word of the recordings and of the posts after the photographs of the day it tells",
         calls=("diary.insert",),
         reads=("pages", "tracks", "posts", "story"),
         adds=dict(pages=("sheet", "events", "glyphs")),
         files=("diary.private.json",), switch=("--disable recap", "--punctuation"),
         scores=(("diary.days", "days with a diary"), ("diary.pages", "diary pages"), ("diary.entries", "passages"),
                 ("diary.characters", "characters"), ("diary.segments", "pieces of transcript in print"),
                 ("diary.placed_by_person", "of them placed by a person"),
                 ("diary.placed_by_recap", "of them placed by the day their recording tells"),
                 ("diary.notes", "posts in print"), ("diary.unprinted", "typed characters the type cannot set, such as emoji"))),
    dict(name="themes", does="Gives every chapter its colours and type",
         calls=("themes.attach",),
         reads=("pages", "story", "stills"),
         adds=dict(pages=("design",)),
         files=(), switch=("--theme",), scores=()),
    dict(name="doubts", does="Lists what the build is unsure of, and asks a person at most three questions a day",
         calls=("doubts.questions",),
         reads=("rows", "stops", "pages", "story"),
         adds={},
         files=("record/doubts.private.json",), switch=(),
         scores=(("doubts.found", "doubts"), ("doubts.asked", "questions for a person, three a day at most"),
                 ("doubts.kinds.night", "nights a camera's clock only guessed"),
                 ("doubts.kinds.unnamed", "stops printed without a name"),
                 ("doubts.kinds.upright", "printed photographs the model would turn but is unsure of"),
                 ("doubts.kinds.rival", "proposed names with another landmark as close"),
                 ("doubts.kinds.town", "stops that print the name of the town around them"),
                 ("doubts.kinds.proposed", "other proposed names"))),
    dict(name="board", does="Writes the board on which a person reviews the selection and answers the questions",
         calls=("contact.board",),
         reads=("rows", "stills", "story", "doubts"),
         adds={},
         files=("review.html",), switch=(), scores=()),
    dict(name="punctuation", does="Punctuates the excerpts",
         calls=("passages.punctuate",),
         reads=("pages", "tracks", "models"),
         adds=dict(quotes=("punctuation",)),
         files=(), switch=("--punctuation",), scores=()),
    dict(name="retime", does="Checks the bounds of each excerpt against a second pass over the sound",
         calls=("retime.apply_alignment",),
         reads=("pages", "tracks", "second-pass timings"),
         adds=dict(quotes=("match", "clip"), pages=("rejected_quotes",)),
         files=(), switch=("--alignment",),
         scores=(("rechecked", "excerpts checked against the second pass"), ("rejected_excerpts", "excerpts taken back"))),
    dict(name="develop", does="Develops each chosen photograph: tone, level and room for the people in it",
         calls=("press.faces", "develop.develop"),
         reads=("photographs", "rows", "stills", "story"),
         adds=dict(rows=("faces", "development", "reference_median")),
         files=("scenes/*/#.jpg", "scenes/*/compare-#.jpg", "scenes/*/scene.private.json"),
         switch=("--disable tone", "--disable level", "--disable zoom"),
         scores=(("developed", "photographs with a tone curve"), ("leveled", "straightened"),
                 ("enlarged", "enlarged for the people in them"), ("protected_boxes", "people and faces kept whole"),
                 ("profile_warnings", "colour profiles that could not be read"), ("cropped_people", "people cut by a frame"),
                 ("store.developed.found", "prints taken from the project's store"),
                 ("store.developed.kept", "prints developed and kept in it"))),
    dict(name="render", does="Sets the pages as a PDF, single and in spreads",
         calls=("museum.Catalogue", "press.Press", "press.spreads"),
         reads=("pages", "rows", "developed photographs"),
         adds=dict(rows=("placement", "crop"), pages=("composition", "gutter", "shared_grid", "extension", "frames")),
         files=("album.pdf", "spreads.pdf"), switch=("--style",),
         scores=(("image_frames", "picture frames in the PDF"), ("spreads", "spreads"))),
    dict(name="trace", does="Writes for each photograph what every step decided about it, where it stands in the book, "
                             "the keys of the story file that change each decision, and what changed since the last edition, "
                             "and puts it into the board",
         calls=("trace.trace", "contact.explain"),
         reads=("rows", "pages", "stops", "story", "carriers", "posts", "the trace of the last edition"),
         adds={},
         files=("record/trace.private.json",), switch=(),
         scores=(("traced.photographs", "photographs traced"), ("traced.changed", "photographs that changed since the last edition"),
                 ("traced.new", "photographs new since the last edition"), ("traced.gone", "photographs gone since the last edition"))),
    dict(name="checks", does="Checks the finished PDF against the pages, the photographs and the words",
         calls=("review.pdf_review", "review.check_spreads", "review.reject_sheet"),
         reads=("the PDF", "pages", "rows", "tracks"),
         adds={},
         files=("book.private.json", "review.private.json", "spread-#.jpg", "rejected.jpg"), switch=(),
         scores=(("errors", "checks that failed"), ("failed_pages", "pages with a failed check"),
                 ("max_spread_delta", "largest difference between a page and its half of a spread"),
                 ("files", "PDF and HTML files with a fingerprint"))),
    dict(name="proofs", does="Writes the viewer of each photograph before and after, or marks a proof that failed",
         calls=("proofs.compare", "proofs.mark"),
         reads=("rows", "developed photographs", "the review"),
         adds={},
         files=("adjustments.html",), switch=(), scores=()),
)


# Files that other commands write beside those of a build: the audit, and the story a prepare carried.
BESIDE = ("audit.html", "audit.private.json", "stills/selection.private.json")


FIELDS = {s["name"]: s["adds"].get("rows", ()) for s in STEPS}


class Watch:
    """Times the steps of one build, and notes the fields that each one adds to the tables."""

    def __init__(self):
        self.seconds = {s["name"]: 0.0 for s in STEPS}
        self.adds = {}
        self.seen = {}
        self.states = {}
        self.mark = perf_counter()

    def load(self, **tables):
        """The fields a table already holds when it is read from an earlier build are of no step."""
        for table, rows in tables.items():
            self.seen.setdefault(table, set()).update(k for r in rows for k in r)

    def lap(self, name, **tables):
        """The time since the last lap goes to this step, and so does every field not seen before. The
        fields that the step declares for the photographs are kept as the step left them at its first lap
        with them, since a step that laps again does so after the work of a later one, as the inventory
        does after the clock."""
        self.seconds[name] += perf_counter() - self.mark
        for table, rows in tables.items():
            seen = self.seen.setdefault(table, set())
            new = {k for r in rows for k in r} - seen
            if new:
                self.adds.setdefault(name, {}).setdefault(table, set()).update(new)
                seen |= new
        fields = FIELDS.get(name)
        if fields and tables.get("rows") and name not in self.states:
            self.states[name] = {r["sha256"]: json.loads(json.dumps({k: r[k] for k in fields if k in r}, default=str))
                                 for r in tables["rows"] if "sha256" in r}
        self.mark = perf_counter()

    def report(self, kind):
        """The cost of the build, and its steps with their seconds and the fields they added."""
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        cores = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count()
        steps = [dict(name=n, seconds=round(s, 1), adds={t: sorted(k) for t, k in self.adds.get(n, {}).items()})
                 for n, s in self.seconds.items()]
        return dict(kind=kind, finished=datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                    seconds=round(sum(self.seconds.values()), 1), peak_memory=peak, cores=cores), steps


def pattern(name):
    return re.sub(r"^scenes/[^/]+/", "scenes/*/", re.sub(r"\d+", "#", name))


def undeclared(review, tables=(), files=()):
    """What a build did that no step declares: fields added, fields held, files written and numbers of the review."""
    by_name = {s["name"]: s for s in STEPS}
    found = [f'{s["name"]} adds {table}.{key}' for s in review.get("steps", []) for table, keys in s["adds"].items()
             for key in keys if key not in by_name[s["name"]]["adds"].get(table, ())]
    for table, rows in dict(tables).items():
        known = {k for s in STEPS for k in s["adds"].get(table, ())}
        found += [f"{table}.{key}" for key in sorted({k for r in rows for k in r} - known)]
    written = {f for s in STEPS for f in s["files"]}
    found += sorted({f"file {pattern(f)}" for f in files if pattern(f) not in written})
    scored = {path.split(".")[0] for s in STEPS for path, _ in s["scores"]} | {"build", "steps"}
    return found + [f"review.{key}" for key in review if key not in scored]
