"""Spacing and line breaks for text that mixes Han letters with Latin words and figures.

A quarter-em gap stands between a Han letter and a Latin letter or figure. The gap is drawn and never
typed, so the words stay as they were spoken. A Latin word is never broken, a closing mark never starts
a line and an opening mark never ends one.
"""
import re

GAP = .25
NO_START = "，。！？、：；”’）》〕」,.?!:;)%"
NO_END = "“‘（《〔「("
HAN, LATIN = "[\u3400-\u9fff]", "[0-9A-Za-z\u00c0-\u024f]"
EDGE = re.compile(f"(?<={HAN})(?={LATIN})|(?<={LATIN})(?={HAN})")


def gaps(text):
    """The positions in `text` at which the gap is drawn."""
    return [m.start() for m in EDGE.finditer(text)]


def tokens(text):
    return re.findall(r"[A-Za-z0-9\u00c0-\u024f\u2024.'’\-]+ ?|.", text)


def wrap(text, first, width, size, length):
    """Lines of one paragraph, the first indented by `first` points. `length` measures a string."""
    rows, line, room = [], [], width - first
    for tok in tokens(text):
        if line and length("".join(line) + tok.rstrip(), "S", size) > room:
            carry = []
            while tok[0] in NO_START and line and (not carry or carry[0][0] in NO_START):
                carry.insert(0, line.pop())
            while line and line[-1][-1] in NO_END:
                carry.insert(0, line.pop())
            rows.append("".join(line).rstrip())
            line, room = carry, width
        if line or not tok.isspace():
            line.append(tok)
    if line:
        rows.append("".join(line).rstrip())
    return [r for r in rows if r]


def spans(text, space, size, length):
    """[offset, letters, loose] for each run of a line set with `space` between its parts. Each letter of
    a loose run is a part. A Latin word is one part and keeps its own letter spacing."""
    cuts, out, at, n = set(gaps(text)), [], 0, 0
    for part in tokens(text):
        gap = GAP * size if n in cuts else 0
        if n:
            at += space + gap
        if out and out[-1][2] and len(part) == 1 and not gap:
            out[-1][1] += part
        else:
            out.append([at, part, len(part) == 1])
        at += length(part, "S", size)
        n += len(part)
    return out
