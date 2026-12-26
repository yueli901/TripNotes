"""A service with accounts: who comes in and how, what each person reaches in each trip and in which role,
what a computer let in to send originals may do, and what withdrawing an original, removing a trip or
removing a person leaves behind."""
import contextlib
from datetime import datetime, timezone
import hashlib
import http.client
import io
import ipaddress
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock

from sycamo import accounts as A
from sycamo import serve as S

LOCAL = ipaddress.ip_network("127.0.0.0/8")


class Accounts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "service"
        # The jobs wait in their queue, and a test runs the one it needs by hand.
        idle = mock.patch.object(S.Jobs, "work", lambda self: None)
        idle.start()
        self.addCleanup(idle.stop)
        self.server = self.start()

    def start(self, **more):
        server = S.serve(self.root, "127.0.0.1", 0, dict(lite=True, days=False, accounts=True, trip_files=5, trip_bytes=1000, **more), LOCAL)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def call(self, method, path, body=None, token=None, headers=None, server=None):
        connection = http.client.HTTPConnection("127.0.0.1", (server or self.server).server_address[1], timeout=30)
        sent = dict(headers or {})
        if token:
            sent["Authorization"] = "Bearer " + token
        connection.request(method, path, body=body if body is None or isinstance(body, bytes) else json.dumps(body).encode(), headers=sent)
        response = connection.getresponse()
        raw = response.read()
        connection.close()
        kind = response.getheader("Content-Type") or ""
        return response.status, json.loads(raw) if raw and kind.startswith("application/json") else raw, response

    def person(self, name, trips=1):
        """Someone new, by an invite of the operator, on a phone: their id and token."""
        code, _ = A.invite(self.root, trips=trips)
        status, made, _ = self.call("POST", "/v1/join", dict(code=code, name=name, kind="phone"))
        self.assertEqual(status, 200, made)
        return made["person"], made["token"]

    def trip(self, token, title="海边"):
        status, made, _ = self.call("POST", "/v1/trips", dict(trip="chosen", title=title, city="Coast"), token=token)
        self.assertEqual(status, 201, made)
        return made["trip"]

    def invited(self, owner, trip, role="contributor", name="Ben", token=None):
        """Someone who joins a trip by its owner's invite: their id and their phone's token, or with token the
        person already signed in on it."""
        code = self.call("POST", f"/v1/trips/{trip}/invites", dict(role=role), token=owner)[1]["code"]
        status, made, _ = self.call("POST", "/v1/join", dict(code=code, name=name, kind="phone"), token=token)
        self.assertEqual(status, 200, made)
        return made["person"], made.get("token", token)

    def send(self, token, trip, data, name="a.jpg", device="phone"):
        sha = hashlib.sha256(data).hexdigest()
        return (*self.call("PUT", f"/v1/trips/{trip}/files/{sha}?device={device}&name={name}", data, token=token)[:2], sha)

    def test_a_person_comes_in_by_an_invite_and_reaches_only_the_trips_they_belong_to(self):
        ana, a = self.person("Ana")
        me = self.call("GET", "/v1/me", token=a)[1]
        self.assertEqual((me["person"], me["name"], me["kind"], me["trips"]), (ana, "Ana", "phone", 1))
        self.assertNotIn(a, (self.root / "devices.private.json").read_text())
        code, _ = A.invite(self.root)
        self.assertEqual(self.call("POST", "/v1/join", dict(code=code, name=" "))[0], 400)
        self.assertEqual(self.call("POST", "/v1/join", dict(code=code, name="Bo", kind="phone"))[0], 200)
        self.assertEqual(self.call("POST", "/v1/join", dict(code=code, name="Bo", kind="phone"))[0], 404)
        # The service names the trip, its starter owns it, and an invite of the operator allows one trip here.
        status, made, _ = self.call("POST", "/v1/trips", dict(trip="chosen", title="海边", city="Coast"), token=a)
        self.assertEqual(status, 201)
        self.assertRegex(made["trip"], r"t[0-9a-f]{10}")
        self.assertEqual(made["people"], {ana: "owner"})
        trip = made["trip"]
        self.assertEqual(self.call("POST", "/v1/trips", dict(title="山", city="Hills"), token=a)[0], 403)
        # A browser that joins keeps its token as a cookie and is never shown it.
        invite = self.call("POST", f"/v1/trips/{trip}/invites", dict(role="contributor", days=2, uses=2), token=a)[1]
        self.assertEqual((invite["role"], invite["uses"], invite["link"]), ("contributor", 2, None))
        status, made, response = self.call("POST", "/v1/join", dict(code=invite["code"], name="Ben"))
        cookie = response.getheader("Set-Cookie")
        self.assertEqual((status, "token" in made), (200, False))
        self.assertTrue("HttpOnly" in cookie and "SameSite=Strict" in cookie and "Secure" not in cookie, cookie)
        jar = dict(Cookie=cookie.split(";")[0])
        self.assertEqual([(t["trip"], t["role"], "people" in t) for t in self.call("GET", "/v1/trips", headers=jar)[1]],
                         [(trip, "contributor", False)])
        self.assertEqual(self.call("POST", "/v1/trips", dict(title="山", city="Hills"), headers=jar)[0], 403)
        # Someone with a trip of their own reaches none of Ana's, nor its jobs.
        cam, c = self.person("Cam")
        own = self.trip(c, "城")
        job = self.call("POST", f"/v1/trips/{trip}/prepare", token=a)[1]
        for path in (f"/v1/trips/{trip}", f"/v1/trips/{trip}/files", f"/v1/jobs/{job['id']}", f"/v1/trips/{trip}/days/2026-06-02/day.private.json"):
            self.assertEqual(self.call("GET", path, token=c)[0], 404, path)
        self.assertEqual([t["trip"] for t in self.call("GET", "/v1/trips", token=c)[1]], [own])
        self.assertEqual(self.call("GET", "/v1/jobs", token=c)[1], [])
        self.assertEqual([j["id"] for j in self.call("GET", "/v1/jobs", token=a)[1]], [job["id"]])
        # Signed in, Cam joins Ana's trip with the account he has, and an invite to start trips is not for him.
        self.assertEqual(self.invited(a, trip, "viewer", token=c), (cam, c))
        self.assertEqual(dict((t["trip"], t["role"]) for t in self.call("GET", "/v1/trips", token=c)[1]), {own: "owner", trip: "viewer"})
        self.assertEqual(self.call("POST", "/v1/join", dict(code=A.invite(self.root)[0]), token=c)[0], 409)
        self.assertEqual(sorted((p["name"], p["role"]) for p in self.call("GET", f"/v1/trips/{trip}/people", token=c)[1]),
                         [("Ana", "owner"), ("Ben", "contributor"), ("Cam", "viewer")])
        # A device made without a person, as a household's are, reaches nothing, and a service with accounts makes none.
        self.assertEqual(self.call("GET", "/v1/me", token=S.add_device(self.root, "old-phone"))[0], 401)
        (self.root / "settings.private.json").write_text(json.dumps(dict(accounts=True, site="https://app.example/")))
        with self.assertRaises(ValueError):
            S.main([str(self.root), "--add-device", "new-phone"])
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            S.main([str(self.root), "--invite", "2"])
        code, link = printed.getvalue().split()
        self.assertEqual(link, "https://app.example/#/join/" + code)
        status, made, _ = self.call("POST", "/v1/join", dict(code=code, name="Dee", kind="computer"))
        self.assertEqual((status, self.call("GET", "/v1/me", token=made["token"])[1]["trips"]), (200, 2))
        secure = self.start(secure=True, site="https://app.example")
        status, made, response = self.call("POST", "/v1/join", dict(code=A.invite(self.root)[0], name="Eve"), server=secure)
        self.assertIn("; Secure", response.getheader("Set-Cookie"))
        invite = self.call("POST", f"/v1/trips/{trip}/invites", dict(role="viewer"), token=a, server=secure)[1]
        self.assertEqual(invite["link"], "https://app.example/#/join/" + invite["code"])

    def test_each_role_in_a_trip_does_what_it_may_and_anyone_may_leave(self):
        ana, a = self.person("Ana")
        trip = self.trip(a)
        ben, b = self.invited(a, trip)
        cam, c = self.invited(a, trip, "viewer", "Cam")
        self.assertEqual(self.call("GET", f"/v1/trips/{trip}", token=c)[1]["role"], "viewer")
        for method, path in (("POST", "prepare"), ("POST", "days/2026-06-02/build"), ("PUT", "days/2026-06-02/choice"),
                             ("POST", "days/2026-06-02/story"), ("POST", "posts")):
            self.assertEqual(self.call(method, f"/v1/trips/{trip}/{path}", {}, token=c)[0], 403, path)
        self.assertEqual(self.send(c, trip, b"x" * 10)[0], 403)
        self.assertEqual(self.send(b, trip, b"x" * 10)[0], 201)
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/prepare", token=b)[0], 202)
        for method, path in (("POST", "invites"), ("GET", "invites"), ("POST", "make"), ("POST", "story"), ("POST", "remove"),
                             ("POST", f"people/{cam}/remove")):
            self.assertEqual(self.call(method, f"/v1/trips/{trip}/{path}", {}, token=b)[0], 403, path)
        for role in ("contributor", "viewer"):
            self.call("POST", f"/v1/trips/{trip}/invites", dict(role=role), token=a)
        listed = self.call("GET", f"/v1/trips/{trip}/invites", token=a)[1]
        self.assertEqual([i["role"] for i in listed], ["contributor", "viewer"])
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/invites/{listed[0]['id']}/remove", token=a)[0], 200)
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/invites/{listed[0]['id']}/remove", token=a)[0], 404)
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/invites", dict(role="owner"), token=a)[0], 400)
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/invites", dict(days=S.MOST_DAYS + 1), token=a)[0], 400)
        # The viewer leaves, the owner takes the contributor out, and neither reaches the trip after. The owner stays.
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/people/{cam}/remove", token=c)[0], 200)
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/people/{ben}/remove", token=a)[0], 200)
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/people/{ana}/remove", token=a)[0], 409)
        for token in (b, c):
            self.assertEqual(self.call("GET", f"/v1/trips/{trip}", token=token)[0], 404)
        self.assertEqual(list(S.read(self.root / "trips" / trip / "trip.json")["people"]), [ana])

    def test_each_persons_originals_are_kept_apart_within_the_trips_bounds(self):
        ana, a = self.person("Ana")
        trip = self.trip(a)
        ben, b = self.invited(a, trip)
        folder = self.root / "trips" / trip
        status, entry, sha = self.send(a, trip, b"a" * 100)
        self.assertEqual((status, entry["device"], entry["person"]), (201, f"{ana}.phone", ana))
        self.assertEqual(self.send(b, trip, b"b" * 100)[:2][0], 201)
        self.assertEqual((folder / "photos" / f"{ben}.phone" / "a.jpg").read_bytes(), b"b" * 100)
        self.assertEqual(self.call("HEAD", f"/v1/trips/{trip}/files/{sha}?device=phone", token=b)[0], 404)
        self.assertEqual(self.call("HEAD", f"/v1/trips/{trip}/files/{sha}", token=b)[0], 200)
        self.assertEqual(self.send(a, trip, b"c", device="p" * 32)[0], 400)
        # The trip keeps at most five originals and 1000 bytes, and the disk keeps the room the settings ask for.
        self.assertEqual(self.send(a, trip, b"d" * 801, "d.jpg")[0], 507)
        self.assertEqual(self.send(a, trip, b"d" * 795, "d.jpg")[0], 201)
        self.server.settings["keep_free"] = 1 << 60
        self.assertEqual(self.send(a, trip, b"e", "e.jpg")[0], 507)
        del self.server.settings["keep_free"]
        for name in ("e.jpg", "f.jpg"):
            self.assertEqual(self.send(a, trip, name[:1].encode(), name)[0], 201)
        status, refused, _ = self.send(a, trip, b"g", "g.jpg")
        self.assertEqual(status, 507, refused)
        self.assertEqual(sorted({f["person"] for f in S.read(folder / "files.json")}), sorted({ana, ben}))

    def test_a_computer_let_in_to_send_originals_does_nothing_else(self):
        ana, a = self.person("Ana", trips=2)
        trip, other = self.trip(a), self.trip(a, "山")
        cam, c = self.person("Cam")
        theirs = self.trip(c, "城")
        asked = dict(kind="computer", scope="upload", trip=trip, days=1, bytes=150)
        self.assertEqual(self.call("POST", "/v1/pairings", dict(asked, trip=theirs), token=a)[0], 404)
        for wrong in (dict(days=0), dict(days=S.MOST_DAYS + 1), dict(bytes=0), dict(days=True), dict(scope="all and more")):
            self.assertEqual(self.call("POST", "/v1/pairings", dict(asked, **wrong), token=a)[0], 400, wrong)
        status, paired, _ = self.call("POST", "/v1/pairings", asked, token=a)
        self.assertEqual(status, 201)
        self.assertRegex(paired["code"], f"[{A.LETTERS}]{{10}}")
        status, made, _ = self.call("POST", "/v1/pair", dict(code=" " + paired["code"].lower() + " "))
        self.assertEqual((status, made["scope"], made["trip"], made["kind"], made["person"]), (200, "upload", trip, "computer", ana))
        self.assertEqual(self.call("POST", "/v1/pair", dict(code=paired["code"]))[0], 404)
        agent = made["token"]
        me = self.call("GET", "/v1/me", token=agent)[1]
        self.assertEqual((me["scope"], me["trip"], me["bytes"], me["sent"], "sha256" in me), ("upload", trip, 150, 0, False))
        self.assertEqual(self.send(agent, trip, b"a" * 100)[0], 201)
        self.assertEqual(self.call("HEAD", f"/v1/trips/{trip}/files/{hashlib.sha256(b'a' * 100).hexdigest()}?device=phone", token=agent)[0], 200)
        self.assertEqual(self.call("GET", f"/v1/trips/{trip}/files", token=agent)[0], 200)
        self.assertEqual(self.send(agent, trip, b"b" * 100, "b.jpg")[0], 403)
        self.assertEqual(self.send(agent, trip, b"b" * 50, "b.jpg")[0], 201)
        status, job, _ = self.call("POST", f"/v1/trips/{trip}/prepare", token=agent)
        self.assertEqual((status, self.call("GET", f"/v1/jobs/{job['id']}", token=agent)[0]), (202, 200))
        for method, path in (("GET", "/v1/trips"), ("GET", f"/v1/trips/{trip}"), ("PUT", f"/v1/trips/{other}/files?device=phone&name=c.jpg"),
                             ("POST", f"/v1/trips/{trip}/files/{'0' * 64}/remove"), ("POST", "/v1/pairings"), ("GET", "/v1/devices"),
                             ("GET", f"/v1/trips/{trip}/book/album.pdf"), ("POST", "/v1/me/remove"), ("GET", "/v1/jobs")):
            self.assertEqual(self.call(method, path, b"c", token=agent)[0], 403, path)
        # Ana sees the computer among her devices and withdraws it, and a grant whose time is up holds nothing.
        devices = self.call("GET", "/v1/devices", token=a)[1]
        self.assertEqual(sorted((d["kind"], d["scope"] if "scope" in d else None, d["this"]) for d in devices),
                         [("computer", "upload", False), ("phone", None, True)])
        self.assertFalse(any("sha256" in d for d in devices))
        self.assertEqual(self.call("POST", f"/v1/devices/{made['device']}/remove", token=c)[0], 404)
        self.assertEqual(self.call("POST", f"/v1/devices/{made['device']}/remove", token=a)[0], 200)
        self.assertEqual(self.call("GET", "/v1/me", token=agent)[0], 401)
        again = self.call("POST", "/v1/pair", dict(code=self.call("POST", "/v1/pairings", asked, token=a)[1]["code"]))[1]
        devices = S.read(self.root / "devices.private.json")
        devices[again["device"]]["until"] = "2000-01-01T00:00:00+00:00"
        S.write(self.root / "devices.private.json", devices)
        self.assertEqual(self.call("GET", "/v1/me", token=again["token"])[0], 401)
        # Taking Ben out of the trip withdraws the computer he let in to send to it, and a browser paired keeps a cookie.
        ben, b = self.invited(a, trip)
        held = self.call("POST", "/v1/pair", dict(code=self.call("POST", "/v1/pairings", asked, token=b)[1]["code"]))[1]["token"]
        self.assertEqual(self.call("GET", "/v1/me", token=held)[0], 200)
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/people/{ben}/remove", token=a)[0], 200)
        self.assertEqual(self.call("GET", "/v1/me", token=held)[0], 401)
        self.assertEqual(self.call("GET", "/v1/me", token=b)[0], 200)
        status, made, response = self.call("POST", "/v1/pair", dict(code=self.call("POST", "/v1/pairings", dict(kind="browser"), token=a)[1]["code"]))
        self.assertEqual((status, "token" in made, made["kind"]), (200, False, "browser"))
        self.assertEqual(self.call("GET", "/v1/me", headers=dict(Cookie=response.getheader("Set-Cookie").split(";")[0]))[1]["person"], ana)

    def test_an_address_that_gives_ten_codes_that_are_not_codes_waits(self):
        code, _ = A.invite(self.root)
        for _ in range(S.TRIES):
            self.assertEqual(self.call("POST", "/v1/pair", dict(code="WRONGCODE2"))[0], 404)
        self.assertEqual(self.call("POST", "/v1/join", dict(code=code, name="Ana"))[0], 429)
        # Behind a proxy on this computer, each address it names counts on its own.
        proxied = dict(headers={"X-Forwarded-For": "198.51.100.4, 203.0.113.7"})
        self.assertEqual(self.call("POST", "/v1/join", dict(code=code, name="Ana"), **proxied)[0], 200)
        for _ in range(S.TRIES):
            self.call("POST", "/v1/pair", dict(code="WRONGCODE2"), **proxied)
        self.assertEqual(self.call("POST", "/v1/pair", dict(code="WRONGCODE2"), **proxied)[0], 429)
        self.assertEqual(self.call("POST", "/v1/pair", dict(code="WRONGCODE2"), headers={"X-Forwarded-For": "203.0.113.8"})[0], 404)

    def test_withdrawing_an_original_takes_it_and_whatever_was_made_from_it(self):
        ana, a = self.person("Ana")
        trip = self.trip(a)
        ben, b = self.invited(a, trip)
        cam, c = self.invited(a, trip, "viewer", "Cam")
        folder, jobs = self.root / "trips" / trip, self.server.jobs
        _, _, mine = self.send(a, trip, b"a" * 100)
        _, _, his = self.send(b, trip, b"b" * 100, "b.jpg")
        project = folder / "project"
        day = project / "days" / "2026-06-02"
        (day / "picks").mkdir(parents=True)
        (project / "project.private.json").write_text("{}")
        made = dict(started="2026-06-02T10:00:00+00:00", finished="2026-06-02T10:01:00+00:00", seconds=60)
        S.write(day / "day.private.json", dict(picks=[], posters=[], carousel=[], made=made))
        (day / "picks" / "01.jpg").write_bytes(b"pick")
        (project / "book").mkdir()
        (project / "book" / "album.pdf").write_bytes(b"%PDF")
        for kind in ("stills/0123", "insights/4567", "hashes/89ab"):
            (project / "store" / kind).mkdir(parents=True)
            (project / "store" / kind / "k.json").write_text(json.dumps(dict(sha256=his)))
        (folder / "photos" / S.FRAMES).mkdir()
        (folder / "photos" / S.FRAMES / "01.jpg").write_bytes(b"frame")
        self.assertEqual(self.call("GET", f"/v1/trips/{trip}/days/2026-06-02/picks/01.jpg", token=c)[0], 200)
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/files/{mine}/remove", token=b)[0], 404)
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/files/{his}/remove", token=c)[0], 403)
        status, gone, _ = self.call("POST", f"/v1/trips/{trip}/files/{his}/remove", token=b)
        self.assertEqual((status, gone["withdrawn"], gone["job"]["kind"]), (200, 1, "prepare"))
        self.assertFalse((folder / "photos" / f"{ben}.phone" / "b.jpg").exists())
        self.assertEqual([f["sha256"] for f in S.read(folder / "files.json")], [mine])
        self.assertEqual(S.read(folder / "withdrawn.json")["shas"], [his])
        # Until the prepare it asked for ends well, every day and the book are withheld.
        self.assertTrue(self.call("GET", f"/v1/trips/{trip}", token=c)[1]["withheld"])
        for path in ("days/2026-06-02/picks/01.jpg", "days/2026-06-02/day.private.json", "book/album.pdf"):
            self.assertEqual(self.call("GET", f"/v1/trips/{trip}/{path}", token=c)[0], 410, path)
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/days/2026-06-02/reel", dict(pictures=["posters/film.jpg"]), token=b)[0], 410)
        commands = []
        with mock.patch.object(S.Jobs, "command", lambda self, job: ["prepare", str(project)]), \
                mock.patch.object(S.Jobs, "step", lambda self, command, out: commands.append(command) or dict(exit=0, seconds=0.1, peak_kb=1)):
            jobs.run(gone["job"]["id"])
        self.assertEqual((len(commands), jobs.get(gone["job"]["id"])["state"]), (1, "done"))
        self.assertEqual(sorted(p.name for p in (project / "store").iterdir()), ["hashes"])
        self.assertFalse((folder / "photos" / S.FRAMES).exists())
        self.assertFalse(day.exists() or (project / "book").exists())
        marked = S.read(folder / "withdrawn.json")
        self.assertTrue(marked["cleared"] and not marked["shas"])
        self.assertFalse(self.call("GET", f"/v1/trips/{trip}", token=c)[1]["withheld"])
        (day / "picks").mkdir(parents=True)
        again = datetime.now(timezone.utc).isoformat()
        S.write(day / "day.private.json", dict(picks=[], posters=[], carousel=[], made=dict(started=again, finished=again)))
        (day / "picks" / "01.jpg").write_bytes(b"pick")
        self.assertEqual(self.call("GET", f"/v1/trips/{trip}/days/2026-06-02/picks/01.jpg", token=c)[0], 200)
        # A copy someone else still holds keeps the photograph in the trip, and the owner may withdraw any copy.
        self.send(b, trip, b"a" * 100, "a2.jpg")
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/files/{mine}/remove", token=b)[1]["withdrawn"], 1)
        self.assertEqual(S.read(folder / "withdrawn.json"), marked)
        self.assertEqual(self.call("GET", f"/v1/trips/{trip}/days/2026-06-02/picks/01.jpg", token=c)[0], 200)
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/files/{mine}/remove", token=a)[1]["withdrawn"], 1)
        self.assertEqual(S.read(folder / "files.json"), [])
        self.assertEqual(self.call("GET", f"/v1/trips/{trip}/days/2026-06-02/picks/01.jpg", token=c)[0], 410)
        # With no original left, the next prepare takes the whole project with it.
        S.prune(folder, jobs.marks)
        self.assertFalse(project.exists())

    def test_removing_a_trip_or_a_person_leaves_nothing_of_them(self):
        ana, a = self.person("Ana")
        trip = self.trip(a)
        ben, b = self.invited(a, trip)
        jobs = self.server.jobs
        job = self.call("POST", f"/v1/trips/{trip}/prepare", token=b)[1]
        held = self.call("POST", "/v1/pair", dict(code=self.call(
            "POST", "/v1/pairings", dict(kind="computer", scope="upload", trip=trip, days=1), token=b)[1]["code"]))[1]["token"]
        self.call("POST", f"/v1/trips/{trip}/invites", {}, token=a)
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/remove", token=a)[0], 409)
        with mock.patch.object(S.Jobs, "command", lambda self, job: ["prepare", "x"]), \
                mock.patch.object(S.Jobs, "step", lambda self, command, out: dict(exit=0, seconds=0.1, peak_kb=1)):
            jobs.run(job["id"])
        self.assertEqual(self.call("POST", f"/v1/trips/{trip}/remove", token=a)[0], 200)
        self.assertFalse((self.root / "trips" / trip).exists())
        self.assertEqual((list((self.root / "gone").iterdir()), list((self.root / "jobs").glob(job["id"] + ".*"))), ([], []))
        self.assertEqual((A.invited(self.root, trip), self.call("GET", "/v1/me", token=held)[0]), ([], 401))
        self.assertEqual(self.call("GET", f"/v1/trips/{trip}", token=b)[0], 404)
        # Ben leaves the service: what he sent to Ana's trip is withdrawn, the trip he owns goes, and so does he.
        ana, a = self.person("Ana again")
        trip = self.trip(a)
        ben, b = self.invited(a, trip, token=b)
        cam, c = self.invited(a, trip, "viewer", "Cam")
        self.send(b, trip, b"b" * 10)
        self.send(a, trip, b"a" * 10, "a.jpg")
        S.write(self.root / "people.private.json", dict(S.read(self.root / "people.private.json"), **{ben: dict(name="Ben", trips=1)}))
        own = self.trip(b, "山")
        self.call("POST", f"/v1/trips/{own}/invites", {}, token=b)
        self.assertEqual(self.call("POST", "/v1/me/remove", token=b)[0], 200)
        self.assertFalse((self.root / "trips" / own).exists())
        folder = self.root / "trips" / trip
        self.assertEqual([f["person"] for f in S.read(folder / "files.json")], [ana])
        self.assertNotIn(ben, S.read(folder / "trip.json")["people"])
        self.assertNotIn(ben, S.read(self.root / "people.private.json"))
        self.assertFalse(any(d["person"] == ben for d in S.read(self.root / "devices.private.json").values()))
        self.assertFalse(any(i.get("by") == ben for i in S.read(self.root / "invites.private.json").values()))
        self.assertEqual(self.call("GET", "/v1/me", token=b)[0], 401)
        self.assertEqual(self.call("POST", "/v1/me/remove", token=a)[0], 200)
        self.assertFalse(folder.exists())
        self.assertEqual(self.call("GET", "/v1/trips", token=c)[1], [])
