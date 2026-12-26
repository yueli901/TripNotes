"""The household service: who may call it, what an upload keeps, and a day made through it as the command
line makes it."""
import contextlib
import hashlib
import http.client
import io
import ipaddress
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock
from urllib.parse import quote

import numpy as np

from sycamo import serve as S
from sycamo.cli import main as command
from sycamo.example import ROLLS

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "lisboa-porto"
LOCAL = ipaddress.ip_network("127.0.0.0/8")

try:
    import av
except ImportError:
    av = None


def clip(path, seeds, stamp):
    """Write a clip taken at stamp, of one still view for a second and a half for each seed."""
    with av.open(str(path), "w") as box:
        box.metadata["creation_time"] = stamp
        stream = box.add_stream("mpeg4", rate=20)
        ctx = stream.codec_context
        ctx.width, ctx.height, ctx.pix_fmt, ctx.bit_rate = 96, 64, "yuv420p", 2_000_000
        for seed in seeds:
            picture = np.random.default_rng(seed).integers(0, 2, (8, 12, 1)).repeat(8, 0).repeat(8, 1)
            picture = (picture * np.array([200, 150 + 10 * seed, 60]) + 30).astype(np.uint8)
            for _ in range(30):
                for packet in stream.encode(av.VideoFrame.from_ndarray(picture, format="rgb24")):
                    box.mux(packet)
        for packet in stream.encode():
            box.mux(packet)


def test_a_day_counts_what_came_after_it_began_to_be_made():
    """The story a prepare wrote just before a day began, in the same second, is not later than the day,
    and an original received in the second the day began may be."""
    import os
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        day = folder / "project" / "days" / "2026-06-02"
        day.mkdir(parents=True)
        (folder / "trip.json").write_text(json.dumps(dict(trip="t", title="t", city="c")), encoding="utf8")
        (folder / "files.json").write_text(json.dumps([dict(device="a", received="2026-06-02T10:00:04+00:00"),
                                                       dict(device="a", received="2026-06-02T10:00:05+00:00")]), encoding="utf8")
        made = dict(started="2026-06-02T10:00:05.400000+00:00", finished="2026-06-02T10:00:20+00:00", seconds=15.3)
        (day / "day.private.json").write_text(json.dumps(dict(picks=[], posters=[], carousel=[], made=made)), encoding="utf8")
        story = folder / "project" / "story.private.json"
        story.write_text("{}", encoding="utf8")
        seen = []
        for moment in (1780394405.2, 1780394405.6):
            os.utime(story, (moment, moment))
            got = S.detail(folder, [])["days"]["2026-06-02"]
            seen.append((got["photos_since"], got["story_since"]))
        assert seen == [(1, False), (1, True)]
        # A day that keeps a digest of the story it read is stale when a key it reads changed, whenever the story was saved.
        from sycamo.day import story_digest
        (day / "day.private.json").write_text(json.dumps(dict(picks=[], posters=[], carousel=[], made=made, story=story_digest({}, "2026-06-02"))),
                                              encoding="utf8")
        found = []
        for told in ({}, dict(days={"2026-06-03": dict(title="t")}), dict(days={"2026-06-02": dict(title="t")}), dict(theme="catalogue")):
            story.write_text(json.dumps(told), encoding="utf8")
            found.append(S.detail(folder, [])["days"]["2026-06-02"]["story_since"])
        assert found == [False, False, True, True]


def test_a_prepare_leaves_to_make_each_day_without_one_or_made_from_another_scan_or_story():
    from sycamo.day import scan_digest, story_digest
    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(S.Jobs, "work", lambda self: None):
        root = Path(tmp)
        trip = root / "trips" / "t"
        stills = trip / "project" / "work" / "stills"
        stills.mkdir(parents=True)
        (trip / "trip.json").write_text(json.dumps(dict(trip="t", title="t", city="c")), encoding="utf8")
        for name in ("project.private.json", "story.private.json"):
            (trip / "project" / name).write_text("{}", encoding="utf8")
        scan = json.dumps([dict(number=n, time=f"2026-06-0{n + 1}T10:00:00") for n in (1, 2, 3, 4)]).encode()
        (stills / "photos.private.json").write_bytes(scan)

        def record(date, finished="2026-06-05T10:01:00+00:00", **given):
            folder = trip / "project" / "days" / date
            folder.mkdir(parents=True, exist_ok=True)
            made = dict(started="2026-06-05T10:00:00+00:00", finished=finished, seconds=60)
            (folder / "day.private.json").write_text(json.dumps(dict(picks=[], posters=[], carousel=[], made=made, on=[], **given)), encoding="utf8")

        # 06-02 has no day, 06-03 read the scan and the story the trip holds, 06-04 another scan and 06-05 another story.
        record("2026-06-03", scan=scan_digest(scan), story=story_digest({}, "2026-06-03"), off=["video"])
        record("2026-06-04", "2026-06-05T11:00:00+00:00", scan="another", story=story_digest({}, "2026-06-04"), off=["live"])
        record("2026-06-05", scan=scan_digest(scan), story="another", off=[])
        found = S.detail(trip, [])["days"]
        assert [(found[d]["scan_since"], found[d]["story_since"]) for d in sorted(found)] == [(False, False), (True, False), (False, True)]
        jobs = S.Jobs(root, {})
        prepared = jobs.add("t", "prepare")
        jobs.follow(prepared)

        def queue():
            return [S.read(jobs.folder / f"{name}.json") for _, _, name in sorted(jobs.queue.queue)]

        assert [(j["kind"], j["options"]) for j in queue()] == [
            ("prepare", {}), ("day", dict(date="2026-06-02", off=["live"], on=[], follows=prepared["id"])),
            ("day", dict(date="2026-06-04", off=["live"], on=[], follows=prepared["id"])),
            ("day", dict(date="2026-06-05", off=[], on=[], follows=prepared["id"]))]
        active = [j for j in jobs.recent("t", None) if j["state"] in ("queued", "running")]
        assert (S.detail(trip, [], active)["making"], S.detail(trip, [], active)["preparing"]) == (
            {"2026-06-02": "queued", "2026-06-04": "queued", "2026-06-05": "queued"}, "queued")
        # A day already queued is not queued again, and a job asked for goes before the days a prepare left.
        jobs.follow(jobs.add("t", "prepare"))
        jobs.add("t", "day", dict(date="2026-06-04", off=[], on=[]))
        assert [(j["kind"], j["options"].get("date"), "follows" in j["options"]) for j in queue()] == [
            ("prepare", None, False), ("prepare", None, False), ("day", "2026-06-04", False),
            ("day", "2026-06-02", True), ("day", "2026-06-04", True), ("day", "2026-06-05", True)]
        commands = []
        with mock.patch.object(S.Jobs, "step", lambda self, command, out: commands.append(command) or dict(exit=0, seconds=0.1, peak_kb=1)):
            # The job asked for made 06-04 from the scan and the story the trip holds, so the day left for it is skipped.
            record("2026-06-04", scan=scan_digest(scan), story=story_digest({}, "2026-06-04"), off=[])
            for name in [name for _, _, name in sorted(jobs.queue.queue)][3:5]:
                jobs.run(name)
            ran = {j["options"]["date"]: j for j in jobs.recent("t", None) if "follows" in j["options"]}
            assert (ran["2026-06-02"]["state"], ran["2026-06-02"]["exit"], ran["2026-06-04"]["state"], ran["2026-06-04"]["skipped"]) == (
                "done", 0, "done", "the day was made since")
            assert commands == [["day", str(trip / "project"), "2026-06-02", "--disable", "live"]]
            assert "exit" not in ran["2026-06-04"]
            # A prepare that ends well leaves the days to make, unless the service's settings say days is false.
            record("2026-06-02", scan=scan_digest(scan), story=story_digest({}, "2026-06-02"), off=[])
            with mock.patch.object(S.Jobs, "command", lambda self, job: ["prepare", "x"]):
                for days, more in ((False, 0), (True, 1)):
                    jobs.settings["days"] = days
                    before = len(jobs.queue.queue)
                    record("2026-06-03", scan="another", story=story_digest({}, "2026-06-03"), off=[])
                    jobs.run(jobs.add("t", "prepare")["id"])
                    assert len(jobs.queue.queue) - before == 1 + more, days


def test_a_new_trip_is_built_with_the_switches_the_settings_name():
    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(S.Jobs, "work", lambda self: None):
        root = Path(tmp)
        trip = root / "trips" / "t"
        (trip / "photos" / "phone-a").mkdir(parents=True)
        (trip / "photos" / "phone-a" / "1.jpg").write_bytes(b"a photograph")
        (trip / "trip.json").write_text(json.dumps(dict(trip="t", title="t", city="c")), encoding="utf8")
        job = dict(trip="t", kind="prepare", options={})
        built = S.Jobs(root, dict(lite=True, disable=["recognition", "visits"])).command(job)
        assert built[:2] == ["build", "--photos"] and "--project" in built
        assert [built[k + 1] for k, word in enumerate(built) if word == "--disable"] == ["recognition", "visits"]
        assert "--disable" not in S.Jobs(root, dict(lite=True)).command(job)


class Service(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "service"
        self.token = S.add_device(self.root, "phone-a")
        self.server = self.start(LOCAL)

    def start(self, allowed):
        # The days a prepare leaves to make are tested apart, so these tests ask for each job they wait on.
        server = S.serve(self.root, "127.0.0.1", 0, dict(lite=True, days=False), allowed=allowed)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, method, path, body=None, token=..., headers=None, server=None):
        connection = http.client.HTTPConnection("127.0.0.1", (server or self.server).server_address[1], timeout=120)
        sent = dict(headers or {})
        token = self.token if token is ... else token
        if token:
            sent["Authorization"] = "Bearer " + token
        data = body if body is None or isinstance(body, bytes) else json.dumps(body).encode()
        connection.request(method, path, body=data, headers=sent)
        response = connection.getresponse()
        raw = response.read()
        connection.close()
        kind = response.getheader("Content-Type") or ""
        return response.status, json.loads(raw) if raw and kind.startswith("application/json") else raw, response

    def wait(self, job):
        for _ in range(600):
            found = self.call("GET", f"/v1/jobs/{job['id']}")[1]
            if found["state"] in ("done", "failed"):
                return found
            time.sleep(.5)
        self.fail("the job did not finish")

    def test_only_a_device_with_a_token_inside_the_network_is_answered(self):
        self.assertNotIn(self.token, (self.root / "devices.private.json").read_text())
        self.assertEqual(self.call("GET", "/v1/me", token=None)[0], 401)
        self.assertEqual(self.call("GET", "/v1/me", token="not-a-token")[0], 401)
        self.assertEqual(self.call("GET", "/v1/me")[:2], (200, dict(device="phone-a")))
        status, page, _ = self.call("GET", "/", token=None)
        self.assertEqual(status, 200)
        self.assertIn(b"/app.js", page)
        status, _, response = self.call("POST", "/v1/session", dict(token=self.token), token=None)
        cookie = response.getheader("Set-Cookie")
        self.assertEqual(status, 200)
        self.assertTrue("HttpOnly" in cookie and "SameSite=Strict" in cookie, cookie)
        self.assertEqual(self.call("GET", "/v1/me", token=None, headers=dict(Cookie=cookie.split(";")[0]))[0], 200)
        self.assertEqual(self.call("POST", "/v1/session", dict(token="not-a-token"), token=None)[0], 401)
        self.assertEqual(self.call("GET", "/v1/me", server=self.start(S.TAILNET))[0], 403)
        S.remove_device(self.root, "phone-a")
        self.assertEqual(self.call("GET", "/v1/me")[0], 401)
        with self.assertRaises(ValueError):
            S.main([str(self.root)])
        (self.root / "settings.private.json").write_text(json.dumps(dict(host="192.0.2.1")))
        with self.assertRaises(ValueError):
            S.main([str(self.root)])

    def test_an_original_is_kept_once_under_its_name_and_its_hash(self):
        self.assertEqual(self.call("POST", "/v1/trips", dict(trip="coast", title="海边", city="Coast", zone="Europe/Lisbon"))[0], 201)
        self.assertEqual(self.call("POST", "/v1/trips", dict(trip="coast", title="海边", city="Coast"))[0], 409)
        self.assertEqual(self.call("POST", "/v1/trips", dict(trip="Coast!", title="海边", city="Coast"))[0], 400)
        self.assertEqual(self.call("POST", "/v1/trips", dict(trip="hills", title="山", city="Hills", zone="Mars/Olympus"))[0], 400)
        data = (EXAMPLE / "photos" / ROLLS[0]).glob("*")
        first = sorted(p for p in data if p.is_file())[0].read_bytes()
        sha = hashlib.sha256(first).hexdigest()
        put = f"/v1/trips/coast/files/{sha}?device=phone-a&name=a.jpg"
        self.assertEqual(self.call("PUT", put, first)[0], 201)
        self.assertEqual(self.call("PUT", put, first)[:2][0], 200)
        self.assertEqual(self.call("PUT", f"/v1/trips/coast/files/{'0' * 64}?device=phone-a&name=b.jpg", first)[0], 422)
        self.assertEqual(self.call("PUT", "/v1/trips/coast/files?device=phone-a&name=a.jpg", first + b"x")[0], 409)
        for name in ("..%2Fa.jpg", ".hidden.jpg", "a%2Fb.jpg", ""):
            self.assertEqual(self.call("PUT", f"/v1/trips/coast/files?device=phone-a&name={name}", first)[0], 400, name)
        self.assertEqual(self.call("PUT", "/v1/trips/coast/files?device=..&name=c.jpg", first)[0], 400)
        large = dict(headers={"Content-Length": str(S.LIMIT + 1)})
        self.assertEqual(self.call("PUT", "/v1/trips/coast/files?device=phone-a&name=d.mov", b"", **large)[0], 413)
        status, entry, _ = self.call("PUT", "/v1/trips/coast/files?device=camera&name=c.jpg", first)
        self.assertEqual((status, entry["sha256"], entry["by"]), (201, sha, "phone-a"))
        self.assertEqual(self.call("HEAD", f"/v1/trips/coast/files/{sha}?device=camera")[0], 200)
        self.assertEqual(self.call("HEAD", f"/v1/trips/coast/files/{'1' * 64}")[0], 404)
        self.assertEqual(sorted((f["device"], f["name"]) for f in self.call("GET", "/v1/trips/coast/files")[1]),
                         [("camera", "c.jpg"), ("phone-a", "a.jpg")])
        trip = self.root / "trips" / "coast"
        self.assertEqual((trip / "photos" / "phone-a" / "a.jpg").read_bytes(), first)
        self.assertEqual([p.name for p in trip.rglob(".upload-*")], [])
        book = trip / "project" / "book"
        (trip / "project" / "days" / "2025-12-03").mkdir(parents=True)
        book.mkdir()
        (book / "review.private.json").write_text("{}")
        (book / "review.html").write_text('<html><button id="save"></button></html>', encoding="utf8")
        for path, status in (("/v1/trips/../devices.private.json", 400), ("/v1/trips/coast/days/2025-12-03/../../../trip.json", 404),
                             ("/v1/trips/coast/days/2025-12-03/day.json", 404), ("/v1/trips/coast/book/review.private.json", 404)):
            self.assertEqual(self.call("GET", path)[0], status, path)
        self.assertIn("保存到服务".encode(), self.call("GET", "/v1/trips/coast/book/review.html")[1])
        stopped = self.root / "jobs" / "0123456789ab.json"
        stopped.write_text(json.dumps(dict(id=stopped.stem, trip="coast", kind="make", state="running", asked=S.now())))
        self.start(LOCAL)
        self.assertEqual(json.loads(stopped.read_text())["state"], "failed")
        self.assertEqual(self.wait(self.call("POST", "/v1/trips/coast/make")[1])["error"], "Prepare the trip first")

    def test_a_choice_for_a_days_share_is_kept_by_page_for_every_device_of_the_trip(self):
        self.assertEqual(self.call("POST", "/v1/trips", dict(trip="coast", title="海边", city="Coast"))[0], 201)
        choice = "/v1/trips/coast/days/2025-12-03/choice"
        self.assertEqual(self.call("GET", choice)[:2], (200, {}))
        a, b, c = (hashlib.sha256(bytes([k])).hexdigest() for k in range(3))
        given = dict(cover="posters/film.jpg", look="gallery", order=[b, "route", a, b, c], drop=[b], base=0)
        status, kept, _ = self.call("PUT", choice, given)
        self.assertEqual((status, kept["cover"], kept["look"], kept["order"], kept["drop"], kept["device"], kept["revision"]),
                         (200, "posters/film.jpg", "gallery", [b, "route", a, c], [b], "phone-a", 1))
        other = S.add_device(self.root, "phone-b")
        self.assertEqual(self.call("GET", choice, token=other)[:2], (200, kept))
        # A device that opened the share before another saved it is refused, so nothing the other chose is lost unseen.
        self.assertEqual(self.call("PUT", choice, dict(look="film", base=0), token=other)[:2],
                         (409, dict(error="another device saved this share since: open it again")))
        self.assertEqual(self.call("PUT", choice, dict(look="film", base=1), token=other)[1],
                         dict(cover=None, look="film", order=[], drop=[], saved=self.call("GET", choice)[1]["saved"], device="phone-b", revision=2))
        for wrong in (dict(cover="../trip.json"), dict(cover="posters/film.png"), dict(look="Film!"), dict(look=3), dict(order=a),
                      dict(order=["carousel/01.jpg"]), dict(drop=[a.upper()]), dict(drop=["posters/film.jpg"]), dict(base=None),
                      dict(base=-1), dict(base=True), dict(base="2")):
            self.assertEqual(self.call("PUT", choice, {**dict(base=2), **wrong})[0], 400, wrong)
        self.assertEqual(self.call("PUT", choice, dict(look="film"))[0], 400)
        self.assertEqual(self.call("PUT", choice, b"[]")[0], 400)
        self.assertEqual(self.call("PUT", "/v1/trips/coast/days/2025-13/choice", given)[0], 404)
        self.assertEqual(self.call("GET", choice)[1]["look"], "film")
        # A choice saved before pages had ids is opened by page when it was saved after the day was last made, and
        # otherwise without its pages, to be checked again. A day made before ids gives a page's by what it shows.
        trip = self.root / "trips" / "coast"
        (trip / "project" / "days" / "2025-12-03").mkdir(parents=True)
        S.write(trip / "project" / "days" / "2025-12-03" / "day.private.json", dict(
            made=dict(finished="2025-12-03T20:01:00+00:00"), picks=[dict(number=4, sha256=a), dict(number=9, sha256=c)],
            carousel=[dict(number=4, file="carousel/01.jpg"), dict(file="carousel/02.jpg", route=["x"]), dict(id=c, number=9, file="carousel/03.jpg"),
                      dict(file="carousel/04.jpg", food=[])]))
        filed = dict(cover=None, look="film", order=["carousel/03.jpg", "carousel/01.jpg", "carousel/02.jpg", "carousel/04.jpg"],
                     drop=["carousel/04.jpg"], device="phone-a")
        for saved, pages in (("2025-12-03T20:05:00+00:00", ([c, a, "route", "food"], ["food"], None)), ("2025-12-03T20:01:00+00:00", ([], [], True))):
            S.write(trip / "choices" / "2025-12-03.json", dict(filed, saved=saved))
            got = self.call("GET", choice)[1]
            self.assertEqual((got["order"], got["drop"], got.get("recheck"), got["revision"]), (*pages, 0), saved)
        self.assertEqual(self.call("PUT", choice, dict(look="film", order=[c, a], base=0))[1]["revision"], 1)
        self.assertNotIn("recheck", self.call("GET", choice)[1])

    def test_a_days_words_and_picks_are_told_by_photograph_and_kept_by_their_numbers_now(self):
        from sycamo.day import story_digest
        from sycamo.record import carry
        self.assertEqual(self.call("POST", "/v1/trips", dict(trip="coast", title="海边", city="Coast"))[0], 201)
        told = "/v1/trips/coast/days/2025-12-03/story"
        self.assertEqual(self.call("POST", told, dict(title="海", base="0" * 16))[:2], (404, dict(error="prepare the trip first")))
        project = self.root / "trips" / "coast" / "project"
        project.mkdir()
        (project / "project.private.json").write_text("{}", encoding="utf8")
        a, b, c, x = (hashlib.sha256(bytes([k])).hexdigest() for k in range(4))
        story = project / "story.private.json"
        S.write(story, dict(title="海边", keep=[2], sources=dict(photos=[a, b, c]),
                            days={"2025-12-03": dict(title="旧的", city="Vila", captions={"1": "风", "3": "浪"}), "2025-12-04": dict(title="别的")}))
        # What a day shown read of the story, as its record names it.
        seen = lambda when="2025-12-03": story_digest(S.read(story), when)
        shown = seen()
        self.assertEqual(self.call("POST", told, dict(title=" 新的 ", city="", captions={a: " ", c: "雾散了"}, picks=[c, a], base=shown))[0], 200)
        kept = S.read(story)
        self.assertEqual((kept["keep"], kept["days"]), ([2], {"2025-12-03": dict(title="新的", captions={"3": "雾散了"}, picks=[3, 1]),
                                                              "2025-12-04": dict(title="别的")}))
        # A device that still shows the day as it was before is refused, so that it undoes no change it never saw, and
        # a change to another day leaves what this one read as it was.
        self.assertEqual(self.call("POST", told, dict(title="旧的", base=shown))[:2],
                         (409, dict(error="the day's story changed since the version shown: open the day again once it is made again")))
        now = seen()
        self.assertEqual(self.call("POST", "/v1/trips/coast/days/2025-12-04/story", dict(title="又一天", base=seen("2025-12-04")))[0], 200)
        self.assertEqual(seen(), now)
        # A photograph taken before all the others is numbered first by the next prepare, and a photograph told by its
        # SHA-256 is then kept by its number now, where the number of the day shown would name another.
        rows = [dict(number=n, sha256=h) for n, h in enumerate([x, a, b, c], 1)]
        S.write(story, carry(S.read(story), rows))
        self.assertEqual(self.call("POST", told, dict(captions={b: "灯下"}, base=now))[0], 409)
        self.assertEqual(self.call("POST", told, dict(captions={b: "灯下"}, base=seen()))[0], 200)
        self.assertEqual(S.read(story)["days"]["2025-12-03"], dict(title="新的", captions={"4": "雾散了", "3": "灯下"}, picks=[4, 2]))
        for wrong in (dict(), dict(note="x"), dict(title=3), dict(captions=[a]), dict(captions={"12": "x"}), dict(captions={a: 1}),
                      dict(picks=[]), dict(picks=[a, a]), dict(picks=[3]), dict(picks=a)):
            self.assertEqual(self.call("POST", told, dict(wrong, base=seen()))[0], 400, wrong)
        for wrong in (dict(title="海"), dict(title="海", base=None), dict(title="海", base=seen().upper()), dict(title="海", base=seen()[:15]), b"[]"):
            self.assertEqual(self.call("POST", told, wrong)[0], 400, wrong)
        gone = hashlib.sha256(b"gone").hexdigest()
        self.assertEqual(self.call("POST", told, dict(picks=[a, gone], base=seen()))[:2],
                         (409, dict(error="a photograph named is no longer in the trip: open the day again")))
        # Neither the day's entry nor the whole story is written while a job runs on the trip, as a prepare writes the story.
        self.server.jobs.active = "coast"
        refused = [self.call("POST", path, body)[0] for path, body in ((told, dict(title="海", base=seen())), ("/v1/trips/coast/story", S.read(story)))]
        self.server.jobs.active = "elsewhere"
        self.assertEqual((refused, self.call("POST", told, dict(title="海", base=seen()))[0]), ([409, 409], 200))
        self.server.jobs.active = None
        S.write(story, dict(S.read(story), sources={}))
        self.assertEqual(self.call("POST", told, dict(title="海", base=seen()))[:2], (409, dict(error="prepare the trip first")))

    def test_the_share_of_a_made_day_in_a_look_is_made_live_by_a_job_of_its_own(self):
        from sycamo.looks import looks
        self.assertEqual(self.call("POST", "/v1/trips", dict(trip="coast", title="海边", city="Coast"))[0], 201)
        days = "/v1/trips/coast/days/2025-12-03/"
        self.assertEqual(self.call("POST", days + "looks/nonesuch/live")[:2], (404, dict(error="no such look")))
        self.assertEqual(self.call("POST", days + "looks/film/live")[:2], (404, dict(error="make the day first")))
        trip = self.root / "trips" / "coast"
        folder = trip / "project" / "days" / "2025-12-03"
        folder.mkdir(parents=True)
        (trip / "project" / "project.private.json").write_text(json.dumps(dict(id="t", settings=dict(photos=str(trip / "photos")))), encoding="utf8")
        film = looks(["film"])[0]
        made = dict(started="2025-12-03T20:00:00+00:00", finished="2025-12-03T20:01:00+00:00")
        (folder / "day.private.json").write_text(json.dumps(dict(
            date="2025-12-03", picks=[], posters=[], carousel=[], stops=[], moments=[], hidden=[], design={}, made=made,
            looks=[dict(id="original", name="原图", files=[]), dict(id="film", version=film["version"], name=film["name"], files=[])])), encoding="utf8")
        # The same look of the same day asked for while it waits is the job asked for before.
        waiting = dict(id="0123456789ab", trip="coast", kind="live", options=dict(date="2025-12-03", look="film"), state="queued", asked=S.now())
        S.write(self.root / "jobs" / "0123456789ab.json", waiting)
        self.assertEqual(self.call("POST", days + "looks/film/live")[:2], (202, waiting))
        S.write(self.root / "jobs" / "0123456789ab.json", dict(waiting, state="done"))
        job = self.wait(self.call("POST", days + "looks/film/live")[1])
        self.assertEqual((job["state"], job["exit"], job["command"]), ("done", 0, ["live", str(self.server.root / "trips" / "coast" / "project"), "2025-12-03", "film"]), job.get("log"))
        record = json.loads((folder / "day.private.json").read_text(encoding="utf8"))
        self.assertEqual(record["looks"][1], dict(id="film", version=film["version"], name=film["name"], files=[], live={}))
        self.assertEqual(self.call("GET", days + "looks/film/live/01.mov")[:2], (404, dict(error="not made yet")))
        (folder / "looks" / "film" / "live").mkdir(parents=True, exist_ok=True)
        (folder / "looks" / "film" / "live" / "01.mov").write_bytes(b"moov")
        status, body, response = self.call("GET", days + "looks/film/live/01.mov")
        self.assertEqual((status, body, response.getheader("Content-Type")), (200, b"moov", "video/quicktime"))

    @unittest.skipUnless(av, "needs PyAV (extra: video)")
    def test_the_share_of_a_made_day_is_made_one_movie_by_a_job_of_its_own(self):
        from PIL import Image
        from sycamo.poster import SIZE
        from sycamo.themes import resolve
        self.assertEqual(self.call("POST", "/v1/trips", dict(trip="coast", title="海边", city="Coast"))[0], 201)
        days, cover = "/v1/trips/coast/days/2025-12-03/", ["posters/cover.jpg"]
        self.assertEqual(self.call("POST", days + "reel", dict(pictures=cover))[:2], (404, dict(error="make the day first")))
        for given in (dict(shape="1:1", pictures=cover), dict(), dict(pictures=[]), dict(pictures="posters/cover.jpg"),
                      dict(pictures=["../day.private.json"]), dict(pictures=["--day"]), dict(pictures=cover * 2)):
            self.assertEqual(self.call("POST", days + "reel", given)[0], 400, given)
        trip = self.root / "trips" / "coast"
        folder = trip / "project" / "days" / "2025-12-03"
        (folder / "posters").mkdir(parents=True)
        Image.new("RGB", SIZE, (230, 220, 200)).save(folder / "posters" / "cover.jpg")
        (trip / "project" / "project.private.json").write_text(json.dumps(dict(id="t", settings=dict(photos=str(trip / "photos")))), encoding="utf8")
        made = dict(started="2025-12-03T20:00:00+00:00", finished="2025-12-03T20:01:00+00:00")
        (folder / "day.private.json").write_text(json.dumps(dict(
            date="2025-12-03", picks=[], posters=[dict(template="cover", name="封面", file="posters/cover.jpg")], carousel=[], stops=[], moments=[],
            hidden=[], design=resolve("catalogue"), made=made, looks=[dict(id="original", name="原图", files=[])])), encoding="utf8")
        # The same share in the same shape asked for while its movie waits is the job asked for before.
        waiting = dict(id="0123456789ab", trip="coast", kind="reel", options=dict(date="2025-12-03", shape="9:16", pictures=cover), state="queued", asked=S.now())
        S.write(self.root / "jobs" / "0123456789ab.json", waiting)
        self.assertEqual(self.call("POST", days + "reel", dict(shape="9:16", pictures=cover))[:2], (202, waiting))
        S.write(self.root / "jobs" / "0123456789ab.json", dict(waiting, state="done"))
        job = self.wait(self.call("POST", days + "reel", dict(shape="9:16", pictures=cover))[1])
        self.assertEqual((job["state"], job["exit"], job["command"]),
                         ("done", 0, ["reel", str(self.server.root / "trips" / "coast" / "project"), "2025-12-03", "--shape", "9:16", "posters/cover.jpg"]), job.get("log"))
        movie = json.loads((folder / "day.private.json").read_text(encoding="utf8"))["reels"]["9:16"]
        self.assertEqual([movie["pictures"], movie["seconds"], movie["sound"]], [cover, 3.0, False])
        status, body, response = self.call("GET", days + movie["file"])
        self.assertEqual((status, response.getheader("Content-Type"), body[4:8]), (200, "video/mp4", b"ftyp"))

    @unittest.skipUnless(av, "needs PyAV (extra: video)")
    def test_a_prepare_asked_for_again_while_one_waits_is_that_one(self):
        with mock.patch.object(S.Jobs, "work", lambda self: None):
            server = self.start(LOCAL)
        self.assertEqual(self.call("POST", "/v1/trips", dict(trip="wait", title="等", city="Coast"), server=server)[0], 201)
        asked = [self.call("POST", f"/v1/trips/wait/{kind}", server=server)[1] for kind in ("prepare", "prepare", "make", "make")]
        self.assertEqual([a["id"] for a in asked], [asked[0]["id"]] * 2 + [asked[2]["id"]] * 2)
        self.assertNotEqual(asked[0]["id"], asked[2]["id"])
        self.assertEqual(self.call("POST", "/v1/trips/wait/days/2026-06-02/build", dict(off=[], on=[]), server=server)[0], 202)
        trip = self.call("GET", "/v1/trips/wait", server=server)[1]
        self.assertEqual((trip["preparing"], trip["making"], trip["prepare_makes_days"]), ("queued", {"2026-06-02": "queued"}, False))
        # A prepare under way may have read the originals before the last ones arrived, so another is queued behind it.
        S.write(server.jobs.folder / f"{asked[0]['id']}.json", dict(asked[0], state="running"))
        later = self.call("POST", "/v1/trips/wait/prepare", server=server)[1]
        self.assertNotEqual(later["id"], asked[0]["id"])
        self.assertEqual(self.call("GET", "/v1/trips/wait", server=server)[1]["preparing"], "running")

    def test_the_frames_of_the_clips_a_trip_was_sent_are_prepared_as_one_more_roll(self):
        self.assertEqual(self.call("POST", "/v1/trips", dict(trip="walk", title="走", city="Coast", zone="Europe/Lisbon"))[0], 201)
        sent = Path(self.tmp.name) / "sent"
        sent.mkdir()
        clip(sent / "walk.mp4", [1, 3], "2025-12-03T14:00:00.000000Z")
        clip(sent / "pier.mov", [5], "2025-12-05T17:18:00.000000Z")
        given = [("phone-a", p) for p in sorted((EXAMPLE / "photos" / "phone-a").glob("*.jpg"))]
        for device, path in given + [("phone-a", sent / "walk.mp4"), ("camcorder", sent / "pier.mov")]:
            self.assertEqual(self.call("PUT", f"/v1/trips/walk/files?device={device}&name={path.name}", path.read_bytes())[0], 201)
        self.assertEqual(self.call("PUT", "/v1/trips/walk/files?device=frames&name=a.jpg", b"a frame")[0], 400)
        prepared = self.wait(self.call("POST", "/v1/trips/walk/prepare")[1])
        self.assertEqual((prepared["state"], prepared["exit"], prepared["frames"]["exit"]), ("done", 0, 0), prepared.get("log"))
        self.assertTrue(10_000 < prepared["frames"]["peak_kb"] < 10_000_000, prepared["frames"]["peak_kb"])
        trip = self.server.root / "trips" / "walk"
        self.assertEqual(prepared["frames"]["command"], ["frames", str(trip / "photos"), "--out", str(trip / "photos" / "frames"),
                                                         "--roll", "camcorder", "--roll", "phone-a", "--lite"])
        # The device that sent only a clip is no roll of the scan, which takes the frames of its clip.
        self.assertEqual([c for i, c in enumerate(prepared["command"]) if prepared["command"][i - 1] == "--roll"], ["phone-a", "frames"])
        report = json.loads((trip / "photos" / "frames" / "frames.private.json").read_text(encoding="utf8"))
        frames = sorted("frames/" + f for e in report for f in e["frames"])
        self.assertEqual(len(frames), 3)
        rows = json.loads((trip / "project" / "work" / "stills" / "photos.private.json").read_text(encoding="utf8"))
        self.assertEqual(sorted(r["name"] for r in rows if r["roll"] == "frames"), frames)
        made = {f: (trip / "photos" / f).stat().st_mtime_ns for f in frames}
        again = self.wait(self.call("POST", "/v1/trips/walk/prepare")[1])
        self.assertEqual((again["state"], again["frames"]["exit"], again["command"][0]), ("done", 0, "prepare"), again.get("log"))
        self.assertEqual({f: (trip / "photos" / f).stat().st_mtime_ns for f in frames}, made)
        # Frames that cannot be saved leave the trip with those saved before.
        with mock.patch.object(S.Jobs, "frames", return_value=["frames", str(trip / "photos"), "--roll", "nowhere"]):
            failed = self.wait(self.call("POST", "/v1/trips/walk/prepare")[1])
        self.assertEqual((failed["state"], failed["exit"]), ("done", 0), failed.get("log"))
        self.assertNotEqual(failed["frames"]["exit"], 0)
        self.assertEqual(json.loads((trip / "project" / "project.private.json").read_text(encoding="utf8"))["settings"]["roll"], ["phone-a", "frames"])

    def test_a_day_made_through_the_service_is_the_day_of_the_command_line(self):
        story = json.loads((EXAMPLE / "story.json").read_text(encoding="utf8"))
        given = dict(trip="example", title="海边", city="Coast", zone="Europe/Lisbon", story=story)
        self.assertEqual(self.call("POST", "/v1/trips", given)[0], 201)
        for roll in ROLLS:
            for path in sorted(p for p in (EXAMPLE / "photos" / roll).iterdir() if p.is_file() and not p.name.startswith(".")):
                self.assertEqual(self.call("PUT", f"/v1/trips/example/files?device={roll}&name={path.name}", path.read_bytes())[0], 201)
        prepared = self.wait(self.call("POST", "/v1/trips/example/prepare")[1])
        self.assertEqual((prepared["state"], prepared["exit"]), ("done", 0), prepared.get("log"))
        self.assertNotIn("frames", prepared)
        # A Python with the engine loaded holds more than 10 MB, and a peak in bytes taken for kilobytes would pass 10 GB.
        self.assertTrue(10_000 < prepared["peak_kb"] < 10_000_000, prepared["peak_kb"])
        trip = self.call("GET", "/v1/trips/example")[1]
        self.assertIn("2025-12-03", trip["dates"])
        self.assertEqual(self.call("POST", "/v1/trips/example/days/2025-12-03/build", dict(off=["nonesuch"]))[0], 400)
        self.assertEqual(self.call("POST", "/v1/trips/example/days/2025-12-03/build", dict(member="a"))[0], 400)
        self.assertEqual(self.call("POST", "/v1/trips/example/days/2025-12-03/build", dict(on=["food"]))[0], 400)
        made = self.wait(self.call("POST", "/v1/trips/example/days/2025-12-03/build", dict(off=["food", "video", "live"], on=["essay"]))[1])
        self.assertEqual((made["state"], made["exit"]), ("done", 0), made.get("log"))
        project = self.root / "trips" / "example" / "project"
        with contextlib.redirect_stdout(io.StringIO()):
            command(["day", str(project), "2025-12-03", "--out", str(Path(self.tmp.name) / "cli"), "--disable", "food", "--disable", "video",
                     "--disable", "live", "--enable", "essay"])
        served, cli = project / "days" / "2025-12-03", Path(self.tmp.name) / "cli"
        pictures = sorted(p.relative_to(cli) for p in cli.rglob("*.jpg"))
        self.assertTrue(pictures)
        self.assertEqual([(served / p).read_bytes() for p in pictures], [(cli / p).read_bytes() for p in pictures])
        one, two = (json.loads((d / "day.private.json").read_text(encoding="utf8")) for d in (served, cli))
        self.assertEqual({k: v for k, v in one.items() if k != "made"}, {k: v for k, v in two.items() if k != "made"})
        day = self.call("GET", "/v1/trips/example")[1]["days"]["2025-12-03"]
        self.assertEqual((day["picks"], day["off"], day["on"], day["photos_since"], day["scan_since"], day["story_since"], day["previews"], day["chosen"]),
                         (len(one["picks"]), ["food", "live", "video"], ["essay"], 0, False, False, True, None))
        cover = next(p["file"] for p in one["posters"] if "file" in p)
        self.assertEqual(self.call("PUT", "/v1/trips/example/days/2025-12-03/choice", dict(cover=cover, look="film", base=0))[0], 200)
        self.assertEqual(self.call("GET", "/v1/trips/example")[1]["days"]["2025-12-03"]["chosen"], cover)
        for name in [*one["looks"][1]["files"], "small/" + cover, "small/" + one["looks"][1]["files"][0], "small/carousel/01.jpg", one["passed"][0]["small"]]:
            status, picture, response = self.call("GET", f"/v1/trips/example/days/2025-12-03/{name}")
            self.assertEqual((status, response.getheader("Content-Type"), picture), (200, "image/jpeg", (served / name).read_bytes()), name)
        self.assertEqual(self.call("GET", "/v1/trips/example/days/2025-12-03/looks/film/../../day.private.json")[0], 404)
        # A picture asked for by the version of its day may be kept and one asked for without it is read anew. One asked
        # for by a version the day no longer has is refused, so that a share never mixes two versions of the day.
        version = "?v=" + quote(one["made"]["finished"], safe="")
        asked = [self.call("GET", f"/v1/trips/example/days/2025-12-03/{cover}{query}") for query in (version, "", "?v=2025-12-03T00%3A00%3A00%2B00%3A00")]
        self.assertEqual([(status, response.getheader("Cache-Control")) for status, _, response in asked],
                         [(200, "private, max-age=31536000, immutable"), (200, "no-store"), (409, "no-store")])
        self.assertEqual((asked[0][1], asked[2][1]), ((served / cover).read_bytes(), dict(error="the day was made again since: open it again")))
        record = served / "day.private.json"
        kept = record.read_text(encoding="utf8")
        for given, on in ((dict(off=["food"]), ["essay"]), (dict(off=["essay", "food"]), []), (dict(off=["food"], on=["essay", "video"]), ["essay"])):
            record.write_text(json.dumps(dict({k: v for k, v in one.items() if k != "on"}, **given)), encoding="utf8")
            self.assertEqual(self.call("GET", "/v1/trips/example")[1]["days"]["2025-12-03"]["on"], on, given)
        record.write_text(kept, encoding="utf8")
        days = "/v1/trips/example/days/2025-12-03/"
        self.assertEqual(self.call("GET", days + "video/day.mp4")[:2], (404, dict(error="not made yet")))
        (served / "video").mkdir()
        (served / "video" / "day.mp4").write_bytes(bytes(range(10)))
        status, whole, response = self.call("GET", days + "video/day.mp4")
        self.assertEqual((status, whole, response.getheader("Content-Type"), response.getheader("Accept-Ranges")), (200, bytes(range(10)), "video/mp4", "bytes"))
        for asked, part, where in (("bytes=2-5", bytes(range(2, 6)), "bytes 2-5/10"), ("bytes=7-", bytes(range(7, 10)), "bytes 7-9/10"),
                                   ("bytes=-3", bytes(range(7, 10)), "bytes 7-9/10"), ("bytes=8-20", bytes([8, 9]), "bytes 8-9/10"),
                                   ("bytes=-20", bytes(range(10)), "bytes 0-9/10")):
            status, body, response = self.call("GET", days + "video/day.mp4", headers={"Range": asked})
            self.assertEqual((status, body, response.getheader("Content-Range")), (206, part, where), asked)
        self.assertEqual(self.call("GET", days + "video/day.mp4", headers={"Range": "bytes=10-"})[0], 416)
        self.assertEqual(self.call("GET", days + "video/day.mp4", headers={"Range": "bytes=0-1,4-5"})[:2], (200, bytes(range(10))))
        status, body, response = self.call("HEAD", days + "video/day.mp4", headers={"Range": "bytes=2-5"})
        self.assertEqual((status, body, response.getheader("Content-Length")), (206, b"", "4"))
        self.assertEqual([self.call("GET", days + "video/day.mp4" + query, headers={"Range": "bytes=2-5"})[:2] for query in (version, "?v=1")],
                         [(206, bytes(range(2, 6))), (409, dict(error="the day was made again since: open it again"))])
        # The movie of a Live Photo is served the same way, as QuickTime.
        self.assertEqual(self.call("GET", days + "live/01.mov")[:2], (404, dict(error="not made yet")))
        (served / "live").mkdir()
        (served / "live" / "01.mov").write_bytes(bytes(range(10)))
        status, body, response = self.call("GET", days + "live/01.mov", headers={"Range": "bytes=2-5"})
        self.assertEqual((status, body, response.getheader("Content-Type")), (206, bytes(range(2, 6)), "video/quicktime"))
        status, poster, _ = self.call("GET", f"/v1/trips/example/days/2025-12-03/{day['posters'][0]}")
        self.assertEqual((status, poster), (200, (served / day["posters"][0]).read_bytes()))
        self.assertEqual(self.call("GET", "/v1/trips/example/book/review.html")[0], 404)
        status, current, _ = self.call("GET", "/v1/trips/example/story")
        self.assertEqual(status, 200)

        def stale(story):
            self.assertEqual(self.call("POST", "/v1/trips/example/story", story)[0], 200)
            return self.call("GET", "/v1/trips/example")[1]["days"]["2025-12-03"]["story_since"]

        titled = current.get("days", {})
        # Another day's title leaves the day as it was made, its own title does not, and the story it read is fresh again.
        self.assertEqual([stale(dict(current, days=dict(titled, **{date: dict(titled.get(date, {}), title="新的标题")})))
                          for date in ("2025-12-04", "2025-12-03")] + [stale(current)], [False, True, False])
        (project / ".running").touch()
        self.assertEqual(self.call("POST", "/v1/trips/example/story", dict(current, keep=[1]))[0], 409)
        (project / ".running").unlink()
        self.assertEqual(self.call("POST", "/v1/trips/example/story", dict(current, keep=[1]))[0], 200)
        self.assertEqual(self.call("PUT", "/v1/trips/example/files?device=late&name=late.jpg", b"an original sent later")[0], 201)
        later = self.call("GET", "/v1/trips/example")[1]["days"]["2025-12-03"]
        # An original sent is in no scan until a prepare reads it.
        self.assertEqual((later["photos_since"], later["scan_since"], later["story_since"]), (1, False, True))
        self.assertEqual(json.loads((project / "story.private.json").read_text(encoding="utf8"))["keep"], [1])
