# One day

What `sycamo day` makes of one day of a project, without building the book. A [Chinese version](day.zh-CN.md) is also available.

```sh
sycamo build --photos trip --roll phone-a --roll camera --story story.json --project my-book --prepare
sycamo day my-book 2025-12-03
sycamo day my-book 2025-12-03 --member b --templates magazine,frames --out b-0312
```

`--prepare` registers the project and scans its photographs without composing a page. `make` does the same and builds the book as well. The day command then reads the scan, runs the book's own steps for scenes, duplicates, stops and posts, develops the photographs it chooses as the book develops its photographs, and writes into `days/DATE/`, or into a new folder named by `--out`. It never writes into `work/` or `book/`. A day runs from three in the morning to three in the morning, as in the book.

| Option | Use |
| --- | --- |
| `--out` | A new folder for the outputs. The default, `days/DATE/` in the project, is replaced in one step when the day is made again |
| `--member` | The member who sees the day. The day shows the posts every member may see, and with `--member` also the posts kept for that member's own eyes, into the folder of `--out`, which must lie outside the project's `days/`, as the household service shows that folder to every device. The default is the whole trip |
| `--templates` | The posters to make, such as `magazine,frames`. The default is every template |
| `--disable` | Switches off one of the day's own rules, described under Switches below. Repeatable |
| `--enable` | Switches on the one rule that is off unless asked for, `essay`, described under Switches below |

An unknown template or a name that is not a member stops the command before any work. The same project and day give the same choices and the same poster files. A day takes from the project's store what it measured and developed before, so made again it measures and develops only the photographs it has not seen. A change of theme in the story file reads the scan as it is, and so does a change of member or templates. The day shows the photographs of the last `prepare` or `make`. Photographs added to a roll join after the next one, and a choice made by number follows its photograph to its new number, as in the book.

## What it writes

| Path | Holds |
| --- | --- |
| `day.private.json` | The record of the day, described below |
| `picks/01.jpg` and on | The chosen photographs, developed, in the order they were taken |
| `posters/TEMPLATE.jpg` | One poster for each template the day can fill, 1440 × 1920 pixels |
| `carousel/01.jpg` and on | The pictures of a post that holds pictures of one shape, in the order taken, or of the photo essay when it is on: each chosen photograph as a picture of the posters' shape, the route card after the first picture, and the food page last, or before the essay's ending |
| `food/01.jpg` and on | The photographs of the food page, developed, best first |
| `video/day.mp4` | The day's video, unless `--disable video` switches it off, described below |
| `live/01.mov` and on | The movies of the share's Live Photos, one for each picture of the carousel that shows a photograph, under the picture's own number, unless `--disable live` switches them off, described below |
| `looks/LOOK/01.jpg` and on | The carousel drawn again in each look, the same pictures in the same order under the same numbers, unless `--disable looks` switches them off, described below |
| `small/` | A copy a third of the side of each poster, each picture of the carousel and each page of a look, under its own path, for the screens on which a person chooses |

## The best photographs

At most nine photographs, in the order they were taken. A person's own choice comes first: a photograph listed under `lead`, the cover, a featured or kept photograph, then one that a post the viewer may see shows. None of these is ever dropped as a near-duplicate of another frame, so each stands for its view. A post kept for its author's eyes never makes a photograph count as shown to the trip. The others follow by the score the book chooses frames by: how well a photograph is made, with the travellers in it counted for it. A photograph that looks like one already chosen is passed over (cosine likeness of 0.85 or more between the vectors of the scan), and so is one whose moment already holds three chosen photographs. Without the vectors of a scan with models, nothing tells two photographs of a moment apart, so a moment gives one. A day of fewer different photographs gives fewer than nine.

A face counts for a photograph when it comes back: when three other photographs taken more than an hour away from it show the same face. A stranger photographed again and again at one spot does not count, and the travellers do across a trip. Face vectors stay in memory and are never written.

With faces marked as the members' under `faces` in the story file and a scan with `--insights`, the day knows its travellers: the members whose faces were found anywhere on the trip. A photograph then scores how well it is made, as the book scores it without the people in it, and the travellers add what the book gives the largest person and up to two faces, counted for them alone, times the mean probability that their faces read as happy. A photograph where no traveller's face shows takes all of it. A photograph is held back and stays among the passed when its subject, its largest figure when that is over .09 of the frame, is someone else and no traveller's face shows, or when food or things are what it shows most and no traveller's face shows. One that shows the same travellers as a chosen photograph of its moment within ten seconds is one shot with it and is passed over. A person's own choices are never held back. A face caught eating or speaking can read as not happy, and `keep` puts its photograph back. Without marked faces the picks are made as above.

A photograph held back keeps its reason when the day is full.

One pick leads the day, and the first slot of each poster takes it when it fits there. It is the photograph listed under `lead`, the best of them when the day has several, or else, with marked faces, the best pick that shows a view or people, whose subject is not someone else and whose travellers' faces all read as happy and were marked or taken strictly, or that is a view with no traveller's face and no subject.

## The food page

The share of a day ends with its food: the photographs passed over that show food and no traveller, on one picture of the posters' shape, after the picks, and before the photo essay's ending when the essay is on. The page belongs to the share alone. The book never reads it and keeps every photograph of food where it was taken. The page takes them best first by the score of the picks and as the picks are taken: each shows no person, neither a face nor a figure that a poster's cut keeps whole, each is unlike those already on it (likeness under 0.85), a moment gives at most three, or one without the vectors of a scan with models, and the page holds at most nine, as many as the picks. `food` in the story file sets a photograph of the day on the page with `true`, ahead of the others, or keeps one off it with `false`, by number as every other choice, so a day without marked faces can have a page too:

```json
"food": {"7": true, "9": false}
```

The page prints the date and its place in the carousel on the paper of the day, and sets the photographs below in reading order, the last row centred, in as many columns as make the cells closest in shape to the photographs. Each is cut to its cell without cutting a face or a person, or set whole in it when no cut keeps them.

## The photo essay

The photo essay is off unless `--enable essay` asks for it, until its order is measured against the order taken, and without it the carousel keeps the order taken. With it, the carousel tells the day as a photo essay, after Gordon Cullen's serial vision: a town seen as a sequence of views, each of which changes from the one before. The pick that leads the day comes first, and a closing view or dusk last: the last pick taken, other than the lead, that shows scenery or has the topic `sunset` or `night`. Between them the other picks stand in the order that changes most from one picture to the next. A change adds four terms, each from 0 to 1 and weighed alike: the difference in shot scale (the share of the frame that the largest person fills), a change of kind, a change of topic, and how little the two pictures look alike by the vectors of the scan, when it has them. Every order is tried, as a day holds at most nine picks, and of the orders that change as much the one with the fewest pairs swapped from the order taken is kept. A day with no pick to lead it keeps the order taken, and a day without an ending leaves it out. The essay orders the picks and brings in no other photograph. The route card follows the first picture, and the food page comes before the ending. The story's `lead` sets the pick that opens the essay, and no key of the story file sets the order yet.

## Where the travellers sleep

No picture to share names or draws where the travellers sleep: no poster, no picture of the carousel and no route card. The travellers slept where the last located photograph of a day lies within 300 m, the radius of a stop, of the first of the next day, and came back to where the first or last located photograph of a day lies within 300 m of the first or last of another day. A stop is hidden when its name is a place to stay, such as a hotel or a guest house, when a photograph of it has a hotel room as its first topic, or when the day began or ended there at what may be a place to stay: where the travellers slept the night before or that night, where another day began or ended, where the day began and ended, and on the trip's first morning and its last evening, which may be at home. Every stop of the day within 300 m of one of these is hidden as well, and so is every stop within 300 m of where the travellers slept or came back to on any day of the trip, or of a place under `places` in the story file whose name is a place to stay, and every stop that has the name of a stop hidden. A day that only began and ended at one place, and the trip's first morning and last evening, hide stops of that day alone, as they may be a station, a square or the home. The pictures see the day without the names of its hidden stops, so none is printed as the day's place, among its stops, along its route, on a stamp, in a legend or beside the time of a photograph. `day.private.json` keeps each hidden stop under `hidden` with the reason. Photographs added later may show where the travellers slept or came back to and so hide stops of a day made before. Make the trip's days again after adding photographs, as the household service's pages ask (see [serve.md](serve.md)). No key of the story file hides a stop or shows one yet. A place to stay that neither a night, nor a return on another day, nor a place of the story file shows, under the name of a place beside it, is not known for one, and the pictures may print that name.

## The route card

The route card draws the day's route between its named stops, on the picture after the first. Each stop stands where its photographs were taken, scaled to the card as the book scales the diagram of a day, and a line of dots joins the stops in order of time, with the book's note that it claims no route along streets. The first mark is filled. Each mark carries its names and times beside it, or under or over it, clear of the rings, the other labels and the line where they can stand so. Where a label must stand across the line, the line leaves out its dots among the words. The card draws no map and gives no position, distance or north.

A stop hidden for where the travellers sleep, as above, is left out, so that no line leads there, and so is a stop without a name a public picture may print. The line goes on from the stop before it to the stop after it. Consecutive stops of one name are one mark, and stops too close to tell apart share one, as in the book. Only the busiest region of the day is drawn, and a day with fewer than two marks gets no card. No key of the story file moves a stop on or off the card yet.

## The day's video

The day's video is made with the rest of the day, unless `--disable video` switches it off. It plays the share in motion: the first poster made, which the share opens with, then the pictures of the carousel in their order. Each picture holds the screen for a beat of three seconds, as long as a Live Photo, whose camera records 1.5 seconds before and 1.5 seconds after the moment taken ([Apple Support](https://support.apple.com/en-us/104966)). The video is 1440 × 1920 pixels, the posters' size, at 30 frames a second, the rate at which an iPhone records video by default ([iPhone User Guide](https://support.apple.com/guide/iphone/change-video-recording-settings-iphc1827d32f/ios)), in H.264 with AAC sound.

A chosen photograph plays its movie in its place when it has one. The moving half of a Live Photo lies beside its still under the same name, as the phone sends it, and plays whole. A Live Photo edited in Photos plays the moving half of its edit, and stays still when the edit has none. A frame of a clip, which `sycamo frames` saves as a photograph, plays the part of its view around its moment, a beat at most. The movie is developed as its photograph was, turned upright as the scan turned the photograph, cut to the part a person kept and framed and lit by the photograph's own development, and stands where the picture shows the photograph. A picture cut to the posters' shape cuts it by its box, and a picture on the paper of the day sets it in the photograph's place, with the time and stop still printed below. Its sound plays with it, at the highest sample rate among the movies and in stereo when one of them is, and the rest of the video is silent. A photograph without a movie shows its still photograph, and so does one whose movie has another shape or cannot be read, and the record says why.

A still photograph moves through its beat, unless `--disable motion` keeps it still. It closes in on the travellers it shows, the faces that come back across the trip and the head and chest of the figures they lie in, and ends as near their middle as keeps them whole with the margin a cut keeps around them. A stranger may leave the picture as it closes in. A photograph that shows no traveller draws back from its middle instead, and one whose travellers fill the picture stays still. The move is a zoom of 1440 / 1296, about 1.11, from the widest photograph on the paper of the day, 1296 pixels across between margins of 72, to the posters' whole width. It is a small zoom, like the default Ken Burns effect of Final Cut Pro, whose default start and end settings "result in a small zoom to the center of the image" ([Final Cut Pro User Guide](https://support.apple.com/guide/final-cut-pro/verb8e5de9c/mac)). A push stops short of it where the travellers would not stay whole. The picture scales at a steady rate, and a picture on the paper of the day moves inside the photograph's place while the paper, the time and the stop stand still. The cover, the route card and the food page stand still.

Each picture dissolves into the next over half a second, a sixth of a beat, so that a picture of a whole beat is seen alone for two thirds of it, and over a third of a shorter picture at most. A movie's sound rises and falls with its picture over the dissolve, at an even power. The dissolves overlap the beats, so the video is shorter than its beats by their length. With `--disable motion` each picture cuts to the next.

Making the video needs the optional PyAV package (`pip install "sycamo[video]"`). Without it the record says the video was skipped, and the rest of the day is made. No key of the story file keeps a photograph still, chooses how it moves or chooses the part of a movie it plays yet.

## The Live Photos of the share

Each picture of the carousel that shows a photograph is also a Live Photo of the share, unless `--disable live` switches them off. The picture is its key photo, and its movie, `live/01.mov` for `carousel/01.jpg`, plays as the picture's beat of the day's video does, without the dissolves, at the video's size and rate and in its codecs. A photograph with a movie of its own plays it with its sound, and a still photograph plays its slow move. The key photo is the frame the picture shows, the first of a push, the last of a pull, and in a movie the moment its photograph was taken. A frame of a clip knows its moment, and a Live Photo's is taken as the middle of its movie, since its camera records as long before the moment as after it. A photograph that stands still has no Live Photo, and with `--disable motion` neither has a photograph without a movie of its own, and the record says why. The cover, the route card and the food page have none. The files do not pair themselves. A picture and its movie become one Live Photo when they are saved to Photos together under one identifier.

Making them needs PyAV, as the video does, and without it the record of each picture says so. No key of the story file keeps one picture from being a Live Photo yet.

## The looks

Each look draws every picture of the carousel again in one frame, with the same ground, type and page number on every page, as a series posted to 小红书 keeps them, unless `--disable looks` switches them off. The carousel itself is the look `original`, named 原图, and the only one whose pictures are Live Photos. A look is a JSON file in `src/sycamo/looks/` in the vocabulary of the posters below: its `id`, `version`, `name`, `rank`, `ground`, the `grain` of its paper when it has one, and its `elements`. Its `photo` element takes the page's photograph, cut to its box when that loses at most 18 % and nobody and no person cropped it, else set whole on its `mat`, a colour or `blur`, the photograph itself enlarged, blurred and darkened. A landscape photograph that its box would cut more takes the element's `wide` box when it has one, and the other elements then take their `wide_box` when they have one. An element drawn only on the first page, on the pages after it or on the last says so with `on` (`first`, `rest` or `last`), and `angles` turns the photograph of each page by the next angle of its list, round again. `holes` draws a rounded window down each of its `x` from `from` to `to` every `pitch` pixels, with `width`, `height`, `radius` and `colour`, as the sprocket holes of a strip of film. The route card and the food page are set whole in the photo element, without film, stamp or grey. A text may also name `n`, the page's number, `total`, the number of pages, and `page`, such as `01 / 09`.

| Look | Shows |
| --- | --- |
| `gallery` (留白) | The photograph on warm white with a soft shadow, the day's number and the city above, the title on the first page and each photograph's time and stop on the others, the page number in red |
| `polaroid` (拍立得) | An instant print turned a little on each page, with the title or the photograph's time and stop in a brush script on the print's broad foot |
| `film` (胶片) | A frame of film between sprocket holes, with the date a film camera prints, the frame's number, the time and stop and the page number |
| `kraft` (手账) | A print taped to brown paper and turned a little, a postmark of the city and the date, the words in a brush script |
| `night` (夜色) | The photograph on a blurred and darkened copy of itself in a fine frame, with the weekday, the date and light type |
| `postcard` (明信片) | The photograph as the perforated picture of a postcard, with a postmark, the lines of the address and the words in a brush script |
| `magazine` (杂志) | The photograph across the page under two shades, white type, and the title in large letters on the first page |
| `exif` (参数) | The photograph on white with what its camera said of it beside the date and time |

## Switches

`--disable` switches off one of the day's own rules, the cutting of stops into visits that the book shares, or a part of the carousel, and may be repeated. A person's own choices in the story file hold with any of them off: a photograph under `lead` leads, one that `food` sets true goes on the food page, and a kept photograph is chosen. `day.private.json` lists the switches under `off`. The photo essay is off unless `--enable essay` turns it on, and `--disable essay` keeps it off even then.

| Switch | Turns off |
| --- | --- |
| `travellers` | Knowing the travellers by the faces marked on the trip. Every rule below needs them, so the picks are made as without marked faces |
| `held` | Holding back a photograph whose subject is someone else, or that shows food or things, when no traveller's face shows |
| `shot` | Passing over a photograph of the same travellers within ten seconds of a chosen one of their moment |
| `smile` | Weighing what the travellers add to a photograph by how happy their faces read. They add it in full |
| `lead` | The rule that lets a pick lead the day. Only a photograph under `lead` leads |
| `food` | Gathering the food page. Only photographs that `food` sets true go on it |
| `visits` | Cutting each stop into the visits its photographs show, when the model folder holds an OpenStreetMap extract. Each stop stays whole, as without an extract |
| `essay` | Ordering the carousel as a photo essay, which is off unless asked for. The picks stand in the order taken and the food page comes last |
| `route` | Drawing the route card. The carousel goes without it |
| `video` | Making the day's video. The day goes without it |
| `motion` | Moving each still photograph of the day's video and dissolving each picture into the next. Each photograph stands still and each picture cuts to the next |
| `live` | Making each picture of the carousel that shows a photograph a Live Photo of the share. The share goes without them |
| `looks` | Drawing the carousel again in each look. The day has only the carousel itself, the look `original` |

## The posters

A template is a JSON file in `src/sycamo/posters/`: its `id`, `version` and `name`, its `rank` among the templates, its `canvas`, its `ground`, the `grain` of its paper when it has one, and its `elements` in the order they are drawn. The table of elements below gives what each one draws. A text may carry a `name`, and an element that lists names under `with` is drawn only when those texts printed words, so a rule under a title goes when the day has no title. A colour is one of the day's design (`paper`, `ink`, `accent`, `dark`, `foil`, `white`, `frame` or `black`) or a hex colour such as `#c8372d`.

A photograph slot takes a chosen photograph cut to its shape, and a photograph that a person cropped under `crop` in the story file comes as they cropped it. A cut never passes through a face or a person's head and chest, and a photograph that cannot be cut so does not go into the slot. The first slot leads the poster and takes the pick that leads the day when it fits there. Otherwise a scene goes before a dish, a document or a screen, the travellers before a stranger (a face of some size that does not come back), a calm part under the words before a busy one, and a cut that loses much counts against a photograph. Among slots of one shape the photographs stand in the order they were taken. A template with `"order": "time"` sets all its photographs in the order they were taken, and when it prints their times it takes a set that stands in that order: of the sets that fit, one from as many moments as the day allows, and of these the best. With `"distinct": "spot"` each photograph of the set shows a different named stop, so a walk shows four places and not one place four times. A slot with `"exif": true` takes only a photograph whose camera gave its settings.

Texts take the story file's words for the day (`title`, `latin`, `city`, with the project's `--city` when the day has none), the date, the names of the stops and what the camera says of a photograph. They never take the words of a post, and never the name of a stop hidden for where the travellers sleep. A text lists the words it may take in order of preference, and takes the first whose fields all have a value and that the poster does not print already, so a poster never prints the same words twice, and a text tied to a slot keeps to this too. The lines of each paragraph are made as even as their number allows, so that none ends on a word or a character alone. A text with `"vertical": true` stands upright in columns from the right, as on a scroll, and takes only words in Chinese characters that fit its box at its `least` size. Words over a photograph take the tone that reads on what lies beneath and a soft halo of the other tone.

A template the day cannot fill is skipped, with the reason: too few chosen photographs, no photograph that fits a slot without cutting a person, no set of photographs in the order they were taken or of different named stops, no photograph whose camera gave its settings, fewer named stops than its `needs`, or no words for a text marked `"need": true`.

| Template | Shows |
| --- | --- |
| `magazine` | One photograph across the page, a masthead over a calm part of it, the day's title and stops at the foot |
| `quad` | Four photographs in a square of four, with a card in their middle that holds the title, the Latin words and the date |
| `walk` | Four different named stops in the order of the day, one photograph of each beside a dotted path, each with its number, stop and time. Needs four named stops |
| `block` | A photograph over most of the page, the city on a taped label, and a dark band below with the title, the Latin words and the stops |
| `vertical` | One photograph across the page, the title upright in a brush script, a red seal with the day of the month, the Latin words at the foot. Skipped on a day with no words in Chinese characters that fit |
| `frames` | One wide photograph above four smaller ones, each numbered, with its time and stop below |
| `torn` | Three photographs torn from their prints and taped to the page, in the order they were taken, each with its time and stop |
| `film` | Three prints on paper tape, in the order they were taken, with the date a film camera stamps |
| `quiet` | One photograph in a wide paper margin, with the title, the Latin words, the date in large figures, the weekday and the stops |
| `nine` | Eight square photographs round the date, under a band with the title |
| `stamps` | Three photographs as postage stamps in the order they were taken, and a rubber stamp for each of the day's first four named stops |
| `booth` | Four photographs down a strip as from a photo booth, in the order they were taken, each with its numeral, time and stop |
| `ticket` | A photograph above a ticket from the day's first named stop to its last, with the date, the time it set off, the number of stops, a stub and a postmark. Needs two named stops, and a last that is not the first |
| `press` | A front page: the city as masthead, the title as headline, a large photograph with its caption, and below two more round a column of the day's stops at their times |
| `camcorder` | One photograph as a camcorder's screen, with REC, the battery, the corners of the frame, the date stamp, the stop and the time |
| `exif` | One photograph on white with what its camera said of it: focal length, aperture, shutter time, ISO and the camera. Needs a photograph whose camera gave its settings |
| `route` | The day's named stops down a broken line, each at its time with a photograph of it. Needs three named stops |

| Element | Draws | Keys besides `kind` |
| --- | --- | --- |
| `photo` | A chosen photograph in its `box` | `clear`, the parts kept calm for words, `shape` (`rect`, `arch` or `circle`), `radius`, `frame` (`side`, `top`, `bottom`, `colour`) with a `caption` that is a text, `edge` (`torn` with `sides` and `depth`, or `perforated` with `radius` and `pitch`), `angle`, `shadow`, `mono`, `film`, `stamp`, the date a film camera prints, a fifteenth of the box's height when `true` or as many pixels high as a number says, and `exif` |
| `text` | Words in its `box` | `text`, one or a list in order of preference, `font` (`serif`, `bodoni`, `bodoni-italic`, `display`, `display-italic`, `script` or `brush`), `weight`, `size`, `least`, `lines`, `leading`, `tracking`, `align`, `valign`, `colour` (a colour, or `auto` with `dark`, `light` and `shade`), `glow`, `plate`, `slot`, `name`, `need` and `vertical` |
| `shade` | A dark veil that fades from one edge | `from`, `to`, `alpha` |
| `rule` | A bar or a card | `box`, `colour`, `radius`, `alpha`, `shadow` |
| `tape` | A strip of paper tape with torn ends | `box`, `colour`, `alpha`, `angle` |
| `badge` | A disc or a square with round corners, with words in its middle | `box`, `shape` (`circle` or `square`), `colour`, `ring`, `ring_width`, `ink` and the keys of a text |
| `dots` | Dots from one point to another, bent to one side when `bend` asks | `from`, `to`, `bend`, `dot`, `pitch`, `colour` |
| `stamp` | A rubber stamp, or with `"shape": "seal"` a seal of solid ink | `box`, `top`, `bottom`, `centre`, `font`, `colour`, `alpha`, `angle`, `wear`, and `stop`, a named stop by its place in the day from 0, whose name and time its words may print as `stop` and `at`. A stamp of a stop the day does not have is left out |
| `legend` | One entry for each photograph of the poster | `box`, `columns`, `gap`, `entry`, a text |
| `route` | The day's named stops down a broken line | `box`, `node`, `pitch`, `thumb`, `radius`, `size`, `most` |

The fields a text may name are `title`, `latin`, `city`, `place` (the stop with most photographs, never a place to stay), `stops` (the first three named stops), `stopcount` (the number of named stops), `first_time` and `last_time` (when the day's first moment began and its last ended), `from` and `to` (the day's first and last named stops, when it has two and does not end where it began), `itinerary` (the first four named stops, one to a line, each at its time, when the day has two), `date`, `year`, `month`, `dayn`, `weekday`, `weekday_en`, `issue` (the day's number in the trip) and `film`. A text tied to a slot may also name `time`, `spot` (the stop of its photograph), `numeral`, `n` (the slot's number from 1) and what the photograph's camera says of it: `camera`, `focal`, `aperture`, `shutter` and `iso`. The words of a stamp of a stop may also name `stop` and `at`.

## The record

`day.private.json` holds:

| Field | Meaning |
| --- | --- |
| `date`, `project`, `member` | The day, the project's identifier and the member who saw it, or `null` for the whole trip |
| `issue`, `title`, `latin`, `city`, `events` | The day's number in the trip and its words from the story file. `city` is the project's `--city` when the day has none |
| `design` | The colours of the posters: the story file's theme, or with `auto` colours derived from the chosen photographs |
| `stops` | The day's stops: `start`, `end`, `name`, how it was `named` (`person`, `proposed` or `unnamed`, and for a visit `shown`, `street` or `district`) and the photographs `located` there or `timed` to it. A visit also has the places that agreed when more than one did (`choices`) and its `evidence`: the `rule` that named it and, for each located photograph, its `number`, the `error` of its position in metres, the `topics` it shows and the `places` that agreed, each with `name`, `id`, `kinds`, `metres` and `topics` |
| `hidden` | The stops that no picture to share names or draws, each with its `stop`, its place in `stops` from 0, its `start` and the `reason`: `its name is a place to stay`, `a photograph of it shows a hotel room`, `where the travellers slept the night before`, `where the travellers slept that night`, `where the day began and ended`, `where another day began or ended`, `where the trip began, which may be the home`, `where the trip ended, which may be the home`, `within a stop's radius of a place to stay`, `within a stop's radius of a place to stay the story names`, `within a stop's radius of where the travellers slept the night of` and the date of that evening, `within a stop's radius of where the travellers came back to on` and the date of that day, or `it has the name of a stop hidden` |
| `moments` | The day's scenes in order: `moment`, its place in the day from 1, `id`, the SHA-256 of the photograph that opens it, which holds when another moment is split or joined, `start`, `end`, `stop` and `place`, the `photographs`, the `candidates` that may be chosen, the counts of `duplicates` and of photographs `set_aside`, the `representative` the book would show, the `picks`, the `devices`, the members who carried them (`carriers`) and the `posts` that tell of the moment |
| `picks` | The chosen photographs, each with `number`, `name`, `sha256`, `time`, the `rule` that chose it (`lead`, `cover`, `featured`, `kept`, `posted` or `best of the rest`), `lead`, true for the pick that leads the day, its `score` and its `rank` among the `of` candidates of its moment, `topic`, `aesthetic`, `quality`, `highlights`, the boxes of its `people` and `faces`, the faces that come back (`recurring`), the closest chosen photograph (`like`, `likeness`), its `moment` and `place`, its `print` with its `width`, `height` and `development`, and `exif`, what its camera says of how it took the photograph (`camera`, `focal`, `aperture`, `shutter` and `iso`), empty for a screenshot or a frame of a video. With marked faces also the `travellers` whose faces show, the `kind` it shows most (`scenery`, `people`, `food` or `things`), its `subject` (`traveller`, `someone else` or `null`), the travellers' `smile` and their `credit` |
| `food` | The food page: its `photos`, best first, each with `number`, `name`, `sha256`, `time`, the `rule` that set it (`food` or `held food`), `score`, `print`, `width`, `height`, `people`, `faces` and `development`, and the photographs of food it `left` off, each with its `reason`: `a person keeps it off the page`, `it shows a person`, `looks like a photograph on the page` (with `like` and `likeness`), `its moment holds enough photographs on the page` (with `held`) or `the page is full` |
| `passed` | Every other candidate, with its `score` and the `reason`: `looks like a chosen photograph` (with `like` and `likeness`), `its moment holds enough chosen photographs` (with `held`) or `the day is full`, and with marked faces also `its subject is not a traveller`, `it shows food and no traveller`, `it shows things and no traveller` or `one shot with a chosen photograph` (with `like` and `seconds`), with the same five fields as a pick |
| `essay` | The order of the carousel: its `rule`, `essay`, or `time` with the `reason`, the numbers of the picks in `order`, the `lead` and the `ending`, the `changes` from one picture to the next, their sum as `change`, and the sum for the order taken as `taken`. `null` with `essay` off |
| `route` | The route card: its `marks` in order of first visit, each with its place on the card in pixels as `x` and `y`, its `names`, the `times` its stops began and the `stops` it holds by their place in `stops` from 0, the `hops` of the line from mark to mark, and the stops `left` out, each with its `start` and `reason`: those of `hidden` with theirs, `it has no name to print` or `in another town of the day`. A day without a card has a `reason`. `null` with `route` off |
| `off` | The day's rules switched off with `--disable`, and `essay` unless `--enable essay` turned it on |
| `on` | `essay` when `--enable essay` turned it on |
| `posts` | The posts of the day that the viewer may see, as the diary places them, each with `visible`. See [posts.md](posts.md) |
| `counts` | `photographs`, `candidates`, `duplicates`, `set_aside`, `moments`, `picks`, `posts` and `stops` |
| `posters` | For each template its `template`, `version` and `name`, then either the `file`, the `words` it printed and its `photos` (each with its `slot`, `number`, `strangers`, its cut as `box`, the share of the photograph `lost`, the share of its people under words, `covered`, and how `busy` the part under the words is) or the reason it was `skipped` |
| `carousel` | The pictures in order. A chosen photograph is cut to the shape when that loses at most 18 % and nobody and no person cropped it, with its `box` and `lost`, else set on the paper of the day with its time and stop, as `mat`, with its place on the picture as `rect`, its left, top, width and height in pixels, and the `words` printed under it. The route card lists the names of its marks in `route`. The food page has its `columns`, its `rows` and its photographs in `food`, each with its cut as `box` and `lost`, or `whole`. A picture that shows a photograph has its `live` unless `live` is off, with the movie's `file`, its length in `seconds`, the time of its `key` photo in seconds, whether it has `sound`, and `broken` as its beat of the video has it, or the reason it has none as `skipped` (`its photograph stands still with motion off`, `its travellers fill the picture` or `its print is missing`, or without PyAV that it needs it) |
| `video` | The day's video: its `file`, its length in `seconds`, its `rate` in frames a second, whether it has `sound`, the length of each `dissolve` in seconds unless `motion` is off, and its `beats` in order. Each beat has its `picture`, its `start` and its `seconds`, and a chosen photograph's beat its `number` and either the `movie` it plays or why it plays none (`still`). A movie has its `kind` (`live` or `clip`), its `file` among the photographs, the `start` and `end` it plays from and to in seconds, for a frame of a clip the `moment` its photograph was taken at, whether it has `sound`, and its `turn`, the degrees counterclockwise the scan turned its photograph by, when it did. A photograph plays no movie because `it has no movie`, because `its movie has another shape than the photograph`, or because `its movie cannot be read`, with what went wrong. Unless `motion` is off it then has its `motion`: its `kind` (`push`, `pull` or `still`), for a push or a pull the part of its print shown `first` and `last`, as shares of the print's left, top, width and height, and `why` (`towards the travellers it shows`, `it shows no traveller`, `its travellers fill the picture` or `its print is missing`). A movie that gave fewer frames than its beat is `broken`, with how many it gave, and its picture fills the rest of the beat. Without PyAV the reason it was `skipped`. Absent with `video` off |
| `looks` | The looks of the day, `original` first and the others by their rank, each with its `id`, its `name`, for a file of `looks/` its `version`, and its `files`, one for each picture of the carousel in its order. Only `original` with `looks` off |
| `previews` | `small`, the folder of the small copies |
| `story` | A digest of what the day read of the story file, every key with only the day's own entry under `days`. The household service compares it with the story it holds, to tell whether a later story could change the day |
| `made` | The version, the time it `started` to the microsecond, the time it `finished`, the `seconds` it took, its `peak_memory` in bytes and the `cores` it could use |
