/* One-off keyboard-focus probe: tab through the page and report the focused
 * element lacking a visible focus indicator. Run with the serve-only mock:
 *   ELECTRON_RUN_AS_NODE=1 <node> probe-focus.cjs <base-url> */
"use strict";
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const BASE = process.argv[2];
const CHROME = process.env.NEPSE_CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
let msgId = 0; const pending = new Map(); const listeners = new Map();
function connect(wsUrl) { return new Promise((res, rej) => { const ws = new WebSocket(wsUrl);
  ws.onopen = () => res(ws); ws.onerror = rej;
  ws.onmessage = ev => { const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
    else if (m.method) for (const fn of listeners.get(m.method) || []) fn(m.params); }; }); }
function send(ws, method, params = {}) { const id = ++msgId;
  return new Promise(res => { pending.set(id, res); ws.send(JSON.stringify({ id, method, params })); }); }
async function evaluate(ws, expression) { const r = await send(ws, "Runtime.evaluate",
  { expression, awaitPromise: true, returnByValue: true });
  return r.result?.result?.value; }
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "qa-probe-"));
  const chrome = spawn(CHROME, ["--headless=new", "--disable-gpu", "--remote-debugging-port=0",
    "--user-data-dir=" + profile, "--no-first-run", "about:blank"], { stdio: "ignore" });
  let wsUrl = null;
  for (let i = 0; i < 100 && !wsUrl; i++) { await sleep(200);
    try { const f = path.join(profile, "DevToolsActivePort");
      if (fs.existsSync(f)) { const dp = +fs.readFileSync(f, "utf8").split("\n")[0];
        const list = await (await fetch(`http://127.0.0.1:${dp}/json/list`)).json();
        const page = list.find(t => t.type === "page"); if (page) wsUrl = page.webSocketDebuggerUrl; } } catch {} }
  const ws = await connect(wsUrl);
  await send(ws, "Page.enable"); await send(ws, "Runtime.enable");
  await send(ws, "Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await send(ws, "Page.navigate", { url: BASE + "/index.html" });
  await sleep(4000);
  await evaluate(ws, "document.body.focus();'ok'");
  for (let i = 0; i < 30; i++) {
    await send(ws, "Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
    await send(ws, "Input.dispatchKeyEvent", { type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
    await sleep(80);
    const f = await evaluate(ws, `(() => { const e = document.activeElement;
      if (!e || e === document.body) return 'BODY';
      const s = getComputedStyle(e);
      const indicated = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== 'none';
      return JSON.stringify({tag:e.tagName,id:e.id||null,cls:String(e.className).slice(0,40),
        text:(e.innerText||e.value||'').trim().slice(0,40), indicated,
        outline:s.outlineStyle+"/"+s.outlineWidth, shadow:s.boxShadow.slice(0,40), fv:e.matches(':focus-visible'), f:e.matches(':focus')}); })()`);
    console.log(i, f);
  }
  ws.close(); chrome.kill(); process.exit(0);
})().catch(e => { console.error(e); process.exit(2); });
