"""Where sentences end in a recording, so an excerpt can begin and end with one.

The recogniser cuts speech into segments by breath, not by meaning. The punctuation model reads a
stretch of segments together and sets a full stop where a sentence ends. A long pause ends one too,
unless the speaker broke off on a word that cannot close a sentence.
"""
import re

from .passages import PUNCT, letters, marks, wide

STOPS = "。？！?!"
DANGLING = re.compile("(然后|而且|并且|但是|可是|不过|所以|因为|如果|虽然|或者|以及|首先|就是|就是说|比如|比如说|觉得|这个|那个|的时候|之后|以后|又|和|跟|把|被)$")


def ends(rows, engine):
    """Indexes of the rows after which a sentence ends."""
    found, group, size, last = set(), [], 0, None

    def close():
        text, counts, n = "", [], 0
        for k in group:
            part = wide(rows[k]["text"].strip())
            if text[-1:].isascii() and text[-1:].isalnum() and part[:1].isascii() and part[:1].isalnum():
                text += " "
            text += part
            n += len(letters(part))
            counts.append(n)
        own = marks(text)
        guess = marks(engine.add_punctuation(re.sub("[" + re.escape(PUNCT) + "]", "", text)))
        # The recogniser heard the voice, so its own mark at the end of a segment stands.
        found.update(k for k, n in zip(group, counts) if (own.get(n) or guess.get(n) or " ") in STOPS)
        found.add(group[-1])
        found.difference_update(k for k in group if DANGLING.search(letters(rows[k]["text"])))

    for k, r in enumerate(rows):
        if not letters(r["text"]):
            continue
        gap = r["start"] - last if last is not None else 0
        if group and (gap >= 7 or (size > 260 and gap >= 2.5) or size > 520):
            close()
            group, size = [], 0
        group.append(k)
        size += len(r["text"])
        last = r["end"]
    if group:
        close()
    return found
