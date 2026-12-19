/* NEPSE frontend quality & resilience qualification harness.
 * Run:  ELECTRON_RUN_AS_NODE=1 <node-binary> frontend/qualification/qualify.cjs [--quick]
 * Serves frontend/public-build statically plus a synthetic /v1 API mock, drives
 * headless Chromium over CDP, and writes results/*.json + screenshots.
 * Synthetic fixtures only — no real market data, admitted_records=0 semantics. */
"use strict";
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const { spawn, execFileSync } = require("node:child_process");
const os = require("node:os");

const ROOT = path.resolve(__dirname, "..");
const BUILD = path.join(ROOT, "public-build");
const OUT = path.join(__dirname, "results");
function currentHead() {
  return execFileSync("git", ["rev-parse", "HEAD"], {
    cwd: path.resolve(__dirname, "..", ".."), encoding: "utf8",
    stdio: ["ignore", "pipe", "ignore"]
  }).trim();
}
fs.mkdirSync(OUT, { recursive: true });
const QUICK = process.argv.includes("--quick");
let chromeProc = null;
const CHROME = process.env.NEPSE_CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const WIDTHS = [320, 390, 768, 1024, 1440];

/* ---------------- synthetic fixtures ---------------- */
const SYMBOLS = ["NABIL", "EBL", "NIMB", "ADBL", "KRBL", "NICA", "GBIME", "SBI", "CHCL", "API", "UPPER", "SHIVM"].concat(
  Array.from({ length: 270 }, (_, i) => "SYN" + String(i).padStart(3, "0")));
const INDICES = [
  { index: "NEPSE Index", currentValue: 2451.32, change: 12.44, perChange: 0.51, high: 2460.1, low: 2430.05, previousClose: 2438.88, arithmetic_check: "consistent", generatedTime: "2026-12-05T15:15:00" },
  { index: "Banking Index", currentValue: 1820.55, change: -4.21, perChange: -0.23, high: 1827.4, low: 1815.02, previousClose: 1824.76, arithmetic_check: "consistent", generatedTime: "2026-12-05T15:15:00" },
  { index: "Hydro Index", currentValue: 3120.77, change: 31.9, perChange: 1.03, high: 3133.2, low: 3088.4, previousClose: 3088.87, arithmetic_check: "consistent", generatedTime: "2026-12-05T15:15:00" },
  { index: "Development Bank", currentValue: 421.09, change: 0.0, perChange: 0.0, high: 424.5, low: 419.1, previousClose: 421.09, arithmetic_check: "consistent", generatedTime: "2026-12-05T15:15:00" }
];
const SECTORS = ["Banking", "Hydro", "Development", "Finance", "Insurance", "Others", "Mutual Fund", "Non-Financial", "Promoter", "Corporate"].map((n, i) => ({
  indexName: n + " Index", indexCode: "SEC" + i, value: 1000 + i * 37.5, previous_value: 1000 + i * 36.0,
  turnover: 1.2e8 * (i + 1), volume: 5e6 * (i + 1), trades: 12000 + i * 800, as_of: "2026-12-05"
}));
const TOP = (n, base, sign) => Array.from({ length: n }, (_, i) => ({
  symbol: SYMBOLS[(i * 7 + (sign > 0 ? 0 : 3)) % SYMBOLS.length],
  ltp: base + i * 3.3 * sign, percentageChange: +(sign * (0.4 + i * 0.35)).toFixed(2),
  securityName: "Synthetic Security " + i, turnover: 5e7 + i * 1e6, closingPrice: base + i,
  shareTraded: 100000 + i * 5000
}));
function liveMarket(rows = 281) {
  return {
    status: "ok",
    market: {
      npt_datetime: "2026-12-05 15:15 NPT", weekday: "Friday", phase: "AFTER_CLOSE",
      session_basis: "official_session_calendar", calendar_evidence_status: "verified",
      scheduled_session: "CLOSED"
    },
    summary: { status: "ok", data: [
      { detail: "Turnover (NPR)", value: 4.2e9 }, { detail: "Transactions", value: 51234 },
      { detail: "Securities traded", value: rows }] },
    freshness: { status: "computed", newest_age_seconds: 300, median_age_seconds: 900, oldest_age_seconds: 2400, stale_symbols_gt_15min: 3, symbols_with_timestamp: rows },
    indices: { status: "ok", data: INDICES },
    breadth: { status: "computed_from_live_quotes", advancing: 162, declining: 98, unchanged: 21 },
    top_stocks: { status: "ok", data: { top_gainer: TOP(10, 100, 1), top_loser: TOP(10, 90, -1), top_turnover: TOP(10, 50, 1), top_trade: TOP(10, 60, -1) } },
    sector_values: SECTORS
  };
}
function liveStatus() {
  return { market: { npt_datetime: "2026-12-05 15:20 NPT", weekday: "Friday", phase: "AFTER_CLOSE",
    session_basis: "official_session_calendar", calendar_evidence_status: "verified", scheduled_session: "CLOSED" },
    data_delay_seconds: 45, latest_quote_timestamp: "2026-12-05T09:30:00Z", symbols_quoting: 281, stale: false };
}
function readiness() {
  return { mode: "research_only", candidate_equities: 281, canonical_reviewed_rows: 12407,
    universe_available: true, independent_strategy_validation: false,
    missing_evidence_policy: "fail_closed", production_recommendations_enabled: false,
    ai_recommendations_enabled: false, ranking_enabled: false,
    universe_reconciliation: { candidate_equities: 281, symbols_with_loaded_price_history: 240, without_price_history: 41 },
    record_counts: { loaded_price_bars: 412000, certification_rows: 83000, eligible_records: 0,
      held_records: 12407, turnover_rows: 83534, gap_fill_rows: 0, latest_session: "2026-12-05", admitted_records: 0 },
    modules: { market_structure: "screened", ipda: "available", zone_lifecycle: "available",
      multitimeframe: "partial", broker_confluence: "available", combined_strategy: "research_only" } };
}
function marketHealth() {
  return { market_health_score: 62.4, score_kind: "research_composite_descriptive_only",
    coverage_status: "partial", regime: "neutral", confidence: "medium", coverage_pct: 71.3,
    components: { trend: { status: "ok" }, breadth: { status: "ok" }, volatility: { status: "partial" } },
    missing_components: ["broker_footprint"], decision_session: "2026-12-05",
    data_timestamp: "2026-12-05T10:00:00Z", note: "Synthetic fixture for qualification." };
}
function ohlcv(symbol, n = 400) {
  const rows = [];
  let price = 100;
  const start = Date.UTC(2024, 0, 1);
  // Advance calendar days until exactly n trading-day rows are produced.
  for (let day = 0; rows.length < n && day < n * 4 + 30; day++) {
    const d = new Date(start + day * 86400000);
    if (d.getUTCDay() === 5 || d.getUTCDay() === 6) continue; // skip Fri/Sat; NEPSE trades Sun-Thu
    const i = rows.length;
    price *= 1 + (Math.sin(i / 17) * 0.02 + (i % 7 - 3) * 0.004);
    const o = price, c = price * (1 + Math.sin(i / 9) * 0.008);
    const h = Math.max(o, c) * 1.01, l = Math.min(o, c) * 0.99;
    rows.push({ date: d.toISOString().slice(0, 10), open: +o.toFixed(2), high: +h.toFixed(2),
      low: +l.toFixed(2), close: +c.toFixed(2), volume: 50000 + (i * 137) % 90000 });
  }
  return { symbol, rows };
}
const LARGE_ROWS = 2000;
function fixtures(pathname, method) {
  const p = pathname;
  if (p === "/health") return { status: "ok", mode: "research_only" };
  if (p === "/v1/research/readiness") return readiness();
  if (p === "/v1/market-health" || p === "/v1/research/market-health") return marketHealth();
  if (p === "/v1/symbols") return { symbols: SYMBOLS };
  if (p === "/v1/universe/symbols") {
    const symbols = SYMBOLS.map((symbol, i) => ({
      symbol, name: "Synthetic " + symbol, sector: "Research fixture",
      security_id: null, price_history: i < 3 ? "loaded" : "candidate_only",
      held_reasons: [], note: i < 3 ? null : "synthetic_candidate_without_price_history"
    }));
    return { schema: "nepse-universe-symbols/1", research_only: true,
      production_eligible: false, count: symbols.length,
      loaded_count: 3, candidate_only_count: symbols.length - 3, symbols };
  }
  if (p === "/v1/live/market") return liveMarket(281);
  if (p === "/v1/live/status") return liveStatus();
  if (p === "/v1/live/refresh") return { status: "ok" };
  if (p.startsWith("/v1/live/quote/")) return { symbol: decodeURIComponent(p.split("/").pop()),
    ltp: 123.45, freshness: { last_updated: "2026-12-05T09:30:00Z", age_seconds: 120, stale: false },
    intraday: { status: "ok", ltp: 123.45 } };
  if (p === "/v1/release-status") return { status: "ok", release: { status: "research_hold" },
    certification: { admitted_records: 0 }, production_recommendations_enabled: false, ranking_enabled: false };
  if (p === "/v1/research/reliability") return { status: "research_only", production_recommendations_enabled: false,
    experiments: [{ id: "EXP-1", strategy: "synthetic", decision: "HOLD", period: "2020-2026",
      classification: "exploratory", cost_percentage_points: 0.5,
      outcomes: [{ sessions: 120, n: 30, mean_net_pct: 1.2, win_pct: 55, profit_factor: 1.4 }],
      limitations: ["Synthetic fixture; not certified evidence."] }] };
  if (p === "/v1/research/unified-coverage") {
    const rows = [];
    for (let i = 0; i < LARGE_ROWS; i++) rows.push({ symbol: "SYN" + String(i % 300).padStart(3, "0"),
      contiguous_observed_rows: 800 - (i % 50), trend_status: i % 3 ? "ok" : "partial",
      wyckoff_status: "ok", volume_status: "ok", smc_status: "partial", broker_status: "unavailable",
      relative_strength_status: "ok", sector_status: "ok", liquidity_status: "ok" });
    return { status: "archive_research_only", production_eligible: false,
      summary: { as_of: "2026-12-05" }, rows };
  }
  if (p === "/v1/research/agent6-market-intelligence/snapshot") return { status: "ok", regime: "neutral",
    breadth: { advancing: 160, declining: 100 }, decision_date: "2026-12-05" };
  if (p === "/v1/research/agent6-market-intelligence") return { status: "ok" };
  if (p === "/v1/research/signals") return { status: "ok", signals: [] };
  if (p === "/v1/research/financial-symbols") {
    const symbols = ["EBL", "NABIL", "SBI"].map(symbol => ({
      symbol, review_status: "synthetic_review_only",
      quarantined_metrics: 0, prior_conflicts: 0
    }));
    return { schema: "nepse-financial-symbols/1",
      generated_from: "synthetic qualification fixture",
      manifest_verification: { status: "synthetic_not_verified" },
      research_only: true, production_eligible: false,
      symbol_count: symbols.length, symbols };
  }
  if (p.startsWith("/v1/research/financial-overview")) return { symbol: "EBL", production_eligible: false,
    action: "RESEARCH_REVIEW_ONLY", fundamentals: { status: "OK", metrics: { revenue_growth: 0.11, roe_pct: 14.3 } },
    valuation: { status: "UNAVAILABLE", reason: "no verified mark" } };
  if (p === "/v1/portfolios" || p.startsWith("/v1/portfolios")) return method === "GET" ? [] : { status: "ok" };
  if (p.startsWith("/v1/data/")) return ohlcv(decodeURIComponent(p.split("/").pop()));
  if (p === "/v1/scan") return { mode: "research_only", results: [] };
  if (p === "/v1/research/horizon-screen" || p === "/v1/research/investment-review" ||
      p === "/v1/research/sector-rotation" || p === "/v1/research/risk-gates" || p === "/v1/research/trade-plan")
    return { status: "research_only", production_eligible: false };
  if (p.startsWith("/v1/research/candidate-history/") || p.startsWith("/v1/research/intraday/") ||
      p.startsWith("/v1/volume-profile/") || p.startsWith("/v1/live/floorsheet/") ||
      p.startsWith("/v1/research/broker-") || p.startsWith("/v1/research/historical/"))
    return { status: "unavailable", reason: "synthetic fixture has no evidence" };
  return { status: "unavailable", reason: "no fixture" };
}

/* ---------------- mock server ---------------- */
const control = { delayMs: 0, delayFirst: {}, fail: null, requests: {} };
function sendJson(res, code, body, raw) {
  const data = raw !== undefined ? raw : JSON.stringify(body);
  res.writeHead(code, { "Content-Type": raw !== undefined ? "text/plain" : "application/json",
    "Cache-Control": "no-store" });
  res.end(data);
}
const server = http.createServer(async (req, res) => {
  const u = new URL(req.url, "http://x");
  const p = u.pathname;
  if (p === "/__control" && req.method === "POST") {
    let b = ""; for await (const c of req) b += c;
    Object.assign(control, JSON.parse(b || "{}"));
    return sendJson(res, 200, { ok: true });
  }
  if (p === "/__stats") return sendJson(res, 200, { requests: control.requests });
  if (p.startsWith("/v1/") || p === "/health") {
    control.requests[p] = (control.requests[p] || 0) + 1;
    const f = control.fail;
    const failing = f && (f.path === "*" || p === f.path || p.startsWith(f.path));
    if (failing) {
      if (f.mode === "hang") return; // never respond
      if (f.mode === "malformed") return sendJson(res, 200, undefined, "{");
      if (f.mode === "partial") return sendJson(res, 200, undefined, '{"status":"ok","data":[{"a":1');
      return sendJson(res, f.code || 500, { status: "error", reason: "synthetic failure" });
    }
    const dFirst = control.delayFirst[p];
    if (dFirst && control.requests[p] === 1) await new Promise(r => setTimeout(r, dFirst));
    else if (control.delayMs) await new Promise(r => setTimeout(r, control.delayMs));
    return sendJson(res, 200, fixtures(p, req.method));
  }
  // static
  let fp = p === "/" ? "/index.html" : p;
  const file = path.normalize(path.join(BUILD, fp));
  if (!file.startsWith(BUILD) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) {
    res.writeHead(404); return res.end("nf");
  }
  const types = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript",
    ".mjs": "text/javascript", ".json": "application/json", ".png": "image/png",
    ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml" };
  res.writeHead(200, { "Content-Type": types[path.extname(file)] || "application/octet-stream",
    "Cache-Control": "no-store" });
  fs.createReadStream(file).pipe(res);
});

/* ---------------- CDP client ---------------- */
let msgId = 0;
const pending = new Map();
const listeners = new Map();
function connect(wsUrl) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    ws.onopen = () => resolve(ws);
    ws.onerror = reject;
    ws.onmessage = ev => {
      const m = JSON.parse(ev.data);
      if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
      else if (m.method) {
        for (const fn of listeners.get(m.method) || []) fn(m.params);
        if (m.method === "Page.loadEventFired") for (const fn of listeners.get("__load") || []) fn();
      }
    };
  });
}
function send(ws, method, params = {}) {
  const id = ++msgId;
  return new Promise(res => { pending.set(id, res); ws.send(JSON.stringify({ id, method, params })); });
}
function on(ws, method, fn) { if (!listeners.has(method)) listeners.set(method, []); listeners.get(method).push(fn); }
async function evaluate(ws, expression, awaitPromise = true) {
  const r = await send(ws, "Runtime.evaluate", { expression, awaitPromise, returnByValue: true });
  if (r.result?.exceptionDetails) throw new Error("page eval: " + JSON.stringify(r.result.exceptionDetails).slice(0, 300));
  return r.result?.result?.value;
}
async function waitLoad(ws, timeout = 20000) {
  return Promise.race([
    new Promise(res => { const f = () => res(true); on(ws, "Page.loadEventFired", f); on(ws, "__load", f); }),
    new Promise(res => setTimeout(() => res(false), timeout))]);
}
async function shot(ws, name) {
  const r = await send(ws, "Page.captureScreenshot", { format: "png" });
  fs.writeFileSync(path.join(OUT, name + ".png"), Buffer.from(r.result.data, "base64"));
}
async function settle(ws, ms = 300) { await evaluate(ws, `new Promise(r=>setTimeout(r,${ms}))`); }

/* ---------------- page-side audit snippets ---------------- */
const AUDIT_JS = `(() => {
  const vis = e => { const det = e.closest('details:not([open])');
    if (det && !e.closest('summary')) return false;
    const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0'; };
  const name = e => (e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') ||
    (e.innerText || e.value || '').trim() || e.getAttribute('title') || '').trim();
  const btns = [...document.querySelectorAll('button, [role="button"]')].filter(vis);
  const links = [...document.querySelectorAll('a[href]')].filter(vis);
  const inputs = [...document.querySelectorAll('input,select,textarea')].filter(vis)
    .filter(i => !['hidden','submit','button'].includes(i.type));
  const labelled = i => i.id && document.querySelector('label[for="'+CSS.escape(i.id)+'"]')
    || i.closest('label') || i.getAttribute('aria-label') || i.getAttribute('aria-labelledby');
  const noLabel = inputs.filter(i => !labelled(i)).map(i => i.id || i.name || i.type);
  const placeholderOnly = inputs.filter(i => !labelled(i) && i.placeholder).length;
  const imgs = [...document.querySelectorAll('img')].filter(vis).filter(i => !i.hasAttribute('alt')).length;
  const svgNoLabel = [...document.querySelectorAll('svg[role="img"]')].filter(s => !s.getAttribute('aria-label') && !s.getAttribute('aria-labelledby')).length;
  const tables = [...document.querySelectorAll('table')].filter(vis).length;
  const thCount = [...document.querySelectorAll('th')].length;
  const de = document.documentElement;
  const overflowX = Math.max(0, de.scrollWidth - window.innerWidth);
  const offenders = [...document.querySelectorAll('body *')].filter(e => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && (r.right > window.innerWidth + 1 || r.left < -1);
  }).slice(0, 8).map(e => e.tagName + (e.id ? '#'+e.id : '') + '.' + String(e.className && e.className.baseVal === undefined ? e.className : '').split(' ')[0]);
  return { viewport: window.innerWidth,
    noNameButtons: btns.filter(b => !name(b)).map(b => b.id || (b.innerText||'').slice(0,24)),
    noNameLinks: links.filter(a => !name(a)).map(a => a.getAttribute('href')),
    inputsTotal: inputs.length, noLabel, placeholderOnly,
    imgsMissingAlt: imgs, svgMissingLabel: svgNoLabel,
    lang: document.documentElement.lang || null,
    tables, thCount, domNodes: document.querySelectorAll('*').length,
    overflowX, offenders,
    desktopNav: getComputedStyle(document.querySelector('.desktop-nav')).display,
    mobileNav: getComputedStyle(document.querySelector('.mobile-nav')).display };
})()`;

const CONTRAST_JS = `(() => {
  function lum(rgb){const m=rgb.match(/[\\d.]+/g).map(Number);const f=c=>{c/=255;return c<=0.03928?c/12.92:Math.pow((c+0.055)/1.055,2.4)};return 0.2126*f(m[0])+0.7152*f(m[1])+0.0722*f(m[2]);}
  function bgOf(e){let n=e;while(n&&n!==document.documentElement){const b=getComputedStyle(n).backgroundColor;if(b&&b!=='rgba(0, 0, 0, 0)'&&b!=='transparent')return b;n=n.parentElement;}return getComputedStyle(document.body).backgroundColor||'rgb(0,0,0)';}
  const els=[...document.querySelectorAll('p,span,td,th,h1,h2,h3,h4,small,strong,label,dt,dd,a,button,li')]
    .filter(e=>{const r=e.getBoundingClientRect();const s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none'&&e.innerText&&e.innerText.trim().length>1&&e.children.length===0}).slice(0,400);
  const bad=[];let checked=0;
  for(const e of els){const cs=getComputedStyle(e);if(cs.fontSize==='0px')continue;checked++;
    const L1=lum(cs.color),L2=lum(bgOf(e));const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
    const large=parseFloat(cs.fontSize)>=24||(parseFloat(cs.fontSize)>=18.66&&parseInt(cs.fontWeight)>=700);
    const need=large?3:4.5;
    if(ratio<need)bad.push({t:(e.innerText||'').trim().slice(0,40),ratio:+ratio.toFixed(2),need,color:cs.color,bg:bgOf(e),cls:String(e.className).slice(0,30)});}
  return {checked, failures:bad.slice(0,15), failureCount:bad.length};
})()`;

const OVERVIEW_STATE_JS = `(() => {
  const t = id => { const e = document.getElementById(id); return e ? e.textContent.trim().slice(0,60) : null; };
  return { indices: t('overview-indices'), breadth: t('overview-breadth'), tops: t('overview-tops'),
    sectors: t('overview-sectors'), api: t('api-status'), conn: t('connection'),
    health: t('market-health'), healthNote: t('market-health-note'), freshness: t('market-data-freshness'),
    liveStatus: t('live-status'), liveBadge: t('live-data-badge'),
    loadingLeft: [...document.querySelectorAll('[id^="overview-"]')].filter(e => /Loading/.test(e.textContent)).map(e => e.id),
    symbolCount: t('symbol-count') };
})()`;

/* ---------------- scenarios ---------------- */
const results = { started: new Date().toISOString(), head: currentHead(), scenarios: [] };
function rec(name, pass, metrics, notes = "") {
  results.scenarios.push({ name, pass, metrics, notes });
  console.log((pass ? "PASS" : "FAIL") + "  " + name + (notes ? "  — " + notes : ""));
}

async function main() {
  await new Promise(r => server.listen(0, "127.0.0.1", r));
  const port = server.address().port;
  const base = `http://127.0.0.1:${port}`;
  console.log("mock+static on " + base);
  if (process.argv.includes("--serve")) { console.log("SERVE_ONLY " + base); await new Promise(() => {}); }

  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "qa-chrome-"));
  chromeProc = spawn(CHROME, ["--headless=new", "--disable-gpu", "--hide-scrollbars",
    "--remote-debugging-port=0", "--user-data-dir=" + profile, "--no-first-run", "about:blank"],
    { stdio: "ignore" });
  // find devtools port
  let wsUrl = null;
  for (let i = 0; i < 100 && !wsUrl; i++) {
    await new Promise(r => setTimeout(r, 200));
    try {
      const f = path.join(profile, "DevToolsActivePort");
      if (fs.existsSync(f)) {
        const dp = +fs.readFileSync(f, "utf8").split("\n")[0];
        const list = await (await fetch(`http://127.0.0.1:${dp}/json/list`)).json();
        const page = list.find(t => t.type === "page");
        if (page) wsUrl = page.webSocketDebuggerUrl;
      }
    } catch {}
  }
  if (!wsUrl) { console.error("no CDP endpoint"); chromeProc.kill(); server.close(); process.exit(2); }
  const ws = await connect(wsUrl);
  await send(ws, "Page.enable"); await send(ws, "Runtime.enable"); await send(ws, "Log.enable");
  await send(ws, "Network.enable");
  const runtimeExceptions = [];
  const consoleErrors = [];
  on(ws, "Runtime.exceptionThrown", p => runtimeExceptions.push(p.exceptionDetails?.text || "exception"));
  on(ws, "Log.entryAdded", p => { if (p.entry.level === "error") consoleErrors.push(p.entry.text); });

  async function goto(width, height = 900, url = base + "/index.html") {
    await send(ws, "Emulation.setDeviceMetricsOverride",
      { width, height, deviceScaleFactor: 1, mobile: width < 500 });
    await send(ws, "Page.navigate", { url });
    await waitLoad(ws);
    // wait for overview cards to settle (ok or unavailable)
    for (let i = 0; i < 40; i++) {
      await settle(ws, 250);
      const s = await evaluate(ws, `document.getElementById('overview-indices') && !/Loading/.test(document.getElementById('overview-indices').textContent)`);
      if (s) break;
    }
    await settle(ws, 800);
  }
  async function controlSet(obj) {
    await fetch(base + "/__control", { method: "POST", body: JSON.stringify(obj) });
  }
  const state = () => evaluate(ws, OVERVIEW_STATE_JS);

  /* ===== 1. layout matrix ===== */
  for (const w of (QUICK ? [390, 1440] : WIDTHS)) {
    await controlSet({ delayMs: 0, delayFirst: {}, fail: null });
    await goto(w);
    const a = await evaluate(ws, AUDIT_JS);
    await shot(ws, `layout-${w}`);
    const pass = a.overflowX === 0;
    rec(`layout-${w}px`, pass, { overflowX: a.overflowX, offenders: a.offenders, domNodes: a.domNodes,
      desktopNav: a.desktopNav, mobileNav: a.mobileNav }, a.overflowX ? "horizontal overflow" : "");
  }

  /* ===== 2. accessibility ===== */
  await goto(1440);
  const a11y = await evaluate(ws, AUDIT_JS);
  const contrast = await evaluate(ws, CONTRAST_JS);
  await shot(ws, "a11y-desktop-1440");
  rec("a11y-dom-audit", a11y.noNameButtons.length === 0 && a11y.noNameLinks.length === 0 &&
    a11y.noLabel.length === 0 && a11y.imgsMissingAlt === 0 && a11y.svgMissingLabel === 0,
    { noNameButtons: a11y.noNameButtons.slice(0, 10), noNameButtonsCount: a11y.noNameButtons.length,
      noNameLinks: a11y.noNameLinks.slice(0, 10), noLabel: a11y.noLabel.slice(0, 15),
      inputsTotal: a11y.inputsTotal, placeholderOnly: a11y.placeholderOnly,
      imgsMissingAlt: a11y.imgsMissingAlt, svgMissingLabel: a11y.svgMissingLabel,
      lang: a11y.lang, tables: a11y.tables, thCount: a11y.thCount },
    "WCAG 4.1.2 name/role checks");
  rec("a11y-contrast", contrast.failureCount === 0,
    { checked: contrast.checked, failureCount: contrast.failureCount, failures: contrast.failures.slice(0, 8) },
    "WCAG 1.4.3 sampled text elements");

  // keyboard traversal
  await evaluate(ws, "document.body.focus(); 'ok'");
  const focusSeq = [];
  for (let i = 0; i < 25; i++) {
    await send(ws, "Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
    await send(ws, "Input.dispatchKeyEvent", { type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
    await settle(ws, 60);
    const f = await evaluate(ws, `(() => { const e = document.activeElement;
      if (!e || e === document.body) return 'BODY';
      const s = getComputedStyle(e);
      const outlined = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== 'none';
      // Chrome date/time inputs delegate focus into shadow segments; only count
      // a missing indicator while the element itself still matches :focus.
      const needsIndicator = e.matches(':focus') || e.matches(':focus-visible');
      return (e.tagName + (e.id ? '#'+e.id : '') + '|' + (e.innerText||e.value||'').trim().slice(0,30) + '|focusVisible:' + (needsIndicator ? outlined : 'n/a')); })()`);
    focusSeq.push(f);
  }
  const stuckBody = focusSeq.filter(f => f === "BODY").length;
  const noFocusStyle = focusSeq.filter(f => f.includes("focusVisible:false")).length;
  // The 25-step Tab sequence above does not reach every changed control type
  // (select / textarea / summary). Focus each visible one explicitly and
  // inspect its focus indicator while keyboard modality is active.
  const changedControls = await evaluate(ws, `(async () => {
    const out = {};
    for (const tag of ['select', 'textarea', 'summary']) {
      const els = [...document.querySelectorAll(tag)].filter(e => {
        const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
        return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
      });
      let fixture = null, fixtureRoot = null;
      if (els.length === 0) {
        fixture = document.createElement(tag);
        fixture.setAttribute('aria-label', 'qualification focus fixture ' + tag);
        if (tag === 'summary') {
          const details = document.createElement('details');
          details.open = true;
          details.appendChild(fixture);
          fixture.textContent = 'Keyboard focus fixture';
          document.body.appendChild(details);
          fixtureRoot = details;
        } else {
          fixture.style.cssText = 'position:fixed;left:4px;top:4px;width:180px;height:36px;z-index:2147483647;background:white;color:black';
          document.body.appendChild(fixture);
          fixtureRoot = fixture;
        }
        els.push(fixture);
      }
      let checked = 0, missing = 0, missingFocusVisible = 0;
      for (const e of els.slice(0, 3)) {
        e.focus();
        await new Promise(r => requestAnimationFrame(r));
        const s = getComputedStyle(e);
        const outlined = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== 'none';
        checked++;
        if (!outlined) missing++;
        if (e.matches(':focus') || e.matches(':focus-visible')) {
          if (!outlined) missingFocusVisible++;
        }
      }
      out[tag] = { present: els.length, checked, missingIndicator: missing,
        missingIndicatorWhileFocused: missingFocusVisible };
      if (fixtureRoot) fixtureRoot.remove();
    }
    return out;
  })()`);
  const changedChecked = Object.values(changedControls).reduce((a, c) => a + c.checked, 0);
  const changedMissing = Object.values(changedControls).reduce((a, c) => a + c.missingIndicator, 0);
  rec("a11y-keyboard-tab", stuckBody <= 2 && focusSeq.some(f => f !== "BODY") &&
    noFocusStyle === 0 && changedMissing === 0 && changedChecked > 0,
    { steps: focusSeq.length, stuckOnBody: stuckBody, withoutVisibleIndicator: noFocusStyle,
      changedControls, changedControlsChecked: changedChecked, changedControlsMissingIndicator: changedMissing,
      sequence: focusSeq }, "Tab traversal order + focus visibility (incl. select/textarea/summary)");

  // touch / mobile-nav interaction at 390px
  await goto(390, 844);
  const touch = await evaluate(ws, `(async () => {
    const link = document.querySelector('.mobile-nav a[href="#live"]');
    const r = link.getBoundingClientRect();
    const targetOK = r.height >= 40 && r.width >= 40;
    const y0 = window.scrollY;
    link.click();
    await new Promise(r2 => setTimeout(r2, 400));
    return { hash: location.hash, scrolled: window.scrollY > y0 || location.hash === '#live',
      targetHeight: Math.round(r.height), targetWidth: Math.round(r.width), targetOK };
  })()`);
  await shot(ws, "touch-mobile-390");
  rec("touch-mobile-nav", touch.targetOK && touch.hash === "#live",
    touch, "mobile bottom-nav target size >=40px and navigates");

  /* ===== 3. resilience ===== */
  const failModes = [
    ["http-500", { fail: { path: "*", code: 500 } }],
    ["http-502", { fail: { path: "*", code: 502 } }],
    ["http-503", { fail: { path: "*", code: 503 } }],
    ["http-429", { fail: { path: "*", code: 429 } }],
    ["malformed-json", { fail: { path: "/v1/live/market", mode: "malformed" } }],
    ["partial-json", { fail: { path: "/v1/live/market", mode: "partial" } }],
  ];
  for (const [name, ctl] of QUICK ? failModes.slice(0, 3) : failModes) {
    await controlSet({ delayMs: 0, delayFirst: {}, fail: null });
    await controlSet(ctl);
    await goto(1280, 900);
    const s = await state();
    const cardsUnavailable = ["indices", "breadth", "tops", "sectors"].every(k => s[k] === "Unavailable");
    const noLoading = s.loadingLeft.length === 0;
    const honest = s.health === "UNKNOWN" || /unavailable|failed|OFFLINE|DEGRADED/i.test(s.conn + " " + s.health + " " + (s.liveStatus || ""));
    await shot(ws, "resilience-" + name);
    rec("resilience-" + name, cardsUnavailable && noLoading && honest,
      { cards: [s.indices, s.breadth, s.tops, s.sectors], api: s.api, conn: (s.conn || "").slice(0, 80),
        health: s.health, liveStatus: (s.liveStatus || "").slice(0, 80), loadingLeft: s.loadingLeft },
      "failed/partial payloads must not leave Loading… or stale values");
  }
  await controlSet({ delayMs: 0, delayFirst: {}, fail: null });

  // API timeout: hang market-health (app.js 10s AbortSignal timeout)
  if (!QUICK) {
    await controlSet({ fail: { path: "/v1/market-health", mode: "hang" } });
    const t0 = Date.now();
    await send(ws, "Page.navigate", { url: base + "/index.html" }); await waitLoad(ws);
    await settle(ws, 11500);
    const s = await state();
    const elapsedMs = Date.now() - t0;
    const healthyOverview = [s.indices, s.breadth, s.tops, s.sectors]
      .every(value => typeof value === "string" && value !== "Unavailable" && !/Loading/i.test(value));
    const timeoutHandled = /market-health endpoint unavailable/i.test(s.healthNote || "");
    rec("resilience-api-timeout",
      s.health === "UNKNOWN" && s.freshness === "UNKNOWN" && timeoutHandled &&
      healthyOverview && s.loadingLeft.length === 0 && elapsedMs >= 10000,
      { health: s.health, healthNote: s.healthNote, freshness: s.freshness,
        healthyOverview, loadingLeft: s.loadingLeft, elapsedMs },
      "requires completed timeout handler, unavailable note, settled healthy overview requests and no Loading state");
    await controlSet({ fail: null });
  }

  // slow network: 1.5s latency on all API
  await controlSet({ delayMs: 1500 });
  const t1 = Date.now();
  await goto(1280, 900);
  const sSlow = await state();
  rec("resilience-slow-network", sSlow.indices !== "Unavailable" && !/Loading/.test(sSlow.indices || ""),
    { indices: (sSlow.indices || "").slice(0, 50), elapsedMs: Date.now() - t1 },
    "slow responses still render");
  await controlSet({ delayMs: 0 });

  // offline -> online recovery
  await send(ws, "Network.emulateNetworkConditions",
    { offline: true, latency: 0, downloadThroughput: 0, uploadThroughput: 0 });
  await goto(1280, 900);
  const sOff = await state();
  await shot(ws, "resilience-offline");
  await send(ws, "Network.emulateNetworkConditions",
    { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
  await goto(1280, 900);
  const sOn = await state();
  rec("resilience-offline-recovery", sOff.indices === "Unavailable" && sOn.indices !== "Unavailable",
    { offline: sOff.indices, online: (sOn.indices || "").slice(0, 40) },
    "offline must degrade honestly; reconnect must restore data");

  // stale response rejection (financial dashboard): first request slow, second fast
  await goto(1280, 900);
  await controlSet({ delayFirst: { "/v1/research/financial-overview": 2500 } });
  const staleRes = await evaluate(ws, `(async () => {
    const inp = document.getElementById('financial-symbol');
    const btn = document.getElementById('financial-run');
    inp.value = 'OLD'; btn.click();
    await new Promise(r => setTimeout(r, 150));
    inp.value = 'NEW'; btn.click();
    await new Promise(r => setTimeout(r, 3500));
    return document.getElementById('financial-status').textContent;
  })()`);
  rec("resilience-stale-response", /NEW/.test(staleRes) && !/OLD/.test(staleRes),
    { finalStatus: staleRes }, "superseded request must not overwrite newer result");
  await controlSet({ delayFirst: {} });

  // Verify endpoint fixtures preserve their distinct production response contracts.
  const fixtureContracts = await evaluate(ws, `(async () => {
    const [universe, financial, loaded] = await Promise.all([
      fetch('/v1/universe/symbols', {cache:'no-store'}).then(r => r.json()),
      fetch('/v1/research/financial-symbols', {cache:'no-store'}).then(r => r.json()),
      fetch('/v1/symbols', {cache:'no-store'}).then(r => r.json())
    ]);
    return {
      universe: Array.isArray(universe.symbols) && universe.symbols.length === universe.count &&
        universe.symbols.every(x => x && typeof x.symbol === 'string' && typeof x.price_history === 'string') &&
        universe.research_only === true && universe.production_eligible === false,
      financial: Array.isArray(financial.symbols) && financial.symbols.length === financial.symbol_count &&
        financial.symbols.every(x => x && typeof x.symbol === 'string' &&
          Object.hasOwn(x, 'review_status') && Number.isInteger(x.quarantined_metrics) &&
          Number.isInteger(x.prior_conflicts)) &&
        financial.research_only === true && financial.production_eligible === false,
      loaded: Array.isArray(loaded.symbols) && loaded.symbols.every(x => typeof x === 'string')
    };
  })()`);
  rec("qualification-fixture-response-contracts",
    fixtureContracts.universe && fixtureContracts.financial && fixtureContracts.loaded,
    fixtureContracts, "universe and financial symbols are object contracts; loaded symbols remain flat strings");

  // concurrent requests
  const conc = await evaluate(ws, `(async () => {
    const rs = await Promise.all([...Array(12)].map(() => fetch('/v1/symbols', {cache:'no-store'}).then(r => r.json())));
    return rs.every(r => Array.isArray(r.symbols) && r.symbols.length > 200 &&
      r.symbols.every(s => typeof s === 'string'));
  })()`);
  rec("resilience-concurrent-requests", conc === true, {}, "12 parallel API calls all resolve");

  // rapid navigation — keep errors from earlier scenarios; only inspect new ones
  const navErrStart = runtimeExceptions.length;
  for (let i = 0; i < 5; i++) { await send(ws, "Page.navigate", { url: base + "/index.html" }); await settle(ws, 120); }
  await waitLoad(ws); await settle(ws, 2500);
  const navErrors = runtimeExceptions.slice(navErrStart);
  rec("resilience-rapid-navigation", navErrors.length === 0,
    { pageErrors: navErrors.slice(0, 5), priorPageErrors: navErrStart }, "5 rapid reloads, no uncaught errors");

  /* ===== 4. performance ===== */
  await send(ws, "Page.addScriptToEvaluateOnNewDocument", { source: `
    window.__qa = { longtasks: [], resources: [] };
    try { new PerformanceObserver(l => { for (const e of l.getEntries()) window.__qa.longtasks.push(e.duration); }).observe({entryTypes:['longtask']}); } catch(e){}
    addEventListener('load', () => { window.__qa.resources = performance.getEntriesByType('resource').map(r => ({name:r.name.split('/').pop(), dur:Math.round(r.duration), size:r.transferSize})); });
  ` });
  await goto(1440, 900);
  const perf = await evaluate(ws, `(async () => {
    const nav = performance.getEntriesByType('navigation')[0] || {};
    const m = await new Promise(res => { // Performance.getMetrics via CDP not reachable here; use memory if available
      res({ jsHeap: performance.memory ? Math.round(performance.memory.usedJSHeapSize/1048576) : null });
    });
    return { dcl: Math.round(nav.domContentLoadedEventEnd||0), load: Math.round(nav.loadEventEnd||0),
      transfer: nav.transferSize, encoded: nav.encodedBodySize, decoded: nav.decodedBodySize,
      jsHeapMB: m.jsHeap, domNodes: document.querySelectorAll('*').length,
      longtasks: window.__qa ? window.__qa.longtasks : [],
      topResources: (window.__qa && window.__qa.resources || []).sort((a,b)=>b.dur-a.dur).slice(0,8),
      apiCalls: null };
  })()`);
  const stats = await (await fetch(base + "/__stats")).json();
  perf.apiRequests = stats.requests;
  perf.apiTotal = Object.values(stats.requests).reduce((a, b) => a + b, 0);
  rec("perf-initial-load", true, perf, "navigation timing + heap + longtasks + request inventory");

  // chart render performance + leak check
  if (!QUICK) {
    const chart = await evaluate(ws, `(async () => {
      const out = { loads: [], heapStart: null, heapEnd: null, svgNodes: 0 };
      const sym = document.getElementById('chart-symbol');
      const btn = document.getElementById('chart-load');
      sym.value = 'NABIL';
      for (let i = 0; i < 10; i++) {
        const t0 = performance.now();
        btn.click();
        await new Promise(res => { const iv = setInterval(() => {
          const st = document.getElementById('chart-status').textContent;
          if (/raw observed candles|unavailable|No historical|Invalid/i.test(st) || performance.now() - t0 > 12000) { clearInterval(iv); res(); }
        }, 100); });
        out.loads.push(Math.round(performance.now() - t0));
      }
      out.svgNodes = document.querySelectorAll('#price-chart *').length;
      return out;
    })()`);
    const heap = await evaluate(ws, `performance.memory ? Math.round(performance.memory.usedJSHeapSize/1048576) : null`);
    rec("perf-chart-render", chart.loads.every(t => t < 12000) && chart.svgNodes > 100,
      { loadMs: chart.loads, svgNodes: chart.svgNodes, heapAfterMB: heap },
      "10 chart loads of 400 synthetic candles; watch heap growth");
  }

  // PWA cache isolation: the control is only meaningful when a worker
  // actually controls this page and has populated the versioned app-shell cache.
  const pwa = await evaluate(ws, `(async () => {
    if (!('serviceWorker' in navigator) || !('caches' in window))
      return { supported: false, exercised: false, reason: 'service worker or Cache Storage unsupported' };
    let ready = false;
    try {
      await Promise.race([navigator.serviceWorker.ready, new Promise((_, reject) =>
        setTimeout(() => reject(new Error('service worker readiness timeout')), 7000))]);
      ready = true;
    } catch (e) { return { supported: true, exercised: false, reason: e.message }; }
    if (!navigator.serviceWorker.controller)
      return { supported: true, exercised: false, ready, controlled: false, reason: 'page has no controlling service worker' };
    const keys = await caches.keys();
    const shellKey = keys.find(k => /^nepse-shell-/.test(k));
    if (!shellKey)
      return { supported: true, exercised: false, ready, controlled: true, caches: keys, reason: 'versioned application shell cache missing' };
    const shell = await caches.open(shellKey);
    const entries = await shell.keys();
    const shellUrls = entries.map(r => new URL(r.url).pathname);
    const shellAssetsPresent = shellUrls.some(p => p.endsWith('/index.html')) &&
      shellUrls.some(p => p.endsWith('/styles.css'));
    const apiCached = [];
    for (const k of keys) { const cache = await caches.open(k); const reqs = await cache.keys();
      for (const r of reqs) if (r.url.includes('/v1/') || r.url.includes('/health')) apiCached.push(r.url); }
    return { supported: true, exercised: true, ready, controlled: true, caches: keys,
      shellKey, shellEntryCount: entries.length, shellAssetsPresent, apiCached };
  })()`);
  rec("pwa-cache-isolation",
    pwa.supported === true && pwa.exercised === true && pwa.ready === true &&
    pwa.controlled === true && pwa.shellAssetsPresent === true && pwa.apiCached.length === 0,
    pwa, "requires active controller + populated versioned shell cache + zero cached API responses");

  rec("uncaught-runtime-exceptions", runtimeExceptions.length === 0,
    { count: runtimeExceptions.length, exceptions: runtimeExceptions },
    "complete Runtime.exceptionThrown collection across every scenario");
  results.finished = new Date().toISOString();
  results.pageErrors = runtimeExceptions;
  results.runtimeExceptionCount = runtimeExceptions.length;
  results.consoleErrors = consoleErrors;
  results.consoleErrorCount = consoleErrors.length;
  fs.writeFileSync(path.join(OUT, "qualification-results.json"), JSON.stringify(results, null, 2));
  const fails = results.scenarios.filter(s => !s.pass);
  console.log(`\n${results.scenarios.length - fails.length}/${results.scenarios.length} scenarios passed; ${fails.length} failed`);
  if (runtimeExceptions.length) console.log("uncaught runtime exceptions:", runtimeExceptions);
  if (consoleErrors.length) console.log("console errors (separate from runtime exceptions):", consoleErrors.slice(0, 10));
  ws.close(); chromeProc.kill(); server.close();
  process.exit(fails.length ? 1 : 0);
}
main().catch(e => { console.error(e); try { chromeProc && chromeProc.kill(); } catch {} server.close(); process.exit(2); });
