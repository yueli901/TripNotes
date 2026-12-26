# The household service

`sycamo serve` keeps a household's trips on one computer and makes their days and books when a device asks, and every day that waits once a prepare has read the photographs sent. The travellers' phones and browsers send it photographs, posts and choices, and see the day's pictures and the book in return. While nobody asks, it only listens: one Python process that does no work of its own. A [Chinese version](serve.zh-CN.md) is also available.

It answers only inside a private network, such as a tailnet, whose own encryption carries the traffic, so plain HTTP is enough. It is meant for the household's own devices. It has no accounts, no public links and no sharing.

## Setting it up

```sh
mkdir -p /srv/sycamo
cat > /srv/sycamo/settings.private.json <<'JSON'
{"host": "100.101.102.103", "port": 8765, "cores": "8-11", "models": "/home/me/sycamo-models", "insights": "/home/me/sycamo-models/extra"}
JSON
sycamo serve /srv/sycamo --add-device my-phone
sycamo serve /srv/sycamo
```

| Setting | Use |
| --- | --- |
| `host` | The address to listen on, an address of the private network inside 100.64.0.0/10. The service never listens on every address |
| `port` | The port, 8765 by default |
| `cores` | The cores a job may use, as `taskset -c` takes them, such as `8-11`. Every core by default |
| `models`, `insights` | The model folders a trip's scan uses, as `sycamo build` takes them. `lite: true` scans without models |
| `disable` | The switches a new trip's project is built with, as `sycamo build --disable` takes them, such as `["recognition"]`, which finds faces but never tells one from another. The project keeps them for every later prepare and day. None by default |
| `python` | The interpreter that runs the jobs. The service's own by default |
| `days` | `false` leaves every day for a device to ask for. By default a prepare that ends well makes the days that wait |

`--add-device NAME` prints a new device's token once and keeps only its SHA-256 in `devices.private.json`. `--remove-device NAME` withdraws it at once. Every call but the pages and the sign-in needs a device's token, and every request from outside 100.64.0.0/10 is refused. Tokens are compared in constant time and never written to a log.

## What it keeps

The service's folder holds `settings.private.json`, `devices.private.json`, `jobs/` and a folder for each trip under `trips/`:

| Path | Holds |
| --- | --- |
| `trip.json` | The trip's name, title, city, time zone and country |
| `story.json` | The story its project starts from, with the members |
| `photos/DEVICE/NAME` | The originals, as each device sent them |
| `photos/frames/` | The frames of the clips the devices sent, which `sycamo frames` saves before each prepare, with `frames.private.json`. No device may take the name `frames` |
| `files.json` | Each original's device, name, SHA-256, size, time of arrival and the device that sent it |
| `project/` | The engine's project, made by the trip's first prepare. Its days are under `project/days/` and its book under `project/book/` |
| `choices/DATE.json` | The choice for the day's share that a device saved last, which a day made again keeps |

A job is the engine run as a command of its own, one at a time in the order asked: a prepare (the project's first build, or a new scan with every device that has sent photographs as one of its rolls, and the frames of the clips as one more), a day, the book, or posts. `jobs/ID.json` records its command, the times it was asked, started and finished, its seconds, its peak memory in kilobytes from the job's own resource usage, and its exit code, beside `jobs/ID.log`. A prepare of a trip whose devices sent clips first saves their frames, and records that command under `frames` with its own seconds, peak memory and exit code. A clip that has not changed keeps its frames. When the frames cannot be saved, the prepare takes those saved before, if any. A prepare that ends well then queues a day for each date of its scan that has none, or whose day read another scan or another story than the trip holds now, with the switches that day was made with, and a new day with those of the day made last. These days wait behind every job asked for, so a prepare asked for meanwhile goes first and they read its scan, and a day that a job asked for has made since from the same scan and story is recorded as done with `skipped`. A job still queued or running when the service stops is marked as failed when it starts again.

## The interface

JSON over HTTP under `/v1`. A device sends its token as `Authorization: Bearer TOKEN`, or a browser as the cookie that `POST /v1/session` sets.

| Call | Does |
| --- | --- |
| `POST /v1/session` | With `{"token": ...}`, sets the cookie of a device's browser: HttpOnly, SameSite=Strict, for a year |
| `GET /v1/me` | The device that calls |
| `GET /v1/trips`, `POST /v1/trips` | The trips, or a new one from `trip` (a to z, 0 to 9 and dashes, at most 40), `title`, `city`, `zone`, `country`, `members` and the `story` it starts from |
| `GET /v1/trips/TRIP` | The trip with its photographs by device, the dates of its scan, its days, its book and its last jobs. Each day gives the switches it was made with under `off` and `on`, counts under `photos_since` the originals received since it began to be made, says under `scan_since` whether it read another scan than the trip holds, and under `story_since` whether the story has changed since in what the day reads of it, as each may change what the day hides and shows. Another day's entry under `days` leaves it as it was. A day made before it kept a digest of the scan counts the scan as another when originals arrived after it began, and one made before it kept a digest of the story counts the story as changed when it was saved after the day began. Each day also says under `previews` whether it has small copies and under `chosen` the cover a device chose. The trip gives under `making` each date whose day is queued or being made, as `queued` or `running`, under `preparing` the state of a prepare queued or running, or `null`, and under `prepare_makes_days` whether a prepare that ends well makes the days that wait, as the setting `days` says |
| `GET /v1/trips/TRIP/files` | The originals it holds |
| `PUT /v1/trips/TRIP/files/SHA256?device=D&name=N` | Keeps the body as the original N of device D. The service hashes what arrives and refuses a body that does not match (422). The same file from the same device again changes nothing (200, otherwise 201), and another file under a name the device used is refused (409). Without the SHA-256 in the path the service only computes it. The device `frames` is refused (400). At most 2 GB |
| `HEAD /v1/trips/TRIP/files/SHA256` | Whether the trip holds that file, from any device or with `?device=D` from one |
| `POST /v1/trips/TRIP/prepare`, `POST /v1/trips/TRIP/make` | Queues a prepare or the book. While one is queued and has not started, it answers with that job, which reads every original sent until it starts |
| `POST /v1/trips/TRIP/days/DATE/build` | Queues the day as the whole trip sees it, with `off`, the day's rules to switch off, and `on`, the rules off unless asked for to switch on (`essay`). A `member` is refused: a member's own view is made by `sycamo day --member` into a folder of its own (see [day.md](day.md)) |
| `POST /v1/trips/TRIP/posts` | Queues one post or a list, kept as `sycamo post` keeps them, and the job's record holds their receipts (see [posts.md](posts.md)) |
| `GET /v1/trips/TRIP/story`, `POST /v1/trips/TRIP/story` | The project's story, or a new one in its place. Refused while a prepare, a day or the book of the trip runs |
| `POST /v1/trips/TRIP/days/DATE/story` | Changes the day's entry of the story and leaves the rest as it is: its `title`, `latin` and `city`, each set to its words or taken away when they are empty, its `captions`, words for its photographs by their SHA-256, each set or taken away likewise, and its `picks`, its photographs by their SHA-256 in their order. The service keeps each photograph by its number in the story's own sources, which the next build carries to wherever the photograph stands then. `base` is the `story` of the day's record as the device shows it, what that day read of the story. Refused while a job runs on the trip, once what the day reads of the story has changed since, by another device or a prepare, and when a photograph named is no longer in the trip (409) |
| `POST /v1/trips/TRIP/days/DATE/looks/LOOK/live` | Queues the share of a made day in one look as Live Photos, as `sycamo live` makes them (see [day.md](day.md)). While the same look of the same day is queued or running, it answers with that job. A look the day was made without, or in another version, fails, and the day is made again first |
| `POST /v1/trips/TRIP/days/DATE/reel` | Queues the share of a made day as one movie, as `sycamo reel` makes it (see [day.md](day.md)), from a body with its `pictures`, each once and in their order, as the record names them, and its `shape`, `3:4` by default or `9:16`. While the same share in the same shape is queued or running, it answers with that job. A page of a look the day was made with in another version fails, and the day is made again first |
| `GET /v1/trips/TRIP/days/DATE/choice`, `PUT /v1/trips/TRIP/days/DATE/choice` | The choice for the day's share, or a new one in its place, kept with the device that saved it, when, and its `revision`, counted from 1: the `cover`, a poster of the day such as `posters/film.jpg` or `null`, the `look`, `original` unless another is named, the `order` of the pages of the carousel and the pages to `drop`, each page by the `id` the day's record gives it, the SHA-256 of its photograph, `route` or `food`, so that a day made again with its pages in other places keeps them. A page left out stays out while its photograph is out of the day and when it comes back. A new choice gives as `base` the revision of the one it replaces, 0 for none, and is refused when another device saved one since (409). A choice saved before pages had ids is opened with its pages carried to their ids when it was saved after the day was last made, and otherwise without them and with `recheck` true. The phone and the pages share it |
| `GET /v1/trips/TRIP/days/DATE/FILE` | One output of the day: `day.private.json`, `picks/01.jpg`, `food/01.jpg`, `carousel/01.jpg`, `looks/LOOK/01.jpg` or `posters/TEMPLATE.jpg` and on, the small copy of a poster, a picture of the carousel, a page of a look or a photograph passed over under `small/`, `video/day.mp4`, the share as one movie, `video/reel-3x4-HASH.mp4` or `video/reel-9x16-HASH.mp4`, or the movie of a Live Photo of the share, `live/01.mov` and on, or of a page of a look, `looks/LOOK/live/01.mov` and on. A request may ask for one range of bytes, as a browser does to play a video, and gets 206 with it, or 416 when the range lies outside the file. A request that names the version of the day with `?v=`, its `made.finished`, as the pages and the phone do, may be kept, since a day made again has another version, and once the day has been made again it is refused (409), so that a share gathered from the version shown never holds a picture of another |
| `GET /v1/trips/TRIP/book/FILE` | `album.pdf`, `spreads.pdf`, `adjustments.html` or `review.html`, whose button saves the story to the service instead of downloading it |
| `GET /v1/jobs`, `GET /v1/jobs/ID` | The last jobs, or one with the end of its log |

A name is checked before any path is formed, so no request reaches outside its trip.

## The pages

`http://HOST:PORT/` opens the pages of the service, in Chinese, in any browser inside the private network, light or dark as the device is set. They ask for the device's token once. They show the trips, and each trip's days by the cover chosen for their share. A day opens as a studio, with the share as it will be posted, swiped one picture at a time, beside the choices that make it. Under 封面 (cover) stand the day's posters, under 样式 (look) the carousel in each look, and under 页面 (pages) the pages of the carousel, which a tap leaves out or puts back and a drag moves, at once with a mouse and after a long press on a touch screen. 换一张 (swap) under the share swaps the photograph of the page in view for one the day passed over, chosen from their small copies by the time each was taken and why it was passed over. The day's own picks are written into the story with the one in place of the other and the day is made again, and the share keeps its order and its pages left out, with the new photograph where the old one stood. Each choice is saved to the service at once, and the phone shows the same. A page the day gains when it is made again, such as a photograph a companion sent later, comes in before the page that follows it in the day's own order. When another device saved the share since it was opened, the page takes that share and says so. 下载这一组 (download the set) packs the share as it stands into one ZIP made in the browser, and 还原 (reset) brings back the share as the day was made. The day's words are written in place, its title, its line in Latin letters, its city and a line for each page's photograph, and saving them writes them into the story and makes the day again. Below stands the share as one movie under 视频 (video), 3:4 for 小红书 or 9:16 for 抖音. The share as the day made it plays the day's video in 3:4. When the share as it stands has no movie yet in its shape, 做成视频 (make the movie) asks the service for one, which then plays in the page, and 下载视频 (download the movie) saves it. Below it stand the day's rules folded under 设置 (settings), and the reasons for its picks and the templates the day could not fill, each with its reason, under 为什么这样选 (why these). The buttons of a trip are few: add photographs (hashed by the service, four at a time, with the ones it holds already skipped), which are sorted at once, sort them again, make a day. A line under them says what the service is doing, each day's card says whether it is being made or waits its turn, and the cards follow as each day is made. A day being made or waiting opens by itself once it is made. A day made again while it is open says so and shows the new one when asked, so nothing chosen or typed meanwhile is lost. The device's name, the book and the last jobs sit under the trip's settings. A day made before originals that came later, or before a change to what it reads of the story, says so on its card and above its choices, with a button to make it again, or that the prepare under way will make it again. The pages load nothing from outside the service. They ask it under `/v1/`, unless the attribute `data-root` of their `html` element names another path, as the website's demo does, which opens them on the example trip's last day from the files that `tools/site/snapshot.py` saves from a service.
