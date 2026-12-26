# 家用服务

`sycamo serve` 把一家人的旅行放在一台电脑上，设备要时才做每一天和整本书。旅伴的手机和浏览器把照片、投稿和选择发给它，再看到当天的图和整本书。没人用的时候它只在听：一个 Python 进程，自己不做任何事。另有[英文版](serve.md)。

它只在私有网络里应答，例如 tailnet。网络自己加密，所以用普通 HTTP 就够了。它只给一家人自己的设备用，没有账号，没有公开链接，也不做分享。

## 怎么搭

```sh
mkdir -p /srv/sycamo
cat > /srv/sycamo/settings.private.json <<'JSON'
{"host": "100.101.102.103", "port": 8765, "cores": "8-11", "models": "/home/me/sycamo-models", "insights": "/home/me/sycamo-models/extra"}
JSON
sycamo serve /srv/sycamo --add-device my-phone
sycamo serve /srv/sycamo
```

| 设置 | 用途 |
| --- | --- |
| `host` | 监听的地址，私有网络里 100.64.0.0/10 之内的一个地址。服务从不监听所有地址 |
| `port` | 端口，默认 8765 |
| `cores` | 任务能用的核，写法和 `taskset -c` 一样，例如 `8-11`。默认全部 |
| `models`、`insights` | 扫描旅行用的模型目录，和 `sycamo build` 的写法一样。`lite: true` 表示不用模型扫描 |
| `python` | 运行任务的解释器。默认用服务自己的 |

`--add-device 名字` 给一台新设备打印一次口令，只把它的 SHA-256 存进 `devices.private.json`。`--remove-device 名字` 立刻收回。除了网页本身和登录，每个调用都要设备口令。100.64.0.0/10 之外来的请求一律拒绝。口令按固定时间比较，从不写进日志。

## 存了什么

服务目录里有 `settings.private.json`、`devices.private.json`、`jobs/`，以及 `trips/` 下每趟旅行一个目录：

| 位置 | 内容 |
| --- | --- |
| `trip.json` | 旅行的短名、标题、城市、时区和国家 |
| `story.json` | 项目开始时用的故事文件，带旅伴 |
| `photos/设备/文件名` | 原片，按设备发来的样子存 |
| `photos/frames/` | 设备发来的视频片段的静帧，每次整理前由 `sycamo frames` 存下，旁边是 `frames.private.json`。设备不能叫 `frames` |
| `files.json` | 每张原片的设备、文件名、SHA-256、大小、到达时间，以及是哪台设备发的 |
| `project/` | 引擎的项目，第一次整理时建好。每一天在 `project/days/` 下，整本书在 `project/book/` 下 |
| `choices/日期.json` | 设备最后存下的这一天分享的挑选，重新做这一天时照样保留 |

一个任务就是单独运行一次引擎，一次一个，按要的先后排队：整理（项目的第一次构建，或者把发过照片的每台设备都作为一个相机卷重新扫描，视频片段的静帧再作为一个）、做一天、做书，或者收投稿。`jobs/编号.json` 记下命令，要的、开始和结束的时间，用了几秒，从任务自己的资源用量读到的内存峰值（千字节）和退出码，旁边是 `jobs/编号.log`。设备发过视频片段的旅行，整理前先存下片段的静帧，这条命令记在 `frames` 里，带它自己的秒数、内存峰值和退出码。没变过的片段保留原来的静帧。静帧存不下来时，用之前存下的静帧整理，没有就只用照片。服务停下时还在排队或在运行的任务，下次启动时记为没成功。

## 接口

在 `/v1` 下用 HTTP 传 JSON。设备用 `Authorization: Bearer 口令` 发口令，浏览器用 `POST /v1/session` 设的 cookie。

| 调用 | 作用 |
| --- | --- |
| `POST /v1/session` | 带 `{"token": ...}`，给设备的浏览器设 cookie：HttpOnly、SameSite=Strict，一年有效 |
| `GET /v1/me` | 调用的是哪台设备 |
| `GET /v1/trips`、`POST /v1/trips` | 列出旅行，或者新建一趟：`trip`（小写字母、数字和横线，最多 40 个）、`title`、`city`、`zone`、`country`、`members`，以及开始用的 `story` |
| `GET /v1/trips/旅行` | 这趟旅行：按设备数的照片、扫描到的日期、做好的每一天、整本书和最近的任务。每一天在 `off` 和 `on` 里给出做它时的开关，在 `photos_since` 里数出开始做它以后收到的原图，在 `story_since` 里说开始做它以后，故事里这一天读到的部分有没有变，因为这两样都可能改变这一天藏起和显示的东西。只改 `days` 下别的日子不算。还没记下故事摘要时做的一天，开始做它以后故事存过就算变了。每一天还在 `previews` 里说有没有小图，在 `chosen` 里给出设备选的封面 |
| `GET /v1/trips/旅行/files` | 它存着的原片 |
| `PUT /v1/trips/旅行/files/SHA256?device=D&name=N` | 把请求体存成设备 D 的原片 N。服务对收到的内容算哈希，对不上就拒绝（422）。同一台设备再发同一个文件什么都不变（返回 200，否则 201），同一台设备用过的文件名换了内容会被拒绝（409）。路径里不带 SHA-256 时，服务只负责算。设备名 `frames` 会被拒绝（400）。最大 2 GB |
| `HEAD /v1/trips/旅行/files/SHA256` | 这趟旅行有没有这个文件，任何设备的都算，加 `?device=D` 只看一台 |
| `POST /v1/trips/旅行/prepare`、`POST /v1/trips/旅行/make` | 排队整理，或者排队做书 |
| `POST /v1/trips/旅行/days/日期/build` | 按整趟旅行看到的样子排队做这一天，`off` 写要关掉的规则，`on` 写要打开的默认关着的规则（`essay`）。不接受 `member`：某位成员自己看的版本由 `sycamo day --member` 做到单独的目录里（见 [day.zh-CN.md](day.zh-CN.md)） |
| `POST /v1/trips/旅行/posts` | 排队收一条投稿或一组，和 `sycamo post` 一样存下，任务记录里有回执（见 [posts.zh-CN.md](posts.zh-CN.md)） |
| `GET /v1/trips/旅行/story`、`POST /v1/trips/旅行/story` | 项目的故事文件，或者换一份新的。这趟旅行正在整理、做某一天或做书时拒绝 |
| `GET /v1/trips/旅行/days/日期/choice`、`PUT /v1/trips/旅行/days/日期/choice` | 这一天分享的挑选，或者换一份新的，和存下它的设备、时间一起保存，包括封面 `cover`（这一天的一张海报，例如 `posters/film.jpg`，或者 `null`）、样式 `look`（没写时是 `original`）、按文件写的组图页的顺序 `order`（例如 `carousel/02.jpg`）和不要的页 `drop`，后两项各不超过 40 个。手机和网页共用这一份 |
| `GET /v1/trips/旅行/days/日期/文件` | 这一天的一个成果：`day.private.json`、`picks/01.jpg`、`food/01.jpg`、`carousel/01.jpg`、`looks/样式/01.jpg` 或 `posters/模板.jpg` 等，`small/` 下一张海报、组图里一张图或样式里一页的小图，`video/day.mp4`，或者分享里一张实况照片的动态部分 `live/01.mov` 起。请求可以只要一段字节，浏览器播放视频时就这样要，服务回 206 和这一段，这一段超出文件时回 416。像网页和手机那样用 `?v=` 写明这一天的版本时，可以缓存下来，因为重做的一天版本不同 |
| `GET /v1/trips/旅行/book/文件` | `album.pdf`、`spreads.pdf`、`adjustments.html` 或 `review.html`。经服务打开的选片页，按钮把故事文件保存到服务，不再下载 |
| `GET /v1/jobs`、`GET /v1/jobs/编号` | 最近的任务，或者一个任务和它日志的末尾 |

每个名字都在拼成路径之前检查，所以请求到不了它那趟旅行之外。

## 网页

在私有网络里用任何浏览器打开 `http://地址:端口/`，就是服务的中文网页。第一次要输入设备口令。网页列出旅行，每趟旅行的每一天显示成它的第一张海报。点开一天，先是做成封面的海报，左右滑动一张张换，每张写着模板的名字，下面是按分享顺序排的组图，里面有路线卡和美食页，做了视频的一天再往下是这段视频，附下载链接。每张图点一下看原尺寸，可以保存。按钮很少：添加照片（服务算哈希，一次传四张，已经有的跳过）、整理照片、做这一天。这一天的规则收在“设置”里，选片的理由和这一天做不了的模板及原因收在“为什么这样选”里，设备名、整本书和最近的任务收在这趟旅行的“设置和整本书”里。做好以后又收到原图或改过故事的一天，会在卡片上和封面上方写明，旁边有重做这一天的按钮。网页不从服务之外加载任何东西。
