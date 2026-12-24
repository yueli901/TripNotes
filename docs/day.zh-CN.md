# 一天的成果

`tripnotes day` 不做整本书，只为项目里的一天做出成果。另有[英文版](day.md)。

```sh
tripnotes build --photos trip --roll phone-a --roll camera --story story.json --project my-book --prepare
tripnotes day my-book 2025-12-03
tripnotes day my-book 2025-12-03 --member b --templates magazine,frames --out b-0312
```

`--prepare` 登记项目并扫描照片，不排任何一页。`make` 做同样的事，再把书做出来。之后 `tripnotes day` 读取扫描结果，按书的步骤分场景、合并重复、找停留点、对应投稿，把选中的照片按书的方式显影，写进 `days/日期/`，或 `--out` 指定的新目录。它从不写 `work/` 和 `book/`。一天从凌晨三点算到第二天凌晨三点，与书一致。

| 选项 | 用途 |
| --- | --- |
| `--out` | 存放成果的新目录。默认是项目里的 `days/日期/`，重做时一步整体替换 |
| `--member` | 看这一天的成员。默认是整趟旅行：只看所有成员都能看到的投稿。指定成员时，还包括只给这位成员自己看的投稿 |
| `--templates` | 要做的海报，例如 `magazine,frames`。默认全部 |

模板不存在、或者名字不是成员时，命令在开始工作之前就停下。同一个项目的同一天，每次得到相同的选择和相同的海报文件。一天会从项目的 `store/` 取回以前量过的数值和冲印过的照片，所以重做时只测量和冲印没见过的照片。改故事文件里的主题、换成员或换模板，都直接读现有的扫描结果。一天里的照片是最近一次 `prepare` 或 `make` 扫描到的照片。往相机卷里新加的照片，要等下一次扫描才加入。按编号做的选择会跟着照片换到它的新编号，与书一致。

## 写出的文件

| 位置 | 内容 |
| --- | --- |
| `day.private.json` | 这一天的记录，见下文 |
| `picks/01.jpg` 起 | 选中的照片，已显影，按拍摄先后排列 |
| `posters/模板.jpg` | 这一天填得满的每个模板一张海报，1440 × 1920 像素 |
| `carousel/01.jpg` 起 | 每张选中的照片做成与海报同样比例的图，方便发一组同样比例的图 |

## 精选照片

最多九张，按拍摄先后排列。人自己的选择排在前面：封面、精选或保留的照片，然后是看的人能看到的投稿里展示的照片。这些照片都不会被当作别的照片的重复而丢掉，各自代表自己的画面。只给作者自己看的投稿，不会让一张照片算作已经给整趟旅行看过。其余照片按书挑选画面时用的评分排列：拍得好不好，画面里有旅伴的加分。和已选照片相像的照片（扫描向量的余弦相似度 0.85 及以上）跳过。同一个场景已有三张选中的照片时，这个场景的其他照片也跳过。没有带模型的扫描向量时，分不出同一场景的两张照片有什么不同，所以每个场景只出一张。不同的照片少的一天，选出的也少于九张。

一张脸要反复出现才给照片加分：与这张照片相隔一小时以上的另外三张照片里，也出现同一张脸。在同一个地方被反复拍到的路人不算，旅伴在整趟旅行里会反复出现。脸部向量只在内存里，从不写入文件。

## 海报

模板是 `src/tripnotes/posters/` 里的一个 JSON 文件：画布、底色，以及按绘制顺序排列的元素：照片、暗角、线条、文字、图注、胶带和当天的路线。文字可以带一个 `name`，在 `with` 里列出名字的元素，只在这些文字印出了字时才画，所以这一天没有标题时，标题下的线条也不画。照片位放一张选中的照片，裁成照片位的形状。人在故事文件的 `crop` 里裁过的照片，按人裁好的样子放进来。裁切从不经过人脸，也不切过一个人的头和胸口。没法这样裁的照片不放进这个照片位。第一个照片位是海报的主图。主图优先用风景而不是一盘菜、一张票据或一块屏幕，优先用旅伴而不是路人（有一定大小、没有反复出现的脸），文字下面的部分要清净，裁掉太多的照片要减分。形状相同的照片位里，照片按拍摄先后排列。

文字取故事文件里这一天的说法（`title`、`latin`、`city`，这一天没有 `city` 时用项目的 `--city`）、日期和停留点的名字。从不取投稿的文字，也从不印住处的名字，例如酒店、宾馆或民宿。一段文字按优先顺序列出可用的说法，取第一个所有字段都有值、而且海报上还没有印过的说法。同一张海报不会把同样的字印两遍。压在照片上的文字取在底下读得清的深浅色，再加一圈另一种深浅的柔光。填不满的模板跳过并写明原因：选中的照片太少，没有照片能不切到人地放进某个照片位，或者有名字的停留点不够画路线。

| 模板 | 内容 |
| --- | --- |
| `magazine` | 一张照片铺满整页，刊名压在画面清净的部分，页脚是这一天的标题和停留点 |
| `frames` | 上面一张宽幅照片，下面四张小图，每张有编号，下方印时间和停留点 |
| `film` | 三张贴着纸胶带的照片，按拍摄先后排列，带胶片相机印的日期 |
| `route` | 有名字的停留点沿一条虚线往下排，每个配时间和一张照片。至少需要三个有名字的停留点 |

文字可以用的字段有 `title`、`latin`、`city`、`place`（照片最多的停留点，从不是住处）、`stops`（前三个有名字的停留点）、`date`、`year`、`month`、`dayn`、`weekday`、`weekday_en`、`issue`（这一天在旅行中的序号）和 `film`。绑定照片位的文字还可以用 `time`、`spot`（这张照片所在的停留点）和 `numeral`。

## 记录

`day.private.json` 包括：

| 字段 | 含义 |
| --- | --- |
| `date`、`project`、`member` | 日期、项目标识、看这一天的成员。整趟旅行时为 `null` |
| `issue`、`title`、`latin`、`city`、`events` | 这一天在旅行中的序号，以及故事文件里这一天的文字。这一天没有 `city` 时，`city` 是项目的 `--city` |
| `design` | 海报的配色：故事文件里的主题，主题为 `auto` 时由选中的照片推算 |
| `stops` | 这一天的停留点：`start`、`end`、`name`，以及在那里定位到的照片（`located`）和按时间归入的照片（`timed`） |
| `moments` | 这一天的场景，按先后排列：`moment` 是它在这一天里从 1 数起的位置，`id` 是开启它的那张照片的 SHA-256，别的场景拆开或合并时不变，然后是 `start`、`end`、`stop` 和 `place`，全部照片 `photographs`，可选的照片 `candidates`，重复的照片数 `duplicates`，搁置的照片数 `set_aside`，书会展示的代表照片 `representative`，选中的照片 `picks`，设备 `devices`，携带设备的成员 `carriers`，以及讲这个时刻的投稿 `posts` |
| `picks` | 选中的照片，每张有 `number`、`name`、`sha256`、`time`，选中它的规则 `rule`（`cover`、`featured`、`kept`、`posted` 或 `best of the rest`），评分 `score`，在本场景 `of` 张候选里的名次 `rank`，`topic`、`aesthetic`、`quality`、`highlights`，人物框 `people` 和人脸框 `faces`，反复出现的脸 `recurring`，最像的已选照片（`like`、`likeness`），所在场景 `moment` 和地点 `place`，成片 `print` 及其 `width`、`height` 和 `development` |
| `passed` | 其余每张候选照片，带评分 `score` 和原因 `reason`：`looks like a chosen photograph`（带 `like` 和 `likeness`）、`its moment holds enough chosen photographs`（带 `held`）或 `the day is full` |
| `posts` | 看的人能看到的这一天的投稿，按日记的排法，每条带 `visible`。见 [posts.zh-CN.md](posts.zh-CN.md) |
| `counts` | `photographs`、`candidates`、`duplicates`、`set_aside`、`moments`、`picks`、`posts` 和 `stops` |
| `posters` | 每个模板的 `template`、`version` 和 `name`，然后是文件 `file`、印上的文字 `words` 和照片 `photos`（每张有照片位 `slot`、编号 `number`、路人数 `strangers`、裁切框 `box`、裁掉的比例 `lost`、被文字压住的人物比例 `covered`，以及文字下面有多杂 `busy`），或者跳过的原因 `skipped` |
| `carousel` | 每张选中照片做成的图：裁掉不超过 18%、不切到人，而且人没有裁过时，直接裁成海报比例，带 `box` 和 `lost`。否则放在当天的纸色底上，印时间和停留点，记为 `mat` |
| `made` | 版本、完成时间 `finished`、用时 `seconds`、内存峰值 `peak_memory`（字节）和可用的核数 `cores` |
