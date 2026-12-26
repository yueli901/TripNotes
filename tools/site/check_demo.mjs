// The studio's demo driven in a browser as a visitor would: a look and a cover chosen, a page left out, both kept
// over a reload by page, a share saved since by another device taken in place of the visitor's, a reset, and the
// steps that need a service of one's own each saying so, then the trip, the trips, a phone's width and dark.
// With the site served at SITE, the studio's app.js and app.css copied beside the demo as the workflow Site does,
// and a Chromium listening for the DevTools protocol on PORT:
//
//     node tools/site/check_demo.mjs PORT SITE OUT
//
// The captures go into OUT, the facts of each step are printed, and the exit code is 1 when a check fails.
import { mkdirSync } from "node:fs";
import { sleep, tab } from "./browser.mjs";

const [port, site, out] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const t = await tab(port, site);
const steps = {}, failures = [];
const AWAY = "演示版没有连服务";
const KEY = "demo-choice:trips/example/days/2025-12-05/choice";
const studio = `!!document.querySelector("#pages .page")`;
const open = (hash, width = 1280, height = 860, mobile = false, scheme = "light") =>
  t.open(`${site}/demo/${hash}`, width, height, mobile, scheme, "no-preference", hash.startsWith("#/trip") || hash === "#/" ? `!!document.querySelector(".card, .trips, main a")` : studio);
const facts = async () => JSON.parse(await t.js(`JSON.stringify({
  look: document.querySelector("#looks .on")?.dataset.look, cover: document.querySelector("#covers .on")?.dataset.cover,
  slides: document.querySelectorAll("#slides img").length, first: document.querySelector("#slides img")?.getAttribute("src"),
  out: [...document.querySelectorAll("#pages .page.out")].map(p => p.dataset.page),
  note: document.getElementById("note")?.textContent, kept: JSON.parse(localStorage.getItem(${JSON.stringify(KEY)}) || "null"),
  overflow: document.documentElement.scrollWidth - innerWidth, broken: [...document.images].filter(i => i.complete && i.naturalWidth === 0).length})`));
const expect = (step, ok, why) => { if (!ok) failures.push(`${step}: ${why}`); };

await open("");
await t.js(`localStorage.clear()`);
await open("");
steps.landing = { hash: await t.js(`location.hash`), covers: await t.js(`document.querySelectorAll("#covers [data-cover]").length`),
  looks: await t.js(`document.querySelectorAll("#looks [data-look]").length`), pages: await t.js(`document.querySelectorAll("#pages .page").length`),
  swap: !(await t.js(`document.getElementById("swap").hidden`)), ...(await facts()) };
expect("landing", steps.landing.slides > 1 && !steps.landing.broken && !steps.landing.overflow, "the share is not shown whole");
await t.shot(`${out}/studio-1280.png`, 1280);

await t.js(`document.querySelector('#looks [data-look="polaroid"]').click()`); await sleep(300);
await t.js(`document.querySelector('#covers [data-cover="posters/film.jpg"]').click()`); await sleep(300);
await t.js(`document.querySelector("#pages .page:nth-child(2)").dispatchEvent(new KeyboardEvent("keyup", {key: "Enter", bubbles: true}))`);
await sleep(1200);
steps.chosen = await facts();
const left = steps.chosen.out[0];
expect("chosen", steps.chosen.kept && steps.chosen.kept.revision >= 1 && steps.chosen.kept.look === "polaroid" && steps.chosen.kept.cover === "posters/film.jpg",
  "the choice is not kept with a revision");
expect("chosen", left && steps.chosen.kept && steps.chosen.kept.drop.includes(left), "the page left out is not kept by its id");
await t.shot(`${out}/studio-polaroid-1280.png`, 1280, false);

await open("");
steps.reopened = await facts();
expect("reopened", steps.reopened.look === steps.chosen.look && steps.reopened.cover === steps.chosen.cover && steps.reopened.out.join() === left,
  "a reload does not open the choice kept");

// Another device saves the share in the film look: the visitor's next change is refused and the page takes theirs.
await t.js(`(() => { const k = ${JSON.stringify(KEY)}, held = JSON.parse(localStorage.getItem(k)); localStorage.setItem(k, JSON.stringify({...held, look: "film", revision: held.revision + 5})); })()`);
await t.js(`document.querySelector('#looks [data-look="mono"]').click()`); await sleep(1500);
steps.conflict = await facts();
expect("conflict", steps.conflict.kept.look === "film" && steps.conflict.note.includes("另一台设备"), "a share saved since on another device is not taken");
expect("conflict", steps.conflict.out.join() === left, "the page left out does not stay out");

await t.js(`document.getElementById("reset").click()`); await sleep(1200);
steps.reset = { ...(await facts()), firstCover: await t.js(`document.querySelector("#covers [data-cover]").dataset.cover`) };
expect("reset", steps.reset.look === "original" && steps.reset.cover === steps.reset.firstCover && !steps.reset.out.length,
  "reset does not bring back the share as the day was made");

await t.js(`document.getElementById("filmgo").click()`); await sleep(3500);
steps.movie = await t.js(`[document.getElementById("note").textContent, document.getElementById("filmnote")?.textContent].join(" ")`);
expect("movie", steps.movie.includes(AWAY), "making the movie does not say it needs a service");
await t.js(`(() => { const f = document.getElementById("title"); f.value = "新的标题"; f.dispatchEvent(new Event("input", {bubbles: true})); })()`); await sleep(300);
await t.js(`document.getElementById("retitle").click()`); await sleep(1200);
steps.words = await t.js(`document.getElementById("note").textContent`);
expect("words", steps.words.includes(AWAY), "saving words does not say it needs a service");
if (steps.landing.swap) {
  await t.js(`document.getElementById("swap").click()`); await sleep(600);
  await t.js(`document.querySelector("#passed [data-id]").click()`); await sleep(200);
  await t.js(`document.getElementById("swapgo").click()`); await sleep(1200);
  steps.swap = { note: await t.js(`document.getElementById("note").textContent`), first: (await facts()).first };
  expect("swap", steps.swap.note.includes(AWAY) && steps.swap.first === steps.reset.first, "a swap does not say it needs a service, or changes the share");
}

await t.js(`localStorage.clear()`);
await open("#/trip/example");
await t.shot(`${out}/trip-1280.png`, 1280);
steps.trip = await t.js(`JSON.stringify({cards: document.querySelectorAll(".card").length, upload: getComputedStyle(document.querySelector('label[for="files"]')).display})`);
await t.js(`document.getElementById("prepare").click()`); await sleep(3000);
steps.prepare = await t.js(`document.getElementById("job").textContent`);
expect("prepare", steps.prepare.includes(AWAY), "sorting the photographs does not say it needs a service");
await open("#/");
await t.shot(`${out}/trips-1280.png`, 1280);
await open("", 390, 844, true);
steps.phone = await facts();
expect("phone", !steps.phone.overflow && steps.phone.slides > 1, "the studio overflows or shows no share on a phone");
await t.shot(`${out}/studio-390.png`, 390);
await open("", 1280, 860, false, "dark");
await t.shot(`${out}/studio-1280-dark.png`, 1280, false);
await t.js(`localStorage.clear()`);
const outside = t.outside();
await t.close();
failures.push(...t.problems, ...outside.map(u => `outside ${u}`));
console.log(JSON.stringify({ failures, steps }, null, 1));
process.exitCode = failures.length ? 1 : 0;
