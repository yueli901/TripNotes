"use strict";
const view = document.getElementById("view");
const RULES = {lead: "主图", cover: "封面", featured: "精选", kept: "保留", posted: "投稿里有", "best of the rest": "评分最高"};
const REASONS = {
  "looks like a chosen photograph": "和选中的照片太像", "its moment holds enough chosen photographs": "这个场景选够了",
  "the day is full": "这一天选满了", "its subject is not a traveller": "主角不是旅伴", "it shows food and no traveller": "只有食物，没有旅伴",
  "it shows things and no traveller": "只有物件，没有旅伴", "one shot with a chosen photograph": "和选中的是同一个镜头"};
const SKIPS = [
  [/^needs (\d+) photographs, the day has (\d+)$/, "要 $1 张照片，这一天精选了 $2 张"],
  [/^no photograph fits slot (\d+) without cutting a person$/, "第 $1 个照片位放不下不切到人的照片"],
  [/^needs (\d+) named stops, the day has (\d+)$/, "要 $1 个有名字的停留点，这一天有 $2 个"],
  [/^no photographs of different named stops fit the slots in the order they were taken$/, "找不到按拍摄先后、各在不同停留点的一组照片"],
  [/^no photographs fit the slots in the order they were taken$/, "找不到按拍摄先后放得下的一组照片"],
  [/^no photograph for slot (\d+) gives its camera's settings$/, "第 $1 个照片位找不到记下相机参数的照片"],
  [/^the day has no words for (.+)$/, "这一天没有可印的字（$1）"]];
const skip = reason => {
  const found = SKIPS.find(([pattern]) => pattern.test(reason));
  return found ? reason.replace(...found) : reason;
};
const SWITCHES = {travellers: ["认出旅伴", "按标过的脸认出谁是旅伴，下面几条都要用到"], held: ["放下路人和物件", "主角是路人、只拍了食物或物件的照片不进精选"],
  shot: ["同一镜头只留一张", "同样的旅伴十秒之内只留一张"], smile: ["看笑容", "旅伴笑得越开心，照片分越高"],
  lead: ["自动选主图", "挑一张旅伴都笑着的照片或一张空镜做海报主图"], food: ["美食页", "没进精选的食物照片拼成一张，放在组图最后，排叙事顺序时放在收尾那张之前"],
  essay: ["叙事顺序", "试验中，默认关：领起的那张在前，一幅景色或黄昏收尾，中间每一张都和前一张不同"],
  route: ["路线卡", "第一张之后画出这一天的停留点，住处和住处附近不画"],
  video: ["视频", "封面和组图按分享的顺序连成一段视频，实况照片和视频片段在自己的位置动起来，带原声"],
  motion: ["画面动起来", "视频里的静态照片缓缓推近旅途中反复出现的人，照片里没有这样的人就从中间拉远，前后两张交叠着淡入淡出"],
  live: ["实况", "组图里有照片的图都做成实况照片，播放照片自己的动态部分，或者它在视频里的缓缓移动"]};
const ASKED = ["essay"];
const WEEK = "日一二三四五六";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const weekday = d => "周" + WEEK[new Date(d + "T12:00:00").getDay()];

async function api(path, options = {}) {
  const r = await fetch("/v1/" + path, {credentials: "same-origin", ...options});
  if (r.status === 401) { signIn(); throw new Error("需要登录"); }
  const kind = r.headers.get("Content-Type") || "";
  const data = kind.startsWith("application/json") && r.status !== 204 ? await r.json() : null;
  if (!r.ok) throw new Error((data && data.error) || String(r.status));
  return data;
}
const post = (path, body) => api(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body || {})});

function signIn() {
  view.innerHTML = `<h1>登录</h1><p class="quiet">在服务上运行 <code>tripnotes serve 目录 --add-device 名字</code>，把它给出的口令贴在这里。这台设备会记住它。</p>
    <form class="box" id="in"><label>设备口令</label><input id="token" autocomplete="off"><div class="row"><button>登录</button></div><p id="msg" class="quiet"></p></form>`;
  document.getElementById("in").onsubmit = async e => {
    e.preventDefault();
    const r = await fetch("/v1/session", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({token: document.getElementById("token").value.trim()})});
    if (r.ok) { location.hash = "#/"; route(); } else document.getElementById("msg").textContent = "口令不对";
  };
}

async function watch(job, then) {
  const bar = document.getElementById("job");
  const names = {prepare: "整理照片", make: "做书", day: "做这一天", post: "收投稿"};
  bar.hidden = false;
  for (;;) {
    const j = await api("jobs/" + job.id);
    bar.textContent = `${names[j.kind] || j.kind}：${({queued: "排队中", running: "进行中", done: "完成", failed: "没成功"})[j.state]}` +
      (j.state === "running" && j.log ? " · " + j.log.trim().split("\n").pop().slice(0, 80) : "");
    if (j.state === "done" || j.state === "failed") {
      if (j.state === "failed") bar.textContent += ` · ${j.error || "退出码 " + j.exit}`;
      setTimeout(() => { bar.hidden = true; }, j.state === "done" ? 2500 : 12000);
      if (then) then(j);
      return j;
    }
    await new Promise(ok => setTimeout(ok, 2000));
  }
}

async function trips() {
  const list = await api("trips");
  view.innerHTML = `<h1>旅行</h1><div class="cards">${list.map(t => `<a class="card" href="#/trip/${esc(t.trip)}"><b>${esc(t.title)}</b>
      <span>${esc(t.city)} · ${t.photos} 张照片${t.prepared ? "" : " · 还没整理"}</span></a>`).join("") || `<p class="quiet">还没有旅行。</p>`}</div>
    <details><summary>新旅行</summary><form class="box" id="new">
      <label>短名（小写字母、数字和横线，用在网址里）</label><input name="trip" placeholder="lisbon-2026" required pattern="[a-z0-9-]{1,40}">
      <label>标题</label><input name="title" required><label>城市</label><input name="city" required>
      <label>时区</label><input name="zone" value="${esc(Intl.DateTimeFormat().resolvedOptions().timeZone)}">
      <label>旅伴（可不填，例如 a=小李, b=小王）</label><input name="members">
      <div class="row"><button>建好</button></div><p id="msg" class="quiet"></p></form></details>`;
  document.getElementById("new").onsubmit = async e => {
    e.preventDefault();
    const f = new FormData(e.target), members = {};
    for (const pair of String(f.get("members") || "").split(/[,，]/)) {
      const [k, v] = pair.split("=").map(s => (s || "").trim());
      if (k && v) members[k] = v;
    }
    try {
      const t = await post("trips", {trip: f.get("trip"), title: f.get("title"), city: f.get("city"), zone: f.get("zone") || null, members});
      location.hash = "#/trip/" + t.trip;
    } catch (err) { document.getElementById("msg").textContent = err.message; }
  };
}

function put(url, file, progress) {
  return new Promise((ok, no) => {
    const x = new XMLHttpRequest();
    x.open("PUT", url);
    x.upload.onprogress = e => progress(e.loaded);
    x.onload = () => (x.status < 300 ? ok(JSON.parse(x.responseText)) : no(new Error(x.status + " " + x.responseText)));
    x.onerror = () => no(new Error("网络断了"));
    x.send(file);
  });
}

async function upload(trip, files, deviceName, done) {
  const have = new Set((await api(`trips/${trip}/files`)).map(f => f.device + "/" + f.name + "/" + f.size));
  const todo = [...files].filter(f => !have.has(deviceName + "/" + f.name + "/" + f.size));
  const total = todo.reduce((a, f) => a + f.size, 0) || 1, sent = new Map();
  const bar = document.getElementById("up"), msg = document.getElementById("upmsg");
  let next = 0, finished = 0, failed = 0;
  const show = () => {
    const bytes = [...sent.values()].reduce((a, b) => a + b, 0);
    bar.style.width = (100 * bytes / total).toFixed(1) + "%";
    msg.textContent = `已传 ${finished} / ${todo.length}${failed ? `，${failed} 张没传上` : ""}${files.length - todo.length ? `，${files.length - todo.length} 张已经在了` : ""}`;
  };
  async function worker() {
    while (next < todo.length) {
      const f = todo[next++];
      try {
        await put(`/v1/trips/${trip}/files?device=${encodeURIComponent(deviceName)}&name=${encodeURIComponent(f.name)}`, f, n => { sent.set(f, n); show(); });
        sent.set(f, f.size); finished++;
      } catch (err) { failed++; console.warn(f.name, err); }
      show();
    }
  }
  show();
  // Several uploads at once: a far server gives each connection little, and their sum much more.
  await Promise.all([1, 2, 3, 4].map(worker));
  done();
}

async function trip(name) {
  const t = await api("trips/" + name);
  const deviceName = localStorage.getItem("device:" + name) || "";
  const days = t.dates.map(d => {
    const made = t.days[d];
    const cover = made && (made.posters[0] || made.carousel[0]);
    return `<a class="card" href="#/day/${esc(name)}/${d}">${cover ? `<img loading="lazy" src="/v1/trips/${esc(name)}/days/${d}/${cover}?v=${encodeURIComponent(made.made)}" alt="">` : `<div class="empty">还没做</div>`}
      <b>${d.slice(5).replace("-", ".")} ${weekday(d)}</b><span>${made ? `${made.picks} 张精选${made.food ? ` · 美食 ${made.food}` : ""}${stale(made) ? " · 要重做" : ""}` : "点开做这一天"}</span></a>`;
  }).join("");
  view.innerHTML = `<h1>${esc(t.title)}</h1><p class="quiet">${esc(t.city)} · ${t.photos} 张照片${Object.keys(t.devices).length ? "（" + Object.entries(t.devices).map(([d, n]) => esc(d) + " " + n).join("，") + "）" : ""}</p>
    <div class="row"><label class="button" for="files">添加照片</label><input id="files" type="file" multiple accept="image/*,.heic,.heif" hidden>
      <button id="prepare" class="light">${t.prepared ? "重新整理" : "整理照片"}</button></div>
    <div id="upbox" hidden><div class="bar"><i id="up"></i></div><p id="upmsg" class="quiet"></p></div>
    <h2>每一天</h2>${days ? `<div class="cards">${days}</div>` : `<p class="quiet">${t.photos ? "整理照片以后，这里按天排出来。" : "先添加照片。"}</p>`}
    <details><summary>设置和整本书</summary>
      <label>这台设备的名字（相机、手机甲……，同一台设备一直用同一个名字）</label><input id="device" value="${esc(deviceName)}" placeholder="camera">
      <div class="row"><button id="make" class="light"${t.prepared ? "" : " disabled"}>做整本书</button>
      ${t.book.map(f => `<a href="/v1/trips/${esc(name)}/book/${f}" target="_blank">${({"album.pdf": "画册 PDF", "spreads.pdf": "跨页 PDF", "review.html": "选片和改动", "adjustments.html": "调色前后"})[f]}</a>`).join(" · ")}</div>
      ${t.jobs.length ? `<table><tr><th>最近的任务</th><th>结果</th><th>用时</th></tr>${t.jobs.map(j => `<tr><td>${esc(j.kind)} ${esc(j.options && j.options.date || "")}</td><td>${esc(j.state)}${j.exit ? " · " + j.exit : ""}</td><td>${j.seconds ? j.seconds + " 秒" : ""}</td></tr>`).join("")}</table>` : ""}
    </details>`;
  const deviceInput = document.getElementById("device");
  deviceInput.onchange = () => localStorage.setItem("device:" + name, deviceInput.value.trim());
  document.getElementById("files").onchange = e => {
    let d = deviceInput.value.trim();
    if (!d) {
      d = (prompt("这些照片来自哪台设备？例如 camera、phone-a。以后这台设备一直用这个名字。", "camera") || "").trim();
      if (!d) return;
      deviceInput.value = d; localStorage.setItem("device:" + name, d);
    }
    if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$/.test(d)) { alert("设备名只用字母、数字、点、横线和下划线"); return; }
    document.getElementById("upbox").hidden = false;
    upload(name, e.target.files, d, () => route());
  };
  document.getElementById("prepare").onclick = async () => watch(await post(`trips/${name}/prepare`), () => route());
  document.getElementById("make").onclick = async () => watch(await post(`trips/${name}/make`), () => route());
}

function stale(made) {
  const since = [made.photos_since ? `又收到 ${made.photos_since} 张照片` : "", made.story_since ? "改过故事" : ""].filter(Boolean);
  return since.length ? `做好以后${since.join("，")}。住处的保护和组图都可能变了，重做这一天再分享。` : "";
}

async function day(name, date) {
  const t = await api("trips/" + name);
  const made = t.days[date];
  const saved = JSON.parse(localStorage.getItem("switches:" + name) || "{}");
  const on = k => made ? (ASKED.includes(k) ? made.on.includes(k) : !made.off.includes(k)) : saved[k] ?? !ASKED.includes(k);
  const settings = `<details><summary>设置</summary>${Object.entries(SWITCHES).map(([k, [label, note]]) =>
      `<label class="switch"><input type="checkbox" data-rule="${k}"${on(k) ? " checked" : ""}> ${label} <small>${note}</small></label>`).join("")}
    <div class="row"><button id="again">按这些设置${made ? "重做" : "做"}这一天</button></div></details>`;
  if (!made) {
    view.innerHTML = `<h1>${date.slice(5).replace("-", ".")} ${weekday(date)}</h1><p class="quiet">${esc(t.title)}</p>
      <div class="row"><button id="go">做这一天</button></div>${settings}`;
    document.getElementById("go").onclick = () => build(name, date);
    document.getElementById("again").onclick = () => build(name, date);
    return;
  }
  const record = await api(`trips/${name}/days/${date}/day.private.json`);
  const v = "?v=" + encodeURIComponent(record.made.finished);
  const posters = record.posters.filter(p => p.file), skipped = record.posters.filter(p => !p.file);
  const base = `/v1/trips/${esc(name)}/days/${date}/`;
  const picture = (file, lazy) => `<a href="${base}${file}${v}" target="_blank"><img loading="${lazy ? "lazy" : "eager"}" src="${base}${file}${v}" alt=""></a>`;
  const reasons = {};
  for (const p of record.passed) reasons[p.reason] = (reasons[p.reason] || 0) + 1;
  view.innerHTML = `<h1>${date.slice(5).replace("-", ".")} ${weekday(date)}${record.title ? " · " + esc(record.title) : ""}</h1>
    <p class="quiet">${esc(t.title)} · ${record.picks.length} 张精选${record.food && record.food.photos.length ? ` · 美食页 ${record.food.photos.length} 张` : ""} · 点图看原尺寸，手机上长按保存</p>
    ${stale(made) ? `<div class="row stale"><span>${stale(made)}</span><button id="redo">重做这一天</button></div>` : ""}
    ${posters.length ? `<h2>封面 <small>左右滑动换一种，共 ${posters.length} 种</small></h2>
    <div class="covers">${posters.map((p, i) => `<figure>${picture(p.file, i > 1)}<figcaption>${esc(p.name)} · ${i + 1} / ${posters.length}</figcaption></figure>`).join("")}</div>` : ""}
    <h2>组图 <small>按分享的顺序，共 ${record.carousel.length} 张</small></h2>
    <div class="gallery">${record.carousel.map(c => picture(c.file, true)).join("")}</div>
    ${record.video && record.video.file ? `<h2>视频 <small>${Math.round(record.video.seconds)} 秒${record.video.sound ? "，带原声" : ""} · <a href="${base}${record.video.file}${v}" download>下载</a></small></h2>
    <video class="film" controls playsinline preload="metadata" src="${base}${record.video.file}${v}"></video>` : ""}
    ${record.video && record.video.skipped ? `<p class="quiet">视频没做：${esc(record.video.skipped)}</p>` : ""}
    ${settings}
    <details><summary>为什么这样选</summary><table><tr><th>精选</th><th>时间</th><th>为什么</th></tr>
      ${record.picks.map(p => `<tr><td>#${p.number}</td><td>${esc((p.time || "").slice(11, 16))}</td><td>${esc(RULES[p.rule] || p.rule)}${p.lead ? " · 主图" : ""}</td></tr>`).join("")}</table>
      <p class="quiet">没选的 ${record.passed.length} 张：${Object.entries(reasons).map(([r, n]) => `${esc(REASONS[r] || r)} ${n}`).join("，")}</p>
      ${skipped.length ? `<p class="quiet">这一天没做的封面：${skipped.map(p => `${esc(p.name)}（${esc(skip(p.skipped))}）`).join("，")}</p>` : ""}</details>`;
  document.getElementById("again").onclick = () => build(name, date);
  const redo = document.getElementById("redo");
  if (redo) redo.onclick = () => build(name, date);
}

async function build(name, date) {
  const boxes = [...document.querySelectorAll("[data-rule]")];
  localStorage.setItem("switches:" + name, JSON.stringify(Object.fromEntries(boxes.map(b => [b.dataset.rule, b.checked]))));
  const off = boxes.filter(b => !b.checked && !ASKED.includes(b.dataset.rule)).map(b => b.dataset.rule);
  const on = boxes.filter(b => b.checked && ASKED.includes(b.dataset.rule)).map(b => b.dataset.rule);
  const job = await post(`trips/${name}/days/${date}/build`, {off, on});
  await watch(job, () => route());
}

async function route() {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  try {
    const me = await api("me");
    document.getElementById("who").textContent = me.device;
    if (parts[0] === "trip" && parts[1]) await trip(parts[1]);
    else if (parts[0] === "day" && parts[1] && parts[2]) await day(parts[1], parts[2]);
    else await trips();
  } catch (err) {
    if (err.message !== "需要登录") view.innerHTML = `<p class="quiet">出错了：${esc(err.message)}</p>`;
  }
}
window.addEventListener("hashchange", route);
route();
