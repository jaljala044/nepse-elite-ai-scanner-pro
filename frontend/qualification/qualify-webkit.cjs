/* WebKit frontend qualification harness (Playwright WebKit, no Mac admin).
 * Run:  NEPSE_PLAYWRIGHT=<dir with playwright> node frontend/qualification/qualify-webkit.cjs
 * Reuses the synthetic mock/static server from qualify.cjs (--serve); no real
 * market data, admitted_records=0 fixtures only.
 * Hosted path: GitHub Actions ubuntu-latest + `npx playwright install --with-deps webkit`
 * (free for public repositories; needs no macOS administrator rights).
 * Local smoke override: NEPSE_PW_BROWSER=chromium NEPSE_PW_CHANNEL=chrome for a non-WebKit sanity run.
 */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { spawn, execFileSync } = require("node:child_process");

const HERE = __dirname;
const OUT = path.join(HERE, "results", "webkit");
function currentHead() {
  return execFileSync("git", ["rev-parse", "HEAD"], {
    cwd: path.resolve(__dirname, "..", ".."), encoding: "utf8",
    stdio: ["ignore", "pipe", "ignore"]
  }).trim();
}
fs.mkdirSync(OUT, { recursive: true });
const PW_DIR = process.env.NEPSE_PLAYWRIGHT || path.resolve(HERE, "..", "..");
const pw = require(require.resolve("playwright", { paths: [PW_DIR, process.cwd()] }));
const USE_CHROMIUM = process.env.NEPSE_PW_BROWSER === "chromium";
const browserType = USE_CHROMIUM ? pw.chromium : pw.webkit;
const launchOpts = process.env.NEPSE_PW_CHANNEL ? { channel: process.env.NEPSE_PW_CHANNEL } : {};
const WIDTHS = [320, 390, 768, 1024, 1440];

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
  const imgs = [...document.querySelectorAll('img')].filter(vis).filter(i => !i.hasAttribute('alt')).length;
  const svgNoLabel = [...document.querySelectorAll('svg[role="img"]')].filter(s => !s.getAttribute('aria-label') && !s.getAttribute('aria-labelledby')).length;
  const de = document.documentElement;
  return { viewport: window.innerWidth,
    noNameButtons: btns.filter(b => !name(b)).length,
    noNameLinks: links.filter(a => !name(a)).length,
    inputsTotal: inputs.length, noLabel,
    imgsMissingAlt: imgs, svgMissingLabel: svgNoLabel,
    lang: document.documentElement.lang || null,
    overflowX: Math.max(0, de.scrollWidth - window.innerWidth),
    scrollbars: window.innerWidth - de.clientWidth,
    offenders: [...document.querySelectorAll('body *')].filter(e => {
      const r = e.getBoundingClientRect();
      if (!(r.width > 0 && (r.right > window.innerWidth + 1 || r.left < -1))) return false;
      for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) {
        if (/(auto|scroll|hidden|clip)/.test(getComputedStyle(p).overflowX)) return false;
      }
      return true;
    }).slice(0, 8).map(e => { const r = e.getBoundingClientRect();
      return e.tagName + (e.id ? '#'+e.id : '') + (e.className && typeof e.className === 'string' && e.className ? '.' + e.className.split(' ')[0] : '') + '@' + Math.round(r.left) + '-' + Math.round(r.right); }),
    domNodes: document.querySelectorAll('*').length,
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
    if(ratio<need)bad.push({t:(e.innerText||'').trim().slice(0,40),ratio:+ratio.toFixed(2),need});}
  return {checked, failures:bad.slice(0,10), failureCount:bad.length};
})()`;

const STATE_JS = `(() => {
  const t = id => { const e = document.getElementById(id); return e ? e.textContent.trim().slice(0,60) : null; };
  return { indices: t('overview-indices'), breadth: t('overview-breadth'), tops: t('overview-tops'),
    sectors: t('overview-sectors'), api: t('api-status'), conn: t('connection'),
    health: t('market-health'), healthNote: t('market-health-note'), freshness: t('market-data-freshness'),
    liveStatus: t('live-status'),
    loadingLeft: [...document.querySelectorAll('[id^="overview-"]')].filter(e => /Loading/.test(e.textContent)).map(e => e.id) };
})()`;

const FOCUS_CONTROLS_JS = `(async () => {
  const out = {};
  for (const tag of ['select', 'textarea', 'summary']) {
    const els = [...document.querySelectorAll(tag)].filter(e => {
      const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
      return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
    });
    let fixture = null, fixtureRoot = null;
    if (tag === 'textarea' && els.length === 0) {
      fixture = document.createElement('textarea');
      fixture.setAttribute('aria-label', 'qualification focus fixture textarea');
      fixture.style.cssText = 'position:fixed;left:4px;top:4px;width:180px;height:36px;z-index:2147483647;background:white;color:black';
      document.body.appendChild(fixture);
      fixtureRoot = fixture;
      els.push(fixture);
    }
    let checked = 0, missing = 0;
    for (const e of els.slice(0, 3)) {
      e.focus();
      await new Promise(r => requestAnimationFrame(r));
      const s = getComputedStyle(e);
      const outlined = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== 'none';
      checked++; if (!outlined) missing++;
    }
    out[tag] = { present: els.length, checked, missingIndicator: missing, fixtureInjected: !!fixture };
    if (fixtureRoot) fixtureRoot.remove();
  }
  return out;
})()`;

const results = { browser: USE_CHROMIUM ? "chromium" : "webkit", started: new Date().toISOString(), head: currentHead(), scenarios: [] };
function rec(name, pass, metrics, notes = "") {
  results.scenarios.push({ name, pass, metrics, notes });
  console.log((pass ? "PASS" : "FAIL") + "  " + name + (notes ? "  — " + notes : ""));
}

function startServer() {
  return new Promise((resolve, reject) => {
    const proc = spawn(process.execPath, [path.join(HERE, "qualify.cjs"), "--serve"], { stdio: ["ignore", "pipe", "pipe"] });
    let buf = "";
    const timer = setTimeout(() => reject(new Error("mock server did not start")), 15000);
    proc.stdout.on("data", d => {
      buf += d.toString();
      const m = buf.match(/SERVE_ONLY (http:\/\/[^\s]+)/);
      if (m) { clearTimeout(timer); resolve({ proc, base: m[1] }); }
    });
    proc.stderr.on("data", d => process.stderr.write(d));
    proc.on("exit", c => { if (!/SERVE_ONLY/.test(buf)) { clearTimeout(timer); reject(new Error("mock server exited " + c)); } });
  });
}

async function controlSet(base, obj) {
  await fetch(base + "/__control", { method: "POST", body: JSON.stringify(obj) });
}

async function settlePage(page) {
  for (let i = 0; i < 40; i++) {
    await page.waitForTimeout(250);
    const ready = await page.evaluate(() => document.getElementById("overview-indices") &&
      !/Loading/.test(document.getElementById("overview-indices").textContent)).catch(() => false);
    if (ready) break;
  }
  await page.waitForTimeout(700);
}

async function main() {
  const { proc, base } = await startServer();
  let browser;
  try {
    browser = await browserType.launch(launchOpts);
  } catch (e) {
    console.error("browser launch failed: " + e.message);
    proc.kill();
    process.exit(2);
  }
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const pageErrors = [];
  page.on("pageerror", e => pageErrors.push(String(e.message || e)));

  async function goto(width, height = 900) {
    await page.setViewportSize({ width, height });
    await page.goto(base + "/index.html", { waitUntil: "load", timeout: 30000 });
    await settlePage(page);
  }

  try {
    /* layout matrix */
    const layout = {};
    for (const w of WIDTHS) {
      await controlSet(base, { delayMs: 0, delayFirst: {}, fail: null });
      await goto(w);
      const a = await page.evaluate(AUDIT_JS);
      layout[w] = a;
      if (w === 320 || w === 1440) await page.screenshot({ path: path.join(OUT, `layout-${w}.png`) });
      rec(`webkit-layout-${w}px`, a.overflowX === 0, { overflowX: a.overflowX, scrollbars: a.scrollbars,
        offenders: a.offenders, domNodes: a.domNodes,
        desktopNav: a.desktopNav, mobileNav: a.mobileNav }, a.overflowX ? "horizontal overflow" : "");
    }

    /* accessibility */
    await goto(1440);
    const a11y = await page.evaluate(AUDIT_JS);
    const fixtureContracts = await page.evaluate(async () => {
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
    });
    rec("webkit-fixture-response-contracts",
      fixtureContracts.universe && fixtureContracts.financial && fixtureContracts.loaded,
      fixtureContracts, "candidate universe and financial symbols use object contracts; loaded symbols stay flat strings");
    const contrast = await page.evaluate(CONTRAST_JS);
    await page.screenshot({ path: path.join(OUT, "a11y-desktop-1440.png") });
    rec("webkit-a11y-dom-audit", a11y.noNameButtons === 0 && a11y.noNameLinks === 0 &&
      a11y.noLabel.length === 0 && a11y.imgsMissingAlt === 0 && a11y.svgMissingLabel === 0,
      { noNameButtons: a11y.noNameButtons, noNameLinks: a11y.noNameLinks, noLabel: a11y.noLabel,
        inputsTotal: a11y.inputsTotal, imgsMissingAlt: a11y.imgsMissingAlt,
        svgMissingLabel: a11y.svgMissingLabel, lang: a11y.lang }, "WCAG 4.1.2 name/role checks");
    rec("webkit-a11y-contrast", contrast.failureCount === 0,
      { checked: contrast.checked, failureCount: contrast.failureCount, failures: contrast.failures },
      "WCAG 1.4.3 sampled text elements");

    /* keyboard: Tab traversal and changed control types */
    await page.evaluate(() => { document.body.focus(); });
    const focusSeq = [];
    for (let i = 0; i < 25; i++) {
      await page.keyboard.press("Tab");
      await page.waitForTimeout(50);
      focusSeq.push(await page.evaluate(() => {
        const e = document.activeElement;
        if (!e || e === document.body) return "BODY";
        const s = getComputedStyle(e);
        const outlined = (s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== "none";
        const needs = e.matches(":focus") || e.matches(":focus-visible");
        const nativeDate = e.matches('input[type="date"]');
        return e.tagName + (e.id ? "#" + e.id : "") + "|focusVisible:" + (needs ? (outlined ? "true" : (nativeDate ? "ua-date" : "false")) : "n/a");
      }));
    }
    const stuckBody = focusSeq.filter(f => f === "BODY").length;
    const noFocusStyle = focusSeq.filter(f => f.includes("focusVisible:false")).length;
    const nativeDateStops = focusSeq.filter(f => f.includes("focusVisible:ua-date")).length;
    const controls = await page.evaluate(FOCUS_CONTROLS_JS);
    const controlsChecked = Object.values(controls).reduce((a, c) => a + c.checked, 0);
    const controlsMissing = Object.values(controls).reduce((a, c) => a + c.missingIndicator, 0);
    const controlsExercised = ['select', 'textarea', 'summary'].every(tag => controls[tag]?.checked > 0);
    rec("webkit-a11y-keyboard-focus", stuckBody <= 2 && focusSeq.some(f => f !== "BODY") &&
      noFocusStyle === 0 && controlsMissing === 0 && controlsExercised,
      { steps: focusSeq.length, stuckOnBody: stuckBody, withoutVisibleIndicator: noFocusStyle,
        nativeDateSegmentStops: nativeDateStops,
        changedControls: controls, changedControlsChecked: controlsChecked,
        changedControlsMissingIndicator: controlsMissing, changedControlTypesExercised: controlsExercised, sequence: focusSeq },
      "Tab traversal + focus visibility (incl. select/textarea/summary)");

    /* resilience: HTTP 500, malformed JSON, offline (the errors below are synthetic) */
    await controlSet(base, { fail: { path: "*", code: 500 } });
    await goto(1280);
    const s500 = await page.evaluate(STATE_JS);
    rec("webkit-resilience-http-500",
      ["indices", "breadth", "tops", "sectors"].every(k => s500[k] === "Unavailable") &&
      s500.loadingLeft.length === 0 && /UNKNOWN|OFFLINE|DEGRADED/i.test(String(s500.health) + " " + String(s500.conn)),
      { cards: [s500.indices, s500.breadth, s500.tops, s500.sectors], health: s500.health,
        conn: (s500.conn || "").slice(0, 80), loadingLeft: s500.loadingLeft },
      "failed payloads must not leave Loading… or stale values");

    await controlSet(base, { fail: { path: "/v1/live/market", mode: "malformed" } });
    await goto(1280);
    const sMal = await page.evaluate(STATE_JS);
    rec("webkit-resilience-malformed-json",
      sMal.indices === "Unavailable" && sMal.loadingLeft.length === 0,
      { indices: sMal.indices, loadingLeft: sMal.loadingLeft }, "malformed payload rejected fail-closed");
    await controlSet(base, { fail: null });

    await context.setOffline(true);
    await page.goto(base + "/index.html", { waitUntil: "load", timeout: 30000 }).catch(() => {});
    await page.waitForTimeout(1500);
    const sOff = await page.evaluate(STATE_JS).catch(() => null);
    await context.setOffline(false);
    await goto(1280);
    const sOn = await page.evaluate(STATE_JS);
    rec("webkit-resilience-offline-recovery",
      sOff !== null && sOff.indices === "Unavailable" && sOn.indices !== "Unavailable",
      { offline: sOff && sOff.indices, online: (sOn.indices || "").slice(0, 40) },
      "offline must degrade honestly; reconnect must restore data");

    /* PWA cache isolation */
    const pwa = await page.evaluate(async () => {
      if (!("serviceWorker" in navigator) || !("caches" in window))
        return { supported: false, exercised: false, reason: "service worker or Cache Storage unsupported" };
      let ready = false;
      try {
        await Promise.race([navigator.serviceWorker.ready, new Promise((_, reject) =>
          setTimeout(() => reject(new Error("service worker readiness timeout")), 7000))]);
        ready = true;
      } catch (e) { return { supported: true, exercised: false, reason: e.message }; }
      if (!navigator.serviceWorker.controller)
        return { supported: true, exercised: false, ready, controlled: false, reason: "page has no controlling service worker" };
      const keys = await caches.keys();
      const shellKey = keys.find(k => /^nepse-shell-/.test(k));
      if (!shellKey)
        return { supported: true, exercised: false, ready, controlled: true, caches: keys, reason: "versioned application shell cache missing" };
      const shell = await caches.open(shellKey);
      const entries = await shell.keys();
      const shellUrls = entries.map(r => new URL(r.url).pathname);
      const shellAssetsPresent = shellUrls.some(p => p.endsWith("/index.html")) &&
        shellUrls.some(p => p.endsWith("/styles.css"));
      const apiCached = [];
      for (const k of keys) { const cache = await caches.open(k); const reqs = await cache.keys();
        for (const r of reqs) if (r.url.includes("/v1/") || r.url.includes("/health")) apiCached.push(r.url); }
      return { supported: true, exercised: true, ready, controlled: true, caches: keys,
        shellKey, shellEntryCount: entries.length, shellAssetsPresent, apiCached };
    });
    rec("webkit-pwa-cache-isolation",
      pwa.supported === true && pwa.exercised === true && pwa.ready === true &&
      pwa.controlled === true && pwa.shellAssetsPresent === true && pwa.apiCached.length === 0,
      pwa, "requires active controller + populated versioned shell cache + zero cached API responses");

    const unexpected = [...pageErrors];
    rec("webkit-no-uncaught-errors", unexpected.length === 0,
      { totalUncaughtPageExceptions: unexpected.length, unexpectedErrors: unexpected },
      "all uncaught page exceptions across every scenario must be absent");
  } finally {
    await browser.close().catch(() => {});
    proc.kill();
  }

  results.finished = new Date().toISOString();
  fs.writeFileSync(path.join(OUT, "qualification-results.json"), JSON.stringify(results, null, 2));
  const fails = results.scenarios.filter(s => !s.pass);
  console.log(`\n${results.scenarios.length - fails.length}/${results.scenarios.length} WebKit scenarios passed; ${fails.length} failed`);
  process.exit(fails.length ? 1 : 0);
}

main().catch(e => { console.error(e); process.exit(2); });
