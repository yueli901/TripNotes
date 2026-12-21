# Changelog

## Unreleased

- Clock recovery. When a camera's clock is wrong or was never set, DINOv2 matches its frames with the timed photographs from the other devices. A clock off by a constant gets one offset, a frame found with a time on another roll from the same camera takes that time, and the remaining frames are laid in order along the photographs they resemble. On a test trip, a wrong camera clock was recovered within 10 minutes for every frame. With the camera's times removed, the median error was 12 minutes and 96.5% of frames landed on the right day. It needs the models, and `--disable clock` switches it off.
- Near-duplicates whose times are estimated are judged by likeness alone and must be closer, so a long camera run no longer chains into one group.
- Estimated times are marked in `review.html` and `audit.html`. The book prints only their date, and quotes are not paired with them by time.

## 0.1.0 · 2026-12-20

First public release.

- One Python package, `tripnotes`, with one command line. `tripnotes example` builds the bundled Lisbon and Porto book after installation.
- Photographs: multi-device import with time-zone conversion, four-way orientation with TinyLens, person detection with YOLOX, scene and burst grouping with DINOv2, SIFT and optical flow. Optional CLIP topics, LAION aesthetic scores and recurring-face hints.
- Development: per-photograph levelling and keystone correction from long vertical lines, with people protected from crops, followed by a scene-aware tone curve, local contrast and vibrance.
- Words: cached faster-whisper transcripts, verbatim excerpts paired with photographs by time or by topic. The recogniser's own punctuation is kept and every pause is marked.
- Layout: catalogue and tiles styles, four theme presets or colours derived per city, single pages at 210 × 285 mm and reader spreads at 420 × 285 mm.
- Checks: every build renders its PDFs back and stops on missing photographs, unmatched quotes, overflow, embedded metadata, cropped people or inconsistent spreads.
- Review: `review.html`, `adjustments.html` and `audit.html`, repeatable projects, partial proofs and rebuilds.
- Licences: PDF handling uses pypdf and pypdfium2 and HEIF decoding uses pi-heif, so no GPL or AGPL library is required.
- Documentation in English and Chinese, editable draw.io workflow diagrams in both languages, tests and continuous integration.
