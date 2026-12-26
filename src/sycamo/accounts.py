"""The people of a service that keeps accounts, their devices, and the trips each may reach.

A service with accounts answers a person's devices for the trips they belong to and for no other. A person
comes in by an invite. An invite the operator made lets them start trips of their own. One a trip's owner
made makes them a contributor or a viewer of that trip, and a person already signed in joins with the
account they have. A device of a person lets in another with a short code that lasts ten minutes. A
computer let in that way may be held to sending originals to one trip, until a day and up to a number of
bytes, so that an agent acting for the person can do nothing else.

Everything lies in JSON files beside the service's devices, each written whole under one lock that the
service and its command line share. Tokens and codes are kept only as their SHA-256.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import hmac
import re
import secrets

ROLES = ("owner", "contributor", "viewer")
KINDS = ("browser", "phone", "computer")
PERSON = re.compile(r"[0-9a-f]{8}")
# Capitals and digits that no one reading a code aloud or copying it by hand takes for one another.
LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
PAIRING = timedelta(minutes=10)


def now():
    return datetime.now(timezone.utc)


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


@contextmanager
def held(root):
    """The lock under which the people, devices and invites of root are read and written."""
    root.mkdir(parents=True, exist_ok=True)
    with open(root / "accounts.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def files(root):
    from .serve import read
    return (read(root / "people.private.json", {}), read(root / "devices.private.json", {}),
            read(root / "invites.private.json", {}))


def lasted(record, at=None):
    """Whether a device's or a code's time is up."""
    return "until" in record and datetime.fromisoformat(record["until"]) <= (at or now())


def lookup(root, token):
    """The name and record of the device that holds token, or None and None. Every device is compared in
    constant time, and one whose time is up holds nothing."""
    if not token:
        return None, None
    found = digest(token)
    named = [(name, d) for name, d in files(root)[1].items() if hmac.compare_digest(found, d["sha256"])]
    return named[0] if named and not lasted(named[0][1]) else (None, None)


def device(devices, person, kind, **grant):
    """A new device of a person, put into devices: its name and its token."""
    while True:
        name = f"{person}-{kind}-{secrets.token_hex(2)}"
        if name not in devices:
            break
    token = secrets.token_urlsafe(32)
    devices[name] = dict(sha256=digest(token), added=now().isoformat(timespec="seconds"), person=person, kind=kind, **grant)
    return name, token


def invite(root, trip=None, role="contributor", days=7, uses=1, trips=0, by=None):
    """A new invite's code and the time it lasts to. Without trip it is the operator's, which lets a person
    start trips of their own, as many as trips. With trip it makes whoever comes in by it a member of that
    trip in role, the number of times uses allows."""
    from .serve import write
    if role not in ROLES[1:]:
        raise ValueError("an invite makes a contributor or a viewer")
    code = secrets.token_urlsafe(24)
    until = (now() + timedelta(days=days)).isoformat(timespec="seconds")
    with held(root):
        invites = files(root)[2]
        invites = {k: v for k, v in invites.items() if not lasted(v)}
        invites[digest(code)] = dict(trip=trip, role=role if trip else None, trips=0 if trip else trips, left=uses,
                                     made=now().isoformat(timespec="seconds"), until=until, by=by)
        write(root / "invites.private.json", invites)
    return code, until


def join(root, code, name, kind, person=None, member=None):
    """Spend an invite's code: a new person named name with a device of kind, or, given person, the person
    already signed in, who adds the invite's trip to theirs. member(trip, person, role) makes the trip
    take the person in. Gives the person, the trip and, for a new device, its name and token. Raises
    LookupError for a code that is not an invite or whose time is up, and ValueError for an invite to
    start trips spent by someone who has an account."""
    from .serve import write
    with held(root):
        people, devices, invites = files(root)
        key = digest(code)
        found = invites.get(key)
        if not found or lasted(found) or found["left"] < 1:
            raise LookupError("no such invite, or its time is up")
        if person and not found["trip"]:
            raise ValueError("you have an account already: an invite to start trips is for someone new")
        made = dict(person=person, trip=found["trip"])
        if not person:
            while True:
                made["person"] = secrets.token_hex(4)
                if made["person"] not in people:
                    break
        if found["trip"]:
            member(found["trip"], made["person"], found["role"])
        if not person:
            people[made["person"]] = dict(name=name, trips=found["trips"], added=now().isoformat(timespec="seconds"), by=found["by"])
            made["device"], made["token"] = device(devices, made["person"], kind)
            write(root / "people.private.json", people)
            write(root / "devices.private.json", devices)
        found["left"] -= 1
        if found["left"]:
            invites[key] = found
        else:
            del invites[key]
        write(root / "invites.private.json", invites)
    return made


def invited(root, trip):
    """The invites to trip whose time is not up, each by the first twelve digits of its code's SHA-256."""
    return [dict(id=k[:12], role=v["role"], until=v["until"], left=v["left"]) for k, v in files(root)[2].items()
            if v.get("trip") == trip and not lasted(v)]


def uninvite(root, trip, ident):
    """Withdraw the invite to trip that ident names."""
    from .serve import write
    with held(root):
        invites = files(root)[2]
        gone = [k for k, v in invites.items() if v.get("trip") == trip and k[:12] == ident]
        if not gone:
            raise LookupError("no such invite")
        write(root / "invites.private.json", {k: v for k, v in invites.items() if k not in gone})


def pairing(root, person, kind, scope="all", trip=None, days=None, limit=None):
    """A code that lets one more device of a person in, and the time it lasts to. A computer may be held to
    sending originals to trip, for days and up to limit bytes."""
    from .serve import read, write
    code = "".join(secrets.choice(LETTERS) for _ in range(10))
    until = (now() + PAIRING).isoformat(timespec="seconds")
    grant = dict(scope=scope)
    if scope == "upload":
        grant.update(trip=trip, until=(now() + timedelta(days=days)).isoformat(timespec="seconds"), bytes=limit, sent=0)
    with held(root):
        pairings = {k: v for k, v in read(root / "pairings.private.json", {}).items() if not lasted(v)}
        pairings[digest(code)] = dict(person=person, kind=kind, grant=grant, until=until)
        write(root / "pairings.private.json", pairings)
    return code, until


def pair(root, code):
    """Spend a pairing code: the new device's person, name, token and what it may do. Raises LookupError
    for a code that is not a pairing or whose time is up."""
    from .serve import read, write
    with held(root):
        pairings = read(root / "pairings.private.json", {})
        found = pairings.pop(digest(code.strip().upper()), None)
        if not found or lasted(found):
            raise LookupError("no such code, or its time is up")
        people, devices, _ = files(root)
        if found["person"] not in people:
            raise LookupError("no such code, or its time is up")
        name, token = device(devices, found["person"], found["kind"], **{k: v for k, v in found["grant"].items() if v is not None})
        write(root / "devices.private.json", devices)
        write(root / "pairings.private.json", pairings)
    return dict(person=found["person"], kind=found["kind"], device=name, token=token, **found["grant"])


def sent(root, name, size):
    """Count size bytes against a device held to a number of bytes, or say that they do not fit."""
    from .serve import write
    with held(root):
        devices = files(root)[1]
        d = devices.get(name)
        if d is None or (d.get("bytes") is not None and d["sent"] + size > d["bytes"]):
            return False
        if d.get("bytes") is not None:
            d["sent"] += size
            write(root / "devices.private.json", devices)
        return True


def forget(root, person, name=None):
    """Withdraw one device of a person, or all of them and the person with them, and every invite and
    pairing code the person made."""
    from .serve import read, write
    with held(root):
        people, devices, invites = files(root)
        mine = [n for n, d in devices.items() if d.get("person") == person and name in (None, n)]
        if name and not mine:
            raise LookupError("no such device of yours")
        for n in mine:
            del devices[n]
        write(root / "devices.private.json", devices)
        if name is None:
            people.pop(person, None)
            write(root / "people.private.json", people)
            write(root / "invites.private.json", {k: v for k, v in invites.items() if v.get("by") != person})
            pairings = read(root / "pairings.private.json", {})
            write(root / "pairings.private.json", {k: v for k, v in pairings.items() if v["person"] != person})


def revoke(root, trip, person=None):
    """Withdraw the devices held to sending to trip, of one person or of all, and the trip's invites."""
    from .serve import write
    with held(root):
        _, devices, invites = files(root)
        write(root / "devices.private.json", {n: d for n, d in devices.items()
                                               if not (d.get("trip") == trip and person in (None, d.get("person")))})
        if person is None:
            write(root / "invites.private.json", {k: v for k, v in invites.items() if v.get("trip") != trip})
