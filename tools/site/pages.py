"""The website's pages, home, privacy policy and support in English and Chinese, written into the folder given,
the repository's `site/` when none is, with one header and footer for both languages:

    python tools/site/pages.py [SITE]

Their pictures come from `pictures.py`."""
import sys
from pathlib import Path

SITE = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "site"
OG = "https://yueli901.github.io/Sycamo/assets/og.jpg"
REPO = "https://github.com/yueli901/Sycamo"
COVERS = ["magazine", "nine", "film", "torn", "booth", "quad", "press", "frames", "stamps", "quiet", "camcorder", "vertical", "block"]
LOOKS = ["magazine", "polaroid", "film", "gallery", "player", "postcard", "mono", "cinema", "kraft", "ticket",
         "frost", "headline", "ccd", "museum", "night", "exif", "press", "block", "camcorder", "original"]

T = {
    "en": dict(
        lang="en", brand="Sycamo", other="中文", other_lang="zh-CN", skip="Skip to content",
        how="How it works", privacy="Privacy", support="Support", nav="Site", more_nav="More",
        title="Sycamo · A day of travel, ready to post",
        description="Sycamo gathers a trip's photographs from every phone and camera, picks each day's moments and makes the day ready to post, with covers, nineteen looks and a short movie. It runs on a computer of your own.",
        og_alt="Pages of one day of a trip, made by Sycamo in three looks, fanned on paper",
        pill="In private testing",
        h1=["A day of travel,", "ready to post."],
        lede="Sycamo gathers the photographs and clips from every phone and camera on a trip, sorts them into days and picks the moments that tell each one. Once a day's photographs arrive, the day is ready to post as a carousel in nineteen looks and the original, with covers and a short movie. At the end, the days become a book laid out for print.",
        see="See how it works", try_="Try the demo",
        video="The example trip's last day as a short movie, in the magazine look",
        play="Play the movie", pause="Pause the movie",
        caption="One day of the example trip, as Sycamo made it.",
        looks_h2="Choose how the day looks.",
        looks_p="Seventeen cover designs and nineteen looks for the carousel, all made from the same photographs. Pick the one that fits the day.",
        m_play="Play", m_pause="Pause",
        row1="Thirteen covers Sycamo made for one day of the example trip",
        row2="The first page of another day in each of the nineteen looks and the original",
        note="Above, the covers Sycamo made for one day of the example trip. Below, the first page of another day in every look.",
        s1_h="Add the trip",
        s1_p="Each traveller adds photographs, Live Photos and clips from their phone, and a camera's pictures join from any browser. Sycamo puts every device on one clock, even a camera whose time was never set.",
        s1_alt="The Record screen of the Sycamo app, with a line to write and a button to add photographs and videos",
        s2_h="It finds the day",
        s2_p="It splits each day into moments, keeps the best frame of every burst, levels and develops each photograph, and picks up to nine that tell the day, no two alike. Small models do all of it on a computer of your own.",
        s2_alt="The six pages Sycamo picked for one day of the example trip",
        s3_h="Post it, or change it",
        s3_p="The day opens on the phone as it will be posted. Swap a photograph, choose another cover or look, rewrite a line, then save the pages and the movie to Photos.",
        s3_alt="The Today screen of the Sycamo app, with the cover of the day's carousel and a button that saves its seven pictures to Photos",
        p_h2="Your photographs stay home.",
        p_p="Sycamo runs on a computer in your home. Your phones and browsers talk only to it, inside a private network of your own, and nothing of yours reaches us or anyone else. There is no account, no analytics and no advertising. Place names come from files kept on that computer, so no position leaves it.",
        p_more="Read the privacy policy →",
        facts=[("On your computer", "The service, its models and every photograph."),
               ("No account", "Each phone holds a token from your own service."),
               ("Originals untouched", "Nothing is written over a photograph, and an edit made in Photos is read as it stands.")],
        st_h2="Where it stands",
        st_p="Sycamo is in private testing, and the iPhone app is not yet on the App Store. The engine is source available on GitHub, with an example trip that runs on a Mac or Linux computer.",
        st_run="Run the example", st_run_href=REPO + "#try-it", st_help="Get support",
    ),
    "zh": dict(
        lang="zh-CN", brand="梧桐记", other="English", other_lang="en", skip="跳到正文",
        how="怎么用", privacy="隐私", support="支持", nav="网站", more_nav="更多",
        title="梧桐记 · 一天的旅行，直接就能发",
        description="梧桐记把同行每个人手机和相机里的照片汇到一起，挑出每一天的好时刻，做成可以直接发的一组图，配封面、十九种样式和一段短片。它运行在你自己的电脑上。",
        og_alt="梧桐记为一趟旅行的一天做的三种样式的页面，散放在纸上",
        pill="内测中",
        h1=["一天的旅行，", "直接就能发。"],
        lede="梧桐记把同行每个人手机和相机里的照片、视频汇到一起，按天整理，挑出每一天最值得留下的时刻。这一天的照片一传上来，就排成一组可以直接发的图，十九种样式加原图，配上封面和一段短片。旅行结束，这些天排成一本可以印的书。",
        see="看看怎么用", try_="在线试一试",
        video="样例旅行最后一天的短片，杂志样式",
        play="播放短片", pause="暂停短片",
        caption="样例旅行的一天，由梧桐记做成。",
        looks_h2="挑一个样子发出去。",
        looks_p="十七种封面，十九种组图样式，都用同一批照片做成。挑最合这一天的那一种。",
        m_play="播放", m_pause="暂停",
        row1="梧桐记为样例旅行某一天做的十三张封面",
        row2="另一天的第一页，十九种样式加原图各一张",
        note="上面一排是梧桐记为样例旅行某一天做的封面，下面一排是另一天的第一页，每种样式一张。",
        s1_h="加照片",
        s1_p="每个人从手机里加照片、实况照片和视频，相机里的照片从任何浏览器加进来。梧桐记把所有设备对到同一个时钟上，连从没调过时间的相机也一样。",
        s1_alt="梧桐记 App 的“记录”页，可以写一句，也可以添加照片和视频",
        s2_h="挑出这一天",
        s2_p="它把每一天分成几个时刻，连拍只留最好的一张，把每张照片放正、调好，再挑出最多九张讲述这一天，张张不重样。这些都由小模型在你自己的电脑上完成。",
        s2_alt="梧桐记为样例旅行的一天挑出的六页",
        s3_h="发出去，或者改一改",
        s3_p="这一天在手机上打开，就是发出去的样子。换一张照片，换个封面或样式，改一句话，再把组图和短片存进相册。",
        s3_alt="梧桐记 App 的“今天”页，显示这一天组图的封面，下面的按钮把七张图存进相册",
        p_h2="照片不出家门。",
        p_p="梧桐记运行在你家里的一台电脑上。手机和浏览器只和它说话，走你自己的私有网络，你的东西不会到我们这里，也不会到别人那里。没有账号，没有统计分析，没有广告。地名来自存在这台电脑上的文件，所以位置也不会离开它。",
        p_more="阅读隐私政策 →",
        facts=[("在你的电脑上", "服务、模型和每一张照片。"),
               ("不用账号", "每部手机凭你自己的服务发的口令连接。"),
               ("原片不动", "照片从不被覆盖，在相册里做过的编辑照原样读取。")],
        st_h2="现在到哪一步了",
        st_p="梧桐记正在内测，iPhone App 还没有上架 App Store。引擎的源码公开在 GitHub 上，附带一趟样例旅行，可以在 Mac 或 Linux 电脑上跑。",
        st_run="跑一遍样例", st_run_href=REPO + "/blob/main/README.zh-CN.md#先跑一遍示例", st_help="获取支持",
    ),
}

ICONS = [
    '<path d="M3.5 10.5 12 4l8.5 6.5"/><path d="M5.5 9v10.5h13V9"/><path d="M10 19.5v-5h4v5"/>',
    '<circle cx="8" cy="12" r="3.5"/><path d="M11.5 12H21"/><path d="M17.5 12v3"/><path d="M20.5 12v2"/>',
    '<rect x="3.5" y="5" width="17" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m20.5 16-4.5-4.5-8 7.5"/>',
]


def links(lang, slug):
    depth = slug.count("/") + (1 if lang == "zh" else 0)
    base = "../" * depth
    home = lambda l: (base + ("zh/" if l == "zh" else "")) or "./"
    page = lambda l, s: (base + ("zh/" if l == "zh" else "") + s) or "./"
    return dict(base=base, assets=base + "assets/", demo=base + "demo/", home=home(lang), privacy=page(lang, "privacy/"),
                support=page(lang, "support/"), other=page("en" if lang == "zh" else "zh", slug))


def head(t, L, title, description, og=True):
    meta = [
        '<!doctype html>',
        f'<html lang="{t["lang"]}">',
        '<head>',
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f'<title>{title}</title>',
        f'<meta name="description" content="{description}">',
        '<meta name="theme-color" content="#f5f1ea" media="(prefers-color-scheme: light)">',
        '<meta name="theme-color" content="#15120f" media="(prefers-color-scheme: dark)">',
    ]
    if og:
        meta += [
            '<meta property="og:type" content="website">',
            f'<meta property="og:title" content="{title}">',
            f'<meta property="og:description" content="{description}">',
            f'<meta property="og:image" content="{OG}">',
            '<meta property="og:image:width" content="1200">',
            '<meta property="og:image:height" content="630">',
            f'<meta property="og:image:alt" content="{t["og_alt"]}">',
            '<meta name="twitter:card" content="summary_large_image">',
        ]
    meta += [
        f'<link rel="icon" href="{L["assets"]}icon-64.png" type="image/png">',
        f'<link rel="apple-touch-icon" href="{L["assets"]}apple-touch-icon.png">',
        f'<link rel="stylesheet" href="{L["assets"]}site.css">',
    ]
    return "\n".join(meta)


def top(t, L, current):
    how = "#how" if current == "home" else L["home"] + "#how"
    mark = lambda name: ' aria-current="page"' if current == name else ""
    return f'''<body>
<a class="skip" href="#main">{t["skip"]}</a>
<header class="wrap top">
  <a class="brand" href="{L["home"]}"><img src="{L["assets"]}icon-64.png" alt="" width="30" height="30">{t["brand"]}</a>
  <nav class="nav" aria-label="{t["nav"]}">
    <a class="wide" href="{how}">{t["how"]}</a>
    <a href="{L["privacy"]}"{mark("privacy")}>{t["privacy"]}</a>
    <a href="{L["support"]}"{mark("support")}>{t["support"]}</a>
    <a href="{L["other"]}" lang="{t["other_lang"]}" hreflang="{t["other_lang"]}">{t["other"]}</a>
  </nav>
</header>'''


def foot(t, L):
    return f'''<footer class="wrap foot">
  <span>© 2026 <a href="https://yueli.dev">Yue Li</a></span>
  <nav aria-label="{t["more_nav"]}">
    <a href="{L["privacy"]}">{t["privacy"]}</a>
    <a href="{L["support"]}">{t["support"]}</a>
    <a href="{REPO}">GitHub</a>
    <a href="{L["other"]}" lang="{t["other_lang"]}" hreflang="{t["other_lang"]}">{t["other"]}</a>
  </nav>
</footer>'''


def row(kind, names, label, assets, cls):
    tiles = [f'      <img src="{assets}{kind}/{n}.webp" alt="" width="540" height="720" decoding="async">' for n in names]
    dups = [f'      <img class="dup" src="{assets}{kind}/{n}.webp" alt="" width="540" height="720" decoding="async">' for n in names]
    return f'    <div class="row {cls}" role="img" aria-label="{label}">\n' + "\n".join(tiles + dups) + "\n    </div>"


def home(lang):
    t = T[lang]
    L = links(lang, "")
    a = L["assets"]
    facts = "\n".join(
        f'      <li><svg viewBox="0 0 24 24" aria-hidden="true">{ICONS[i]}</svg><div><b>{b}</b><span>{s}</span></div></li>'
        for i, (b, s) in enumerate(t["facts"]))
    grid = "\n".join(f'          <img src="{a}pages/{i:02d}.webp" alt="" width="300" height="400" loading="lazy" decoding="async">' for i in range(1, 7))
    body = f'''{head(t, L, t["title"], t["description"])}
<script src="{a}site.js" defer></script>
</head>
{top(t, L, "home")}
<main id="main">
  <section class="wrap hero">
    <div class="intro">
      <p class="pill">{t["pill"]}</p>
      <h1>{("" if lang == "zh" else " ").join(f"<span>{c}</span>" for c in t["h1"])}</h1>
      <p class="lede">{t["lede"]}</p>
      <div class="actions">
        <a class="btn primary" href="{L["demo"]}">{t["try_"]}</a>
        <a class="btn" href="#how">{t["see"]}</a>
      </div>
    </div>
    <figure class="show">
      <div class="stage">
        <div class="page left"><img src="{a}looks/polaroid.webp" alt="" width="540" height="720"></div>
        <div class="page right"><img src="{a}looks/player.webp" alt="" width="540" height="720"></div>
        <div class="reel">
          <video src="{a}hero.mp4" poster="{a}hero-poster.webp" width="720" height="960" autoplay muted loop playsinline preload="auto" aria-label="{t["video"]}"></video>
          <button class="play" type="button" data-play="{t["play"]}" data-pause="{t["pause"]}" aria-label="{t["pause"]}">
            <svg class="i-pause" viewBox="0 0 14 14" aria-hidden="true"><rect x="2.5" y="1.5" width="3" height="11" rx="1"/><rect x="8.5" y="1.5" width="3" height="11" rx="1"/></svg>
            <svg class="i-play" viewBox="0 0 14 14" aria-hidden="true"><path d="M3.5 1.8v10.4a.6.6 0 0 0 .9.5l8.2-5.2a.6.6 0 0 0 0-1L4.4 1.3a.6.6 0 0 0-.9.5z"/></svg>
          </button>
        </div>
      </div>
      <figcaption class="caption">{t["caption"]}</figcaption>
    </figure>
  </section>

  <section class="band looks" aria-labelledby="looks-title">
    <div class="wrap head">
      <div>
        <h2 id="looks-title">{t["looks_h2"]}</h2>
        <p>{t["looks_p"]}</p>
      </div>
      <button class="motion" type="button" data-play="{t["m_play"]}" data-pause="{t["m_pause"]}">{t["m_pause"]}</button>
    </div>
    <div class="marquee">
{row("covers", COVERS, t["row1"], a, "covers")}
{row("looks", LOOKS, t["row2"], a, "pages")}
    </div>
    <p class="wrap note">{t["note"]}</p>
  </section>

  <section class="band how" id="how" aria-labelledby="how-title">
    <div class="wrap">
      <h2 id="how-title">{t["how"]}</h2>
      <ol class="steps">
        <li class="step">
          <div class="shot"><div class="phone"><img src="{a}phone-record.webp" alt="{t["s1_alt"]}" width="560" height="1218" loading="lazy" decoding="async"></div></div>
          <p class="n">01</p>
          <h3>{t["s1_h"]}</h3>
          <p>{t["s1_p"]}</p>
        </li>
        <li class="step">
          <div class="shot"><div class="grid6" role="img" aria-label="{t["s2_alt"]}">
{grid}
          </div></div>
          <p class="n">02</p>
          <h3>{t["s2_h"]}</h3>
          <p>{t["s2_p"]}</p>
        </li>
        <li class="step">
          <div class="shot"><div class="phone"><img src="{a}phone-today.webp" alt="{t["s3_alt"]}" width="560" height="1218" loading="lazy" decoding="async"></div></div>
          <p class="n">03</p>
          <h3>{t["s3_h"]}</h3>
          <p>{t["s3_p"]}</p>
        </li>
      </ol>
    </div>
  </section>

  <section class="wrap privacy" id="privacy" aria-labelledby="privacy-title">
    <div class="panel">
      <div>
        <h2 id="privacy-title">{t["p_h2"]}</h2>
        <p>{t["p_p"]}</p>
        <a class="more" href="{L["privacy"]}">{t["p_more"]}</a>
      </div>
      <ul class="facts">
{facts}
      </ul>
    </div>
  </section>

  <section class="wrap status" aria-labelledby="status-title">
    <h2 id="status-title">{t["st_h2"]}</h2>
    <p>{t["st_p"]}</p>
    <div class="actions">
      <a class="btn primary" href="{t["st_run_href"]}">{t["st_run"]}</a>
      <a class="btn" href="{L["support"]}">{t["st_help"]}</a>
    </div>
  </section>
</main>
{foot(t, L)}
</body>
</html>
'''
    return L, body


DOCS = {
    ("en", "privacy/"): dict(
        title="Privacy policy · Sycamo",
        description="Sycamo collects no personal data. Your photographs stay on a computer of your own.",
        body='''<h1>Privacy policy</h1>
  <p class="meta">Effective 26 December 2026</p>
  <p class="summary">Sycamo collects no personal data. The app and the service send none of your photographs, videos, words or other data to the maker of Sycamo or to anyone else. There is no account with us, no analytics, no advertising and no tracking.</p>

  <h2>How Sycamo works</h2>
  <p>The Sycamo app for iPhone works with the Sycamo service, which you run on a computer of your own. The app talks only to the service at the address you enter, inside your private network. The service answers only inside that network, and only to devices that show a token it gave them. Your trips, with their photographs, videos and choices, are kept on that computer.</p>

  <h2>Photographs and videos</h2>
  <p>When you add photographs and videos, the app asks for access to your photo library. It reads only the items you choose, and sends their originals and any edits made in Photos, with the time and place recorded in them, to your service, which uses them to sort the trip into days. When you save pages, covers or a movie, the app asks to add them to your library.</p>

  <h2>On the phone</h2>
  <p>The app keeps your device's token in the iPhone's Keychain, so that it stays connected to your service.</p>

  <h2>In the browser</h2>
  <p>The service's own pages set one cookie, from the service itself, to keep your browser signed in, and remember a few choices, such as the shape of a movie, in the browser's storage. They load nothing from any other address.</p>

  <h2>What the service downloads</h2>
  <p>The service downloads the models it uses from their publishers, such as Hugging Face and GitHub, and, when you ask, the place names of one country from GeoNames by its two-letter code alone. These requests carry no photograph, position or other personal data. Like any download, they show your computer's network address to the server that answers.</p>

  <h2>This website</h2>
  <p>This website is hosted by GitHub Pages, and GitHub records the IP addresses of visitors for security, as <a href="https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement">GitHub's Privacy Statement</a> describes. The site itself sets no cookies, has no analytics and loads nothing from other sites.</p>

  <h2>Your control</h2>
  <p>Everything Sycamo keeps lies on your own computer and phones, so you can look at it, copy it or delete it there. Withdrawing a device's token on the service cuts that device off at once.</p>

  <h2>Changes</h2>
  <p>A change to this policy is posted on this page with a new date. Every earlier version stays in the public history of the <a href="https://github.com/yueli901/Sycamo">Sycamo repository</a> on GitHub.</p>

  <h2>Contact</h2>
  <p>Sycamo is made by Yue Li. For a question about privacy, write to <a href="mailto:support@sycamo.co">support@sycamo.co</a>.</p>'''),
    ("zh", "privacy/"): dict(
        title="隐私政策 · 梧桐记",
        description="梧桐记不收集任何个人数据。你的照片留在你自己的电脑上。",
        body='''<h1>隐私政策</h1>
  <p class="meta">2026 年 12 月 26 日起生效</p>
  <p class="summary">梧桐记不收集任何个人数据。App 和服务不会把你的照片、视频、文字或其他数据发给梧桐记的作者，也不会发给其他任何人。没有账号，没有统计分析，没有广告，也没有跟踪。</p>

  <h2>梧桐记怎么工作</h2>
  <p>梧桐记的 iPhone App 和梧桐记服务一起使用，服务运行在你自己的电脑上。App 只连接你填写的服务地址，在你的私有网络之内。服务只在这个网络里应答，也只应答出示它所发口令的设备。你的旅行，连同其中的照片、视频和所做的选择，都保存在这台电脑上。</p>

  <h2>照片和视频</h2>
  <p>加照片和视频时，App 会请求访问照片图库。它只读取你选中的照片和视频，把原片和在相册里做过的编辑，连同其中记录的拍摄时间和地点，送到你的服务，用来按天整理这趟旅行。保存组图、封面或短片时，App 会请求把它们存进相册。</p>

  <h2>手机上</h2>
  <p>App 把这台设备的口令存在 iPhone 的钥匙串里，以便一直连着你的服务。</p>

  <h2>浏览器里</h2>
  <p>服务自己的网页只设一个 Cookie，由服务本身设置，用来保持浏览器的登录状态，另外在浏览器的存储里记住几项选择，比如短片的画幅。网页不从任何其他地址加载内容。</p>

  <h2>服务会下载什么</h2>
  <p>服务会从发布者那里下载它用的模型，比如 Hugging Face 和 GitHub，在你要求时，还会从 GeoNames 下载一个国家的地名，只凭两个字母的国家代码。这些请求不带任何照片、位置或其他个人数据。和所有下载一样，应答的服务器会看到你电脑的网络地址。</p>

  <h2>本网站</h2>
  <p>本网站由 GitHub Pages 托管，GitHub 为了安全会记录访问者的 IP 地址，详见 <a href="https://docs.github.com/zh/site-policy/privacy-policies/github-general-privacy-statement">GitHub 隐私声明</a>。网站本身不设 Cookie，没有统计分析，也不从其他网站加载内容。</p>

  <h2>你的掌控</h2>
  <p>梧桐记保存的一切都在你自己的电脑和手机上，你可以在那里查看、复制或删除。在服务上撤回一台设备的口令，这台设备立刻就连不上了。</p>

  <h2>变更</h2>
  <p>本政策如有变更，会在本页公布并更新日期。之前的每个版本都保留在梧桐记 GitHub <a href="https://github.com/yueli901/Sycamo">公开仓库</a>的历史里。</p>

  <h2>联系</h2>
  <p>梧桐记由 Yue Li 制作。关于隐私的问题，请写信到 <a href="mailto:support@sycamo.co">support@sycamo.co</a>。</p>'''),
    ("en", "support/"): dict(
        title="Support · Sycamo",
        description="Help with Sycamo, and answers to common questions.",
        body='''<h1>Support</h1>
  <p class="summary">Sycamo is in private testing. For help, a question or a fault, write to support@sycamo.co. A fault of the engine can also go on GitHub as an issue, which is public, so leave out photographs, positions, addresses and the tokens of your devices there.</p>
  <div class="actions">
    <a class="btn primary" href="mailto:support@sycamo.co">Write to support</a>
    <a class="btn" href="https://github.com/yueli901/Sycamo/issues/new">Open an issue</a>
  </div>

  <h2>Questions</h2>
  <h3>What do I need?</h3>
  <p>A computer that stays on at home, running macOS or Linux with Python 3.10, 3.11 or 3.12, for the Sycamo service. An iPhone with iOS 17 or later for the app, or any browser for the service's pages. And a private network made with Tailscale that joins them.</p>

  <h3>Can I try it first?</h3>
  <p>Yes. The engine builds an example trip on any Mac or Linux computer, without the app. The steps are in the <a href="https://github.com/yueli901/Sycamo#try-it">README on GitHub</a>.</p>

  <h3>Is the app on the App Store?</h3>
  <p>Not yet. The iPhone app is in private testing.</p>

  <h3>Where are my photographs kept?</h3>
  <p>On your own computer, in the service's folder. Originals are never changed, and nothing is sent to us. The <a href="../privacy/">privacy policy</a> has the details.</p>

  <h3>Can several travellers add to one trip?</h3>
  <p>Yes. Each traveller's phone or browser joins the same service with a token of its own and adds to the same trip, where every device is put on one clock.</p>

  <h3>Can I change what it chose?</h3>
  <p>Yes. Swap a page's photograph for one the day passed over, leave pages out or move them, choose another cover or look, and rewrite the day's title and each page's line. Each choice is kept by the service, so the phone and the browser show the same.</p>

  <h3>How do I cut off a phone?</h3>
  <p>Run <code>sycamo serve /srv/sycamo --remove-device NAME</code> on the service's computer, with the service's folder and the device's name. Its token is withdrawn at once.</p>

  <h3>Is the code public?</h3>
  <p>The engine is source available under the Functional Source License 1.1, MIT Future License. You may use, change and share it for any purpose except offering it to others as a competing product or service, and each version becomes MIT two years after its release. The iPhone app's code is not published.</p>'''),
    ("zh", "support/"): dict(
        title="支持 · 梧桐记",
        description="梧桐记的帮助和常见问题。",
        body='''<h1>支持</h1>
  <p class="summary">梧桐记正在内测。需要帮助、有问题或发现错误，请写信到 support@sycamo.co。引擎的错误也可以在 GitHub 上提 issue，issue 是公开的，请不要在那里附上照片、位置或地址，也不要贴出设备的口令。</p>
  <div class="actions">
    <a class="btn primary" href="mailto:support@sycamo.co">写信给我们</a>
    <a class="btn" href="https://github.com/yueli901/Sycamo/issues/new">提一个 issue</a>
  </div>

  <h2>常见问题</h2>
  <h3>需要准备什么？</h3>
  <p>一台常开在家里的电脑，macOS 或 Linux，装有 Python 3.10、3.11 或 3.12，用来运行梧桐记服务。一部 iOS 17 或更新系统的 iPhone 用 App，或者任何浏览器用服务的网页。再用 Tailscale 组一个私有网络，把它们连起来。</p>

  <h3>能先试试吗？</h3>
  <p>可以。不用 App，引擎就能在任何 Mac 或 Linux 电脑上做出一趟样例旅行，步骤见 GitHub 上的<a href="https://github.com/yueli901/Sycamo/blob/main/README.zh-CN.md#先跑一遍示例">中文说明</a>。</p>

  <h3>App 上架了吗？</h3>
  <p>还没有。iPhone App 正在内测。</p>

  <h3>照片存在哪里？</h3>
  <p>存在你自己的电脑上，在服务的文件夹里。原片从不改动，也不会发给我们。详见<a href="../privacy/">隐私政策</a>。</p>

  <h3>几个人能往同一趟旅行里加照片吗？</h3>
  <p>可以。每个人的手机或浏览器用各自的口令连到同一个服务，往同一趟旅行里加，所有设备都会对到同一个时钟上。</p>

  <h3>能改它挑的吗？</h3>
  <p>可以。把一页的照片换成这一天没选上的另一张，去掉或挪动页面，换封面或样式，改这一天的标题和每一页的那句话。每个改动都由服务保存，手机和浏览器里看到的一样。</p>

  <h3>怎么让一部手机连不上？</h3>
  <p>在服务所在的电脑上运行 <code>sycamo serve /srv/sycamo --remove-device NAME</code>，换成服务的文件夹和这部设备的名字，它的口令立刻撤回。</p>

  <h3>代码公开吗？</h3>
  <p>引擎源码公开，采用 Functional Source License 1.1（MIT Future License）。除了拿去做和梧桐记竞争的产品或服务，可以为任何目的使用、修改和分享，每个版本发布两年后转为 MIT 许可。iPhone App 的代码不公开。</p>'''),
}


def doc(lang, slug):
    t = T[lang]
    L = links(lang, slug)
    d = DOCS[(lang, slug)]
    current = slug.rstrip("/")
    return L, f'''{head(t, L, d["title"], d["description"], og=False)}
</head>
{top(t, L, current)}
<main id="main" class="doc">
  {d["body"]}
</main>
{foot(t, L)}
</body>
</html>
'''


for lang in ("en", "zh"):
    out = SITE / ("zh" if lang == "zh" else "") / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(home(lang)[1], encoding="utf-8")
    for slug in ("privacy/", "support/"):
        out = SITE / ("zh" if lang == "zh" else "") / slug / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(doc(lang, slug)[1], encoding="utf-8")
print("written")
