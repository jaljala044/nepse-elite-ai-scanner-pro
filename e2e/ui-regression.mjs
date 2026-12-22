/**
 * Browser/UI regression tests for the research terminal.
 *
 * Run:
 *   cd e2e && npm install && npx playwright install chromium && npm test
 *
 * The suite serves the built frontend (frontend/public-build) and intercepts
 * every /v1 call, so each UI state is deterministic and no live backend,
 * private data or paid service is required. It asserts that the terminal:
 *   - never renders private data or fabricated values when authentication,
 *     data or the API is unavailable;
 *   - surfaces the age of a stale research artifact instead of hiding it;
 *   - keeps AI recommendations and production rankings OFF.
 */
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const PUBLIC_ROOT = resolve(fileURLToPath(new URL("../frontend/public-build/", import.meta.url)));
const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
};

function startStaticServer() {
  const server = createServer(async (request, response) => {
    const pathname = new URL(request.url, "http://127.0.0.1").pathname;
    const relative = pathname === "/" ? "index.html" : pathname.replace(/^\/+/, "");
    const file = resolve(join(PUBLIC_ROOT, relative));
    if (!file.startsWith(PUBLIC_ROOT)) {
      response.writeHead(403).end("forbidden");
      return;
    }
    try {
      const body = await readFile(file);
      response.writeHead(200, { "content-type": MIME[extname(file)] ?? "application/octet-stream" });
      response.end(body);
    } catch {
      response.writeHead(404).end("not found");
    }
  });
  return new Promise((done) => server.listen(0, "127.0.0.1", () => done(server)));
}

async function waitForText(page, selector, substring, timeout = 8000) {
  const started = Date.now();
  let last = "";
  while (Date.now() - started < timeout) {
    last = (await page.locator(selector).first().textContent().catch(() => "")) ?? "";
    if (last.includes(substring)) return last;
    await page.waitForTimeout(100);
  }
  throw new Error(
    `timed out waiting for ${selector} to contain ${JSON.stringify(substring)} ` +
    `(last value ${JSON.stringify(last)})`,
  );
}

function json(status, body) {
  return { status, contentType: "application/json", body: JSON.stringify(body) };
}

async function routeApi(page, handlers) {
  // ``/health`` is public by contract (the auth gate exempts it and the
  // shell is served same-origin in production), so the harness must answer
  // it too; without this the terminal reports an OFFLINE API and the
  // connection-state assertions below can never be reached.
  await page.route("**/health", async (route) => {
    const reply = handlers["/health"] ?? json(200, { status: "ok", mode: "research_only" });
    await route.fulfill({ status: reply.status, contentType: "application/json", body: reply.body });
  });
  await page.route("**/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const handler = handlers[path];
    const reply = typeof handler === "function" ? await handler(route) : handler;
    if (!reply) {
      await route.fulfill(json(404, { detail: "Not Found" }));
      return;
    }
    // ``reply.body`` is already a JSON string from json(); fulfill it verbatim.
    await route.fulfill({
      status: reply.status,
      contentType: "application/json",
      body: reply.body,
    });
  });
}

const READINESS = {
  mode: "research_only",
  status: "research_only",
  candidate_equities: 281,
  canonical_reviewed_rows: 0,
  universe_available: true,
  independent_strategy_validation: false,
  production_recommendations_enabled: false,
  ai_recommendations_enabled: false,
  ranking_enabled: false,
  missing_evidence_policy: "UNKNOWN",
  modules: { market_structure: "research_only", ipda: "implemented_not_production_certified" },
};

const UNKNOWN_SCAN = {
  mode: "research_only",
  results: [{
    symbol: "NABIL",
    status: "unknown_result",
    result_bucket: "unknown_results",
    data_status: "UNKNOWN",
    ranking_eligible: false,
    buy_list_eligible: false,
    overall_rating: "NOT_RATED",
    signals: [],
    metrics: {},
    eligibility: { eligible: false, reasons: ["no_rows"] },
    horizon_actions: { t_plus_2: "UNKNOWN", swing: "UNKNOWN", positional: "UNKNOWN", investment: "UNKNOWN" },
  }],
  unknown_results: [],
  ranked_results: [],
  buy_candidates: [],
  out_of_scope_results: [],
  research_only_results: [],
};

let phase6Release = () => {};
const phase6A = {
  inFlight: "slow",
  gate: new Promise((resolve) => { phase6Release = resolve; }),
  release() { phase6Release(); },
};
const phase6B = { inFlight: "ok" };

const CASES = [
  {
    name: "authentication: signed-out surfaces stay empty and say so",
    handlers: {
      "/v1/research/readiness": json(401, { detail: "Authentication required" }),
      "/v1/symbols": json(401, { detail: "Authentication required" }),
      "/v1/portfolios": json(401, { detail: "Authentication required" }),
    },
    async check(page) {
      await waitForText(page, "#connection", "research readiness is unavailable");
      await waitForText(page, "#equities", "\u2014");
      await page.locator("#portfolio-refresh").click();
      await waitForText(page, "#portfolio-status", "Private session unavailable");
      await waitForText(page, "#ai", "OFF");
      await waitForText(page, "#ranking", "OFF");
    },
  },
  {
    name: "missing data: empty symbol catalogue and UNKNOWN scan outcome",
    handlers: {
      "/v1/research/readiness": json(200, READINESS),
      "/v1/symbols": json(200, { symbols: [], count: 0, candidate_universe_count: 281, universe_status: "unavailable" }),
      "/v1/scan": json(200, UNKNOWN_SCAN),
    },
    async check(page) {
      await waitForText(page, "#connection", "Research API connected");
      await waitForText(page, "#symbol-count", "0 loaded symbols");
      await waitForText(page, "#equities", "281");
      await page.locator("#scan-run").click();
      await waitForText(page, "#scan-status", "Scan complete.");
      await waitForText(page, "#scan-status", "Rankings and recommendations are disabled.");
      await waitForText(page, "#ai", "OFF");
      await waitForText(page, "#ranking", "OFF");
    },
  },
  {
    name: "stale data: the research artifact age is disclosed, scores are not",
    handlers: {
      "/v1/research/readiness": json(200, READINESS),
      "/v1/symbols": json(200, { symbols: ["NABIL"], count: 1, candidate_universe_count: 281, universe_status: "available" }),
      "/v1/research/unified-coverage": json(200, {
        status: "archive_research_only",
        production_eligible: false,
        independent_validation: false,
        summary: { as_of: "2025-01-01", symbols: 281, production_eligible: false },
        rows: [{ symbol: "NABIL", as_of: "2025-01-01", contiguous_observed_rows: 12, trend_status: "UNKNOWN", action: "UNKNOWN" }],
      }),
    },
    async check(page) {
      const status = await waitForText(page, "#unified-status", "as of 2025-01-01");
      if (!status.includes("no production scores or recommendations")) {
        throw new Error(`stale artifact status hid its production posture: ${status}`);
      }
    },
  },
  {
    name: "API errors: failures render as unavailable, never as values",
    handlers: {
      "/v1/research/readiness": json(500, { detail: "Internal Server Error" }),
      "/v1/symbols": json(500, { detail: "Internal Server Error" }),
      "/v1/scan": json(500, { detail: "Internal Server Error" }),
      "/v1/research/reliability": json(500, { detail: "Internal Server Error" }),
      "/v1/research/unified-coverage": json(500, { detail: "Internal Server Error" }),
    },
    async check(page) {
      await waitForText(page, "#connection", "research readiness is unavailable");
      await page.locator("#scan-run").click();
      await waitForText(page, "#scan-status", "Scan unavailable. HTTP 500");
      await waitForText(page, "#reliability-results", "UNKNOWN \u2014 reliability evidence unavailable.");
      await waitForText(page, "#unified-status", "UNKNOWN \u2014 research artifact unavailable or invalid.");
    },
  },
  {
    name: "session expiry: previously rendered private data is cleared on 401",
    handlers: {
      "/v1/research/readiness": json(200, READINESS),
      "/v1/portfolios": json(401, { detail: "Authentication required" }),
    },
    async check(page) {
      await waitForText(page, "#portfolio-status", "Private session unavailable");
      await page.evaluate(() => {
        document.getElementById("portfolio-name").textContent = "ALICE-SECRET-BOOK";
        document.getElementById("portfolio-positions").textContent = "NABIL 10 100.00";
        document.getElementById("portfolio-entry").hidden = false;
        localStorage.setItem("unrelated", "keep");
      });
      await page.locator("#portfolio-refresh").click();
      await waitForText(page, "#portfolio-status", "Private session unavailable");
      const state = await page.evaluate(() => ({
        body: document.body.innerText,
        name: document.getElementById("portfolio-name").textContent,
        positions: document.getElementById("portfolio-positions").textContent,
        prefs: JSON.stringify({ ...localStorage }),
      }));
      if (state.body.includes("ALICE-SECRET-BOOK") || state.body.includes("NABIL 10")) {
        throw new Error("stale private data survived an expired session");
      }
      if (state.name !== "No portfolio selected" || state.positions.trim() !== "") {
        throw new Error(`private view was not cleared: ${JSON.stringify(state)}`);
      }
      if (state.prefs.includes("ALICE-SECRET-BOOK")) {
        throw new Error("private data was written to localStorage");
      }
    },
  },
  {
    name: "offline: shell renders without private values and caches no API response",
    handlers: {
      "/v1/research/readiness": json(200, READINESS),
      "/v1/symbols": json(200, { symbols: ["NABIL"], count: 1, candidate_universe_count: 281, universe_status: "available" }),
      "/v1/portfolios": json(401, { detail: "Authentication required" }),
    },
    async check(page, context) {
      await waitForText(page, "#portfolio-status", "Private session unavailable");
      await page.evaluate(() => {
        document.getElementById("portfolio-name").textContent = "ALICE-SECRET-BOOK";
      });
      await page.evaluate(() => navigator.serviceWorker?.ready);
      await page.reload({ waitUntil: "domcontentloaded" });
      await context.setOffline(true);
      let navigated = true;
      try {
        await page.reload({ waitUntil: "domcontentloaded" });
      } catch {
        navigated = false;
      }
      const state = await page.evaluate(async () => {
        const urls = [];
        for (const key of await caches.keys()) {
          const cache = await caches.open(key);
          for (const request of await cache.keys()) urls.push(request.url);
        }
        return { body: document.body.innerText, urls };
      });
      await context.setOffline(false);
      const manifestStart = await page.evaluate(async () => {
        const response = await fetch("./manifest.webmanifest");
        return (await response.json()).start_url;
      });
      const apiCached = state.urls.filter((url) => url.includes("/v1/") || url.includes("/health"));
      if (manifestStart !== "/terminal/") {
        throw new Error(`manifest start_url changed: ${manifestStart}`);
      }
      if (!navigated) throw new Error("offline shell did not load");
      if (apiCached.length) throw new Error(`API responses entered Cache Storage: ${apiCached}`);
      if (state.body.includes("ALICE-SECRET-BOOK")) {
        throw new Error("offline shell exposed a previously rendered private value");
      }
    },
  },
  {
    name: "account switch: an in-flight private response cannot repopulate cleared state",
    handlers: {
      "/v1/portfolios": async () => {
        if (phase6A.inFlight === "slow") {
          await phase6A.gate;
          return json(200, { portfolios: [{ id: "p1", name: "ALICE-SECRET-BOOK" }] });
        }
        return json(401, { detail: "Authentication required" });
      },
      "/v1/portfolios/p1": json(200, { id: "p1", name: "ALICE-SECRET-BOOK" }),
      "/v1/portfolios/p1/positions": json(200, { positions: [] }),
      "/v1/portfolios/p1/transactions": json(200, { transactions: [] }),
      "/v1/portfolios/p1/preferences": json(200, { preferences: [] }),
      "/v1/portfolios/p1/dashboard": json(200, { totals: {}, concentration: {} }),
      "/v1/portfolios/p1/alerts": json(200, { alerts: [] }),
      "/v1/portfolios/p1/notification-preferences": json(200, { preferences: [] }),
    },
    async check(page) {
      await waitForText(page, "#portfolio-status", "Loading private portfolio data");
      // The session changes while the first request is still in flight: a
      // refresh now returns 401 and clears the private view.
      phase6A.inFlight = "denied";
      await page.locator("#portfolio-refresh").click();
      await waitForText(page, "#portfolio-status", "Private session unavailable");
      // Release the old success response; it must be discarded, not rendered.
      phase6A.release();
      await page.waitForTimeout(500);
      const state = await page.evaluate(() => ({
        body: document.body.innerText,
        name: document.getElementById("portfolio-name").textContent,
      }));
      if (state.body.includes("ALICE-SECRET-BOOK") || state.name.includes("ALICE")) {
        throw new Error("an in-flight response repopulated cleared private state");
      }
      await waitForText(page, "#portfolio-status", "Private session unavailable");
    },
  },
  {
    name: "back/forward: private values do not survive pagehide or BFCache restore",
    handlers: {
      "/v1/portfolios": async () => phase6B.inFlight === "denied"
        ? json(401, { detail: "Authentication required" })
        : json(200, { portfolios: [{ id: "p1", name: "ALICE-SECRET-BOOK" }] }),
      "/v1/portfolios/p1": json(200, { id: "p1", name: "ALICE-SECRET-BOOK" }),
      "/v1/portfolios/p1/positions": json(200, { positions: [] }),
      "/v1/portfolios/p1/transactions": json(200, { transactions: [] }),
      "/v1/portfolios/p1/preferences": json(200, { preferences: [] }),
      "/v1/portfolios/p1/dashboard": json(200, { totals: {}, concentration: {} }),
      "/v1/portfolios/p1/alerts": json(200, { alerts: [] }),
      "/v1/portfolios/p1/notification-preferences": json(200, { preferences: [] }),
    },
    async check(page) {
      await waitForText(page, "#portfolio-name", "ALICE-SECRET-BOOK");
      await page.goto("about:blank");
      phase6B.inFlight = "denied";
      await page.goBack();
      await waitForText(page, "#portfolio-status", "Private session unavailable");
      const body = await page.evaluate(() => document.body.innerText);
      if (body.includes("ALICE-SECRET-BOOK")) {
        throw new Error("BFCache restoration exposed a private account value");
      }
      const name = await page.locator("#portfolio-name").textContent();
      if (name.includes("ALICE")) throw new Error(`private name survived: ${name}`);
    },
  },
  {
    name: "hold posture: AI and production ranking remain OFF with data present",
    handlers: {
      "/v1/research/readiness": json(200, READINESS),
      "/v1/symbols": json(200, { symbols: ["NABIL", "ADBL"], count: 2, candidate_universe_count: 281, universe_status: "available" }),
    },
    async check(page) {
      await waitForText(page, "#symbol-count", "2 loaded symbols");
      await waitForText(page, "#ai", "OFF");
      await waitForText(page, "#ranking", "OFF");
      await waitForText(page, "#production", "Disabled");
    },
  },
];

async function main() {
  const server = await startStaticServer();
  const origin = `http://127.0.0.1:${server.address().port}/`;
  const browser = await chromium.launch();
  const failures = [];
  try {
    for (const testCase of CASES) {
      const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
      const page = await context.newPage();
      const pageErrors = [];
      page.on("pageerror", (error) => pageErrors.push(String(error)));
      try {
        await routeApi(page, testCase.handlers);
        await page.goto(origin, { waitUntil: "domcontentloaded" });
        await testCase.check(page, context);
        if (pageErrors.length) throw new Error(`page errors: ${pageErrors.join(" | ")}`);
        console.log(`PASS  ${testCase.name}`);
      } catch (error) {
        failures.push({ name: testCase.name, error: error.message });
        console.log(`FAIL  ${testCase.name}\n      ${error.message}`);
      } finally {
        await context.close();
      }
    }
  } finally {
    await browser.close();
    server.close();
  }
  if (failures.length) {
    console.log(`\n${failures.length}/${CASES.length} UI regression cases failed.`);
    process.exit(1);
  }
  console.log(`\n${CASES.length}/${CASES.length} UI regression cases passed.`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
