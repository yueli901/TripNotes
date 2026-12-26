<p align="center">
  <img src="docs/images/hero.jpg" alt="An opening spread of the example book: the Lisbon chapter title over a street of red roofs, and a seafood lunch with the spoken memo printed beneath it" width="100%">
</p>

# Sycamo

**Take photos as you travel. Say a few words along the way. Come home to a travel book that feels handmade.**

Sycamo turns the photographs from one trip, and optionally a few voice memos, into a print-ready travel book. It is a local Python command-line tool. It merges the originals from several phones and cameras into one timeline, keeps the best frame of every burst, straightens and develops each photograph, and lays the pages out like an exhibition catalogue. When there are recordings, it finds what was said near each photograph and prints those words, verbatim, beside it.

The printed book is the product. There is no feed, no account and no cloud service. Recordings are never played back or embedded in the book. They exist only to recover the traveller's own words for the page.

[Website](https://yueli901.github.io/Sycamo/) · [Demo](https://yueli901.github.io/Sycamo/demo/) · [Book demo](https://yueli.dev/labs/sycamo/) · [中文说明](README.zh-CN.md) · [Workflow diagram](docs/workflow.en.svg) · [Example trip](examples/lisboa-porto/)

## Try it

You need Python 3.10, 3.11 or 3.12 on macOS or Linux, and curl.

```sh
git clone https://github.com/yueli901/Sycamo.git
cd Sycamo
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[punctuation]"
sycamo example
```

`sycamo example` builds an 18-page book from the bundled trip: 41 photographs from two phones and a camera, and 11 short voice memos, over four days in Lisbon and Porto. The first run downloads about 620 MB of model weights into `~/.cache/sycamo/models` and checks each file against a pinned SHA-256. After that the build takes about a minute on the CPU of an Apple M2 laptop. The book lands in `output/lisboa-porto/`:

| File | Contents |
| --- | --- |
| `album.pdf` | Single pages, 210 × 285 mm, at full resolution for printing |
| `spreads.pdf` | Facing pages, 420 × 285 mm, with chapter bookmarks, for reading on screen |
| `review.html` | Contact sheet of every photograph, its scene and why it was kept or set aside. It opens with at most three questions a day. Swap, skip, rotate, choose a new cover, start a scene at a photograph or join it to the scene before, drag the part of a photograph to keep, set a photograph after another, mark a face as a member's or as nobody's, or answer a question, then export the choices. Each photograph shows its trace on request, with the keys of the story file that change each decision |
| `adjustments.html` | The original and the printed version of every photograph, page by page |

`sycamo example --lite` downloads nothing and builds the same trip in about ten seconds using heuristics only. Without the orientation model, the one photograph stored sideways stays sideways.

<p align="center">
  <img src="docs/images/spreads.jpg" alt="Three spreads of the example book: the front and back covers, a dark spread with a Lisbon sunset, and the Porto chapter opener" width="100%">
</p>

## What it does

The full workflow, with every threshold, is in the diagram below. [Open it at full size](docs/workflow.en.svg) to read it region by region: **B** shows the four-way orientation vote and the vision models, **H** details levelling and how it protects people, **I** opens out the tone curve and colour, and **K** lists the checks before delivery. Its [draw.io source](docs/workflow.en.drawio) is editable, and a [Chinese version](docs/workflow.zh-CN.svg) is also available.

![The full Sycamo workflow: orientation, vision models, photo selection, quotes from voice memos, geometric correction, tone curves, layout and PDF proofs](docs/workflow.en.svg)

1. **Import.** Reads JPEG, HEIC, HEIF and PNG from one folder, or from one sub-folder per device with `--roll`. An edit made in Photos is read in place of its original, which is kept: the phone sends it beside the original under the name Apple gives an edited copy, `IMG_E1234` beside `IMG_1234`, followed by the time it was last changed, and the last edit stands. Capture times are converted to the trip's time zone and the device timelines are merged. When a camera's clock is wrong or was never set, DINOv2 compares its frames with the timed photographs from the other devices. A clock that is off by a constant gets one offset, the median of at least eight matches that agree. A frame also found, with a time, on another roll from the same camera takes that time. The remaining frames are laid in order along the timed photographs they resemble. A time that a person gives a photograph under `times` in the story file replaces the one in its file, and the frames of its camera that hold no time are laid on either side of it. These times are estimates: the review pages mark them, the book prints only their date, and quotes are not paired with them by time. Without the models, or with `--disable clock`, such frames are dated by their neighbours only. Frames that `sycamo frames` saved from video clips are read like any photograph.
2. **Orientation and features.** TinyLens votes on orientation after seeing each photograph at 0°, 90°, 180° and 270°, and a photograph is turned only when the averaged confidence reaches 0.80. YOLOX finds whole people. DINOv2-small embeds every frame for similarity.
3. **Scenes and bursts.** A new scene starts after a 25-minute gap or a 320 m move. With the models it also starts after a pause of ten minutes or more when none of the three photographs before the pause is like any of the three after it, by a DINOv2 cosine similarity under 0.3. Each side needs two photographs, so a lone close-up is not cut off. A person splits or joins scenes in the story file. Near-duplicates are confirmed by DINOv2 cosine similarity, dHash, SIFT matching with a RANSAC homography and Lucas–Kanade optical flow. When a time is estimated, near-duplicates are judged by likeness alone and must be closer, and every two frames of a group must also pass the rule for a pair themselves, so the stages of a sunrise stay apart. An upright frame and a wide one are never merged, nor are two frames that show a different number of people of some size, unless they are all but the same. A photograph that a person keeps or that a post shows is never dropped, and `apart` in the story file keeps a photograph out of every group. Each burst keeps its sharpest and best-exposed frame, preferring frames in which people are whole. A picture under eight megapixels is too small to fill a page at 300 dots per inch. Such a picture, for example a frame saved from a video clip, gives way to one with at least twice its pixels. Screenshots are set aside as reserves.
4. **Stops.** Located photographs that follow one another within 300 m form a stop. A photograph without a position joins the stop nearest in time, within 20 minutes, unless its own time is an estimate. A stop needs two photographs, since one frame alone may be shot in passing, and neighbouring stops with the same name count as one. A day with at least two places opens with a day page, which lists its events and its stops with their times, and a route page: a diagram with every stop at its true position, joined in order of time by a broken line. The diagram claims no route along streets. A trip with stops on two days or more opens, after the cover, with a list of its days (number, date, titles, the places of the day and its page) and a diagram of the whole trip, where each mark says which days stopped there. A mark of that diagram can hold a whole city. One with several places takes the `city` that the story file gives to more than half of its days, and a city names only the mark where most of its days stopped. Every other mark takes the name of its busiest stop. A halt of a few photographs at either end of the trip, such as an airport, and anything beyond a hop of more than 400 km stay off that diagram. Photo pages carry the name of their stop in the foot. A name comes from the story file, or is proposed from a GeoNames country file read offline: a landmark within 150 m, else a settlement within 600 m. A stop with neither prints its time alone. With an OpenStreetMap extract in the model folder, each stop is first cut into its visits, so that the café of a stop and the market hall across its street keep their own names. A photograph shows a place when one of its three likeliest topics agrees with the place's category, by a fixed table written for no trip in particular, and the place lies within the error that the phone gave for the photograph's position or holds the position inside its outline. A stall drawn inside a market hall gives way to the hall, and no place to stay is ever named. A visit is a run of photographs that agree on one place, and it prints that place's name. A visit that two places agree with, and a stretch whose photographs show no place, print the street under all of their photographs, else the smallest district around them, else their time, and the question about them lists the places that agreed. A photograph that shows no place joins the visit its time falls in, and a visit takes in its neighbours for as long as each may have been taken at its place: the place lies within the error of its position, or the two positions lie within each other's errors, or within the one error that is known. A position with no error, as on a frame of a video, shows only a place whose outline holds it. Neighbours named after one district stay apart, and the names of the country file near a visit are offered in its question and never printed. Each visit keeps its trace: the error of each position, the topics each photograph shows, the places that agreed and the rule that named it. `--disable visits` keeps the stops whole.
5. **Words.** faster-whisper large-v3 transcribes each recording once into a cache keyed by the recording's SHA-256. Neighbouring speech is joined (gaps up to 5 s, at most 165 characters), screened by how sure the recogniser was of its words, and paired with a photograph taken within 12 minutes. With the punctuation model, an excerpt begins where a sentence begins and ends where one ends. A recap that names the stops of its day is tied to them: what is said after a stop's name belongs to that stop until the next stop is named, an excerpt ends where the telling moves on to another stop, and it is printed beside a photograph that shows its topic, at its stop or on the way to or from it. With the optional CLIP model, a memo can also find the photograph it talks about, taken up to 36 hours earlier, when its subject is named in the speech.
6. **Punctuation.** The recogniser's own marks are kept, because it heard the voice. Every pause between segments receives a mark. The CT-Transformer model only chooses which mark, and the printed characters must match the transcript exactly.
7. **Development.** Each original is re-read and converted to sRGB. Levelling votes on long vertical lines found by OpenCV's line segment detector and corrects a tilt between 0.38° and 4.6°, plus moderate keystone. It backs off whenever the correction would cut into a person. A tone curve with eleven control points, local contrast and a natural vibrance step follow, estimated per photograph with reference to its scene. A photograph edited in Photos keeps the look it was given there. The phone sends the recipe of the edit beside it, `IMG_E1234.AAE`, and the tone curve, local contrast and vibrance leave the photograph unless every adjustment the recipe switches on only frames or mends it: a crop or a turn, the frame chosen from a Live Photo, red eyes or a blemish mended, or the part the camera saw outside the frame. An edit whose recipe is missing, written by another editor or unreadable keeps its look too, and the development records the recipe under `edited`.
8. **Layout.** Dynamic programming splits each chapter into pages of one to five photographs, respecting time gaps and scenes. Every page is a tree of cuts on a 10 pt gutter. Facing pages share a grid where they can, and a photograph spans the fold only if no person sits in it. Chinese text is set in Noto Serif SC, subset for each book. A quarter-em gap is drawn between a Chinese character and a Latin word or figure, with no space typed, and a Latin word is never broken at a line end. Titles use DM Serif Display and Bodoni Moda at two optical sizes.
9. **Checks.** Both PDFs are rendered back and inspected before delivery. Every photograph and every quote must be accounted for, with no text overflow, no metadata in any embedded image, no person cropped, and spreads that match the single pages. Any error stops the build and leaves the last good edition untouched.

<p align="center">
  <img src="docs/images/before-after.jpg" alt="The same Lisbon street photograph as shot, slightly tilted, and as printed, levelled with straight verticals" width="100%">
</p>
<p align="center"><sub>Photograph 1 of the example, as shot and as printed: a 1.70° roll correction, a keystone correction and a trim by a factor of 1.055, chosen automatically.</sub></p>

### From voice to page

One memo from the example, recognised as four unpunctuated segments:

| Time | Recognised segment |
| --- | --- |
| 0.81–4.57 s | 这里就是欧洲大陆最西边的地方了 |
| 4.57–7.53 s | 再往前就只有大西洋 |
| 7.53–11.52 s | 红顶的灯塔站在草坡上 |
| 11.52–14.26 s | 风吹得眼睛都睁不开 |

It is printed on the page with the lighthouse photograph, taken four minutes after the memo, as:

> 这里就是欧洲大陆最西边的地方了，再往前，就只有大西洋，红顶的灯塔站在草坡上，风吹得眼睛都睁不开。
>
> *This is the westernmost point of mainland Europe. Beyond it there is only the Atlantic. The red-roofed lighthouse stands on the grassy slope, and the wind makes it hard to keep your eyes open.*

The example memos are illustrative. Their text was written for this repository and voiced by a speech synthesiser. See the [example README](examples/lisboa-porto/README.md).

## What is implemented

Implemented and tested: everything described above, the HTML review pages, repeatable projects, partial proofs, the bundled example, and English and Chinese documentation.

Not implemented, or deliberately left to a person:

- **Printing.** The PDFs are sRGB proofs at trim size. Bleed, spine and CMYK conversion follow each printer's specification and must still be added.
- **Languages.** Speech handling is tuned for Mandarin Chinese, and text screening expects Chinese characters. Books without recordings work for any trip.
- **Video.** `sycamo frames` saves still frames of clips as photographs. A frame of a Full HD clip has two megapixels, so across a full page it reaches about 230 dots per inch, less than a photograph does. The sound of a clip is not transcribed. HDR clips in the PQ format are skipped.
- **Maps.** The route page is a diagram without a base map. Stops come from the positions in photographs alone, so a stretch photographed only with a camera has none, and a proposed name can be the wrong one. `stops.private.json` lists every stop with its proposals.
- **Judgement.** Where a day's recordings name its stops, an excerpt stays at the stop it tells of. Where they do not, matching by topic can pair a memo with the wrong meal or miss an implied reference. Proofs should be read before printing.
- **Interface.** The pages of the household service and the review pages are in Chinese only. The iPhone app is in private testing and is not part of this repository.

## Your own trip

**Photographs only.** Folders are read one level deep. Originals are never modified.

```sh
sycamo build --photos ~/Pictures/porto --zone Europe/Lisbon \
  --city Porto --title "Porto in winter" --country Portugal --out porto-book
```

**Several devices.** Put each device's photographs in its own sub-folder and name each one with `--roll`. A story file sets the trip window and the day titles. The example's [`story.json`](examples/lisboa-porto/story.json) is a template.

```sh
sycamo build --photos trip --roll phone-a --roll phone-b --roll camera \
  --zone Europe/Lisbon --story story.json --insights ~/.cache/sycamo/models/extra \
  --city "Lisboa · Porto" --title "Lisbon and Porto" --out book
```

`sycamo models --insights` fetches the optional CLIP, aesthetic, face and expression models used by `--insights`.

**Video clips.** `sycamo frames` saves still frames of the clips in a device's folder as photographs, in a folder of their own that is named as one more `--roll`. A clip is cut into views. A new view begins when a small copy of the picture differs from the frame that opened the view by more than a tenth of the full range, on average. Each view that lasts 0.7 s gives its sharpest frame, at most twelve a clip, and a clip in which no view lasts gives its longest view. A hand-held close-up changes with every move, so one subject can fill many views. DINOv2 therefore groups the views of a clip into scenes: a view joins the first scene whose views it resembles on average (cosine 0.6 or more), else it opens a scene, and each scene keeps its sharpest frame. `--lite` skips this step and keeps a frame for every view. A frame carries the moment and the position of its clip, so the usual selection treats it like any photograph and decides whether it is printed. HDR clips from phones (HLG) are converted to sRGB the way a standard screen shows them. The moving half of a live photograph is left out, and an edit of a clip made in Photos is read in place of the clip. `frames.private.json` lists the views, their scenes and the chosen frames of every clip, with its size, the time it last changed and whether the likeness model grouped its views. A later run keeps the frames of a clip that has not changed and removes those of a clip that is gone or read no more, and the household service runs it before each prepare. Keep the frames with the originals.

```sh
pip install -e ".[video]"
sycamo frames trip --roll phone-a                 # writes trip/frames
sycamo build --photos trip --roll phone-a --roll phone-b --roll camera --roll frames \
  --zone Europe/Lisbon --story story.json --city "Lisboa · Porto" --title "Lisbon and Porto" --out book
```

**Voice memos.** Transcribe once, ideally on a machine with a CUDA GPU, then build with the transcript cache. Recording times come from the last date and time in each file name, such as `2025-12-02_13-52-10.m4a`, or from the M4A container when `--zone` is given. `--shift` corrects a recorder's clock in minutes.

```sh
pip install -e ".[voice]"
sycamo voice recordings/ transcripts/              # or: --device cpu --batch 2
sycamo models --punctuation
sycamo build --photos trip --audio recordings --cache transcripts \
  --punctuation ~/.cache/sycamo/models/punct.onnx \
  --city Porto --title "Porto in winter" --out book
```

**Places.** `sycamo places PT` fetches the GeoNames place names of one country, by its two-letter code, into the model folder. Builds read them offline to propose a name for each stop. `sycamo places PT --osm portugal-latest.osm.pbf` reads an OpenStreetMap extract of the country that you download yourself and keeps, cut into tiles in the model folder, the named places, streets and districts that can name a visit. Builds read the tiles around their stops offline. It needs `pip install 'sycamo[osm]'`. A country the size of Portugal takes about two minutes and 1.5 GB of memory, and its tiles take about 250 MB. Names from OpenStreetMap are © OpenStreetMap contributors, available under the Open Database License. Check the proposals in `stops.private.json` and put your own names under `places` in the story file. `--disable route` leaves the trip, day and route pages out.

**Recaps.** A recording made after the day is matched to the stops by their names. A stop answers to its printed name, to the other names its place file lists, and to your own words for it under `said`. The longest run of names that follows the order of the stops is the thread of the telling. What is said after a name on the thread belongs to that stop until the next stop is named, and an excerpt ends where the telling moves on to another stop. Such an excerpt is printed beside a photograph that shows its topic, on a page of its stop or on a page at no stop on the way to or from it. The first excerpt that names a stop is the arrival there. It stands on the first page that shows what the name says or what the excerpt speaks of, and on the stop's first free page when no page shows either. The other excerpts that name the stop choose next, then the rest, one for each topic at a stop. What follows the name of the day's last stop may tell of the evening after it, so it goes only to pages after that stop. A name out of order is a look back and speaks for its own sentence only. Nothing is assumed across a stop that is never named, an excerpt off the thread stays in the diary, and words spoken while a stop was being photographed are still paired by the clock. `mentions.private.json` lists the names each day was heard to use and the stops no recording names, which are the ones worth adding to `said`. `--disable mentions` switches the rule off.

**Projects.** `--project my-book` in place of `--out` registers the inputs once, so the book can be rebuilt after each round of edits. Choices exported from `review.html` or `adjustments.html` come back as a story file.

| Command | Use it when |
| --- | --- |
| `sycamo render my-book --story edited.json` | Photographs were swapped, kept or skipped, or development switches changed |
| `sycamo reflow my-book` | Only the theme or the text changed. Developed photographs are reused |
| `sycamo make my-book` | Originals, rotations or devices changed, or new photographs arrived. Starts again from the originals and takes back from `store/` the work done for every file it has seen |
| `sycamo sample my-book proof 12 40-58` | Proof a few photograph ranges through the full engine, leaving the book alone |
| `sycamo audit my-book` | Write `book/audit.html`: sources, swaps, similar pairs and where each quote came from |
| `sycamo scorecard my-book` | Print every step of the last build with its time and its numbers, the budget and the measures of the product |
| `sycamo clean my-book` | Delete the work cache and the store. Finished editions are kept |
| `sycamo post my-book posts.json` | A traveller wrote something or picked photographs. Keeps each post once, prints its receipt, and the next build prints the words |
| `sycamo day my-book 2025-12-03` | You want one day's best photographs and posters for a social post, without the book. Writes `days/2025-12-03/` |
| `sycamo reel my-book 2025-12-03 --shape 9:16` | You want a made day's share as one movie, its pages moving as their Live Photos do, for a story at 9:16 or a post at 3:4. Writes `days/2025-12-03/video/reel-9x16-HASH.mp4` |
| `sycamo serve /srv/sycamo` | The travellers' phones and browsers send the photographs and see the days and the book. Listens inside a private network and runs one job at a time when asked |

Each successful build moves the previous edition into a timestamped folder. A failed build never replaces a good one. A proof that does not pass its checks is kept in `draft/`. Every page of its two PDFs carries a band across the top that says so. The first page lists the failed checks, and a check that names a page is printed on that page. The next build replaces the draft.

**Store.** A project keeps the work done for each photograph in `store/`, by the SHA-256 of its original: the still with its orientation, its people and its likeness vector, the developed print with the thumbnails of its proof, and the likeness vectors of the clock step. What the choice among near-duplicates measures, of each still and of each still beside the ones taken just before it, is kept by the bytes of the stills, so a change to the rules that weigh those measures measures nothing again. With `--insights`, the topics, aesthetic score, kinds and faces that the local review gives each still, with the expressions and turn of each face, are kept by the bytes of the still as well, with the result for the whole trip. The features that compare faces are never kept: when the trip changes, only the stills with a face of some size are looked at again, and only for those features. The SHA-256 of each original is kept by its path, size, times and inode, so an original that has not changed since it was last read is not read again to tell that it is the same. One changed less than 2 seconds before it was read is hashed again the next time, since a second write within the coarsest step of a file time can leave the same times. `make` clears the work folder and keeps the store, so a photograph seen before is not read, turned, searched for people, measured or developed again. A photograph turned by a person is read again, and a change to its boxes, its light or its development switches develops it again. A change to the code, the library versions or the settings of one kind of work starts that kind anew. Kept files are read-only and are linked into the work folder. A drive that refuses links and permissions, such as a Windows drive seen from WSL, gets copies that stay writable, and a project works there all the same. The review counts what a build took from the store and what it put there under `store`. A build that took anything but hashes from it is a warm build, and the added day of the budget is a warm make that found exactly one day with no still in the store. `clean` deletes the store.

**Posts.** Several travellers can write into one project. Each one is a member, named under `members` in the story file with the name the book prints. A post is what one member adds: words typed on the way, the photographs the words are about (by the SHA-256 of each file), or both, with the time of writing and its offset. `sycamo post my-book posts.json` keeps one post or a list of them under `trip/posts/`, one file each, numbered in the order they arrive, and prints a receipt for each. The same post sent again gets the receipt it got the first time. An author changes a post with a later post that corrects it or withdraws it, so no file is ever rewritten. A post may tell of a day, a moment, a photograph or another post, and a post kept out of the book is a memo. A post about a memo stays out too, unless its author says otherwise. The diary prints the words of every other post once, as they were typed, under the author's name and the time of writing. A post that names a day goes after what happened that day. Else it goes to the moment it names, to the time of the photograph it names, with the post it names, or to the earliest photograph it shows. Any other post goes to the time it was written, or to an earlier day that its opening names, as a recording does. The type cannot set emoji, so print leaves them out and the review counts them. Each build records in `record/posts.private.json` what became of every post, and the trace lists the posts that show each photograph. [docs/posts.md](docs/posts.md) describes every field.

**One day.** `sycamo day my-book 2025-12-03` makes the outputs of one day from the project's scan, without building the book, so `build --project my-book --prepare` is enough before it. It writes the day's moments, at most nine best photographs in the order they were taken, posters of 1440 × 1920 pixels from the seventeen templates in `src/sycamo/posters/`, and each chosen photograph as a picture of the same shape. A person's own choices and the photographs that posts show come first. The rest follow by the book's score, with no two that look alike and at most three from one moment. With faces marked as the members' under `faces`, the travellers' smiles weigh in, a photograph of a stranger or of food or things alone is held back, two shots of the same travellers within ten seconds count once, and one pick leads the posters. The carousel keeps the order taken, and with `--enable essay` it tells the day as a photo essay: the pick that leads the day first, a closing view or dusk last, and between them the order of the other picks that changes most from one picture to the next, in shot scale, kind, topic and look. A route card after the first picture draws the day's named stops where their photographs were taken, joined in order of time, with no map, and leaves out every place to stay and every stop within 300 m of one. The day's photographs of food that show no traveller gather on a food page at the end of the carousel, before the essay's ending when the essay is on, for the share alone. The carousel is drawn again in each of the nineteen looks of `src/sycamo/looks/`, from a gallery's white margin to a colour card, a strip of film, a postcard, a music player and a magazine page, and every picture to choose from has a copy a third of its side. Every other candidate is listed with the reason it was passed over. `--disable` switches off one of the day's own rules (`travellers`, `held`, `shot`, `smile`, `lead` or `food`) or a part of the carousel (`essay` or `route`), and a person's own choices hold with any of them off. A poster's cuts never pass through a face or a person's head and chest, its words never quote a post or name a place to stay or a stop within 300 m of one, and a template the day cannot fill is skipped with the reason. `--member` shows the day as one member sees it, with the posts kept for that member's own eyes, in a folder of its own outside the project's `days/`, `--templates` chooses the posters and `--out` the folder. A change of theme reads the scan as it is. [docs/day.md](docs/day.md) describes the outputs and the template format.

**The household service.** `sycamo serve /srv/sycamo` keeps a household's trips on one computer, such as the one that holds the models, and makes their days and books when a phone or a browser asks, one job at a time. While nobody asks, it only listens. It answers only inside a private network such as a tailnet, and only devices that show a token it gave them. Its pages, in Chinese, add a trip's photographs, which the service sorts at once and makes into days, and open each day as a studio, where the share as it will be posted stands beside its covers, its looks and its pages to leave out, move or swap for a photograph the day passed over. Each choice is kept by the service, so the phone shows the same, and the share downloads as one ZIP or one movie. The day's rules and the reasons for its picks are folded under settings. [docs/serve.md](docs/serve.md) describes the setup, the interface and the pages.

**Story file.** Every choice is keyed by photograph number. Under `sources` the file also records the SHA-256 of every photograph and recording in order. That hash is the permanent identifier of a file. When files are added, removed or put in another order, each build first carries the choices over to the new numbers by identifier, and rewrites the project's story file in the new numbering. The photographs on either side of a chapter start stay in their chapters. New ones between them go with the later day, or to the side of the longest pause of more than 25 minutes. The same file found twice, in one folder or from two devices, is one photograph with two sources, and a recording found twice is heard once and answers to either file name. Only files with the same bytes count as the same, and likeness never does. A choice whose photograph or recording is gone moves to the list `lost` in the story file, and no other photograph takes its place. Only an edit made in Photos takes the choices of the files it stands in for, but a turn, a crop and the marks on faces go to `lost` with the reason, as the edit may have changed that part of the picture. A hand-picked excerpt is named by the pieces a recogniser cut its recording into. When another recogniser cuts the recording into other pieces, the same numbers would name other words, so the excerpt moves to `lost` too. The proof does not pass while that list holds an entry, so delete the entry once you have read it. A build also stops when photographs have changed their order across a chapter start, and asks for the chapter starts to be reviewed.

**Trip record.** Each build writes the record of its inputs as plain files into `record/` of its own output, so every edition and every draft holds the record of the build that made it: the devices with the people who carried them, every photograph and recording with all its sources and with how its time was found, the trails that a phone will bring, and the revision, a fingerprint of the photographs, the recordings with their words, the story and the settings that the build read. Two builds that read the same things have the same revision. A build reads an earlier record only for the names of files that are gone, so nothing that a person or a device supplies is kept in it. Who carried a device is a choice in the story file. A lost choice is named after the file as the last edition knew it. The layout, with the fields kept for variants and trails, is in [docs/trip-record.md](docs/trip-record.md).

**Trace.** Every build that is not a sample writes `record/trace.private.json`, one entry for each photograph: the fields that each step declares for it, as the step left them, where it stands in the book (printed or not and why, page, chapter, scene, stop, its frame on the page in PDF points, crop), the devices it came from with the person who carried each, the posts that show it, and what the story file says about it. The trace names, for each kind of decision, the keys of the story file that change it, and the kinds that no key changes yet: stop and frame. Held against the trace of the last edition, it marks for each photograph what changed, which photographs are new and which are gone, and the review counts them under `traced`. The trace goes into `review.html`, where the button 为什么 (why) under a photograph lists where it went, its page and chapter, how its time was found, its turn, scene and stop, the keys of the story file that speak of it and what changed since the last edition, each line with the keys that change it.

**Questions.** Each build lists what it is unsure of in `record/doubts.private.json`: nights that a camera's clock only guessed, stops printed without a name, printed photographs that the model would turn but is not sure enough to, proposed names with another landmark within 150 m, stops that print the name of the town around them, and other proposed names. Where stops are cut into visits, it also lists visits that more than one place agrees with, visits named after their district or their street, and visits named after the one place their photographs show that nobody has confirmed. `review.html` opens with at most three of them a day, the ones that show most in print first, each with its photographs and the reason it is asked. A stop's question lists the names near it. The answer goes to `places` in the story file at the stop's position. Its reach ends halfway to the nearest other stop, at most 300 m, so it names no other stop. It takes effect at the next `render` or `reflow`. A night is in doubt when a frame on either side of it was laid by likeness without a match. Its question shows the frames around it and lists the camera's frames from noon to noon, and the times given for the last frame of the evening and the first of the morning go to `times` and take effect at the next `make`. The answer to a photograph's question goes to `rotate`. It is not asked again, and the photograph turns at the next `make`. Any question can be skipped. The next build asks it again, and a settled question makes room for the next one. The review counts the doubts and the questions under `doubts`.

**Steps and scores.** A build runs twenty-three steps, from reading the transcripts to checking the PDF. `src/sycamo/steps.py` lists them in order. Each step declares what it reads, the fields it adds to the photographs, recordings, stops, pages and excerpts, the files that keep the evidence for its decisions, the numbers of the review that score it, and the settings that switch it off or choose another way. Every build writes to its review how long each step took and which fields it added. `sycamo scorecard` prints all of it for a project or for one output folder, together with the budget of a machine with 4 cores, 8 GB of memory and no GPU and the three measures of the product. The budget is a cold build of 1,100 photographs within 60 minutes, the minutes of work for an hour of sound, a rebuild after one edit, and one added day within 10 minutes. A rebuild follows an edit when its revision differs from that of the build before it, so a make with nothing changed is none. The measures are at most 2 minutes of extra effort on a travel day, at most 15 minutes of work by hand after the trip, and at least 90% of the pages kept as they were made. A number that has not been measured says so. The command fails when a build added a field, wrote a file or reported a number that no step declares.

| Key | Meaning |
| --- | --- |
| `window` | First and last day of the trip, inclusive. A day runs to 03:00 the next morning |
| `days` | Per date: `title`, `latin` subtitle, `theme`, the `city` that groups days and is printed on the diagram of the whole trip, `events`, short labels printed on the day page, or under the diary heading when the day has no day page, `picks`, the photographs by number that `sycamo day` takes as the day's picks, and `captions`, words by photograph number that the day's pictures to share print in place of the photograph's stop, neither of which the book reads |
| `chapters` | Chapter starts by photograph number, with titles and hand-picked quotes such as `{"range": "1.4-8", "with": 3}` |
| `cover` | Cover photograph |
| `lead` | Photographs that lead their day in `sycamo day`: each is chosen and goes into the first slot of each poster where it fits, the best-scoring when a day has several |
| `food` | Number to `true` or `false`: whether a photograph goes on its day's food page, the picture of the carousel in `sycamo day` after the picks. Without it the page takes the photographs passed over that show food and no traveller. The book never reads it |
| `carriers` | Who carried each device, by its roll, or `photos` for a trip without rolls: one name for the whole trip, or a list of spans such as `{"who": "B", "from": "2026-03-12T12:00:00"}` in the time of the trip. A span without `from` or `to` runs to the edge of the trip. A trip with members names a member |
| `members` | The travellers, as identifiers with the names the book prints, such as `{"a": "Ana", "b": "Ben"}`. Posts and carriers name them |
| `faces` | A person's marks on faces, per photograph, as `[member, box]` with the box in fractions of the photograph as it stands upright, such as `{"12": [["a", [.31, .22, .4, .35]]]}`. A member of `null` marks a face as nobody of the trip. With `--insights` a marked face is that member's, and any other face is the member whose mean marked face it is most like, from a likeness of .48, or loosely from .363. Each photograph keeps only which member each face was taken for. `review.html` writes it, and it takes effect with `render` or `make` |
| `keep`, `omit`, `reserve` | Always print, never print (with a reason), or hold as a backup |
| `rotate` | Quarter turns, counter-clockwise, per photograph |
| `times` | A person's time for a photograph in the time of the trip, such as `"2026-03-12T21:30"`. It replaces the time in the file, the frames of its camera that hold no time are laid on either side of it, and the book prints only its date |
| `develop` | Per photograph switches for `tone`, `level` and `zoom`. `tone` true develops an edit made in Photos with the tone as well |
| `crop` | The part of a photograph to print, as `[left, top, right, bottom]` in fractions of the photograph as it stands upright, such as `[0, 0, .8, 1]`. The print holds that part alone and is not enlarged for the people in it, and no page of the book or picture of the carousel cuts it further. A slot of a poster still cuts it to its shape. It takes effect with `render` or `make` |
| `clippings`, `feature` | Print as an untouched clipping, or favour as a large image |
| `split`, `join` | Start a new scene at a photograph, or keep a photograph in the scene of the one before it. `review.html` writes both, and they take effect with `render` or `make` |
| `apart` | Never merge a photograph with another as a near-duplicate |
| `beside` | Set a photograph beside another, as `{"8": 5}` for photograph 8 after photograph 5. It goes into the chapter of 5, on its page when the page has room, and keeps its own time. Several set beside one photograph follow it in their own order. Neither is dropped as a near-duplicate or held as a backup |
| `theme` | `catalogue`, `sevilla`, `lisboa`, `porto`, `auto`, or an object with a `base` and overrides |
| `diary` | Print every recorded word after the photographs of its day. `days` maps a date to `passages` as `[recording, from, to]` in reading order. `marks` lists `[old, new]` changes of punctuation. An empty object leaves the placement to the rules below |
| `places` | A person's names for places, as `[name, latitude, longitude]` with an optional reach in metres (300 by default). A stop within reach takes the name. Any other stop prints its first proposal if that is close enough |
| `said` | The travellers' own words for a place, as `{"printed name": ["spoken name"]}`. A recording that uses one of them names that stop |
| `sources`, `lost` | Written by the build: the identifier of every photograph and recording in order with a fingerprint of each transcript's pieces, and the choices whose file is gone |
| `words` | Corrections to the transcripts. `fix` lists `[recording, seconds, old, new]`, `skip` lists `[recording, from, to, reason]` and `exclude` maps a recording to a reason. A recording is named by its file name, or by the SHA-256 of its file. Two recordings that share a file name must be named by their SHA-256, and the build stops otherwise |

The diary is the full text. Nothing is summarised, and only punctuation is added to the corrected transcript. A passage goes to the day a person names for it. A recording goes to an earlier day when its opening names that day. It must start with "昨天" or "前天", or give a date such as "6月3号" in its first 22 letters. A passing mention further in, a "今天" in front, two days that disagree, or a day more than a week back move nothing. The diary prints when each entry was recorded, so a moved entry shows its own date. `diary.private.json` marks such an entry as a recap with the words that decided it, and `--disable recap` switches the rule off. Every other word goes to the day it was recorded, and a recording made after midnight counts with the evening before. The build fails unless each spoken segment is printed exactly once. Posts join the diary by the rules under Posts above, and a trip with posts has a diary even when the story file holds no `diary`.

A correction changes the words for this book only. The transcript in the cache stays as the recogniser wrote it. Each correction is applied to the segment at its moment, counted as satisfied when the new words are already there, or reported, and a correction without a place stops the build. A second recogniser does not overwrite a cached transcript. The earlier file is kept beside the new one under the model's name.

`sycamo lines` searches transcripts and prints the range ids used in `quotes`. `sycamo <command> --help` documents every option.

## Models

`sycamo models` downloads only what is asked for into `$SYCAMO_MODELS`, or `~/.cache/sycamo/models` by default. Every file is checked against a SHA-256 pinned in the source before use. Licences and sources are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

| Role | Model | Size | Licence | Needed for |
| --- | --- | --- | --- | --- |
| Orientation | TinyLens image-orientation-small | 22 MB | Apache-2.0 | default build |
| Similarity | DINOv2-small | 88 MB | Apache-2.0 | default build |
| People | YOLOX, OpenCV Zoo | 36 MB | Apache-2.0 | default build |
| Topics | CLIP ViT-B/32, quantised | 156 MB | MIT | `--insights` |
| Aesthetic score | LAION aesthetic predictor | 3 KB | MIT | `--insights` |
| Faces | YuNet and SFace, OpenCV Zoo | 39 MB | MIT, Apache-2.0 | `--insights` |
| Expressions | MobileFaceNet expression recognition, OpenCV Zoo | 4.8 MB | Apache-2.0 | `--insights` |
| Punctuation | CT-Transformer zh-en, sherpa-onnx | 294 MB | Apache-2.0 | `--punctuation` |
| Speech | Whisper large-v3, faster-whisper | about 3 GB | MIT | `sycamo voice` |

Every model runs on the CPU, apart from speech recognition, which prefers a CUDA GPU.

## Privacy

- Everything runs on your machine. Nothing is uploaded and there is no telemetry. The network is used only to download model weights and, on request, the place names of a country. No position is sent anywhere.
- Originals are never modified. Derived JPEGs carry no EXIF, and the delivery check fails if any image embedded in a PDF still has metadata.
- Files named `*.private.*` hold personal material such as transcripts, selections and local paths. The `.gitignore` excludes them. Share the PDFs, never a project folder.
- Face vectors exist only in memory. They notice faces that recur across a trip, in photographs taken more than an hour apart, and with the marks of `faces` in the story file they take a face for the member of the trip whose marked faces it is like. Sycamo tells apart only the members a person marked, never tries to identify anyone else, and keeps only which member each face was taken for.
- `--disable recognition` keeps face recognition out of a build, and out of every later run of a project built with it. Faces are still found and kept as boxes, so no cut passes through one, but SFace and the expression model are never loaded, no face vector exists even in memory, and no face comes back across the trip or is taken for a member. What rests on the travellers' faces goes without them. No photograph scores for a face that comes back, a day knows no traveller, and its video pulls back from the middle of every still.
- The example material was prepared for publication: faces covered in the pixels, metadata rebuilt, dates shifted and memos synthesised. See the [example README](examples/lisboa-porto/README.md).

## Repository layout

```
src/sycamo/             the package: one module per stage of the workflow diagram, and steps.py listing the steps of a build
  fonts/                OFL fonts with their licence texts
  looks/                looks of the carousel
  posters/              poster templates for one day
  themes.json           theme presets
tests/                  unit tests and an end-to-end build of the example
examples/lisboa-porto/  photographs, synthetic memos, cached transcripts, story.json
docs/                   workflow diagrams (draw.io and SVG, English and Chinese), the trip record, posts, one day, README images
```

## Development

```sh
pip install -e ".[dev,punctuation]"
pytest
ruff check src tests docs
```

GitHub Actions runs the tests on Python 3.10, 3.11 and 3.12 and builds the example both without models and with the full model set. `python docs/render_images.py output/lisboa-porto` regenerates the images in this README from a fresh example build. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

The code is released under the [Functional Source License, Version 1.1, MIT Future License](LICENSE) (FSL-1.1-MIT). You may use, copy, change and share it for any purpose except a competing use, which means offering it to others in a commercial product or service that substitutes for Sycamo or offers substantially the same functions. Making your own books, research and teaching are all allowed. Each version becomes available under the MIT licence two years after its release. Versions up to commit 2e20cc3 of 24 December 2026 were released under the MIT licence and remain under it. The bundled fonts are under the SIL Open Font License 1.1. The example photographs, memos and transcripts are under CC BY-NC 4.0. Model weights keep their own licences and are downloaded from their publishers. Details are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Made by [Yue Li](https://yueli.dev).
