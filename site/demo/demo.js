"use strict";
// The pages answered from static files, what the service gave for one day, with what a visitor chooses kept in this browser.
(() => {
  const root = new URL(document.documentElement.dataset.root, location.href);
  const away = "演示版没有连服务，这一步要在你自己的服务上做";
  const jobs = {build: "day", reel: "reel", prepare: "prepare", make: "make"};
  if (!location.hash) history.replaceState(null, "", "#/day/example/2025-12-05");
  const real = window.fetch.bind(window);
  const reply = (status, body) => new Response(body === undefined ? null : JSON.stringify(body), {status, headers: {"Content-Type": "application/json"}});
  window.fetch = async (input, options = {}) => {
    const url = new URL(typeof input === "string" ? input : input.url, location.href);
    if (!url.href.startsWith(root.href)) return real(input, options);
    const path = url.pathname.slice(root.pathname.length), method = (options.method || "GET").toUpperCase(), last = path.split("/").pop();
    // A choice is kept by page id with its revision, as the service keeps it. One kept by file before ids is let go.
    if (last === "choice") localStorage.removeItem("demo:" + path);
    const held = last === "choice" ? JSON.parse(localStorage.getItem("demo-choice:" + path) || "{}") : null;
    if (last === "choice" && method === "PUT") {
      const given = JSON.parse(options.body), revision = held.revision || 0;
      if (given.base !== revision) return reply(409, {error: "another device saved this share since: open it again"});
      const kept = {cover: given.cover, look: given.look, order: given.order, drop: given.drop, revision: revision + 1};
      localStorage.setItem("demo-choice:" + path, JSON.stringify(kept));
      return reply(200, kept);
    }
    if (last === "choice" && held.revision) return reply(200, held);
    if (path.startsWith("jobs/")) return reply(200, {id: last, kind: last, state: "failed", error: away});
    if (method !== "GET") return jobs[last] ? reply(202, {id: jobs[last], kind: jobs[last], state: "queued"}) : reply(403, {error: away});
    if (last === "story" || last === "files") return reply(403, {error: away});
    const file = last === "day.private.json" ? path.replace(/day\.private\.json$/, "day.json") : /\.[a-z0-9]+$/i.test(last) ? path : path + ".json";
    return real(new URL(file, root).href + url.search, options);
  };
})();
