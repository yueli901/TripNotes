# Changelog

## 0.1.0 · 2026-12-20

First public release.

- One Python package, `tripnotes`, with one command line. `tripnotes example` builds the bundled Lisbon and Porto book after installation.
- Photographs: multi-device import with time-zone conversion, four-way orientation with TinyLens, person detection with YOLOX, scene and burst grouping with DINOv2, SIFT and optical flow. Optional CLIP topics, LAION aesthetic scores and recurring-face hints.
- Development: per-photograph levelling and keystone correction from long vertical lines, with people protected from crops, followed by a scene-aware tone curve, local contrast and vibrance.
- Words: cached faster-whisper transcripts, verbatim excerpts paired with photographs by time or by topic. The recogniser's own punctuation is kept and every pause is marked.
- Layout: catalogue and tiles styles, four theme presets or colours derived per city, single pages at 210 × 285 mm and reader spreads at 420 × 285 mm.
- Checks: every build renders its PDFs back and stops on missing photographs, unmatched quotes, overflow, embedded metadata, cropped people or inconsistent spreads.
- Review: `review.html`, `adjustments.html` and `audit.html`, repeatable projects, partial proofs and rebuilds.
- Licences: PDF handling moved to pypdf and pypdfium2, HEIF decoding to pi-heif, so that no GPL or AGPL library is required.
- Documentation in English and Chinese, editable draw.io workflow diagrams in both languages, tests and continuous integration.
