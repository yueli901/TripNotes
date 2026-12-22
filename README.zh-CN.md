<p align="center">
  <img src="docs/images/hero.jpg" alt="示例书的一组跨页：里斯本章名、红色屋顶的街道，以及一顿海鲜午餐和印在下方的口述原话" width="100%">
</p>

# Tripnotes · 从相机卷和录音到一本书

**旅途中拍照，沿途说几句话，回家时得到一本像手工做的旅行书。**

Tripnotes 把一次旅行的照片和可选的语音备忘录做成可以付印的旅行书。它是在本机运行的 Python 命令行工具。程序把多部手机和相机的原片合并到同一条时间线，从每组连拍中留下最好的一张，逐张转正、校正和调色，再按展览图录的方式排版。有录音时，程序找出每张照片附近说过的话，一字不改地印在照片旁边。

成品是印刷的书。没有信息流、账号或云端服务。录音不会被播放，也不会嵌入书中，只用于找回旅行者自己的原话。

[在线演示](https://yueli.dev/labs/tripnotes/) · [English](README.md) · [完整工作流图](docs/workflow.zh-CN.svg) · [示例旅行](examples/lisboa-porto/)

## 先跑一遍示例

需要 macOS 或 Linux、Python 3.10 至 3.12 和 curl。

```sh
git clone https://github.com/yueli901/TripNotes.git
cd TripNotes
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[punctuation]"
tripnotes example
```

`tripnotes example` 用仓库自带的旅行生成一本 18 页的书。素材是两部手机和一台相机拍的 41 张照片，以及 11 条简短的语音备忘录，来自里斯本和波尔图的四天。第一次运行会把约 620 MB 的模型权重下载到 `~/.cache/tripnotes/models`，每个文件都与源码中固定的 SHA-256 核对。之后在 Apple M2 笔记本的 CPU 上成书约需一分钟。成品在 `output/lisboa-porto/`。

| 文件 | 内容 |
| --- | --- |
| `album.pdf` | 210 × 285 mm 单页，保留印刷所需的完整分辨率 |
| `spreads.pdf` | 420 × 285 mm 跨页，带章节书签，适合在屏幕上阅读 |
| `review.html` | 选片底稿。开头每天最多三个需要确认的问题，下面列出每张照片、所属场景和入选或备选的原因。可以替换、略过、旋转、换封面或回答问题，再导出选择 |
| `adjustments.html` | 按页对照每张照片的原片和成书效果 |

`tripnotes example --lite` 不下载任何模型，只用规则在约十秒内做出同一趟旅行的书。没有方向模型时，那张横着存储的照片会保持横向。

<p align="center">
  <img src="docs/images/spreads.jpg" alt="示例书的三组跨页：封面与封底、里斯本日落的深色跨页、波尔图章首页" width="100%">
</p>

## 印刷图录的制作流程

[放大查看完整工作流](docs/workflow.zh-CN.svg) · [下载 draw.io 源图](docs/workflow.zh-CN.drawio) · [English diagram](docs/workflow.en.svg)

放大后可按区域查阅。**B** 标出四向转正和视觉模型，**H** 详解微旋转与人物保护，**I** 展开亮度曲线和色彩调整，**K** 列出交付前的检查。

![Tripnotes 印刷图录全流程，包含照片转正、图像模型、选片、录音引文、几何校正、色彩曲线、版式与 PDF 校样](docs/workflow.zh-CN.svg)

1. **导入。** 读取 JPEG、HEIC、HEIF 和 PNG。可以是一个目录，也可以用 `--roll` 为每部设备指定一个子目录。拍摄时间换算到旅行地时区后合并。相机时钟错误或从未设置时，DINOv2 把它的照片与其他设备有时间的照片比对。整体偏差的时钟取统一偏移，即至少八对一致匹配的中位数。同一相机的照片若在另一卷中有带时间的副本，就用副本的时间。其余照片按顺序排布在与之相似的有时间照片之间。这些时间都是估计值：审阅页会标明，成书只印日期，原话也不按这些时间配图。不加载模型或使用 `--disable clock` 时，这类照片只按邻片定日期。`tripnotes frames` 从视频片段存下的静帧与照片同样读取。
2. **方向与特征。** TinyLens 分别从 0°、90°、180°、270° 观察每张照片，平均置信度达到 0.80 才转正。YOLOX 检测完整人物，DINOv2-small 提取用于比较相似度的特征。
3. **场景与连拍。** 间隔超过 25 分钟或移动超过 320 米即分出新场景。近似照片由 DINOv2 余弦相似度、dHash、SIFT 匹配加 RANSAC 单应性和 Lucas–Kanade 光流共同确认。时间为估计值时，只按画面判断，且要求更相似。每组连拍保留最清晰、曝光最好的一张，优先选人物完整入镜的画面。不足八百万像素的图印满一页达不到 300 dpi，这样的小图（比如视频静帧）让位给像素多一倍以上的图。截图进入备选。
4. **停留点。** 前后相接、相距 300 米以内的带定位照片归为一个停留点。没有定位的照片按时间并入 20 分钟内最近的停留点，时间为估计值的照片不并入。只有一张照片的地方不算停留点，因为可能只是路过时随手一拍。相邻而同名的停留点合为一个。一天里有两处以上可画的地点时，这一天以一页“日程”开头，列出当天的事件和各停留点的时间，对页是路线示意：各点按真实位置落位，按时间先后用虚线相连，不代表实际走过的道路。停留点分布在两天以上的旅行，封面之后先有两页：“行程”逐日列出序号、日期、标题、当天的地点和页码，对页“全程”把整个旅行画在一张示意图上，每个点标出在那里停留的是哪几天。全程图上的一个点可能包含整座城市：点里有几处地点时，印出故事文件 `days` 里这些天过半数所属的 `city`，同一个城市名只标在该城市停留天数最多的那个点上，其余的点印出照片最多的停留点的名字。旅行首尾只拍了几张照片的途中停留（比如机场），以及相隔 400 公里以上的一段，不画进全程图。照片页的页脚印出所在停留点的名字。名字取自故事文件，没有时从离线读取的 GeoNames 国家文件中建议：150 米内的地标优先，否则取 600 米内的聚落，两者都没有时只印时间。
5. **原话。** faster-whisper large-v3 只转写一次，缓存以录音的 SHA-256 为键。相邻语句合并（间隔不超过 5 秒，不超过 165 字），按识别模型对文字的把握筛选后，与 12 分钟内拍摄的照片配对。装了标点模型时，摘句从一句话的开头起、到一句话的结尾止。事后回顾的录音若说出了当天停留点的名字，就按名字对应：说出一个地名之后的话都属于这个停留点，直到说出下一个地名，摘句在讲述转到另一个停留点的地方结束，印在该停留点或往返途中、画面与话题相符的照片旁。启用可选的 CLIP 模型后，若原话点出了画面主题，也能找到 36 小时内更早拍摄的那张照片。
6. **标点。** 识别器自己的标点保留，因为它听到了语气。每个分段之间的停顿都会得到一个标点。CT-Transformer 只决定用哪个标点，印出的字必须与转写逐字一致。
7. **显影。** 从原片重新读取并转换到 sRGB。校平依据 OpenCV 线段检测找到的长竖线投票，修正 0.38° 至 4.6° 之间的倾斜和适度的透视。校正可能切到人物时会减弱或放弃。随后是 11 个控制点的影调曲线、局部反差和自然饱和度，参数逐张估计并参照同场景的照片。
8. **版式。** 动态规划把每章分成每页一至五张照片的页面，尊重时间间隔和场景。每一页都是以 10 pt 图缝切分的版面树。相邻两页尽量共用网格。只有画面里没有人物落在折缝上时，照片才会跨页。中文正文用 Noto Serif SC，每本书单独取子集。汉字与西文单词或数字之间画出四分之一字宽的间距，文字里不加空格，西文单词不在行末拆开。标题用 DM Serif Display 和两种光学尺寸的 Bodoni Moda。
9. **检查。** 交付前把两份 PDF 重新渲染并逐项核对。每张照片和每段原话都要对得上，文字不溢出，嵌入图片不带元数据，人物不被裁切，跨页与单页一致。任何错误都会中止成书，上一版成品保持不变。

<p align="center">
  <img src="docs/images/before-after.jpg" alt="同一张里斯本街景，左边是略微倾斜的原片，右边是校平、竖线拉直后的成书效果" width="100%">
</p>
<p align="center"><sub>示例第 1 张照片的原片与成书效果：程序自动选择了 1.70° 的旋转校正、透视校正和 1.055 倍裁切。</sub></p>

### 从录音到纸面

示例中的一条备忘录被识别为四段没有标点的话：

| 时间 | 识别结果 |
| --- | --- |
| 0.81–4.57 秒 | 这里就是欧洲大陆最西边的地方了 |
| 4.57–7.53 秒 | 再往前就只有大西洋 |
| 7.53–11.52 秒 | 红顶的灯塔站在草坡上 |
| 11.52–14.26 秒 | 风吹得眼睛都睁不开 |

它印在灯塔照片所在的页面上。照片是说完这段话四分钟后拍的。

> 这里就是欧洲大陆最西边的地方了，再往前，就只有大西洋，红顶的灯塔站在草坡上，风吹得眼睛都睁不开。

示例中的备忘录是演示材料。文字专为本仓库撰写，由语音合成模型朗读。详见[示例说明](examples/lisboa-porto/README.md)。

## 已实现与未实现

已实现并有测试：上述全部流程、HTML 复核页面、可重复的项目、局部小样、自带示例，以及中英文文档。

尚未实现，或有意留给人判断：

- **印刷。** PDF 是 sRGB 校样，尺寸为成品尺寸。出血、书脊和 CMYK 转换要按具体印厂规格另行处理。
- **语言。** 语音处理针对普通话，文字筛选要求中文字符。不带录音的书适用于任何旅行。
- **视频。** `tripnotes frames` 把视频片段的静帧存成照片。1080p 的一帧只有两百万像素，印满一页约 230 dpi，不及照片。视频里的声音不转写，PQ 格式的 HDR 片段会被跳过。
- **地图。** 路线页是没有底图的示意图。停留点只来自照片里的定位，只用相机拍的一段路没有停留点，建议的地名也可能不对。`stops.private.json` 列出每个停留点和它的候选地名。
- **判断。** 录音里说出了当天的地名时，摘句留在它所讲的停留点。没有说出地名时，按话题配文可能把两次用餐混淆，也会漏掉隐含的指代。付印前请通读校样。
- **界面。** 没有手机或桌面 App。复核在本地 HTML 页面中完成，编辑通过故事文件完成。

## 用自己的照片做书

**只有照片。** 只读取目录第一层，不改动原片。

```sh
tripnotes build --photos ~/Pictures/granada --zone Europe/Madrid \
  --city Granada --title 格拉纳达 --country España --out granada-book
```

**多部设备，先试一小段。** 把手机和相机的照片分别放在同一目录下的子目录里，用 `--roll` 逐一指定。即使两部设备拍出同名文件，程序也会保留各自的来源。在故事文件里写入行程日期。照片没有指定章名时按天分组。跨城市旅行可以在 `days` 里用 `city` 给同一城市的各天取相同的分组名，也可以在 `chapters` 里按起始照片编号分组。城市名用于分组，也会印在全程图上，所以请写想印出来的名字。示例的 [`story.json`](examples/lisboa-porto/story.json) 可以作为模板。

```json
{"window":["2026-04-01","2026-04-04"],"theme":"auto","days":{"2026-04-01":{"city":"Lisboa","title":"抵达"},"2026-04-02":{"city":"Lisboa"},"2026-04-03":{"city":"Porto"},"2026-04-04":{"city":"Porto"}}}
```

```sh
tripnotes models --insights
tripnotes build --photos local/trip --roll phone-a --roll phone-b --roll camera \
  --city Andalucía --title 安达卢西亚 --zone Europe/Madrid --story local/story.json \
  --insights ~/.cache/tripnotes/models/extra --prepare --project local/journey
tripnotes sample local/journey local/proof 1-12 19 27-36
tripnotes render local/journey
tripnotes audit local/journey
```

用实际的编号替换样本范围。小样只处理所选照片，保留原编号，使用同一套排版和检查。抽样会改变相邻照片、自动主题、去重结果和分页，不能代替全量检查。小样目录必须是新目录。行程窗口包含两端日期，一天算到次日凌晨三点。多卷中时间在范围外的照片留在邻近位置，隐藏不可靠的时间，保留同一设备内部的拍摄间隔。程序不猜测时钟错了多少小时。已知日期在行程外的录音不进入引文和封面日期，原始编号不变。

**视频片段。** `tripnotes frames` 从一部设备目录里的视频片段取出静帧，存成照片，放进单独的目录，成书时把这个目录当作又一个 `--roll`。程序把片段切成若干镜头。缩小后的画面与镜头第一帧的平均差别超过全幅的十分之一，就开始新的镜头。持续 0.7 秒以上的镜头各取最清晰的一帧，每个片段最多十二帧，没有哪个镜头够长时取最长的那个。手持近拍时画面随动作不断变化，同一个主体会占去许多镜头，所以再用 DINOv2 把一个片段的镜头归成场景：一个镜头与某个场景里各镜头的平均余弦相似度达到 0.6 就并入这个场景，否则另起一个场景，每个场景只留最清晰的一帧。加 `--lite` 时跳过这一步，每个镜头各留一帧。静帧带着片段的拍摄时刻和定位，选片时与普通照片一样对待，印不印由选片决定。手机拍的 HDR 片段（HLG）按标准屏幕显示它的方式转成 sRGB。实况照片附带的短片不取帧。`frames.private.json` 逐个片段列出镜头、所属场景和选中的帧。这条命令运行一次即可，静帧与原片放在一起保存。

```sh
pip install -e ".[video]"
tripnotes frames local/trip --roll phone-a           # 写入 local/trip/frames
tripnotes build --photos local/trip --roll phone-a --roll phone-b --roll camera --roll frames \
  --city Andalucía --title 安达卢西亚 --zone Europe/Madrid --story local/story.json --out local/book
```

`tripnotes places PT` 按两位国家代码把一个国家的 GeoNames 地名下载到模型目录，成书时离线读取，为每个停留点建议名字。候选列在 `stops.private.json` 里，核对后把自己的叫法写进故事文件的 `places`。任何位置都不会发往外部。`--disable route` 可以不要行程页、日程页和路线页。

事后录的回顾按地名对应到停留点。停留点认三种叫法：印出的名字、地名文件里列出的其他名字，以及故事文件 `said` 里你们自己的叫法，格式为 `{"印出的名字": ["口头叫法"]}`。一天的录音里，与停留点先后顺序一致的最长一串地名是讲述的主线。主线上说出一个地名之后的话都属于这个停留点，直到说出下一个地名，摘句在讲述转到另一个停留点的地方结束。这样的摘句印在画面与话题相符的照片旁，先找该停留点的页面，再找往返途中不属于任何停留点的页面。最早点出某个停留点名字的那一句算作到达，放在第一个画面与地名或与这句话的话题相符的页面，都没有时放在该停留点第一个空页。其余点出地名的摘句先选，然后是其他摘句，同一停留点每个话题只印一句。当天最后一个停留点的名字之后的话，可能说的是离开之后的晚上，所以只放到这个停留点之后的页面。顺序对不上的地名是回头提一句，只管它自己那句话。没被说出名字的停留点前后不做推断，主线之外的摘句只留在日记里，在停留点拍照期间说的话仍按时间配图。`mentions.private.json` 列出每天听到的地名和没有任何录音提到的停留点，后者最值得补进 `said`。`--disable mentions` 可以关掉这条规则。

启用 `--insights` 后，[CLIP](https://huggingface.co/Xenova/clip-vit-base-patch32) 比较画面与一组旅行话题，[LAION](https://github.com/LAION-AI/aesthetic-predictor) 提供通用审美分。[YuNet 与 SFace](https://docs.opencv.org/4.x/d0/dd4/tutorial_dnn_face.html) 寻找在其他照片中反复出现的人脸。脸部向量只存在于本次运行的内存中，保存的是框和重复出现的框序号。路人也可能反复出现，程序无法确认谁是旅行者。用 `keep` 锁定必选照片。不启用此选项仍能成书。

## 换主题、换原话，复用已显影照片

启用场景模型且未指定主题时，图录根据每组入选照片的色相和场景自动选择纸色、墨色、章标题、封面和深色跨页间隔。没有分组名时整趟旅行共用一套主题。不同目的地可能得到相近的设计。可以在 `story.private.json` 顶层、单章或单日设置 `theme`。可用值包括 `auto`、`catalogue`、`sevilla`、`lisboa`、`porto` 或下面这样的对象。预设名称只表示风格。单独使用 `--theme local/theme.json` 时，文件只包含主题，并优先于故事的全书主题。显式的章主题仍然有效。全书最后一页沿用最后一章的设计。

```json
{"base":"lisboa","accent":"#194367","heading":"roman","interval":12}
```

```sh
tripnotes palette local/journey/work/stills local/theme.json --first 1 --last 36 --brief local/brief.txt
tripnotes reflow local/journey --story local/edited-story.json
```

第一条命令可以单独试色。可选的 brief 只写入示例、取样数量和常见场景统计。程序不会上传照片，也不联系外部模型。可以手动把 brief 交给模型，再把返回的 JSON 用作主题。颜色、对比度、标题和封面类型会先经过校验。第二条命令读取另存的完整故事文件。没有另存时可以省略 `--story`。它重新核对输入、选片结果、人物框、几何和调色开关，并复用场景 JPEG。修改选片或显影用 `render`，更改方向或原片用 `make`。

## 增减照片或录音之后

每张照片、每段录音都以原始文件的 SHA-256 作为永久标识。故事文件里的选择按照片编号书写，文件同时在 `sources` 里按顺序记下全部标识。往已登记的目录里补进或删掉文件之后，直接重新 `make`。要增加一部设备，就用原来的故事文件新建项目，写法见下。成书前程序按标识把封面、取舍、旋转、显影开关、引文和章节起点带到新的编号上，并把项目根目录的故事文件改写成新的编号。章节起点两侧的旧照片留在原来的章节。落在中间的新照片归入后一天，同一天内以超过 25 分钟的最长拍摄间隔为界。

同一个文件出现两次，无论在同一目录里还是来自两部设备，只算一张照片，两处来源都会记下。同一段录音出现两次也只听一次，校正时写哪个文件名都可以。只有字节完全相同的文件才算同一份，画面相似不算。

找不到原文件的选择不会落到别的照片上。它被移入故事文件的 `lost` 列表，列表清空之前小样不会通过，看过之后删掉这一项即可。手选引文按识别结果的分段编号。另一个识别模型把同一段录音切成不同的分段时，原来的编号会指向别的话，这样的引文同样移入 `lost`。旧照片的先后顺序跨过了某个章节起点时，程序会停下，请重新确定章节起点。项目里不保留照片原件的额外副本。

```sh
tripnotes build --photos local/trip --roll phone-a --roll phone-b --zone Europe/Madrid \
  --city Granada --title 格拉纳达 --audio local/audio --cache local/asr \
  --story local/first/book/story.private.json --prepare --project local/merged
tripnotes render local/merged
tripnotes audit local/merged --prior local/first/book
```

`--prepare` 只做初筛准备。先查看 `work/stills/contact.jpg` 和 `work/stills/selection.private.json`。给 `render` 加 `--story 编辑文件路径` 可以导入另存的编辑选择，默认从项目根目录读取选择。多目录模型版使用最长边 1440 像素的分析底稿，显影时重新读取原片，输出尺寸由 `--edge` 决定。再次执行 `render` 会沿用特征重新选片、显影和排版。原始文件、模型、时区或旋转设置改变后，请用 `make` 重做。没有变化的照片从 `store/` 取回，不再重读原片。

清理缓存前先运行 `tripnotes audit`。生成的 `book/audit.html` 包含封面、各设备入选数量、各章配文、跨页主图和最多 12 组相似照片，点击可跳到成书页。用 `--prior` 指定旧成品目录后，还会列出能追溯到本轮替代照片的落选旧片。左侧是合并后的底稿，右侧是本次显影的成品。对照页包含未出版的照片，请留在本地。重排后重新执行该命令。

同组照片里，如果画质最好的画面几乎没有人物，而另有至少两张不同的原片检测到完整入镜的较大人物，画质接近时优先选有人的一张。程序无法确认人物身份，明确的 `keep` 选择优先。跨全书的高相似度只用于复看，不一律合并。跨场景的视觉相似度还用于自动封面评分，手选封面优先。未指定章节时，可以在编辑文件中加入 `"days":{"2026-05-01":{"title":"旧城","latin":"Centro"}}` 设置日期标题，分页仍由程序生成。

## 一键制作与清理

第一次用 `--project` 在一个新目录登记原始照片、选片、模型和其他输入，并生成图录。以后在 Mac 上双击项目里的 **make.command** 重新制作，双击 **clean.command** 回收工作空间。命令行的等价操作如下。

```sh
tripnotes make local/photo-book
tripnotes clean local/photo-book
```

每次制作都会清空上次的工作缓存，重新核对每个原片的散列，再聚类、选片、排版与校验。项目目录里的 `store/` 按原片的 SHA-256 保存每张照片做过的工作：转正后的底稿、人物框和特征向量，显影后的成片和对照缩略图，以及时钟恢复用的特征向量。见过的照片不再重新读取、转正、检测人物和显影。被人改了方向的照片重新读取，人物框、光线或显影开关变了的照片重新显影。代码、依赖库版本或某一类工作的设置变了，这一类工作从头再做。保存的文件是只读的，以链接放进工作目录。有的盘不允许链接和修改权限，例如 WSL 下的 Windows 盘，那里放的是可写的副本，项目照样能用。复核记录的 `store` 统计每次制作从中取用和新存入的数量。取用过的制作记作 warm build，预算里的“增加一天”就是恰好有一天没有任何底稿来自 `store/` 的那次 make。匹配音频散列的转写和已有的片段对齐会被复用。首次转写需要单独运行。请把模型、原片、音频、转写和对齐文件放在项目目录之外。

| 位置 | 内容 |
| --- | --- |
| `project.private.json` | 本机绝对路径、风格、分辨率与音频选项。移动素材后需要更新路径 |
| `story.private.json` | 按原片编号保存取舍、章节、引文、方向与逐张调整偏好，并记录素材的顺序和散列 |
| `work/stills/` | 转正后的分析底稿、照片元数据和特征。程序检查项目标记、目录和文件类型后才允许清理 |
| `store/` | 按原片散列保存的底稿、成片和特征向量。make 保留它，clean 连同工作缓存一起删除 |
| `work/scenes/序号_日期时间/` | 各场景的入选 JPEG、原片与成品对照图和 `scene.private.json`。清单包括未选照片、原因、人物框、曲线与几何变换 |
| `book/` | 通过校验的 PDF、复核页、调整对照和制作记录。下次成功后，原成品另存为带时间戳的目录。清理缓存不会删除历史成品 |
| `book/record/` | 这一版的旅行记录：设备和携带它的人，每张照片和每段录音的全部来源与时间的来历，留给手机的轨迹，以及修订号，即这次制作读到的照片、录音及其文字、故事文件和设置的指纹。读到的东西相同，修订号就相同。程序只写不读，只在文件不见了时查它原来的名字，所以人和设备提供的内容都不放在这里。其中 `trace.private.json` 是每张照片的履历：每个步骤给它留下的字段，它在书里的位置（是否入册及原因、页码、章节、场景、停留点、页面上的位置和裁切），来自哪台设备、当时由谁携带，故事文件对它说了什么，以及和上一版相比变了什么。履历还列出每种决定由故事文件的哪个键改动，时间、场景、停留点、页码、页面位置和裁切目前还没有键能改。格式见 [docs/trip-record.zh-CN.md](docs/trip-record.zh-CN.md) |
| `draft/` | 最近一次没有通过校验的小样，带着它自己的 `record/`。两份 PDF 的每一页顶部都有一条标记，第一页列出没有通过的检查，指明页码的检查印在那一页上。下一次制作会替换它 |

`work` 目录只供程序使用。下一次制作失败时，已有成品不会被替换。若进程被强行结束，确认没有其他制作进程后再删除遗留的 `.running` 锁文件。中途出错留下的 `.proof-*` 目录仅用于诊断，不进入成品。书稿和缓存包含个人资料，请勿分享整个项目目录。

## 显影与取景

从原片重新读取色彩配置并转入 sRGB。自然调色根据中间调、白点和色度调整曲线与局部反差，暗淡的颜色适度增强，鲜艳的区域逐步收敛。过曝成纯白的位置没有可以恢复的纹理。程序先统计跨多个区域的长竖线，再估计倾斜和透视。证据矛盾、修正幅度太大或可能碰到人脸和身体时，会减小调整或跳过。普通校正最多放大 1.10 倍，单一明确的小主体最多 1.30 倍。剪贴页默认跳过这三种调整。

图录把图缝宽度计入图组尺寸，按显影后的长宽比拼合。相邻页面的照片数量、比例和正文空间允许时，共用一组版面坐标。程序从输出的 PDF 重新读取实际图框，核验拼缝、外边线和共用网格。检测框保护只适用于检测到的人物，漏检和原片本身的截断仍需目视检查。

打开 `book/adjustments.html` 可按页查看原片与成书的对照，并勾选下一轮允许的步骤。下载修改后的 `story.private.json`，放到项目根目录后重新制作。这个文件包含整本书的选择。若同时使用选片底稿，请按顺序修改并重做，避免较旧的下载覆盖新的改动。命令行可以重复使用 `--disable tone`、`--disable level`、`--disable zoom` 更改默认值，也可以在故事文件中逐张设置。如需保留第 7 张的调色并锁定取景，可以加入以下字段。

```json
{"develop":{"7":{"tone":true,"level":false,"zoom":false}}}
```

只生成一次可以用 `--out`，此时底稿、场景和成品共用一个输出目录。`--stills` 只能从已有 JPEG 显影，不再带有原片的嵌入色彩配置。想保留色彩管理请用 `--photos`。

## 从录音提取纸面引文

在存放录音的机器上安装语音环境。下面的模型下载命令只获取权重。使用已有的本地模型时，可以把 `--model` 改为本地目录。GPU 环境还需要能运行 CTranslate2 的 CUDA 和 cuDNN。只有 CPU 时改用 `--device cpu --batch 2`。

```sh
pip install -e ".[voice]"
python -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-large-v3')"
tripnotes voice local/audio local/asr --model large-v3 --device cuda --language zh --batch 18
```

输入支持 MP3、WAV 和 M4A，语音正文针对中文。文件名中最后一组年月日时分秒是录音开始时间，例如 `2025-12-02_13-52-10.m4a`。文件名没有时间的 M4A，在指定 `--zone` 时读取容器的创建时间，导出过的录音应另行核对。`--shift` 只调整录音时间，单位是分钟。转写按文件散列缓存。如果分两台机器运行，只需在受信任的设备之间同步录音目录和返回的转写目录，不需要传整套原片。同步可以用 rsync 或已有的加密通道。命令不包含主机、账号或密钥，每台机器使用自己的本地路径。

在相册环境生成第一版。不给 `--story` 即可自动选片、按场景分组，并从时间相近的语音中抽取连续原话。时间相近不代表内容相关，旅途中的谈话可能在回顾另一个地方。用 `--minutes` 修改时间窗。`--style catalogue` 是图录，`tiles` 是较早的几何花纹版。

```sh
tripnotes models --punctuation
tripnotes build --photos local/photos --audio local/audio --cache local/asr \
  --city Granada --title 格拉纳达 --country España \
  --punctuation ~/.cache/tripnotes/models/punct.onnx --out local/draft
tripnotes retime prepare local/draft/book.private.json local/jobs.private.json
```

标点模型只决定停顿处用哪个标点，并为没有标点的分段补上句内标点。识别器已有的标点保留。若补标点后的文字与转写不一致，程序退回只在停顿处加标点的版本。手工修改标点时，正文字符必须仍与转写一致。

可以在语音环境做第二遍识别。这一步只需要任务文件、原声和模型。单独传递的任务文件仍包含私人文字。

```sh
tripnotes retime run local/audio local/jobs.private.json local/align.private.json
```

如果已经在章节中指定了引文，可以用下面的命令生成任务。跨设备时也可以只把 `windows.npz` 发给语音机器做局部校时。这个文件仍包含原声和转写，需要保护。首次转写仍需要原始录音。两种校时方法任选一种。

```sh
tripnotes retime story local/story.json local/audio local/asr local/jobs.private.json --zone Europe/Madrid
tripnotes windows extract local/audio local/jobs.private.json local/windows.npz
tripnotes windows locate local/windows.npz local/align.private.json
```

回到相册环境，指定相机原片和上一轮的选片记录。成书时会剔除匹配度低或时间异常长的片段。局部重识别只调整定位，正文仍取第一次转写的连续范围。修改了选段后，请重新生成任务和校准文件。

```sh
tripnotes build --photos local/photos --audio local/audio --cache local/asr \
  --city Granada --title 格拉纳达 --country España \
  --punctuation ~/.cache/tripnotes/models/punct.onnx --alignment local/align.private.json \
  --story local/draft/story.private.json --project local/edition
tripnotes rebuild local/edition/book local/another-edition
```

`rebuild` 使用原来的文件路径、缓存、模型和私人编辑文件。移动素材后，请用普通命令重新指定路径。程序会校验原片和录音的散列及顺序。

## 印前复看和修改

- `spreads.pdf` 是左右跨页，封底与封面配成第一组。`album.pdf` 是分开的 210 × 285 mm 单页，保留较高的图像分辨率。照片按 sRGB 处理。尚未添加印厂要求的出血、书脊或印刷色彩转换。送印前请按具体印厂规格打样。
- 交付时只取 PDF。HTML 是本地的选片、调色对照与复核工具，包含私人素材，不随印刷文件分发。
- `review.html` 可以查看分组、恢复、略过、旋转和换封面。截图识别结合画幅、设备信息、格式和可选的画面证据，疑似截图默认进入备选。点“同场景”查看相邻备选，略过原片，保留替代照片，再导出。可以用 `reserve` 主动列出备选编号。点击保存会下载新的 `story.private.json`。用 `--story` 指向新文件，并从 `--photos` 重新运行。源目录不会被改动。
- `review.html` 开头的“请确认”一节列出引擎没有把握的地方，每天最多三个问题，在书里最显眼的先问。问题有五种：没有名字、只印了时间的停留点，模型想转、但把握不够因而没有转的入册照片，150 米内还有另一处地标的候选地名，印了周围城镇名字的停留点，以及其他未经确认的候选地名。每个问题附照片和提问的原因。停留点的问题列出附近的地名，回答以停留点的位置写进故事文件的 `places`，范围到最近另一个停留点的一半为止，最多 300 米，不会改到别的停留点。下一次 render 或 reflow 就生效。照片方向的回答写进 `rotate`，之后不再问，照片要等下一次 make 才转过来。每个问题都可以跳过，下一次制作会再问，确认一个，下一个就补上来。全部疑问写在 `record/doubts.private.json`，复核记录的 `doubts` 统计疑问和问题的数量。
- `book.private.json` 记录原片编号、场景、裁切、每段文字对应的录音区间与落版位置。`review.private.json` 记录图像与引文的对账、边界检查、单双页视觉差异和成品散列。`rejected.jpg` 对照合并的候选与入选照片。
- 方向置信度低时保持 EXIF 结果并提示复核。故事文件中的 `keep` 是保留编号，`omit` 是编号到原因的映射，`rotate` 是编号到逆时针角度的映射，`clippings` 是剪贴内容的编号。`carriers` 写每台设备由谁携带，设备按照片所在的子目录区分，没有子目录时叫 `photos`：整趟旅行写一个名字，中途换人就写一组时段，比如 `{"who": "B", "from": "2026-03-12T12:00:00"}`，时间按旅行当地时间写，不带时区，没写 `from` 或 `to` 的一端延伸到旅行的边上。照片编号从 1 开始。`days` 里每天可以写 `events`，即当天的几个短标签，印在日程页上，当天没有日程页时印在日记标题下。`places` 是自己给地点起的名字，格式为 `[名字, 纬度, 经度]`，可再加一个以米计的范围（默认 300），范围内的停留点用这个名字，其余停留点在第一个候选足够近时印这个候选。`diary` 把全部录音原话印在当天照片之后：`days` 按日期给出按阅读顺序排列的 `passages`，即 `[录音文件名, 起, 止]`，用于次日才补录的回顾；`marks` 是 `[原文, 改后]` 的标点修改；空对象表示全部按下面的规则排入。开头就点明更早某一天的录音（以“昨天”“前天”开头，或在前 22 个字里说出“6月3号”这样的日期）排到它所讲的那一天，日记里照样印出录音时间。后面顺口提到的“昨天”、前面先说了“今天”、两个日子对不上、或者早于一周之前，都不移动。`diary.private.json` 把这样的条目标为回顾并记下依据的字眼，`--disable recap` 可以关掉这条规则。其余的话按录音当天排入。日记不做摘要，只在更正后的转写上加标点，凌晨录的话算前一晚，每个有话的分段必须恰好印出一次，否则制作停止。`words` 保存对转写的更正：`fix` 是 `[录音文件名, 秒, 原字, 改字]`，`skip` 是 `[录音文件名, 起, 止, 原因]`，`exclude` 是录音文件名到原因的映射。录音也可以用文件的 SHA-256 指名。两段不同的录音文件名相同时，必须用 SHA-256 指名，否则制作停止，`diary` 的 `passages` 也一样。更正只作用于本书，缓存里的转写保持识别器写下的原样。找不到位置的更正会让制作停止。换用另一个识别器时，原有转写会以模型名另存，不被覆盖。除非原片内容或顺序变化，修改这些选择不需要重跑语音模型。
- 想自己选段，可以运行 `tripnotes lines local/audio local/asr 1 --pattern 花园` 查看带编号的原话，用 `tripnotes detail local/draft/stills local/look.jpg 1 2 3` 检查照片。章节只提供素材边界和名称，不提供页面坐标。下例从第一张照片开始，引用第一条录音的第 4 至 8 段。`with` 把引文放到靠近某张照片的页面。省略 `quotes` 会自动匹配，空列表保留无字章节。

```json
{"chapters":[{"from":1,"title":"花园","latin":"Jardín","quotes":[{"range":"1.4-8","with":3}]}]}
```

启用场景模型后，没有指定引文的章节先按时间选择原话，再从当天的回顾中查找与画面同一话题的连续原话。备忘录也可以在照片拍摄前一小时内录下。默认凌晨三点前的回顾可以关联前一日，明确的餐次须与照片时段相符。在故事文件中写入 `"match_reflections":false` 可以关闭回顾补配。这个功能适合私人初稿。它会漏掉隐含的指代，也可能把两次用餐混淆。发布前需要人工核对。

手选原话时，`{"range":"1.4-8","reflection":true}` 会从中文原话中提取话题，再在章内寻找画面。也可以加 `"topics":["bridge","water"]` 指定看图方向。词表在 `src/tripnotes/insight.py`。证据不足时跳过。`tripnotes audit` 生成的 `book/audit.html` 可以查看每句话的页码、照片、来源段落和对应方式，并跳转到单页 PDF。照片和文字均为私人内容。

## 步骤与评分

一次制作分二十二个步骤，从读取转写到核对 PDF，按运行顺序列在 `src/tripnotes/steps.py`。每个步骤写明它读取什么，给照片、录音、停留点、页面和引文添加哪些字段，哪些文件保存它做决定的依据，复核记录里哪些数字给它打分，以及关闭它或换一种做法的设置。每次制作都把各步骤的用时和新增的字段写进复核记录。

```sh
tripnotes scorecard local/photo-book
```

这条命令打印项目最近一次成书的全部分数：各步骤的用时和数字，一台 4 核、8 GB 内存、没有 GPU 的机器上的预算，以及产品的三项指标。预算包括 1,100 张照片的全量制作不超过 60 分钟、每小时录音需要的识别时间、改动一处之后的重做，以及新增一天不超过 10 分钟。三项指标是旅途中每天多花的工夫不超过 2 分钟，旅行结束后手工修改不超过 15 分钟，九成以上的页面原样保留。还没有测过的数字会注明。也可以把单次生成的输出目录交给这条命令。某次制作添加了没有声明的字段、写出了没有声明的文件或报告了没有声明的数字时，命令会把它们列出来并以失败结束。

## 模块

| 文件（`src/tripnotes/`） | 负责内容 |
| --- | --- |
| `stills.py`、`vision.py` | 安全读取、EXIF、四方向投票、全身检测、DINOv2 特征。派生 JPEG 去掉 EXIF |
| `rolls.py`、`audit.py` | 多相机卷时区对齐、各设备统计和全书相似照片复看 |
| `record.py` | 以原始文件的 SHA-256 作为照片和录音的永久标识，重复出现的文件只算一份，按标识把故事文件里的选择带到新的编号，并把旅行记录写成文件 |
| `themes.py`、`themes.json`、`palette.py` | 图录风格、自动配色、主题校验与本地设计摘要 |
| `insight.py` | 可选的画面话题、审美与反复出现的人脸提示 |
| `sample.py`、`windows.py` | 局部成书，以及提取第二遍校时需要的短音频 |
| `curate.py` | GPS 球面距离、时间间隔和停留半径分段。结合局部几何、对齐残差、视觉向量、人物大小、清晰度与高光选出连拍代表。机器合并可以撤销 |
| `clock.py`、`days.py` | 相机时钟恢复，以及一天从凌晨三点算起的统一规则 |
| `video.py` | 把视频片段切成镜头，相似的镜头归成场景，每个场景取最清晰的一帧，HLG 转 sRGB，存成带时间和定位的照片 |
| `stops.py`、`places.py`、`itinerary.py` | 由带定位的照片得出停留点、离线地名建议、行程页、日程页与路线示意 |
| `voice.py`、`passages.py`、`retime.py` | 转写缓存、原话筛选、标点、二次识别和引文核对 |
| `words.py`、`diary.py`、`recap.py` | 按录音和秒数定位的转写更正、全文日记页、把回顾录音归到它所讲的那一天 |
| `sentences.py`、`mentions.py`、`spacing.py` | 摘句的整句边界、按地名把回顾对应到停留点、中西文间距与断行 |
| `sequence.py`、`layout.py` | 按时间、空间边界、照片数量及宽高比分页，搜索候选组合 |
| `develop.py`、`tone.py`、`framing.py` | 分场景显影、色彩转换、亮度与色度调整、竖线校正、主体放大和检测框保护 |
| `museum.py`、`press.py` | 图录与几何花纹两套版式。图录保留显影后的完整画面。人物检测不声称知道人物身份 |
| `pdfio.py` | 读回成品 PDF 的文字、图片和图框供检查，并拼合跨页 |
| `project.py`、`proofs.py` | 一键重做、清理、保留成品、逐张对照与导出调整 |
| `contact.py`、`review.py` | 本地选片底稿、逐页核对 |
| `doubts.py` | 列出没有把握的地方，每天最多问三个问题 |
| `store.py` | 按内容保存每张照片做过的工作，下一次制作直接取回 |
| `steps.py`、`scores.py` | 成书步骤的声明与计时，一条命令打印全部评分 |
| `cli.py`、`example.py`、`fetch_punctuation.py` | `tripnotes` 命令、自带示例、标点模型下载 |

没有人名推断、自动路线补全、订阅、云端审核或独立 App。照片优先级是启发式评分，不是训练出来的个人审美模型。转写、模型输入、坐标、录音和派生内容都属于私人资料。仓库的 `.gitignore` 默认排除 `*.private.json` 和 `*.private.npz`。请勿直接公开工作目录。

## 开发

```sh
pip install -e ".[dev,punctuation]"
pytest
ruff check src tests docs
```

GitHub Actions 在 Python 3.10、3.11、3.12 上运行测试，并分别在不带模型和带全部模型的情况下生成示例书。`python docs/render_images.py output/lisboa-porto` 可以从新生成的示例书重新渲染本文中的图片。参与方式见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可

代码采用 [MIT 许可](LICENSE)。字体采用 SIL Open Font License 1.1，授权文本在 `src/tripnotes/fonts/`。示例照片、录音和转写采用 CC BY-NC 4.0。模型权重不随仓库提供，按各自的许可从发布方下载。详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。方向模型见 [TinyLens](https://huggingface.co/tinylens/image-orientation-small)，视觉向量见 [DINOv2](https://huggingface.co/Xenova/dinov2-small)，人物检测见 [OpenCV Zoo YOLOX](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox)，语音见 [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 与 [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)。图录的图组尺度和留白参考了 [C/O Berlin 出版物规格第 6 页](https://co-berlin.org/sites/default/files/2025-11/CO%20Berlin_Specs_2026.pdf#page=6)。

作者：[Yue Li](https://yueli.dev)
