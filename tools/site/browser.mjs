// A tab of a Chromium started with --remote-debugging-port, driven through the DevTools protocol, which gathers
// every script error, console warning or error, failed request and request outside the site.
import { writeFileSync } from "node:fs";

export const sleep = ms => new Promise(ok => setTimeout(ok, ms));

export async function tab(port, site) {
  const page = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" })).json();
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  const pending = new Map(), problems = [], urls = new Set();
  let id = 0;
  ws.onmessage = e => {
    const m = JSON.parse(e.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
    if (m.method === "Runtime.exceptionThrown") problems.push("exception " + JSON.stringify(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text));
    if (m.method === "Runtime.consoleAPICalled" && ["error", "warning"].includes(m.params.type)) problems.push("console " + m.params.args.map(a => a.value ?? a.description).join(" "));
    if (m.method === "Network.requestWillBeSent") urls.add(m.params.request.url);
    if (m.method === "Network.responseReceived" && m.params.response.status >= 400) problems.push(`status ${m.params.response.status} ${m.params.response.url}`);
    if (m.method === "Network.loadingFailed" && !m.params.canceled) problems.push(`failed ${m.params.errorText} ${m.params.type}`);
  };
  await new Promise(ok => { ws.onopen = ok; });
  const cmd = (method, params = {}) => new Promise(ok => { const i = ++id; pending.set(i, ok); ws.send(JSON.stringify({ id: i, method, params })); });
  const js = async expression => (await cmd("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result?.result?.value;
  await cmd("Page.enable"); await cmd("Runtime.enable"); await cmd("Network.enable");
  await cmd("Network.setCacheDisabled", { cacheDisabled: true });
  return {
    cmd, js, problems,
    // The page at this size and colour scheme, scrolled through once so that every lazy picture loads.
    async open(url, width, height, mobile, scheme = "light", motion = "no-preference", ready = `document.readyState === "complete"`) {
      await cmd("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile });
      await cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: scheme }, { name: "prefers-reduced-motion", value: motion }] });
      await cmd("Page.navigate", { url: "about:blank" }); await sleep(200);
      await cmd("Page.navigate", { url });
      for (let k = 0; k < 80 && !(await js(ready)); k++) await sleep(150);
      const full = await js(`document.documentElement.scrollHeight`);
      for (let y = 0; y < full; y += height) { await js(`scrollTo(0, ${y})`); await sleep(120); }
      await js(`scrollTo(0, 0)`); await sleep(900);
    },
    async shot(file, width, full = true) {
      const height = await js(full ? `document.documentElement.scrollHeight` : `innerHeight`);
      const { data } = (await cmd("Page.captureScreenshot", { format: "png", clip: { x: 0, y: 0, width, height, scale: 1 }, captureBeyondViewport: true })).result;
      writeFileSync(file, Buffer.from(data, "base64"));
    },
    outside: () => [...urls].filter(u => !u.startsWith(site) && !/^(about|data|blob):/.test(u)),
    async close() {
      await cmd("Emulation.clearDeviceMetricsOverride");
      await cmd("Emulation.setEmulatedMedia", { features: [] });
      ws.close();
      await fetch(`http://127.0.0.1:${port}/json/close/${page.id}`);
    },
  };
}
