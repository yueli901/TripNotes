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
| `--disable` | 关掉这一天自己的某条规则，见下文“开关”。可以重复 |

模板不存在、或者名字不是成员时，命令在开始工作之前就停下。同一个项目的同一天，每次得到相同的选择和相同的海报文件。一天会从项目的 `store/` 取回以前量过的数值和冲印过的照片，所以重做时只测量和冲印没见过的照片。改故事文件里的主题、换成员或换模板，都直接读现有的扫描结果。一天里的照片是最近一次 `prepare` 或 `make` 扫描到的照片。往相机卷里新加的照片，要等下一次扫描才加入。按编号做的选择会跟着照片换到它的新编号，与书一致。

## 写出的文件

| 位置 | 内容 |
| --- | --- |
| `day.private.json` | 这一天的记录，见下文 |
| `picks/01.jpg` 起 | 选中的照片，已显影，按拍摄先后排列 |
| `posters/模板.jpg` | 这一天填得满的每个模板一张海报，1440 × 1920 像素 |
| `carousel/01.jpg` 起 | 每张选中的照片做成与海报同样比例的图，方便发一组同样比例的图。这一天有美食页时放在最后 |
| `food/01.jpg` 起 | 美食页上的照片，已显影，按好坏排列 |

## 精选照片

最多九张，按拍摄先后排列。人自己的选择排在前面：列在 `lead` 里的照片、封面、精选或保留的照片，然后是看的人能看到的投稿里展示的照片。这些照片都不会被当作别的照片的重复而丢掉，各自代表自己的画面。只给作者自己看的投稿，不会让一张照片算作已经给整趟旅行看过。其余照片按书挑选画面时用的评分排列：拍得好不好，画面里有旅伴的加分。和已选照片相像的照片（扫描向量的余弦相似度 0.85 及以上）跳过。同一个场景已有三张选中的照片时，这个场景的其他照片也跳过。没有带模型的扫描向量时，分不出同一场景的两张照片有什么不同，所以每个场景只出一张。不同的照片少的一天，选出的也少于九张。

一张脸要反复出现才给照片加分：与这张照片相隔一小时以上的另外三张照片里，也出现同一张脸。在同一个地方被反复拍到的路人不算，旅伴在整趟旅行里会反复出现。脸部向量只在内存里，从不写入文件。

故事文件的 `faces` 里标出了成员的脸、扫描又用了 `--insights` 时，这一天知道谁是旅伴：整趟旅行里找到过脸的成员。这时一张照片的评分是书给它的画质分（不算画面里的人），加上旅伴带来的分：书给最大人物框和最多两张脸的加分，只算旅伴的，乘以旅伴的脸读作开心的平均概率。画面里看不到旅伴的脸时，这部分分全给。主角（最大的人物，占画面 .09 以上时）是别人、又看不到旅伴的脸的照片，以及主要拍的是食物或物品、又看不到旅伴的脸的照片，先放在一边，留在未选里。和本场景一张已选照片拍的是同样的旅伴、前后相差十秒以内的照片，算同一个镜头，跳过。人自己的选择从不被放在一边。正在吃东西或说话的脸可能读作不开心，用 `keep` 可以把这张照片放回来。没有标过的脸时，照上面的规则选。

先放在一边的照片，这一天选满了也还记它自己的原因。

一张精选是这一天的主图，每张海报的第一个照片位放得下它时就放它。它是列在 `lead` 里的照片，这一天有几张时取评分最高的。没有时，标过脸的旅行取精选里最好的一张：拍的是风景或人物，主角不是别人，旅伴的脸都读作开心而且是标过或严格认出的，或者是看不到旅伴的脸、也没有主角的风景。

## 美食页

一天的分享以美食收尾：没选上、只拍了食物、看不到旅伴的照片，排在精选之后，拼成一张与海报同样比例的图。美食页只用在分享里。书从不读它，每张拍食物的照片在书里都留在拍摄的时间顺序里。美食页按精选的评分从好到坏、照精选的取法取这些照片：每张都不拍到人，既没有人脸，也没有海报裁切时要保全的人物，每张都和已放上的照片不像（相似度低于 0.85），一个场景最多三张，没有带模型的扫描向量时一张，整页最多九张，与精选一样多。故事文件的 `food` 用 `true` 把这一天的一张照片放上美食页，排在其他照片前面，用 `false` 把一张拿下来。和其他选择一样按编号写，所以没有标过脸的一天也可以有美食页：

```json
"food": {"7": true, "9": false}
```

美食页在当天的纸色底上印日期和它在组图里的序号，下面按阅读顺序排照片，最后一行居中。列数取让格子形状最接近照片形状的那个。每张裁成格子的形状，不切到人脸或人。怎么裁都会切到时，整张放进格子里。

## 开关

`--disable` 关掉这一天自己的某条规则，或者和书共用的把停留点切成到访，可以重复。无论关掉哪条，故事文件里人自己的选择照样有效：列在 `lead` 里的照片做主图，`food` 设为 `true` 的照片上美食页，保留的照片入选。`day.private.json` 在 `off` 里列出关掉的开关。

| 开关 | 关掉的是 |
| --- | --- |
| `travellers` | 按整趟旅行里标出的脸认出旅伴。下面每条规则都要用到旅伴，所以关掉以后照没有标过脸的规则选 |
| `held` | 主角是别人、或者主要拍的是食物或物品，又看不到旅伴的脸时，先把照片放在一边 |
| `shot` | 和本场景一张已选照片拍的是同样的旅伴、前后相差十秒以内时，跳过这张 |
| `smile` | 按旅伴的脸读作开心的程度给旅伴带来的分打折。关掉以后全给 |
| `lead` | 按规则选这一天的主图。关掉以后只有列在 `lead` 里的照片做主图 |
| `food` | 按规则凑美食页。关掉以后只有 `food` 设为 `true` 的照片上美食页 |
| `visits` | 模型目录里有 OpenStreetMap 地图数据时，按照片拍到的地点把每个停留点切成几段到访。关掉以后停留点保持完整，和没有地图数据时一样 |

## 海报

模板是 `src/tripnotes/posters/` 里的一个 JSON 文件：`id`、`version` 和 `name`，在所有模板里的排位 `rank`，画布 `canvas`，底色 `ground`，纸面有颗粒时的 `grain`，以及按绘制顺序排列的元素 `elements`。每种元素画什么，见下面的元素表。文字可以带一个 `name`，在 `with` 里列出名字的元素，只在这些文字印出了字时才画，所以这一天没有标题时，标题下的线条也不画。颜色写这一天配色里的一种（`paper`、`ink`、`accent`、`dark`、`foil`、`white`、`frame` 或 `black`），或者写成 `#c8372d` 这样的十六进制颜色。

照片位放一张选中的照片，裁成照片位的形状。人在故事文件的 `crop` 里裁过的照片，按人裁好的样子放进来。裁切从不经过人脸，也不切过一个人的头和胸口。没法这样裁的照片不放进这个照片位。第一个照片位是海报的主图，放得下这一天的主图时就放它。否则主图优先用风景而不是一盘菜、一张票据或一块屏幕，优先用旅伴而不是路人（有一定大小、没有反复出现的脸），文字下面的部分要清净，裁掉太多的照片要减分。形状相同的照片位里，照片按拍摄先后排列。写了 `"order": "time"` 的模板把所有照片按拍摄先后排列。它还印出照片的时间时，取一组本身就按先后排好的照片：在放得下的各组里，取来自尽量多个场景的，再从中取最好的一组。写了 `"distinct": "spot"` 时，这组照片每张拍的是不同的有名字的停留点，所以一条步行线展示四个地方，而不是把一个地方拍四遍。写了 `"exif": true` 的照片位只放相机记下了拍摄参数的照片。

文字取故事文件里这一天的说法（`title`、`latin`、`city`，这一天没有 `city` 时用项目的 `--city`）、日期、停留点的名字，以及相机为一张照片记下的参数。从不取投稿的文字，也从不印住处的名字，例如酒店、宾馆或民宿。一段文字按优先顺序列出可用的说法，取第一个所有字段都有值、而且海报上还没有印过的说法，所以同一张海报不会把同样的字印两遍，绑定照片位的文字也一样。每一段的各行排得尽量一样长，不让哪一行只剩一个词或一个字。写了 `"vertical": true` 的文字从右往左一列列竖排，像卷轴那样，只取全是汉字、而且按 `least` 的字号放得进文字框的说法。压在照片上的文字取在底下读得清的深浅色，再加一圈另一种深浅的柔光。

填不满的模板跳过并写明原因：选中的照片太少，没有照片能不切到人地放进某个照片位，找不到一组按拍摄先后排好的照片或拍的是不同停留点的照片，没有相机记下参数的照片，有名字的停留点少于 `needs` 的要求，或者写了 `"need": true` 的文字没有字可印。

| 模板 | 内容 |
| --- | --- |
| `magazine` | 一张照片铺满整页，刊名压在画面清净的部分，页脚是这一天的标题和停留点 |
| `quad` | 四张照片拼成田字格，中间一张卡片印标题、拉丁文字和日期 |
| `walk` | 按当天先后排的四个不同的有名字的停留点，每个一张照片，排在一条虚线两侧，各有序号、停留点和时间。至少需要四个有名字的停留点 |
| `block` | 一张照片占去大半页，城市名写在用胶带贴住的标签上，下面一条深色色块印标题、拉丁文字和停留点 |
| `vertical` | 一张照片铺满整页，标题用毛笔字竖排，一方红印写这一天是几日，页脚是拉丁文字。这一天没有放得下的全汉字说法时跳过 |
| `frames` | 上面一张宽幅照片，下面四张小图，每张有编号，下方印时间和停留点 |
| `torn` | 三张从相纸上撕下、用胶带贴在页上的照片，按拍摄先后排列，各印时间和停留点 |
| `film` | 三张贴着纸胶带的照片，按拍摄先后排列，带胶片相机印的日期 |
| `quiet` | 一张照片四周留出宽宽的纸边，印标题、拉丁文字、大号的日期、星期和停留点 |
| `nine` | 八张方形照片围着中间的日期，上面一条印标题的横栏 |
| `stamps` | 三张做成邮票的照片，按拍摄先后排列，这一天前四个有名字的停留点各盖一个橡皮图章 |
| `booth` | 四张照片沿一条竖条排下来，像大头贴机拍的那样，按拍摄先后排列，各有罗马数字、时间和停留点 |
| `ticket` | 照片下面一张车票，从这一天第一个有名字的停留点到最后一个，带日期、出发时间、停留点个数、票根和邮戳。至少需要两个有名字的停留点，而且最后一个不是第一个 |
| `press` | 一张报纸头版：城市名做报头，标题做头条，一张大照片配图注，下面两张照片夹着一栏带时间的当天停留点 |
| `camcorder` | 一张照片做成 DV 的取景画面，带 REC、电量、取景框四角、日期戳、停留点和时间 |
| `exif` | 白底上一张照片，配上相机为它记下的参数：焦距、光圈、快门、ISO 和机型。需要一张相机记下了参数的照片 |
| `route` | 有名字的停留点沿一条虚线往下排，每个配时间和一张照片。至少需要三个有名字的停留点 |

| 元素 | 画什么 | `kind` 以外的键 |
| --- | --- | --- |
| `photo` | 在 `box` 里放一张选中的照片 | `clear`（留给文字、要清净的部分），`shape`（`rect`、`arch` 或 `circle`），`radius`，`frame`（`side`、`top`、`bottom`、`colour`）和其中的图注 `caption`（一段文字），`edge`（带 `sides` 和 `depth` 的 `torn`，或带 `radius` 和 `pitch` 的 `perforated`），`angle`，`shadow`，`mono`，`film`，`stamp`（胶片相机印的日期）和 `exif` |
| `text` | 在 `box` 里写字 | `text`（一个说法，或按优先顺序排列的一组），`font`（`serif`、`bodoni`、`bodoni-italic`、`display`、`display-italic`、`script` 或 `brush`），`weight`，`size`，`least`，`lines`，`leading`，`tracking`，`align`，`valign`，`colour`（一种颜色，或者 `auto` 配 `dark`、`light` 和 `shade`），`glow`，`plate`，`slot`，`name`，`need` 和 `vertical` |
| `shade` | 从一边渐隐的暗角 | `from`、`to`、`alpha` |
| `rule` | 一条线或一张卡片 | `box`、`colour`、`radius`、`alpha`、`shadow` |
| `tape` | 一条两端撕开的纸胶带 | `box`、`colour`、`alpha`、`angle` |
| `badge` | 一个圆或圆角方块，中间有字 | `box`，`shape`（`circle` 或 `square`），`colour`，`ring`，`ring_width`，`ink`，以及文字的各个键 |
| `dots` | 从一点到另一点的一串圆点，写了 `bend` 时向一侧弯 | `from`、`to`、`bend`、`dot`、`pitch`、`colour` |
| `stamp` | 一个橡皮图章，写了 `"shape": "seal"` 时是一方实心的印 | `box`、`top`、`bottom`、`centre`、`font`、`colour`、`alpha`、`angle`、`wear`，以及 `stop`：按当天顺序从 0 数的一个有名字的停留点，图章上的字可以用 `stop` 和 `at` 印出它的名字和时间。这一天没有这个停留点时，这个图章不画 |
| `legend` | 海报上每张照片一条图注 | `box`、`columns`、`gap`，以及一段文字 `entry` |
| `route` | 当天有名字的停留点沿一条折线往下排 | `box`、`node`、`pitch`、`thumb`、`radius`、`size`、`most` |

文字可以用的字段有 `title`、`latin`、`city`、`place`（照片最多的停留点，从不是住处）、`stops`（前三个有名字的停留点）、`stopcount`（有名字的停留点个数）、`first_time` 和 `last_time`（这一天第一个场景开始、最后一个场景结束的时间）、`from` 和 `to`（这一天第一个和最后一个有名字的停留点，要有两个，而且最后没有回到出发的地方）、`itinerary`（前四个有名字的停留点，每行一个，带时间，要有两个）、`date`、`year`、`month`、`dayn`、`weekday`、`weekday_en`、`issue`（这一天在旅行中的序号）和 `film`。绑定照片位的文字还可以用 `time`、`spot`（这张照片所在的停留点）、`numeral`、`n`（照片位的序号，从 1 数起），以及相机为这张照片记下的参数：`camera`、`focal`、`aperture`、`shutter` 和 `iso`。停留点图章上的字还可以用 `stop` 和 `at`。

## 记录

`day.private.json` 包括：

| 字段 | 含义 |
| --- | --- |
| `date`、`project`、`member` | 日期、项目标识、看这一天的成员。整趟旅行时为 `null` |
| `issue`、`title`、`latin`、`city`、`events` | 这一天在旅行中的序号，以及故事文件里这一天的文字。这一天没有 `city` 时，`city` 是项目的 `--city` |
| `design` | 海报的配色：故事文件里的主题，主题为 `auto` 时由选中的照片推算 |
| `stops` | 这一天的停留点：`start`、`end`、`name`，名字的来历 `named`（`person`、`proposed` 或 `unnamed`，到访还有 `shown`、`street` 和 `district`），以及在那里定位到的照片（`located`）和按时间归入的照片（`timed`）。到访还有不止一处地点对得上时的这些地点（`choices`）和依据 `evidence`：命名用的规则 `rule`，每张定位照片的编号 `number`、定位误差 `error`（米）、拍到的话题 `topics` 和对得上的地点 `places`，每个地点带 `name`、`id`、`kinds`、`metres` 和 `topics` |
| `moments` | 这一天的场景，按先后排列：`moment` 是它在这一天里从 1 数起的位置，`id` 是开启它的那张照片的 SHA-256，别的场景拆开或合并时不变，然后是 `start`、`end`、`stop` 和 `place`，全部照片 `photographs`，可选的照片 `candidates`，重复的照片数 `duplicates`，搁置的照片数 `set_aside`，书会展示的代表照片 `representative`，选中的照片 `picks`，设备 `devices`，携带设备的成员 `carriers`，以及讲这个时刻的投稿 `posts` |
| `picks` | 选中的照片，每张有 `number`、`name`、`sha256`、`time`，选中它的规则 `rule`（`lead`、`cover`、`featured`、`kept`、`posted` 或 `best of the rest`），是不是这一天的主图 `lead`，评分 `score`，在本场景 `of` 张候选里的名次 `rank`，`topic`、`aesthetic`、`quality`、`highlights`，人物框 `people` 和人脸框 `faces`，反复出现的脸 `recurring`，最像的已选照片（`like`、`likeness`），所在场景 `moment` 和地点 `place`，成片 `print` 及其 `width`、`height` 和 `development`，以及相机为这张照片记下的拍摄参数 `exif`（`camera`、`focal`、`aperture`、`shutter` 和 `iso`），截屏和视频帧没有。标过脸时还有露出脸的旅伴 `travellers`、主要拍的是什么 `kind`（`scenery`、`people`、`food` 或 `things`）、主角 `subject`（`traveller`、`someone else` 或 `null`）、旅伴的笑 `smile` 和旅伴的加分 `credit` |
| `food` | 美食页：照片 `photos`，按好坏排列，每张有 `number`、`name`、`sha256`、`time`、放它上去的规则 `rule`（`food` 或 `held food`）、`score`、`print`、`width`、`height`、`people`、`faces` 和 `development`，以及没放上去的拍食物的照片 `left`，每张带原因 `reason`：`a person keeps it off the page`、`it shows a person`、`looks like a photograph on the page`（带 `like` 和 `likeness`）、`its moment holds enough photographs on the page`（带 `held`）或 `the page is full` |
| `passed` | 其余每张候选照片，带评分 `score` 和原因 `reason`：`looks like a chosen photograph`（带 `like` 和 `likeness`）、`its moment holds enough chosen photographs`（带 `held`）或 `the day is full`，标过脸时还有 `its subject is not a traveller`、`it shows food and no traveller`、`it shows things and no traveller` 或 `one shot with a chosen photograph`（带 `like` 和 `seconds`），并带和精选一样的五项 |
| `off` | 用 `--disable` 关掉的规则 |
| `posts` | 看的人能看到的这一天的投稿，按日记的排法，每条带 `visible`。见 [posts.zh-CN.md](posts.zh-CN.md) |
| `counts` | `photographs`、`candidates`、`duplicates`、`set_aside`、`moments`、`picks`、`posts` 和 `stops` |
| `posters` | 每个模板的 `template`、`version` 和 `name`，然后是文件 `file`、印上的文字 `words` 和照片 `photos`（每张有照片位 `slot`、编号 `number`、路人数 `strangers`、裁切框 `box`、裁掉的比例 `lost`、被文字压住的人物比例 `covered`，以及文字下面有多杂 `busy`），或者跳过的原因 `skipped` |
| `carousel` | 每张选中照片做成的图：裁掉不超过 18%、不切到人，而且人没有裁过时，直接裁成海报比例，带 `box` 和 `lost`。否则放在当天的纸色底上，印时间和停留点，记为 `mat`。美食页放在最后，带列数 `columns`、行数 `rows`，以及 `food` 里的照片，每张带裁切框 `box` 和裁掉的比例 `lost`，或者整张放入的 `whole` |
| `made` | 版本、完成时间 `finished`、用时 `seconds`、内存峰值 `peak_memory`（字节）和可用的核数 `cores` |
