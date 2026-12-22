# Changelog

## Unreleased

- Stops, and pages that open the trip and each day. Located photographs that follow one another within 300 m form a stop, and a photograph without a position joins the stop nearest in time, within 20 minutes. A stop needs two photographs, and neighbouring stops with the same name count as one. A day with at least two places opens with a day page, listing its events and stops, and a diagram of the stops at their true positions, joined in order of time by a broken line. A trip with stops on two days or more opens with a list of its days and a diagram of the whole trip. Photo pages carry the name of their stop in the foot. `stops.private.json` records every stop with its photographs and name proposals, and `--disable route` leaves these pages out.
- Place names. `tripnotes places <country code>` fetches one GeoNames country file. Builds read it offline and propose a landmark within 150 m of a stop, else a settlement within 600 m. A stop with neither prints its time alone. `places` in the story file holds a person's own names by position, and they win. No position is sent anywhere.
- A day is one chapter. Days with more than 70 printed photographs were cut into several chapters, each with the same heading at an arbitrary photograph.
- The day's `events` moved from `diary.days` to `days`. They print on the day page, or under the diary heading when the day has no day page.
- Clock recovery. When a camera's clock is wrong or was never set, DINOv2 matches its frames with the timed photographs from the other devices. A clock off by a constant gets one offset, a frame found with a time on another roll from the same camera takes that time, and the remaining frames are laid in order along the photographs they resemble. It needs the models, and `--disable clock` switches it off. Three trials show what to expect. In a replay, a 910-frame roll with a working clock was shifted by one made-up offset, and the offset was found to within 2 minutes. With that roll's times removed, the median error was 12 minutes and 96.5% of frames landed on the right day. On a trip whose camera clock was never set, 90% of 285 frames were filed under the day a hand-made album gives them, and for 64 frames whose true times were hidden the median error was 6.5 hours. An estimated time is good for filing a frame under a day. It is too coarse for the order within a day.
- Diary pages. With `diary` in the story file, every word of the recordings is printed after the photographs of its day, in two justified columns under a heading with the date, the day's title and optional event labels. A passage goes to the day a person names, and every other word to the day it was recorded. Only punctuation is added, Latin words stay whole at line ends, and the build checks that each spoken segment is printed exactly once.
- Word corrections. The story file takes `words`: fixes tied to a recording and a moment in seconds, spans to skip and recordings to leave out, each with a reason. The cached transcript is never changed. A correction is applied, found already satisfied or reported, and one without a place stops the build. A transcript made by another recogniser is kept beside the new one, where it used to be overwritten.
- One rule for the start of a day. A day runs from 03:00 to 03:00 for photographs and recordings alike. Chapters carried over with `--extend`, clock recovery and the trip window used different hours before. A recap recorded after midnight is filed with the evening before, and the trip window keeps the small hours after its last day.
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
