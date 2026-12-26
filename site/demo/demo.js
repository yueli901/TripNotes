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
    if (last === "choice" && method === "PUT") { localStorage.setItem("demo:" + path, options.body); return reply(204); }
    if (last === "choice" && localStorage.getItem("demo:" + path)) return reply(200, JSON.parse(localStorage.getItem("demo:" + path)));
    if (path.startsWith("jobs/")) return reply(200, {id: last, kind: last, state: "failed", error: away});
    if (method !== "GET") return jobs[last] ? reply(202, {id: jobs[last], kind: jobs[last], state: "queued"}) : reply(403, {error: away});
    if (last === "story" || last === "files") return reply(403, {error: away});
    const file = last === "day.private.json" ? path.replace(/day\.private\.json$/, "day.json") : /\.[a-z0-9]+$/i.test(last) ? path : path + ".json";
    return real(new URL(file, root).href + url.search, options);
  };
})();
