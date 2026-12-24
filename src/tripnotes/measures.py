"""What the pixels of stills measure, one by one and in pairs, for the choice among near repeats.

The values depend on the stills alone, so a store keeps them by the bytes of the stills. The rules that
weigh them live in curate and change without measuring again.
"""
import cv2
import numpy as np
from PIL import Image

from .stills import fingerprints, overlap, similarity


def still(path):
    """What one still measures, and what a pair needs of it."""
    with Image.open(path) as f:
        f.draft("RGB", (384, 384))
        f.thumbnail((480, 480))
        fp = fingerprints(f)
        im = np.array(f)
    gray = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)
    own = dict(clipped=float(np.mean((gray < 8) | (gray > 247))), highlights=round(float(np.mean(gray >= 245)), 3),
               sharp=float(cv2.Laplacian(gray, cv2.CV_32F).var()), contrast=float(gray.std()))
    pts, desc = cv2.SIFT_create(nfeatures=420).detectAndCompute(gray, None)
    return own, (fp, np.float32([p.pt for p in pts]), desc)


def geometry(one, two):
    _, pts1, desc1 = one
    _, pts2, desc2 = two
    n = min(len(pts1), len(pts2))
    if n < 12:
        return 0
    good = [a for a, b in cv2.BFMatcher().knnMatch(desc1, desc2, k=2) if a.distance < .76 * b.distance]
    if len(good) < 10:
        return 0
    a = pts1[[m.queryIdx for m in good]]
    b = pts2[[m.trainIdx for m in good]]
    _, mask = cv2.findHomography(a, b, cv2.RANSAC, 3)
    return round(float(mask.sum() / n), 3) if mask is not None else 0


def pair(one, two, align):
    """What two stills measure together, the first taken before the second. The corners of the first are
    followed into the second only when align is set."""
    left, right = one[0], two[0]
    found = dict(ham=bin(left[1] ^ right[1]).count("1"))
    found["mad"], found["rms"] = similarity(left[0], right[0])
    if align:
        found["shared"], found["residual"] = overlap(left[2], right[2])
    found["sift"] = geometry(one, two)
    return found
