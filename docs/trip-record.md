# The trip record

One trip is one record: plain JSON files in a fixed layout. Every build writes the record of its inputs into `record/` inside its own output: the edition or the draft of a project, or the output folder of a single build with `--out`. The record describes one build. A later build reads it only for the names of files that are gone, and writes its own. So nothing that a person or a device supplies is ever kept in the record. A phone app or a web page reads the record, and hands what it has to say to the engine as the inputs below. What the travellers write and the photographs they pick arrive as posts, kept in the project's `trip/posts/` as they arrived ([posts.md](posts.md)).

This page describes layout 1. The number stands in `trip.private.json`, and it changes when a field changes its meaning. A [Chinese version](trip-record.zh-CN.md) is also available.

## Three kinds of value

| Kind | Meaning | Rule |
| --- | --- | --- |
| Observed | A device wrote it: a file, the time in it, a position | Never changed |
| Inferred | A module worked it out, such as the time of a frame from a camera with a wrong clock | Can be computed again at any time |
| Decided | A person chose it: a cover, a correction, who carried a device | Kept in the story file, which a build carries to the present numbering and never otherwise changes. The record shows it |

## Where each part lives

| Part | File | Kind |
| --- | --- | --- |
| The trip | `record/trip.private.json` | `window` and `zone` are decided |
| Devices | `record/devices.private.json` | Observed and inferred. `carrier` shows `carriers` from the story file |
| Photographs and recordings | `record/assets.private.json` | Observed and inferred |
| Trails | `record/trails.private.json` | Observed |
| Doubts | `record/doubts.private.json` | Inferred. A person settles one in the story file |
| Trace | `record/trace.private.json` | Inferred, with the decided keys that change it |
| Words | The transcript cache, one file for each recording and recogniser | Inferred |
| Choices and corrections | `story.private.json` | Decided |
| Members | `members` in the story file | Decided |
| Posts | `trip/posts/` of a project, one file a post | Observed. An author corrects or withdraws a post with a later post |
| What became of each post | `record/posts.private.json` | Inferred |
| Open conflicts | `lost` in the story file | Waits for a person |

## The rules of identity

- The identifier of a photograph or a recording is the SHA-256 of the file read: its original file, or the edit of a photograph made in Photos, which is read in its place. It changes only when such an edit arrives.
- Taking the same file in twice changes nothing. A file found again adds a source to the entry it already has.
- Only files with the same bytes are the same file. Likeness never makes two files one.
- A choice is tied to an identifier. When the file is gone the choice moves to `lost`, and no other file takes it. Only an edit made in Photos takes the choices tied to the files it stands in for, with the times given them and the posts that show them, but a turn, a crop and the marks on faces name a part of the picture the edit may have changed, so they move to `lost` with that reason under `why`. A day's own `picks` and `captions` under `days` move the same way, and an entry of `lost` for one of them names its `day`.

## `trip`

| Field | Meaning |
| --- | --- |
| `layout` | 1 |
| `revision` | A fingerprint of what the build read: the photographs and recordings by identifier, the words of each recording, the story file in the present numbering, the settings, and the posts of the travellers without their time of arrival. Two builds that read the same things have the same revision. The code and the models are not part of it |
| `window` | First and last day of the trip, or null |
| `zone` | The time zone of the trip, or null |
| `photographs`, `recordings` | How many distinct files the record holds |

## `devices`

One entry for each roll. A trip without rolls has one device named `photos`.

| Field | Meaning |
| --- | --- |
| `id` | The name of the roll |
| `carrier` | Who carried the device, as `carriers` in the story file says, else null. A list of spans, each with `who`, and with `from` and `to` in the time of the trip. Null in `from` or `to` runs to the edge of the trip. The spans follow each other and do not overlap. In the story file one name stands for one span over the whole trip. A trip with `members` names a member |
| `models` | The camera models that the files name, with the number of photographs of each |
| `files` | Files found on the device |
| `photographs` | Photographs read from the device. A file also found on an earlier device counts there |
| `times` | How the times of its photographs were found, with a count for each way. The ways are listed under `time.found`, and a file that could not be read counts as `unreadable` |
| `clock_errors` | For a clock that ran but was set wrong: the `seconds` added to the device's time, the number of `photographs` they apply to and how they were `found`. A clock that was set again during the trip has one entry for each stretch. Empty otherwise |

## `assets`

One entry for each distinct file. Photographs come first, in the order of the book's numbering. The recordings follow.

| Field | Meaning |
| --- | --- |
| `id` | The SHA-256 of the original file |
| `kind` | `photograph` or `recording` |
| `sources` | Every place the file was found, with its `name` and, for a photograph, its `device`. The first source is the file that is read |
| `variants` | Other files of the same photograph or recording with bytes of their own, each with its `role`, the SHA-256 of its file as `id`, its `device` and its `name`. A photograph edited in Photos is read from the edit and holds the `original` it edits, a copy of it found elsewhere, and each `earlier edit`. Only a device or a person can say that two files are variants: the phone says so by the name it gives an edit. A small copy sent ahead and a forwarded copy will be variants too |
| `time.used` | The time the book uses, in the trip's zone, or null |
| `time.found` | How that time was found, from the list below |
| `time.device` | The time as the device wrote it |
| `time.offset` | The zone offset that the device wrote, or null |
| `time.range` | For a time worked out from other photographs: the earliest and the latest moment the photograph can have been taken. The frames before and after it on the same card that have a time of their own set them. A side without such a frame takes the limit that the dates in the folder's name or the trip window set, and is null when neither sets one. A `copy` takes the range of the photograph it copies. Null for every other time |
| `position` | Latitude and longitude that the device wrote, or null |
| `pixels` | Width times height of a photograph |
| `seconds` | Length of a recording |

| `time.found` | Meaning |
| --- | --- |
| `original`, `digitized` | Read from the photograph |
| `unplaced` | The file holds no time, and none was worked out |
| `zone` | Converted from the device's own zone offset to the trip's zone |
| `neighbours` | The file holds no time. The frames before and after it are of one day, and the photograph goes to that day |
| `outlier` | The device's time lies outside the trip and is not used. Without a `window`, the trip is the stretches of its photographs that hold one from a phone, which records its zone, or else the stretch with the most photographs, a stretch ending where a month passes without a photograph. Only a clock that records no zone, such as a camera's, lies outside them |
| `offset` | The device's clock was wrong by one amount, measured against another device |
| `copy`, `matched`, `spread`, `aligned` | Estimated from photographs that show the same view. The book prints only the date of such a photograph |
| `said` | A person gave it under `times` in the story file. It bounds the frames of its camera that hold no time, and the book prints only its date |
| `file name`, `recording` | For a recording: read from its file name, or from the recording itself |
| null | A photograph that could not be read, or a recording without a time |

## `trails`

Reserved, and empty until the engine takes in trails from a phone. A trail is an observation, so it will come in beside the photographs, never by a write into the record. A phone records one trail. Two travellers who walk apart stay two trails.

| Field | Meaning |
| --- | --- |
| `device` | The `id` of the phone |
| `fields` | `["time", "latitude", "longitude", "accuracy", "altitude", "speed", "motion"]` |
| `points` | One list for each fix, in order of time, with its values in the order of `fields`. `time` is ISO 8601 with a zone offset. `accuracy` and `altitude` are in metres and `speed` in metres a second. `motion` is the state the phone reports, such as `walking` |

## `doubts`

What the build is unsure of, in the order a person is asked about it. The list goes by day, and within a day by the kinds below in their order. Among doubts of one kind, the stop with more photographs in print and the photograph the model was less sure of come first. Every build writes the list again. An answer goes into the story file, so the next build lists one doubt fewer.

| Field | Meaning |
| --- | --- |
| `kind` | `night`, a night that falls between two frames of one device of which one was laid by likeness without a match. Times on both sides settle it. `unnamed`, a stop printed without a name. `upright`, a printed photograph that the model would turn another way, though not surely enough to turn it. A rotation in the story file settles it. `rival`, a proposed name with another landmark within 150 m. `town`, a stop that prints the name of the settlement around it because no landmark lies within 150 m. `proposed`, any other name the build proposed |
| `day` | The date of the day, which runs from 03:00 to 03:00, or `undated` |
| `asked` | Whether the selection board asks it. Each day asks at most three |
| `printed` | How many photographs of the stop are in print, how many times the photograph is, or for a night how many of the device's photographs from noon to noon are |
| `settle` | The key of the story file that settles it: `times` for a night, `places` for a stop, `rotate` for a photograph |
| `evening`, `morning`, `times`, `around` | For a night: the frames on either side of it and their times, and the device's frames from noon on the day before the night to noon on the day after |
| `order`, `name`, `start`, `end`, `centre` | For a stop: its number on the day page, the name it prints, its first and last time, and its position |
| `reach` | For a stop: how far a name given for it reaches, in metres. Half the way to the nearest other stop, at most 300 |
| `proposals` | For a stop: up to three names near it, the likeliest first. Each has its `name`, its distance in `metres`, its `kind` (`landmark` or `settlement`), whether it is `close` enough to print, and under `also` the other names its place file lists |
| `photographs` | For a stop: up to three of its printed photographs. For a night: the two frames on either side of it and one more beyond each |
| `photograph`, `angle`, `suggested`, `confidence` | For a photograph: which one it is, the angle it is turned by now, the angle the model would turn it by, both counter-clockwise in degrees, and how sure the model was of its suggestion, from 0 to 1 |

A photograph is named by its number, which is its place in `assets`, counted from 1.

## `trace`

For each photograph, what every step of the build decided about it, where it stands in the book, and which key of the story file changes each decision. Held against the trace of the last edition, it says what changed. A sample build writes none.

| Field | Meaning |
| --- | --- |
| `revision` | The revision of the build, as in `trip` |
| `last` | The revision of the last edition, whose trace this one is held against, or null |
| `keys` | For each kind of decision, the keys of the story file that change it, or null where no key does yet. The kinds are `time`, `rotation`, `scene`, `duplicate`, `printed`, `stop`, `stop name`, `chapter`, `page`, `frame`, `crop` and `development` |
| `photographs` | One entry for each photograph, in the order of the book's numbering |
| `gone` | The photographs of the last edition that this build no longer has, each with its `id`, `name` and the `number` it had |

| Field of an entry | Meaning |
| --- | --- |
| `number`, `id`, `name` | Its number, the SHA-256 of its original and the name of the file that is read |
| `sources` | Each file of the photograph, with its `device`, its `name` and its `carrier`, the person who carried the device at the time of the photograph, or null |
| `outcome` | `printed`, `omitted`, `duplicate`, `backup`, `unreadable` or `not chosen` |
| `place` | Where it stands: `printed`, the `page` counted from 1 with the `kind` of that page, the `chapter`, the `scene`, the `stop` with its `stop_name` and how it was found (`stop_by`, `position` or `time`), the `frame` on the page as `[x, y, width, height]` in PDF points, and the `crop` |
| `steps` | For each step that declares fields of the photographs, in the order they run, those fields as the step left them. A render or a reflow takes the work of the earlier steps from the work folder |
| `story` | What the story file says about the photograph, key by key |
| `posts` | The identifiers of the posts that show the photograph, when any do |
| `changed` | Null for a build with no edition before it. `new` for a photograph the last edition did not have. Else the parts that differ from the last edition: a field of `place`, `outcome`, `story`, `posts`, or `steps.` and the name of a step |
