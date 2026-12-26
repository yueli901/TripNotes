// The website's six pages captured and checked in a browser, at 1280 and 390 pixels, light, dark and with reduced
// motion: no script error, failed request or request outside the site, no dead link inside it, no sideways
// overflow and every picture loaded, and with reduced motion the movie paused and the rows of pictures still.
// With the site served at SITE and a Chromium listening for the DevTools protocol on PORT:
//
//     node tools/site/check_site.mjs PORT SITE OUT
//
// The captures go into OUT, the facts of each page are printed, and the exit code is 1 when a check fails.
import { mkdirSync } from "node:fs";
import { tab } from "./browser.mjs";

const [port, site, out] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const t = await tab(port, site);
const report = {}, failures = [];

async function visit(path, width, height, mobile, scheme, motion) {
  await t.open(`${site}/${path}`, width, height, mobile, scheme, motion);
  const facts = JSON.parse(await t.js(`JSON.stringify({
    overflow: document.documentElement.scrollWidth - innerWidth,
    broken: [...document.images].filter(i => i.complete && i.naturalWidth === 0).map(i => i.getAttribute("src")),
    unloaded: [...document.images].filter(i => !i.complete).length,
    video: document.querySelector("video") ? { paused: document.querySelector("video").paused, label: document.querySelector(".play").getAttribute("aria-label") } : null,
    rows: [...document.querySelectorAll(".row")].map(r => getComputedStyle(r).animationName),
    title: document.title,
    links: [...document.querySelectorAll("a[href]")].map(a => a.href).filter(h => h.startsWith(location.origin)),
  })`));
  const name = `${(path || "home").replaceAll("/", "-").replace(/-$/, "")}-${width}-${scheme}${motion === "reduce" ? "-still" : ""}`;
  await t.shot(`${out}/${name}.png`, width);
  if (facts.overflow) failures.push(`${name} overflows by ${facts.overflow} px`);
  if (facts.broken.length || facts.unloaded) failures.push(`${name} has pictures not loaded`);
  if (motion === "reduce" && (facts.video && !facts.video.paused || facts.rows.some(r => r !== "none"))) failures.push(`${name} moves with reduced motion`);
  report[name] = facts;
}
for (const path of ["", "privacy/", "support/", "zh/", "zh/privacy/", "zh/support/"]) {
  await visit(path, 1280, 800, false, "light", "no-preference");
  await visit(path, 390, 844, true, "light", "no-preference");
}
for (const path of ["", "zh/", "privacy/"]) {
  await visit(path, 1280, 800, false, "dark", "no-preference");
  await visit(path, 390, 844, true, "dark", "no-preference");
}
await visit("", 1280, 800, false, "light", "reduce");
await visit("", 390, 844, true, "light", "reduce");

const links = new Set(Object.values(report).flatMap(r => r.links).map(h => h.split("#")[0]));
const dead = [];
for (const h of links) {
  try { const r = await fetch(h); if (r.status !== 200) dead.push(`${r.status} ${h}`); } catch (e) { dead.push(`unchecked ${h} ${e.cause?.message || e.message}`); }
}
for (const r of Object.values(report)) delete r.links;
const outside = t.outside();
await t.close();
failures.push(...t.problems, ...outside.map(u => `outside ${u}`), ...dead.map(d => `dead ${d}`));
console.log(JSON.stringify({ failures, inner_links: links.size, report }, null, 1));
process.exitCode = failures.length ? 1 : 0;
