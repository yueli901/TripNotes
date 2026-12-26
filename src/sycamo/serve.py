"""The household service: the travellers' devices send it a trip's photographs, posts and choices, and it
makes the days and the book when asked, one job at a time. Once a prepare has read the photographs sent, it
makes every day that has none yet or was made from another scan or story. Otherwise it only listens.

`sycamo serve ROOT` listens on the address that ROOT/settings.private.json names, an address of a
private network, and answers only peers inside that network's range and devices that show a token it
gave them. The network encrypts its own traffic, so plain HTTP is enough inside it. `--add-device NAME`
prints a new device's token once and keeps only its SHA-256, and `--remove-device NAME` withdraws it.

ROOT holds settings.private.json, devices.private.json, jobs/ and one folder for each trip under trips/:
trip.json (its title, city and time zone), story.json (the story its project starts from), photos/DEVICE/
(the originals as their devices sent them), files.json (their names, SHA-256, sizes and times of arrival)
and project/, the engine's project, made by the trip's first prepare. Each job is the engine run as a
command of its own, and records its command, times, peak memory and exit code beside its log.

With `accounts` true in its settings the service keeps people, as accounts.py describes, and listens on this
computer's own address behind a proxy that gives HTTPS, or inside the private network. Each trip then answers
only its people, in the role each holds, and each person's devices keep their originals apart.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import itertools
import json
import os
from pathlib import Path
from queue import PriorityQueue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import uuid4

from . import accounts as A

# The range from which a tailnet gives its addresses, the shared address space of RFC 6598.
TAILNET = ipaddress.ip_network("100.64.0.0/10")
# This computer's own addresses, where a proxy in front of the service reaches it.
LOOPBACK = ipaddress.ip_network("127.0.0.0/8")
TRIP = re.compile(r"[a-z0-9-]{1,40}")
SHA = re.compile(r"[0-9a-f]{64}")
# What a day read of the story, as its record names it.
TOLD = re.compile(r"[0-9a-f]{16}")
DATE = re.compile(r"\d{4}-\d\d-\d\d")
DEVICE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
# The folder beside the devices' folders that holds the frames of a trip's clips, which no device takes as its name.
FRAMES = "frames"
JOB = re.compile(r"[0-9a-f]{12}")
OUTPUT = re.compile(r"day\.private\.json|(picks|food|carousel)/\d{2}\.jpg|posters/[a-z0-9-]+\.jpg|video/day\.mp4|video/reel-(3x4|9x16)-[0-9a-f]{8}\.mp4|live/\d{2}\.mov"
                    r"|looks/[a-z0-9-]+/\d{2}\.jpg|looks/[a-z0-9-]+/live/\d{2}\.mov|small/(carousel/\d{2}|posters/[a-z0-9-]+|looks/[a-z0-9-]+/\d{2}|passed/\d{1,6})\.jpg")
# A device's choice for a day's share names a page of the carousel by its id: the SHA-256 of its photograph, route or food.
PAGE = re.compile(r"[0-9a-f]{64}|route|food")
# A choice saved before pages had ids named them by file.
FILED = re.compile(r"carousel/\d{2}\.jpg")
# A picture of a share, as a movie of it names them: a cover or a page of a look, the carousel's too.
SHARED = re.compile(r"posters/[a-z0-9-]+\.jpg|carousel/\d{2}\.jpg|looks/[a-z0-9-]+/\d{2}\.jpg")
BOOK = ("album.pdf", "spreads.pdf", "review.html", "adjustments.html")
TYPES = {".json": "application/json", ".jpg": "image/jpeg", ".pdf": "application/pdf", ".html": "text/html; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".mp4": "video/mp4",
         ".mov": "video/quicktime"}
# The largest original a device may send, and the largest story or post.
LIMIT, WORDS = 2 << 30, 64 << 20
COOKIE = "sycamo"
WEB = Path(__file__).parent / "web"
# A person mistypes a code a few times. Ten codes that are not codes in ten minutes from one address leave someone
# guessing a pairing code, ten letters of thirty-one that last ten minutes, over a billion years.
TRIES, WAIT = 10, 600
# An invite or a computer's grant lasts at most a month, and an invite lets in at most a trip's party, so that a
# link that leaks lets few in and not for long.
MOST_DAYS, MOST_USES = 30, 20
WITHHELD = "an original was withdrawn from the trip since this was made: it is being made again without it"
SAVE = """<script>
(()=>{const b=document.getElementById("save");b.textContent="保存到服务";
b.onclick=async()=>{story.keep=[...keep];const r=await fetch(location.pathname.replace(/\\/book\\/review\\.html$/,"/story"),
{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(story)});
b.textContent=r.ok?"已保存，下次制作生效":"没有保存上（"+r.status+"）";};})();
</script>"""


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read(path, default=None):
    return json.loads(path.read_text(encoding="utf8")) if path.is_file() else default


def write(path, value):
    """A JSON file written whole or not at all."""
    temp = path.with_name("." + path.name + "-" + uuid4().hex[:8])
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    temp.replace(path)


def add_device(root, name):
    """A new device's token, kept only as its SHA-256."""
    if not DEVICE.fullmatch(name):
        raise ValueError("A device name is a letter or digit, then letters, digits, dots, dashes or underscores, at most 40")
    root.mkdir(parents=True, exist_ok=True)
    devices = read(root / "devices.private.json", {})
    if name in devices:
        raise ValueError(f"There is a device named {name}. Remove it first")
    token = secrets.token_urlsafe(32)
    devices[name] = dict(sha256=A.digest(token), added=now())
    write(root / "devices.private.json", devices)
    return token


def remove_device(root, name):
    devices = read(root / "devices.private.json", {})
    if devices.pop(name, None) is None:
        raise ValueError(f"No device named {name}")
    write(root / "devices.private.json", devices)


def named(name):
    """A name a device may give an original: one name, no folder, not hidden."""
    if not name or len(name) > 200 or name != Path(name).name or name.startswith(".") or any(c in name for c in "\\/:\0"):
        raise Refused(400, "a file needs a plain name")
    return name


def peak(usage):
    """The peak memory of a finished job in kilobytes, from its own resource usage, which macOS counts in bytes."""
    return usage.ru_maxrss // 1024 if sys.platform == "darwin" else usage.ru_maxrss


class Jobs:
    """The jobs of the service, run one at a time in the order they were asked for. The days a prepare leaves
    to make wait behind every job asked for, so a prepare asked for meanwhile goes first and they read its scan."""

    def __init__(self, root, settings, marks=None):
        self.root, self.settings = root, settings
        # The lock under which a trip's files.json and withdrawn.json are written, the service's own.
        self.marks = marks or threading.Lock()
        self.folder = root / "jobs"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.queue, self.order = PriorityQueue(), itertools.count()
        # The trip of the job running. A story is written under the lock, so no job starts while one is.
        self.lock, self.active = threading.Lock(), None
        for path in self.folder.glob("*.json"):
            job = read(path)
            if isinstance(job, dict) and job.get("state") in ("queued", "running"):
                write(path, dict(job, state="failed", error="the service stopped before the job finished", finished=now()))
        threading.Thread(target=self.work, daemon=True).start()

    def add(self, trip, kind, options=None, body=None, behind=False):
        job = dict(id=uuid4().hex[:12], trip=trip, kind=kind, options=options or {}, state="queued", asked=now())
        if body is not None:
            write(self.folder / f"{job['id']}.input.json", body)
        write(self.folder / f"{job['id']}.json", job)
        self.queue.put((behind, next(self.order), job["id"]))
        return job

    def get(self, name):
        return read(self.folder / f"{name}.json") if JOB.fullmatch(name) else None

    def recent(self, trip=None, most=30):
        found = [j for j in (read(p) for p in self.folder.glob("*.json") if JOB.fullmatch(p.stem)) if j and (not trip or j["trip"] == trip)]
        return sorted(found, key=lambda j: j["asked"], reverse=True)[:most]

    def work(self):
        while True:
            self.run(self.queue.get()[2])

    def follow(self, prepare):
        """Queue the days a prepare leaves to make: each date of its scan without a day, and each day made from
        another scan or story than the trip holds now. A day made before keeps its switches, and a new one takes
        those of the day made last."""
        trip = prepare["trip"]
        found = detail(self.root / "trips" / trip, [])
        waiting = {j["options"].get("date") for j in self.recent(trip, None) if j["kind"] == "day" and j["state"] == "queued"}
        last = max(found["days"].values(), key=lambda d: d["made"], default=None)
        for date in found["dates"]:
            like = found["days"].get(date) or last
            if date not in waiting and due(found, date):
                self.add(trip, "day", dict(date=date, off=like["off"] if like else [], on=like["on"] if like else [],
                                           follows=prepare["id"]), behind=True)

    def run(self, name):
        path, log = self.folder / f"{name}.json", self.folder / f"{name}.log"
        begun = datetime.now(timezone.utc)
        job = dict(read(path), state="running", started=now())
        with self.lock:
            self.active = job["trip"]
        write(path, job)
        try:
            if "follows" in job["options"] and not due(detail(self.root / "trips" / job["trip"], []), job["options"]["date"]):
                # A job asked for since made the day from the scan and story the trip holds.
                job.update(state="done", skipped="the day was made since")
            else:
                with log.open("w", encoding="utf8") as out:
                    if job["kind"] == "prepare":
                        prune(self.root / "trips" / job["trip"], self.marks)
                    # The frames of the clips go before the prepare, which takes them as one more roll. When they
                    # cannot be saved, the prepare takes those saved before, if any.
                    clips = self.frames(job) if job["kind"] == "prepare" else None
                    if clips:
                        job["frames"] = dict(command=clips)
                        write(path, job)
                        job["frames"].update(self.step(clips, out))
                    command = self.command(job)
                    job["command"] = command
                    write(path, job)
                    job.update(self.step(command, out))
                job["state"] = "done" if job["exit"] == 0 else "failed"
                if job["kind"] == "post" and job["exit"] == 0:
                    job["receipts"] = [json.loads(line) for line in log.read_text(encoding="utf8").splitlines() if line.startswith("{")]
        except Exception as err:
            job.update(state="failed", error=str(err))
        with self.lock:
            self.active = None
        job["finished"] = now()
        write(path, job)
        if job["kind"] == "prepare" and job["state"] == "done":
            settle(self.root / "trips" / job["trip"], self.marks, begun)
        if job["kind"] == "prepare" and job["state"] == "done" and self.settings.get("days", True):
            try:
                self.follow(job)
            except Exception as err:
                write(path, dict(job, follow=str(err)))

    def step(self, command, out):
        """Run one command of the engine with its output into out, and say how it went: its exit code, its
        seconds and its peak memory."""
        prefix = (["taskset", "-c", self.settings["cores"]] if self.settings.get("cores") and shutil.which("taskset") else [])
        started = time.monotonic()
        child = subprocess.Popen(prefix + [self.settings.get("python") or sys.executable, "-m", "sycamo"] + command,
                                 stdout=out, stderr=subprocess.STDOUT, cwd=self.root)
        _, status, usage = os.wait4(child.pid, 0)
        child.returncode = code = os.waitstatus_to_exitcode(status)
        return dict(exit=code, seconds=round(time.monotonic() - started, 2), peak_kb=peak(usage))

    def devices(self, trip):
        """The folders of the devices that have sent a trip originals."""
        photos = self.root / "trips" / trip / "photos"
        return sorted(d.name for d in photos.iterdir() if d.is_dir() and DEVICE.fullmatch(d.name) and d.name != FRAMES) if photos.is_dir() else []

    def frames(self, job):
        """The command that saves the frames of the clips the trip's devices sent, or None when they sent none."""
        from .video import MOVIES
        photos, devices = self.root / "trips" / job["trip"] / "photos", self.devices(job["trip"])
        if not any(p.suffix.lower() in MOVIES for d in devices for p in (photos / d).iterdir()):
            return None
        command = ["frames", str(photos), "--out", str(photos / FRAMES)]
        for d in devices:
            command += ["--roll", d]
        return command + (["--lite"] if self.settings.get("lite") else ["--models", self.settings["models"]] if self.settings.get("models") else [])

    def command(self, job):
        """The engine's command for a job, with the trip's devices that sent photographs as its rolls, and the
        frames of its clips as one more."""
        folder = self.root / "trips" / job["trip"]
        project, options = folder / "project", job["options"]
        if job["kind"] == "prepare":
            from .stills import FORMATS
            photos = folder / "photos"
            devices = [d for d in self.devices(job["trip"]) if any(p.suffix.lower() in FORMATS for p in (photos / d).iterdir())]
            if any(e.get("frames") for e in read(photos / FRAMES / "frames.private.json", [])):
                devices.append(FRAMES)
            if not devices:
                raise ValueError("The trip has no photographs yet")
            if (project / "project.private.json").is_file():
                info = read(project / "project.private.json")
                if info["settings"].get("roll") != devices:
                    info["settings"]["roll"] = devices
                    write(project / "project.private.json", info)
                return ["prepare", str(project)]
            trip = read(folder / "trip.json")
            command = ["build", "--photos", str(folder / "photos"), "--story", str(folder / "story.json"), "--project", str(project),
                       "--prepare", "--title", trip["title"], "--city", trip["city"]]
            for d in devices:
                command += ["--roll", d]
            for key in ("zone", "country"):
                command += [f"--{key}", trip[key]] if trip.get(key) else []
            command += ["--lite"] if self.settings.get("lite") else ["--models", self.settings["models"]] if self.settings.get("models") else []
            command += ["--insights", self.settings["insights"]] if self.settings.get("insights") and not self.settings.get("lite") else []
            for rule in self.settings.get("disable", []):
                command += ["--disable", rule]
            return command
        if not (project / "project.private.json").is_file():
            raise ValueError("Prepare the trip first")
        if job["kind"] == "make":
            return ["make", str(project)]
        if job["kind"] == "day":
            command = ["day", str(project), options["date"]]
            for rule in options.get("off", []):
                command += ["--disable", rule]
            for rule in options.get("on", []):
                command += ["--enable", rule]
            return command
        if job["kind"] == "live":
            return ["live", str(project), options["date"], options["look"]]
        if job["kind"] == "reel":
            return ["reel", str(project), options["date"], "--shape", options["shape"], *options["pictures"]]
        if job["kind"] == "post":
            return ["post", str(project), str(self.folder / f"{job['id']}.input.json")]
        raise ValueError(f"Unknown job {job['kind']}")


class Handler(BaseHTTPRequestHandler):
    server_version = "sycamo"

    def do_GET(self):
        self.answer("GET")

    def do_HEAD(self):
        self.answer("HEAD")

    def do_POST(self):
        self.answer("POST")

    def do_PUT(self):
        self.answer("PUT")

    def answer(self, method):
        self.consumed = False
        try:
            if ipaddress.ip_address(self.client_address[0]) not in self.server.allowed:
                raise Refused(403, "outside the private network")
            split = urlsplit(self.path)
            parts = [unquote(p) for p in split.path.split("/") if p]
            query = {k: v[-1] for k, v in parse_qs(split.query).items()}
            if method == "GET" and len(parts) <= 1 and (not parts or parts[0] in ("app.js", "app.css")):
                return self.send(WEB / (parts[0] if parts else "index.html"))
            self.device, self.grant = A.lookup(self.server.root, self.token())
            # With accounts a device belongs to a person, and one made without one reaches nothing.
            if self.server.accounts and self.device and not self.grant.get("person"):
                self.device, self.grant = None, None
            self.person = self.grant.get("person") if self.grant else None
            if parts == ["v1", "session"] and method == "POST":
                return self.session()
            if self.server.accounts and parts in (["v1", "join"], ["v1", "pair"]) and method == "POST":
                return self.enter(parts[1])
            if not self.device:
                raise Refused(401, "a device token is needed")
            if parts[:1] != ["v1"]:
                raise Refused(404, "no such page")
            if self.grant.get("scope") == "upload" and not self.within(method, parts[1:]):
                raise Refused(403, "this device may only send originals to one trip")
            self.route(method, parts[1:], query)
        except Refused as err:
            if err.status != 403:
                self.drain()
            self.reply(err.status, dict(error=err.message))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as err:
            self.log_error("failed: %r", err)
            self.reply(500, dict(error="the service failed"))

    def token(self):
        given = self.headers.get("Authorization", "")
        if given.startswith("Bearer "):
            return given[7:].strip()
        for part in self.headers.get("Cookie", "").split(";"):
            key, _, value = part.strip().partition("=")
            if key == COOKIE:
                return value
        return None

    def session(self):
        token = self.body().get("token", "")
        name, grant = A.lookup(self.server.root, token) if isinstance(token, str) else (None, None)
        if not name or self.server.accounts and not grant.get("person"):
            raise Refused(401, "that token is not a device's")
        self.reply(200, dict(device=name), cookie=self.cookie(token))

    def cookie(self, token):
        """The cookie that keeps a browser's token, Secure too where a proxy in front gives HTTPS."""
        return (f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000"
                + ("; Secure" if self.server.settings.get("secure") else ""))

    def client(self):
        """The address a request came from: the one a proxy on this computer names, else the peer's own."""
        peer, named = self.client_address[0], self.headers.get("X-Forwarded-For")
        return named.split(",")[-1].strip() if named and ipaddress.ip_address(peer) in LOOPBACK else peer

    def tries(self):
        """Refuse any code from an address that gave TRIES codes that were not codes within WAIT seconds."""
        at = time.monotonic()
        with self.server.lock:
            self.server.misses = {k: [t for t in v if at - t < WAIT] for k, v in self.server.misses.items() if at - v[-1] < WAIT}
            if len(self.server.misses.get(self.client(), [])) >= TRIES:
                raise Refused(429, "too many codes that were not codes: try again in ten minutes")

    def missed(self):
        with self.server.lock:
            self.server.misses.setdefault(self.client(), []).append(time.monotonic())

    def enter(self, what):
        """A person comes in: by an invite, as someone new or, signed in, with the account they have, or by a
        pairing code that another of their devices made. A browser keeps the new device's token as its cookie,
        and a phone or a computer is given it."""
        given = self.body()
        code = given.get("code")
        if not isinstance(code, str) or not 0 < len(code) <= 100:
            raise Refused(400, "code is the code you were given")
        self.tries()
        root = self.server.root
        try:
            if what == "pair":
                made = A.pair(root, code)
            else:
                person = self.person if self.grant and self.grant.get("scope", "all") == "all" else None
                name, kind = given.get("name"), given.get("kind", "browser")
                if kind not in A.KINDS:
                    raise Refused(400, "kind is browser, phone or computer")
                if not person and not (isinstance(name, str) and 0 < len(name.strip()) <= 60 and name.isprintable()):
                    raise Refused(400, "name is how the trips you join know you, at most 60 letters")
                made = dict(A.join(root, code, None if person else name.strip(), kind, person,
                                   lambda trip, who, role: admit(root, trip, who, role)), kind=kind)
        except LookupError as err:
            self.missed()
            raise Refused(404, str(err)) from None
        except ValueError as err:
            raise Refused(409, str(err)) from None
        token = made.pop("token", None)
        if token and made["kind"] == "browser":
            return self.reply(200, made, cookie=self.cookie(token))
        self.reply(200, dict(made, token=token) if token else made)

    def within(self, method, parts):
        """Whether a device held to sending originals to one trip may make a call: say who it is, list, look for
        and send the trip's originals, ask for a prepare and follow the jobs of its trip."""
        rest = parts[2:]
        if parts == ["me"] or parts[:1] == ["jobs"] and len(parts) == 2:
            return method == "GET"
        return parts[:2] == ["trips", self.grant.get("trip")] and (
            rest == ["files"] and method == "GET" or rest[:1] == ["files"] and len(rest) <= 2 and method in ("PUT", "HEAD")
            or rest == ["prepare"] and method == "POST")

    def role(self, info):
        """The caller's role in a trip, from its trip.json. Every device of a household is an owner of every trip.
        With accounts a person holds the role the trip's people give them, and a device held to one trip reaches
        no other."""
        if not self.server.accounts:
            return "owner"
        if self.grant.get("scope") == "upload" and info.get("trip") != self.grant.get("trip"):
            return None
        return info.get("people", {}).get(self.person)

    def reach(self, trip):
        """Whether the caller may see a trip, by its name."""
        return not self.server.accounts or bool(TRIP.fullmatch(trip) and self.role(read(self.server.root / "trips" / trip / "trip.json", {})))

    def allow(self, role, method, rest):
        """Refuse a call to a trip that the caller's role does not allow. A viewer looks. Only the owner invites,
        takes people out, replaces the whole story, makes the book and removes the trip. Anyone may leave."""
        looks = method in ("GET", "HEAD")
        leaving = rest[:1] == ["people"] and rest[1:] == [self.person, "remove"] and method == "POST"
        owners = (rest[:1] == ["invites"] or rest[:1] == ["people"] and not looks and not leaving
                  or not looks and rest in (["story"], ["make"], ["remove"]))
        if owners and role != "owner":
            raise Refused(403, "only the trip's owner may do that")
        if not looks and not leaving and role == "viewer":
            raise Refused(403, "a viewer of the trip may look at it but not change it")

    def me(self):
        """The device that calls, and with accounts its person, the trips they may start and what it may do."""
        if not self.server.accounts:
            return dict(device=self.device)
        person = A.files(self.server.root)[0].get(self.person, {})
        return dict({k: v for k, v in self.grant.items() if k != "sha256"}, device=self.device, name=person.get("name"),
                    trips=person.get("trips", 0))

    def own(self, method, parts):
        """A person's own calls: their devices, a code that lets another in, and leaving the service."""
        root = self.server.root
        if parts == ["me", "remove"] and method == "POST":
            self.forsake()
            return self.reply(200, dict(removed=self.person))
        if parts == ["devices"] and method == "GET":
            return self.reply(200, [dict({k: v for k, v in d.items() if k != "sha256"}, name=n, this=n == self.device)
                                    for n, d in A.files(root)[1].items() if d.get("person") == self.person])
        if parts[:1] == ["devices"] and len(parts) == 3 and parts[2] == "remove" and method == "POST":
            try:
                A.forget(root, self.person, parts[1])
            except LookupError as err:
                raise Refused(404, str(err)) from None
            return self.reply(200, dict(removed=parts[1]))
        if parts == ["pairings"] and method == "POST":
            given = self.body()
            kind, scope, trip = given.get("kind", "computer"), given.get("scope", "all"), given.get("trip")
            if kind not in A.KINDS or scope not in ("all", "upload"):
                raise Refused(400, "kind is browser, phone or computer, and scope all or upload")
            if scope == "all":
                return self.reply(201, dict(zip(("code", "until"), A.pairing(root, self.person, kind))))
            info = read(root / "trips" / trip / "trip.json") if isinstance(trip, str) and TRIP.fullmatch(trip) else None
            if not info or self.role(info) not in A.ROLES[:2]:
                raise Refused(404, "no trip of yours to send originals to by that name")
            days, most = given.get("days"), given.get("bytes")
            if not counted(days, MOST_DAYS) or most is not None and not counted(most):
                raise Refused(400, f"days is a whole number from 1 to {MOST_DAYS}, and bytes, when given, a whole number from 1")
            return self.reply(201, dict(zip(("code", "until"), A.pairing(root, self.person, kind, "upload", trip, days, most))))
        raise Refused(404, "no such call")

    def start(self, given):
        """A trip that the person calling starts and owns, under a name the service gives it, while they have
        trips left to start."""
        root = self.server.root
        with A.held(root):
            allowed = A.files(root)[0].get(self.person, {}).get("trips", 0)
            owned = sum(read(p).get("people", {}).get(self.person) == "owner" for p in (root / "trips").glob("*/trip.json"))
            if owned >= allowed:
                raise Refused(403, "you have started as many trips as you may" if allowed else "a trip's owner invites you to it, and you may not start one")
            while True:
                name = "t" + secrets.token_hex(5)
                if not (root / "trips" / name).exists():
                    return create(root, dict(given, trip=name), {self.person: "owner"})

    def ask(self, trip, kind):
        """A prepare or the book of a trip: the one queued that has not started, which reads every original sent
        until it starts, or a new one."""
        jobs = self.server.jobs
        return next((j for j in jobs.recent(trip, None) if j["kind"] == kind and j["state"] == "queued"), None) or jobs.add(trip, kind)

    def withdraw(self, folder, trip, sha, role):
        """Take an original out of a trip: every copy of it the caller may take, their own, or any as the trip's
        owner. Its files go at once. The next prepare, asked for here when the trip has a project or a job, first
        removes what was made from it, and until that prepare ends well the days and the book are withheld."""
        jobs = self.server.jobs
        with self.server.lock:
            index = read(folder / "files.json", [])
            gone = [f for f in index if f["sha256"] == sha and (role == "owner" or f.get("person") == self.person)]
            if not gone:
                raise Refused(404, "no original of yours in the trip has that SHA-256")
            kept = [f for f in index if f not in gone]
            write(folder / "files.json", kept)
            for f in gone:
                (folder / "photos" / f["device"] / f["name"]).unlink(missing_ok=True)
            if not any(f["sha256"] == sha for f in kept):
                shas = (read(folder / "withdrawn.json") or {}).get("shas", [])
                write(folder / "withdrawn.json", dict(at=datetime.now(timezone.utc).isoformat(), shas=sorted({*shas, sha})))
        busy = (folder / "project").is_dir() or any(j["state"] in ("queued", "running") for j in jobs.recent(trip, None))
        return dict(withdrawn=len(gone), job=self.ask(trip, "prepare") if busy else None)

    def leave(self, folder, trip, person):
        """Take a person out of a trip, with the devices held to sending originals to it. What they sent stays
        unless they withdraw it, and the owner leaves only by removing the trip."""
        root = self.server.root
        with A.held(root):
            info = read(folder / "trip.json")
            people = dict(info.get("people", {}))
            if person not in people:
                raise Refused(404, "no such person in the trip")
            if people[person] == "owner":
                raise Refused(409, "the owner of a trip leaves it by removing it")
            del people[person]
            write(folder / "trip.json", dict(info, people=people))
        A.revoke(root, trip, person)

    def remove(self, folder, trip):
        """Remove a trip and all it holds, once no job of it is queued or running, with the records and logs of
        its jobs, the devices held to it and its invites."""
        root, jobs = self.server.root, self.server.jobs
        gone = root / "gone" / uuid4().hex
        with jobs.lock, A.held(root):
            if jobs.active == trip or any(j["state"] in ("queued", "running") for j in jobs.recent(trip, None)):
                raise Refused(409, "a job of the trip is queued or running: try again when it is done")
            gone.parent.mkdir(exist_ok=True)
            folder.replace(gone)
        for job in jobs.recent(trip, None):
            for f in jobs.folder.glob(job["id"] + ".*"):
                f.unlink(missing_ok=True)
        A.revoke(root, trip)
        shutil.rmtree(gone)

    def forsake(self):
        """Remove the person calling from the service: every trip they own goes, every original they sent to any
        other is withdrawn, they leave each, and their devices, invites and codes go with them."""
        root = self.server.root
        for path in sorted((root / "trips").glob("*/trip.json")):
            info, folder = read(path), path.parent
            if info.get("people", {}).get(self.person) == "owner":
                self.remove(folder, info["trip"])
                continue
            for sha in sorted({f["sha256"] for f in read(folder / "files.json", []) if f.get("person") == self.person}):
                self.withdraw(folder, info["trip"], sha, None)
            if self.person in info.get("people", {}):
                self.leave(folder, info["trip"], self.person)
        A.forget(root, self.person)

    def drain(self):
        """The rest of a refused request's body, read so that its sender hears the answer, unless it is large."""
        try:
            left = 0 if self.consumed else int(self.headers.get("Content-Length") or 0)
        except ValueError:
            left = WORDS + 1
        if left > WORDS:
            self.close_connection = True
            return
        while left > 0:
            chunk = self.rfile.read(min(1 << 20, left))
            if not chunk:
                break
            left -= len(chunk)

    def length(self):
        try:
            return int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise Refused(400, "the length is not a number") from None

    def body(self, lists=False):
        """The JSON object of a request, or with lists also a list."""
        length = self.length()
        if length > WORDS:
            raise Refused(413, "too large")
        self.consumed = True
        try:
            value = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            raise Refused(400, "the body is not JSON") from None
        if not isinstance(value, (dict, list) if lists else dict):
            raise Refused(400, "the body is not a JSON object")
        return value

    def route(self, method, parts, query):
        root, jobs = self.server.root, self.server.jobs
        if parts == ["me"] and method == "GET":
            return self.reply(200, self.me())
        if self.server.accounts and parts[:1] in (["me"], ["devices"], ["pairings"]):
            return self.own(method, parts)
        if parts == ["jobs"] and method == "GET":
            return self.reply(200, [j for j in jobs.recent(query.get("trip"), None) if self.reach(j["trip"])][:30])
        if parts[:1] == ["jobs"] and len(parts) == 2 and method == "GET":
            job = jobs.get(parts[1])
            if not job or not self.reach(job["trip"]):
                raise Refused(404, "no such job")
            log = root / "jobs" / f"{parts[1]}.log"
            return self.reply(200, dict(job, log=log.read_text(encoding="utf8", errors="replace")[-4000:] if log.is_file() else ""))
        if parts == ["trips"] and method == "GET":
            found = []
            for p in sorted((root / "trips").glob("*")):
                role = (p / "trip.json").is_file() and self.role(read(p / "trip.json"))
                if role:
                    found.append(dict(summary(p), role=role) if self.server.accounts else summary(p))
            return self.reply(200, found)
        if parts == ["trips"] and method == "POST":
            return self.reply(201, self.start(self.body()) if self.server.accounts else create(root, self.body()))
        if parts[:1] != ["trips"] or len(parts) < 2 or not TRIP.fullmatch(parts[1]):
            raise Refused(400 if parts[:1] == ["trips"] else 404, "a trip is a-z, 0-9 and dashes, at most 40" if parts[:1] == ["trips"] else "no such call")
        folder, rest = root / "trips" / parts[1], parts[2:]
        info = read(folder / "trip.json")
        role = info and self.role(info)
        if not role:
            raise Refused(404, "no such trip")
        self.allow(role, method, rest)
        project = folder / "project"
        if not rest and method == "GET":
            every = jobs.recent(parts[1], None)
            found = dict(detail(folder, every[:5], [j for j in every if j["state"] in ("queued", "running")]),
                         prepare_makes_days=jobs.settings.get("days", True))
            return self.reply(200, dict(found, role=role) if self.server.accounts else found)
        if rest == ["remove"] and method == "POST":
            self.remove(folder, parts[1])
            return self.reply(200, dict(removed=parts[1]))
        if rest == ["files"] and method == "GET":
            return self.reply(200, read(folder / "files.json", []))
        if rest[:1] == ["files"] and len(rest) == 3 and rest[2] == "remove" and method == "POST":
            if not SHA.fullmatch(rest[1]):
                raise Refused(400, "a SHA-256 is 64 lowercase hex digits")
            return self.reply(200, self.withdraw(folder, parts[1], rest[1], role))
        if rest[:1] == ["files"] and len(rest) <= 2 and method == "PUT":
            sha = rest[1] if len(rest) == 2 else None
            if sha is not None and not SHA.fullmatch(sha):
                raise Refused(400, "a SHA-256 is 64 lowercase hex digits")
            status, entry = self.upload(folder, sha, query)
            return self.reply(status, entry)
        if rest[:1] == ["files"] and len(rest) == 2 and method == "HEAD":
            given = query.get("device")
            roll = f"{self.person}.{given}" if given is not None and self.server.accounts else given
            found = any(f["sha256"] == rest[1] and roll in (None, f["device"]) for f in read(folder / "files.json", []))
            return self.reply(200 if found else 404, None)
        if rest in (["prepare"], ["make"]) and method == "POST":
            return self.reply(202, self.ask(parts[1], rest[0]))
        if self.server.accounts and rest == ["people"] and method == "GET":
            names = A.files(root)[0]
            return self.reply(200, [dict(person=p, name=names.get(p, {}).get("name"), role=r, you=p == self.person)
                                    for p, r in info.get("people", {}).items()])
        if self.server.accounts and rest[:1] == ["people"] and len(rest) == 3 and rest[2] == "remove" and method == "POST":
            self.leave(folder, parts[1], rest[1])
            return self.reply(200, dict(removed=rest[1]))
        if self.server.accounts and rest == ["invites"] and method == "POST":
            given = self.body()
            kind, days, uses = given.get("role", "contributor"), given.get("days", 7), given.get("uses", 1)
            if kind not in A.ROLES[1:] or not counted(days, MOST_DAYS) or not counted(uses, MOST_USES):
                raise Refused(400, f"role is contributor or viewer, days a whole number from 1 to {MOST_DAYS} and uses one from 1 to {MOST_USES}")
            code, until = A.invite(root, parts[1], kind, days, uses, by=self.person)
            return self.reply(201, dict(code=code, until=until, role=kind, uses=uses, link=link(self.server.settings, code)))
        if self.server.accounts and rest == ["invites"] and method == "GET":
            return self.reply(200, A.invited(root, parts[1]))
        if self.server.accounts and rest[:1] == ["invites"] and len(rest) == 3 and rest[2] == "remove" and method == "POST":
            try:
                A.uninvite(root, parts[1], rest[1])
            except LookupError as err:
                raise Refused(404, str(err)) from None
            return self.reply(200, dict(removed=rest[1]))
        if rest == ["posts"] and method == "POST":
            return self.reply(202, jobs.add(parts[1], "post", body=self.body(lists=True)))
        if rest == ["story"] and method == "GET":
            from .project import latest
            if not (project / "project.private.json").is_file():
                raise Refused(404, "prepare the trip first")
            return self.send(latest(project))
        if rest == ["story"] and method == "POST":
            story = self.body()
            with jobs.lock:
                self.idle(parts[1], project)
                write(project / "story.private.json", story)
            return self.reply(200, dict(saved=now()))
        if rest[:1] == ["days"] and len(rest) >= 2 and DATE.fullmatch(rest[1]):
            if rest[2:] == ["build"] and method == "POST":
                given = self.body()
                from .day import ASKED, MODULES
                off, on = given.get("off", []), given.get("on", [])
                if not isinstance(off, list) or not set(off) <= set(MODULES):
                    raise Refused(400, "off names the day's rules: " + ", ".join(MODULES))
                if not isinstance(on, list) or not set(on) <= set(ASKED):
                    raise Refused(400, "on names the rules that are off unless asked for: " + ", ".join(ASKED))
                if "member" in given:
                    raise Refused(400, "the service makes a day as the whole trip sees it: "
                                       "a member's own view is made by sycamo day --member into a folder of its own")
                return self.reply(202, jobs.add(parts[1], "day", dict(date=rest[1], off=sorted(off), on=sorted(on))))
            if rest[2:3] == ["looks"] and len(rest) == 5 and rest[4] == "live" and method == "POST":
                from .looks import looks
                if rest[3] not in {t["id"] for t in looks()}:
                    raise Refused(404, "no such look")
                if not (project / "days" / rest[1] / "day.private.json").is_file():
                    raise Refused(404, "make the day first")
                self.kept(folder, project / "days" / rest[1])
                # The same look of the same day asked for again while it is being made is the job already asked for.
                options = dict(date=rest[1], look=rest[3])
                asked = next((j for j in jobs.recent(parts[1]) if j["kind"] == "live" and j["options"] == options
                              and j["state"] in ("queued", "running")), None)
                return self.reply(202, asked or jobs.add(parts[1], "live", options))
            if rest[2:] == ["reel"] and method == "POST":
                given = self.body()
                shape, pictures = given.get("shape", "3:4"), given.get("pictures")
                if shape not in ("3:4", "9:16"):
                    raise Refused(400, "shape is 3:4 or 9:16")
                if (not isinstance(pictures, list) or not pictures or not all(isinstance(f, str) and SHARED.fullmatch(f) for f in pictures)
                        or len(set(pictures)) < len(pictures)):
                    raise Refused(400, "pictures lists the share's pictures once each in their order, such as posters/film.jpg and looks/film/01.jpg")
                if not (project / "days" / rest[1] / "day.private.json").is_file():
                    raise Refused(404, "make the day first")
                self.kept(folder, project / "days" / rest[1])
                # The same share asked for again while its movie is being made is the job already asked for.
                options = dict(date=rest[1], shape=shape, pictures=pictures)
                asked = next((j for j in jobs.recent(parts[1]) if j["kind"] == "reel" and j["options"] == options
                              and j["state"] in ("queued", "running")), None)
                return self.reply(202, asked or jobs.add(parts[1], "reel", options))
            if rest[2:] == ["story"] and method == "POST":
                told, base = said(self.body())
                from .day import story_digest
                from .project import latest
                with jobs.lock:
                    self.idle(parts[1], project)
                    story = json.loads(latest(project).read_text(encoding="utf8"))
                    # A device changes the words and picks of the day as it was made, so once what the day reads of the
                    # story has changed, by another device or a prepare, the change could undo one it never saw.
                    if story_digest(story, rest[1]) != base:
                        raise Refused(409, "the day's story changed since the version shown: open the day again once it is made again")
                    write(project / "story.private.json", retold(story, rest[1], told))
                return self.reply(200, dict(saved=now()))
            if rest[2:] == ["choice"] and method == "GET":
                return self.reply(200, carried(read(folder / "choices" / f"{rest[1]}.json", {}), project / "days" / rest[1]))
            if rest[2:] == ["choice"] and method == "PUT":
                choice, base = chosen(self.body())
                path = folder / "choices" / f"{rest[1]}.json"
                with self.server.lock:
                    held = read(path, {}).get("revision", 0)
                    if base != held:
                        raise Refused(409, "another device saved this share since: open it again")
                    choice = dict(choice, saved=now(), device=self.device, revision=held + 1)
                    path.parent.mkdir(exist_ok=True)
                    write(path, choice)
                return self.reply(200, choice)
            if method in ("GET", "HEAD") and OUTPUT.fullmatch("/".join(rest[2:])):
                # A request that names the version of the day it shows, as the pages and the phone do, may be kept,
                # since a day made again has another version, and once the day is made again it is refused, so that
                # no share gathered from the version shown holds a picture of another.
                day = project / "days" / rest[1]
                self.kept(folder, day)
                if "v" in query:
                    return self.send(day / "/".join(rest[2:]), head=method == "HEAD", cache="private, max-age=31536000, immutable",
                                     version=(day, query["v"]))
                return self.send(day / "/".join(rest[2:]), head=method == "HEAD")
        if rest[:1] == ["book"] and len(rest) == 2 and rest[1] in BOOK and method in ("GET", "HEAD"):
            path = project / "book" / rest[1]
            if path.is_file() and withheld(read(folder / "withdrawn.json"), datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)):
                raise Refused(410, WITHHELD)
            if rest[1] == "review.html" and path.is_file():
                text = path.read_text(encoding="utf8")
                at = text.rindex("</html>")
                return self.reply(200, (text[:at] + SAVE + text[at:]).encode(), kind=TYPES[".html"])
            return self.send(path, head=method == "HEAD")
        raise Refused(404, "no such call")

    def upload(self, folder, sha, query):
        """An original from a device, kept under its name once. The same file again changes nothing. With accounts
        the originals of each person's devices are kept apart, under the person's id."""
        given = query.get("device", "")
        if not DEVICE.fullmatch(given):
            raise Refused(400, "a device is a letter or digit, then letters, digits, dots, dashes or underscores")
        if given == FRAMES:
            raise Refused(400, f"{FRAMES} holds the frames of the trip's clips and names no device")
        roll = f"{self.person}.{given}" if self.server.accounts else given
        if not DEVICE.fullmatch(roll):
            raise Refused(400, "a device is at most 31 letters, digits, dots, dashes or underscores")
        name = named(query.get("name", ""))
        if self.headers.get("Content-Length") is None:
            raise Refused(411, "the length is needed")
        length = self.length()
        if length > LIMIT:
            raise Refused(413, "an original is at most 2 GB")
        self.room(folder, length)
        if self.grant.get("bytes") is not None and not A.sent(self.server.root, self.device, length):
            raise Refused(403, "this device has sent as many bytes as it was let send")
        target = folder / "photos" / roll
        target.mkdir(parents=True, exist_ok=True)
        temp, hashed, left = target / f".upload-{uuid4().hex}", hashlib.sha256(), length
        self.consumed = True
        try:
            with temp.open("wb") as out:
                while left:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        raise Refused(400, "the body ended early")
                    hashed.update(chunk)
                    out.write(chunk)
                    left -= len(chunk)
            found = hashed.hexdigest()
            if sha and found != sha:
                raise Refused(422, "the body does not match its SHA-256")
            with self.server.lock:
                index = read(folder / "files.json", [])
                same = next((f for f in index if f["device"] == roll and f["sha256"] == found), None)
                if same:
                    return 200, same
                if any(f["device"] == roll and f["name"] == name for f in index) or (target / name).exists():
                    raise Refused(409, f"{given} sent another file named {name}")
                temp.replace(target / name)
                entry = dict(device=roll, name=name, sha256=found, size=length, received=now(), by=self.device,
                             **({"person": self.person} if self.person else {}))
                write(folder / "files.json", index + [entry])
                return 201, entry
        finally:
            if temp.exists():
                temp.unlink()

    def room(self, folder, length):
        """Refuse an original that would take a trip past the originals or the bytes the settings let a trip keep,
        or leave the disk less free than they keep it, as it begins to arrive."""
        settings, index = self.server.settings, read(folder / "files.json", [])
        if settings.get("trip_files") and len(index) >= settings["trip_files"]:
            raise Refused(507, f"the trip holds as many originals as it may, {settings['trip_files']}")
        if settings.get("trip_bytes") and sum(f["size"] for f in index) + length > settings["trip_bytes"]:
            raise Refused(507, f"the trip may hold {settings['trip_bytes'] / 1e9:.1f} GB of originals and this one goes past it")
        if settings.get("keep_free") and shutil.disk_usage(self.server.root).free - length < settings["keep_free"]:
            raise Refused(507, "the service is short of room: try again later")

    def kept(self, folder, day):
        """Refuse what a day holds when it was made before the prepare that followed the trip's last withdrawal
        ended well, as it may show what was withdrawn."""
        marked = read(folder / "withdrawn.json")
        record = marked and read(day / "day.private.json")
        if record and withheld(marked, began(record["made"])):
            raise Refused(410, WITHHELD)

    def send(self, path, head=False, cache="no-store", version=None):
        """A file, or the one range of its bytes a request asks for, which a browser needs to play a video. With
        version, a day's folder and the version a request names, the file is sent only while the day is that
        version. The file is opened before the version is read, so what it holds is of the version read or of
        an earlier one."""
        kind = TYPES.get(path.suffix, "application/octet-stream")
        asked = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
        whole = not asked or asked.groups() == ("", "")
        try:
            f = path.open("rb")
        except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
            raise Refused(404, "not made yet") from None
        with f:
            if version and made(version[0]) != version[1]:
                raise Refused(409, "the day was made again since: open it again")
            size = os.fstat(f.fileno()).st_size
            if not whole:
                first, last = asked.groups()
                start, end = (max(0, size - int(last)), size - 1) if not first else (int(first), min(size - 1, int(last)) if last else size - 1)
                if start > end:
                    raise Refused(416, "the range asked for lies outside the file")
                f.seek(start)
            data = b"" if head else f.read() if whole else f.read(end - start + 1)
        if whole:
            return self.reply(200, data, kind=kind, length=size, more={"Accept-Ranges": "bytes"}, cache=cache)
        self.reply(206, data, kind=kind, length=end - start + 1, more={"Accept-Ranges": "bytes", "Content-Range": f"bytes {start}-{end}/{size}"}, cache=cache)

    def idle(self, trip, project):
        """Refuses a change to a prepared trip's story while a job runs on it, as the job may write the story or
        have read it. A caller holds the jobs' lock, under which no job starts."""
        if not (project / "project.private.json").is_file():
            raise Refused(404, "prepare the trip first")
        if self.server.jobs.active == trip or (project / ".running").exists():
            raise Refused(409, "a job is running on the trip, try again when it is done")

    def reply(self, status, value, kind="application/json", cookie=None, length=None, more=None, cache="no-store"):
        data = value if isinstance(value, bytes) else b"" if value is None else json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length if length is not None else len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (more or {}).items():
            self.send_header(key, value)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


def create(root, given, people=None):
    """A new trip from its name, title, city and time zone, and the story its project starts from: the
    story given, with the members given. With accounts, people gives each person's role in it."""
    trip = given.get("trip", "")
    if not isinstance(trip, str) or not TRIP.fullmatch(trip):
        raise Refused(400, "a trip is a-z, 0-9 and dashes, at most 40")
    if not all(isinstance(given.get(k), str) and given[k].strip() for k in ("title", "city")):
        raise Refused(400, "a trip needs a title and a city")
    zone = given.get("zone") or None
    if zone is not None:
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(zone)
        except Exception:
            raise Refused(400, "the time zone is not an IANA zone such as Europe/Lisbon") from None
    story = given.get("story") or {}
    if not isinstance(story, dict):
        raise Refused(400, "a story is a JSON object")
    members = given.get("members") or story.get("members") or {}
    if not isinstance(members, dict) or not all(isinstance(k, str) and DEVICE.fullmatch(k) and isinstance(v, str) for k, v in members.items()):
        raise Refused(400, "members map short names to the names the book prints")
    folder = root / "trips" / trip
    try:
        folder.mkdir(parents=True)
    except FileExistsError:
        raise Refused(409, "there is a trip of that name") from None
    info = dict(trip=trip, title=given["title"].strip(), city=given["city"].strip(), zone=zone,
                country=(given.get("country") or "").strip() or None, created=now(), **({"people": people} if people else {}))
    write(folder / "trip.json", info)
    write(folder / "story.json", dict(story, members=members) if members else story)
    return info


def summary(folder):
    info = {k: v for k, v in read(folder / "trip.json").items() if k != "people"}
    return dict(info, photos=len(read(folder / "files.json", [])), prepared=(folder / "project" / "project.private.json").is_file())


def counted(value, most=None):
    """Whether a value is a whole number from 1, and at most most when given."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1 and (most is None or value <= most)


def link(settings, code):
    """The link that opens an invite on the service's pages, when the settings name the address they are reached at."""
    return settings["site"].rstrip("/") + "/#/join/" + code if settings.get("site") else None


def admit(root, trip, person, role):
    """Take a person into a trip in role, or leave them the role they hold when it is higher. Called under the
    accounts' lock, as every change to a trip's people is."""
    path = root / "trips" / trip / "trip.json"
    info = read(path)
    if not info:
        raise LookupError("the trip of that invite is gone")
    people = info.get("people", {})
    if person not in people or A.ROLES.index(role) < A.ROLES.index(people[person]):
        write(path, dict(info, people=dict(people, **{person: role})))


def began(made):
    """When a day began to be made, from its record's made. A record made before it kept its start gives it by its seconds."""
    return (datetime.fromisoformat(made["started"]) if "started" in made
            else datetime.fromisoformat(made["finished"]) - timedelta(seconds=made.get("seconds", 0)))


def withheld(marked, made):
    """Whether what a trip made at made may show an original withdrawn from it, by its withdrawn.json: it was made
    before the prepare that followed the last withdrawal ended well, or no such prepare has."""
    return bool(marked) and (not marked.get("cleared") or made < datetime.fromisoformat(marked["cleared"]))


def prune(folder, lock):
    """Before a prepare, remove what the engine made from originals withdrawn from a trip since the last one:
    its whole store but the table of hashes, since each kind of work keeps photographs by keys that lead back
    to none, the frames of the clips, which the prepare saves again, and the whole project once no original is
    left. The prepare makes the rest again."""
    with lock:
        shas = (read(folder / "withdrawn.json") or {}).get("shas", [])
    if not shas:
        return
    project, frames = folder / "project", folder / "photos" / FRAMES
    if not read(folder / "files.json", []) and project.is_dir():
        shutil.rmtree(project)
    for kind in (project / "store").glob("*") if (project / "store").is_dir() else []:
        if kind.is_dir() and kind.name != "hashes":
            shutil.rmtree(kind)
    if frames.is_dir():
        shutil.rmtree(frames)
    with lock:
        marked = read(folder / "withdrawn.json")
        write(folder / "withdrawn.json", dict(marked, shas=[s for s in marked["shas"] if s not in shas]))


def settle(folder, lock, begun):
    """After a prepare that began at begun ends well: when it began after the trip's last withdrawal, the
    withdrawal is made good, and every day and the book made before it are removed, so that what the trip
    holds from then on is made without it and the days that wait are made again."""
    with lock:
        marked = read(folder / "withdrawn.json")
        if not marked or marked.get("cleared") or datetime.fromisoformat(marked["at"]) >= begun:
            return
        cleared = datetime.now(timezone.utc)
        write(folder / "withdrawn.json", dict(marked, cleared=cleared.isoformat()))
    project = folder / "project"
    for day in (project / "days").glob("*") if (project / "days").is_dir() else []:
        record = read(day / "day.private.json")
        if not record or began(record["made"]) < cleared:
            shutil.rmtree(day)
    for old in ("book", "draft"):
        if (project / old).is_dir():
            shutil.rmtree(project / old)


def chosen(given):
    """A device's choice for a day's share, which the service keeps beside the trip, so that a day made again
    keeps it: the cover, the look, the order of the pages and the pages left out, each page by its id, and the
    revision of the choice the device opened, 0 when there was none."""
    cover, look, base = given.get("cover"), given.get("look", "original"), given.get("base")
    if cover is not None and not (isinstance(cover, str) and re.fullmatch(r"posters/[a-z0-9-]+\.jpg", cover)):
        raise Refused(400, "cover names a poster of the day, such as posters/film.jpg")
    if not isinstance(look, str) or not re.fullmatch(r"[a-z0-9-]{1,40}", look):
        raise Refused(400, "look names a look of the day, such as gallery")
    if not isinstance(base, int) or isinstance(base, bool) or base < 0:
        raise Refused(400, "base is the revision of the choice the device opened, 0 when there was none")
    pages = {}
    for key in ("order", "drop"):
        value = given.get(key, [])
        if not isinstance(value, list) or not all(isinstance(f, str) and PAGE.fullmatch(f) for f in value):
            raise Refused(400, f"{key} lists pages of the carousel by id: the SHA-256 of a photograph, route or food")
        pages[key] = list(dict.fromkeys(value))
    return dict(cover=cover, look=look, **pages), base


def page(entry, record):
    """The id of a page of a day's carousel, which a day made before pages had ids gives by what the page shows."""
    if "id" in entry:
        return entry["id"]
    if entry.get("number") is not None:
        return next((p["sha256"] for p in record["picks"] if p["number"] == entry["number"]), None)
    return "route" if "route" in entry else "food"


def carried(choice, day):
    """A choice as a device opens it, with its revision. A choice saved before pages had ids names them by file,
    which holds for the version of the day it was saved against. Its pages go to their ids through the record
    of the day's folder when it was saved after the day was last made. Otherwise they go, and recheck asks the
    device to have them checked again."""
    if not choice:
        return {}
    found = dict(choice, revision=choice.get("revision", 0))
    if not any(FILED.fullmatch(f) for key in ("order", "drop") for f in choice.get(key, [])):
        return found
    record = read(day / "day.private.json")
    if record and datetime.fromisoformat(choice["saved"]) > datetime.fromisoformat(record["made"]["finished"]):
        ids = {c["file"]: page(c, record) for c in record["carousel"]}
        return dict(found, **{key: [ids[f] for f in choice.get(key, []) if ids.get(f)] for key in ("order", "drop")})
    return dict(found, order=[], drop=[], recheck=True)


def said(given):
    """A device's change to a day's entry of the story and its base: its title, line in Latin letters and city,
    each as words, empty to take it away, the captions of its photographs as words by their SHA-256, and its
    picks as SHA-256 in their order, with base, what the day shown read of the story as its record says."""
    if not set(given) - {"base"} or set(given) - {"title", "latin", "city", "captions", "picks", "base"}:
        raise Refused(400, "a day's entry of the story takes title, latin, city, captions and picks")
    if not isinstance(given.get("base"), str) or not TOLD.fullmatch(given["base"]):
        raise Refused(400, "base is what the day shown read of the story, as its record's story gives it")
    if any(not isinstance(given[key], str) for key in ("title", "latin", "city") if key in given):
        raise Refused(400, "title, latin and city are words")
    captions = given.get("captions", {})
    if not isinstance(captions, dict) or not all(SHA.fullmatch(h) and isinstance(v, str) for h, v in captions.items()):
        raise Refused(400, "captions gives words for photographs by their SHA-256")
    picks = given.get("picks", [])
    if "picks" in given and (not isinstance(picks, list) or not picks or len(set(map(str, picks))) < len(picks)
                             or not all(isinstance(h, str) and SHA.fullmatch(h) for h in picks)):
        raise Refused(400, "picks lists photographs of the day by their SHA-256, each once")
    return {k: v for k, v in given.items() if k != "base"}, given["base"]


def retold(story, date, told):
    """The story with a day's entry changed as told: each of its words set, or taken away when empty, and so
    each caption, and its picks. A photograph told by its SHA-256 is kept in the story by its number in the
    story's own sources, which the next build carries to its photographs."""
    known = story.get("sources", {}).get("photos")
    if not known:
        raise Refused(409, "prepare the trip first")
    number = {h: n for n, h in enumerate(known, 1)}
    if any(h not in number for h in [*told.get("captions", {}), *told.get("picks", [])]):
        raise Refused(409, "a photograph named is no longer in the trip: open the day again")
    own = dict(story.get("days", {}).get(date, {}))
    for key in ("title", "latin", "city"):
        if key in told:
            own[key] = told[key].strip()
            if not own[key]:
                del own[key]
    if "captions" in told:
        lines = dict(own.get("captions", {}))
        for h, words in told["captions"].items():
            lines[str(number[h])] = words.strip()
            if not lines[str(number[h])]:
                del lines[str(number[h])]
        own["captions"] = lines
        if not lines:
            del own["captions"]
    if "picks" in told:
        own["picks"] = [number[h] for h in told["picks"]]
    return dict(story, days=dict(story.get("days", {}), **{date: own}))


def made(day):
    """The version of a day, the time it was last made, or None while it has none."""
    record = read(day / "day.private.json")
    return record["made"]["finished"] if record else None


def detail(folder, jobs, active=()):
    """A trip as a device sees it: its photographs by device, the dates of its scan, its days, the days being
    made and the prepare under way among the jobs active, and its book. Each day counts the originals received
    since it began to be made and says whether it read another scan than the trip holds and whether the story
    changed since, as each may change what it hides and shows."""
    project = folder / "project"
    files = read(folder / "files.json", [])
    told = project / "story.private.json"
    from .project import latest
    story = json.loads(latest(project).read_text(encoding="utf8")) if told.is_file() else None
    told = told.stat().st_mtime if told.is_file() else None
    devices = {}
    for f in files:
        devices[f["device"]] = devices.get(f["device"], 0) + 1
    from .day import ASKED, scan_digest, story_digest
    scan = project / "work" / "stills" / "photos.private.json"
    scan = scan.read_bytes() if scan.is_file() else None
    rows, scanned = (json.loads(scan), scan_digest(scan)) if scan else ([], None)
    from .sequence import day as day_of
    dates = sorted({day_of(r) for r in rows if r.get("time")})
    days = {}
    for d in sorted((project / "days").glob("*")) if (project / "days").is_dir() else []:
        day = read(d / "day.private.json")
        if DATE.fullmatch(d.name) and day:
            started = began(day["made"])
            off = day.get("off", [])
            # A record made before it held on names the essay under off when the essay was off. Every record made while
            # the video had to be asked for names it under off when the day went without it, so on keeps the rules
            # asked for now.
            on = [r for r in day.get("on", [r for r in ASKED if r not in off]) if r in ASKED]
            since = sum(datetime.fromisoformat(f["received"]) >= started.replace(microsecond=0) for f in files if f.get("received"))
            days[d.name] = dict(picks=len(day["picks"]), food=len((day.get("food") or {}).get("photos", [])),
                                posters=[p["file"] for p in day["posters"] if "file" in p], carousel=[c["file"] for c in day["carousel"]],
                                title=day.get("title"), off=off, on=on, made=day["made"]["finished"], photos_since=since,
                                # A day made with a digest of its scan read another scan when the digests differ, and one made
                                # before when originals arrived after it began.
                                scan_since=day["scan"] != scanned if "scan" in day else since > 0,
                                # A day made with a digest of the story it read is stale when that part changed, and
                                # one made before by the time the story was saved.
                                story_since=(story_digest(story, d.name) != day["story"] if "story" in day and story is not None
                                             else told is not None and told >= started.timestamp()),
                                previews=bool(day.get("previews")), chosen=read(folder / "choices" / f"{d.name}.json", {}).get("cover"))
    making = {}
    for j in active:
        if j["kind"] == "day":
            date = j["options"]["date"]
            making[date] = "running" if "running" in (j["state"], making.get(date)) else j["state"]
    preparing = next((j["state"] for j in sorted(active, key=lambda j: j["state"] != "running") if j["kind"] == "prepare"), None)
    marked = read(folder / "withdrawn.json")
    return dict(summary(folder), devices=devices, dates=dates, days=days, jobs=jobs, making=making, preparing=preparing,
                book=[f for f in BOOK if (project / "book" / f).is_file()], withheld=bool(marked) and not marked.get("cleared"))


def due(found, date):
    """Whether a date of a trip, as detail gives it, waits to be made: it has no day, or its day read another
    scan or story than the trip holds now."""
    made = found["days"].get(date)
    return made is None or made["scan_since"] or made["story_since"]


def serve(root, host, port, settings=None, allowed=TAILNET):
    """The service of root, bound to host and port. It answers peers inside allowed only."""
    root = root.resolve()
    (root / "trips").mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    server.root, server.allowed, server.lock, server.settings = root, allowed, threading.Lock(), settings or {}
    server.accounts, server.misses = bool(server.settings.get("accounts")), {}
    server.jobs = Jobs(root, server.settings, server.lock)
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sycamo serve", description=__doc__.split("\n\n")[0])
    parser.add_argument("root", type=Path, help="the service's folder, with settings.private.json")
    parser.add_argument("--add-device", metavar="NAME", help="print a token for a new device, once, and keep its SHA-256")
    parser.add_argument("--remove-device", metavar="NAME", help="withdraw a device's token")
    parser.add_argument("--invite", metavar="TRIPS", type=int,
                        help="with accounts, print an invite for someone new who may start up to TRIPS trips, good once for a week")
    args = parser.parse_args(argv)
    settings = read(args.root / "settings.private.json") or {}
    if args.add_device:
        if settings.get("accounts"):
            raise ValueError("A service with accounts lets a device in by an invite or a pairing code: --invite makes an invite")
        print(add_device(args.root, args.add_device), flush=True)
        return
    if args.remove_device:
        remove_device(args.root, args.remove_device)
        print("Removed", args.remove_device, flush=True)
        return
    if args.invite is not None:
        if not settings.get("accounts"):
            raise ValueError("Only a service with accounts keeps invites: set accounts to true in settings.private.json")
        if args.invite < 0:
            raise ValueError("TRIPS is a whole number from 0")
        code, until = A.invite(args.root, trips=args.invite)
        print(code, flush=True)
        print(link(settings, code) or f"good until {until}", flush=True)
        return
    if not settings.get("host"):
        raise ValueError(f"{args.root / 'settings.private.json'} names no host, the address of the private network to listen on")
    host = ipaddress.ip_address(settings["host"])
    if host not in TAILNET and host not in LOOPBACK:
        raise ValueError(f"{settings['host']} is outside {TAILNET}, the range of a private network, and is not this computer's own address, "
                         "where a proxy in front of the service reaches it")
    allowed = LOOPBACK if host in LOOPBACK else TAILNET
    server = serve(args.root, settings["host"], int(settings.get("port", 8765)), settings, allowed)
    print(f"Listening on http://{settings['host']}:{server.server_address[1]}/ for {allowed}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
