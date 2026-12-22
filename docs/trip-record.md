# The trip record

One trip is one record: plain JSON files in a fixed layout. Every build writes the record of its inputs into `record/`, inside the project folder or, for a single build with `--out`, inside the output folder. A phone app or a web page that works with the engine reads and writes the same files.

This page describes layout 1. The number stands in `trip.private.json`, and it changes when a field changes its meaning. A [Chinese version](trip-record.zh-CN.md) is also available.

## Three kinds of value

| Kind | Meaning | Rule |
| --- | --- | --- |
| Observed | A device wrote it: a file, the time in it, a position | Never changed |
| Inferred | A module worked it out, such as the time of a frame from a camera with a wrong clock | Can be computed again at any time |
| Decided | A person chose it: a cover, a correction, who carried a device | Never overwritten by a build |

## Where each part lives

| Part | File | Kind |
| --- | --- | --- |
| The trip | `record/trip.private.json` | `window` and `zone` are decided |
| Devices | `record/devices.private.json` | Observed and inferred. `carrier` is decided |
| Photographs and recordings | `record/assets.private.json` | Observed and inferred |
| Trails | `record/trails.private.json` | Observed |
| Words | The transcript cache, one file for each recording and recogniser | Inferred |
| Choices and corrections | `story.private.json` | Decided |
| Open conflicts | `lost` in the story file | Waits for a person |

## The rules of identity

- The identifier of a photograph or a recording is the SHA-256 of its original file. It never changes.
- Taking the same file in twice changes nothing. A file found again adds a source to the entry it already has.
- Only files with the same bytes are the same file. Likeness never makes two files one.
- A choice is tied to an identifier. When the file is gone the choice moves to `lost`, and no other file takes it.

## `trip`

| Field | Meaning |
| --- | --- |
| `layout` | 1 |
| `window` | First and last day of the trip, or null |
| `zone` | The time zone of the trip, or null |
| `photographs`, `recordings` | How many distinct files the record holds |

## `devices`

One entry for each roll. A trip without rolls has one device named `photos`.

| Field | Meaning |
| --- | --- |
| `id` | The name of the roll |
| `carrier` | Who carried the device. Null until a person says. The field is reserved, and no command sets it yet |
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
| `variants` | Reserved, and empty today. Other files of the same photograph or recording with bytes of their own: a small copy sent ahead, an edited copy, a forwarded copy. Each will hold a `role` and the SHA-256 of its file. Only a device or a person can say that two files are variants |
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
| `outlier` | The device's time lies outside the trip and is not used |
| `offset` | The device's clock was wrong by one amount, measured against another device |
| `copy`, `matched`, `spread`, `aligned` | Estimated from photographs that show the same view. The book prints only the date of such a photograph |
| `file name`, `recording` | For a recording: read from its file name, or from the recording itself |
| null | A photograph that could not be read, or a recording without a time |

## `trails`

Reserved, and empty for a trip made from photographs alone. A phone records one trail. Two travellers who walk apart stay two trails.

| Field | Meaning |
| --- | --- |
| `device` | The `id` of the phone |
| `fields` | `["time", "latitude", "longitude", "accuracy", "altitude", "speed", "motion"]` |
| `points` | One list for each fix, in order of time, with its values in the order of `fields`. `time` is ISO 8601 with a zone offset. `accuracy` and `altitude` are in metres and `speed` in metres a second. `motion` is the state the phone reports, such as `walking` |
