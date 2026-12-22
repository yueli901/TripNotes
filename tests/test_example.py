"""The bundled example stays safe to publish and builds end to end."""
import hashlib
import json
import struct
from pathlib import Path

import pytest
from PIL import Image

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "lisboa-porto"
JPEGS = sorted((EXAMPLE / "photos").rglob("*.jpg"))
MEMOS = sorted((EXAMPLE / "voice").glob("*.m4a"))


def markers(data):
    assert data[:2] == b"\xff\xd8"
    i = 2
    while data[i + 1] != 0xDA:
        size = struct.unpack(">H", data[i + 2:i + 4])[0]
        yield data[i + 1], data[i + 4:i + 2 + size]
        i += 2 + size


def atoms(data, start, end):
    while start + 8 <= end:
        size, kind = struct.unpack(">I4s", data[start:start + 8])
        yield kind, start, start + size
        start += size


def test_example_is_complete():
    names = {p.relative_to(EXAMPLE / "photos").as_posix() for p in (EXAMPLE / "photos").rglob("*") if p.is_file()}
    assert len(names) == 41 and {n.split("/")[0] for n in names} == {"phone-a", "phone-b", "camera"}
    assert len(MEMOS) == 11
    story = json.loads((EXAMPLE / "story.json").read_text(encoding="utf8"))
    assert sorted(story["days"]) == ["2025-12-02", "2025-12-03", "2025-12-04", "2025-12-05"]


@pytest.mark.parametrize("path", JPEGS, ids=lambda p: p.name)
def test_example_photo_has_only_minimal_exif(path):
    for marker, body in markers(path.read_bytes()):
        # Huffman and quantisation tables, baseline frame, JFIF and one EXIF block: no ICC, XMP, IPTC or comments.
        assert marker in (0xC0, 0xC4, 0xDB, 0xE0, 0xE1), hex(marker)
        if marker == 0xE1:
            assert body.startswith(b"Exif\0\0") and b"\xff\xd8" not in body
    exif = Image.open(path).getexif()
    assert set(exif) <= {271, 272, 34665}
    assert set(exif.get_ifd(0x8769)) <= {36867, 36881}
    assert not exif.get_ifd(0x8825)


def test_example_screenshot_has_no_metadata():
    for path in (EXAMPLE / "photos").rglob("*.png"):
        data, i, kinds = path.read_bytes(), 8, set()
        while i < len(data):
            size = struct.unpack(">I", data[i:i + 4])[0]
            kinds.add(data[i + 4:i + 8])
            i += 12 + size
        assert kinds == {b"IHDR", b"IDAT", b"IEND"}


@pytest.mark.parametrize("path", MEMOS, ids=lambda p: p.name)
def test_example_memo_has_only_a_gapless_tag(path):
    data = path.read_bytes()
    top = {kind: (a, b) for kind, a, b in atoms(data, 0, len(data))}
    assert set(top) <= {b"ftyp", b"moov", b"free", b"mdat"}
    moov = {kind: (a, b) for kind, a, b in atoms(data, top[b"moov"][0] + 8, top[b"moov"][1])}
    assert set(moov) <= {b"mvhd", b"trak", b"udta"}
    if b"udta" in moov:
        (kind, a, b), = atoms(data, moov[b"udta"][0] + 8, moov[b"udta"][1])
        meta = {kind: (x, y) for kind, x, y in atoms(data, a + 12, b)}
        tags = list(atoms(data, meta[b"ilst"][0] + 8, meta[b"ilst"][1]))
        assert kind == b"meta" and [t[0] for t in tags] == [b"----"]
        assert b"iTunSMPB" in data[tags[0][1]:tags[0][2]]


def test_example_transcripts_match_their_memos():
    memos = {hashlib.sha256(p.read_bytes()).hexdigest() for p in MEMOS}
    transcripts = {p.name.split(".")[0]: json.loads(p.read_text(encoding="utf8"))
                   for p in (EXAMPLE / "transcripts").glob("*.private.json")}
    assert set(transcripts) == memos
    for sha, transcript in transcripts.items():
        assert transcript["sha256"] == sha
        assert set(transcript) == {"engine", "model", "language", "duration", "segments", "sha256"}


def test_example_builds_without_models(tmp_path):
    from tripnotes.example import main

    out = tmp_path / "book"
    main(["--lite", "--out", str(out)])
    review = json.loads((out / "review.private.json").read_text(encoding="utf8"))
    assert review["errors"] == []
    assert review["pages"] >= 12 and review["excerpts"] >= 8
    for name in ("album.pdf", "spreads.pdf", "review.html", "adjustments.html"):
        assert (out / name).stat().st_size > 0
    record = {p.name.split(".")[0]: json.loads(p.read_text(encoding="utf8")) for p in (out / "record").iterdir()}
    assert record["trip"] == dict(layout=1, revision=review["build"]["revision"], window=["2025-12-02", "2025-12-05"],
                                  zone="Europe/Lisbon", photographs=41, recordings=11)
    assert len(review["build"]["revision"]) == 16
    assert {d["id"]: d["photographs"] for d in record["devices"]} == {"phone-a": 4, "phone-b": 10, "camera": 27}
    assert all(d["carrier"] is None and d["models"] for d in record["devices"])
    assert [a["kind"] for a in record["assets"]] == ["photograph"] * 41 + ["recording"] * 11
    assert len({a["id"] for a in record["assets"]}) == 52 and all(a["variants"] == [] for a in record["assets"])
    assert record["trails"] == []
    from tripnotes.scores import card

    lines, odd = card(out)
    assert odd == [] and lines[2] == "Checks      passed"
