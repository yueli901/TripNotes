# Example trip: Lisbon and Porto

Four days, three devices and eleven voice memos. `tripnotes example` turns this folder into an 18-page book in four chapters. The [main README](../../README.md) shows the result.

| Path | Contents |
| --- | --- |
| `photos/phone-a/` | 4 photographs, `IMG_1001` to `IMG_1004` |
| `photos/phone-b/` | 9 photographs and one screenshot, `IMG_2001` to `IMG_2010` |
| `photos/camera/` | 27 photographs, `DSC_0001` to `DSC_0027` |
| `voice/` | 11 memos in Mandarin, 14 to 24 seconds each, named by the time they were spoken |
| `transcripts/` | What the speech recogniser heard in each memo, named by the memo's SHA-256 |
| `story.json` | The trip window, the four day titles and the city of each day |

With the transcripts present, the example needs no speech model. To recreate them, install the `voice` extra and run `tripnotes voice examples/lisboa-porto/voice new-transcripts`. On a machine without CUDA, add `--device cpu --batch 2`.

## Deliberate difficulties

The roll is small, but it holds the problems a real trip produces.

- `DSC_0016` is stored sideways with no orientation tag. The orientation model turns it upright, and it becomes the cover.
- `DSC_0001` carries a camera clock reset to 1 January 2000. It keeps its place in the camera's order and takes its day from its neighbours on the same roll.
- `IMG_2004` has no EXIF at all, so it has no capture time. It joins the scene before it, and must not merge that scene with the next one.
- `IMG_2007.png` is a screenshot of a to-do list. It is set aside as a reserve and never printed.
- Several bursts contain near-identical frames and recomposed views of the same scene. The default build prints one frame of each.
- Two memos, about a lunch and a bookshop, were spoken about a quarter of an hour before the photographs they describe. With the optional CLIP model, each still reaches the right page. `tripnotes example --lite` prints 8 of the 11 memos.

## How the material was prepared

**Photographs.** The photographs come from the author's own trip. They were chosen for landscapes, streets, interiors, food and details. Each file was re-encoded from its pixels, with orientation applied (except `DSC_0016`), converted to sRGB and resized to a long edge of 1600 px. All original metadata was discarded. A new, minimal EXIF block holds only a generic device name (`Phone A`, `Phone B` or `Camera`) and a capture time moved by a fixed offset, so the real dates are not published. There is no GPS position, no thumbnail, no colour profile and no XMP.

**People.** Only one person appears close to the camera, in `IMG_1001`, and an opaque cartoon sticker covers their face. The sticker is drawn into the image pixels, so nothing lies underneath it. The few other people are seen from behind, in silhouette, or too small to recognise.

**Screenshot.** `IMG_2007.png` was drawn by a script. Its footer says, in Chinese, that it is an example made to show screenshot filtering.

**Voice memos.** The memos are illustrative and are not recordings of a traveller. Their text was written for this example and spoken by two Mandarin voices of [Kokoro-82M v1.1-zh](https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh) (Apache-2.0), using the int8 sherpa-onnx export. They were saved as AAC in M4A, with no metadata besides the encoder's gapless-playback tag.

**Transcripts.** `tripnotes voice` produced the transcripts from these memo files with its defaults: faster-whisper large-v3 on a CUDA GPU. They record what the recogniser heard, with its own punctuation and timings, and were not edited.

**Day titles.** The titles and subtitles in `story.json` were written for this example.

## Licence

The photographs, memos, transcripts and `story.json` in this folder are © 2026 Yue Li and licensed under [Creative Commons Attribution-NonCommercial 4.0 International](https://creativecommons.org/licenses/by-nc/4.0/). You may share and adapt them for non-commercial purposes with attribution. The Tripnotes code is MIT-licensed, as stated in the repository's [LICENSE](../../LICENSE).
