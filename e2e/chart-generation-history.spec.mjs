// FE16–FE25: chart history browser/network contract cases using synthetic responses.
// These tests validate UI behavior only; they do not substitute for authenticated NABIL staging proof.
import { test, expect } from "@playwright/test";

const BASE = process.env.BASE_URL || "http://127.0.0.1:18000";
const HEADERS = {
  "x-nepse-proxy-secret": process.env.NEPSE_PROXY_SECRET || "",
  "x-nepse-subject": "ci-reviewer",
};
const bars = [{
  date: "2026-11-30", open: 10, high: 12, low: 9, close: 11, volume: 100,
}];
const success = {
  schema: "nepse-generation-bound-research-history/1",
  mode: "research_only", status: "available", symbol: "NABIL",
  generation_id: "gh1-" + "a".repeat(64),
  release_id: "canonical-reviewed-rows-sha256:" + "b".repeat(64),
  bars,
  freshness: { status: "FRESH" },
  source_availability: { latest_source_available_at: "2026-11-30T10:00:00+00:00" },
};

async function openChart(page, response) {
  await page.route("**/v1/research/historical/NABIL", async route => {
    if (typeof response === "function") return response(route);
    await route.fulfill(response);
  });
  await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
  await page.locator("#chart-symbol").fill("NABIL");
  await page.locator("#chart-cutoff").fill("2026-11-30T23:59");
  await page.locator("#chart-load").click();
}

test.describe("generation-bound chart history FE16–FE25", () => {
  test.use({ extraHTTPHeaders: HEADERS, serviceWorkers: "block" });

  test("FE16 — successful generation renders raw candles and metadata", async ({ page }) => {
    await openChart(page, { status: 200, contentType: "application/json", body: JSON.stringify(success) });
    await expect(page.locator("#chart-status")).toContainText("freshness FRESH");
    await expect(page.locator("#chart-status")).toContainText("2026-11-30T10:00:00+00:00");
  });

  test("FE17 — expired/unauthenticated session fails closed on 401", async ({ page }) => {
    await openChart(page, { status: 401, contentType: "application/json", body: JSON.stringify({ detail: "unauthorized" }) });
    await expect(page.locator("#chart-status")).toHaveText("Authentication required");
  });

  test("FE18 — forbidden session fails closed on 403", async ({ page }) => {
    await openChart(page, { status: 403, contentType: "application/json", body: JSON.stringify({ detail: "forbidden" }) });
    await expect(page.locator("#chart-status")).toHaveText("Access denied");
  });

  test("FE19 — timed-out request does not render stale candles", async ({ page }) => {
    await openChart(page, async route => { await route.abort("timedout"); });
    await expect(page.locator("#chart-status")).toContainText(/Failed to fetch|NetworkError|timed out/i);
    await expect(page.locator("#price-chart")).toBeVisible();
  });

  test("FE20 — malformed JSON is rejected", async ({ page }) => {
    await openChart(page, { status: 200, contentType: "application/json", body: "{" });
    await expect(page.locator("#chart-status")).not.toContainText("raw reviewed candles");
  });

  test("FE21 — empty history is rejected", async ({ page }) => {
    await openChart(page, { status: 200, contentType: "application/json", body: JSON.stringify({ ...success, bars: [] }) });
    await expect(page.locator("#chart-status")).toHaveText("No reviewed history");
  });

  test("FE22 — stale source remains visibly labelled STALE", async ({ page }) => {
    await openChart(page, { status: 200, contentType: "application/json", body: JSON.stringify({ ...success, freshness: { status: "STALE" } }) });
    await expect(page.locator("#chart-status")).toContainText("freshness STALE");
  });

  test("FE23 — partial response is rejected rather than treated as a full generation", async ({ page }) => {
    await openChart(page, { status: 200, contentType: "application/json", body: JSON.stringify({ ...success, status: "partial" }) });
    await expect(page.locator("#chart-status")).toHaveText("Invalid generation-bound history envelope");
  });

  test("FE24 — unavailable evidence returns an honest unavailable state", async ({ page }) => {
    await openChart(page, { status: 503, contentType: "application/json", body: JSON.stringify({ detail: "unavailable" }) });
    await expect(page.locator("#chart-status")).toHaveText("Reviewed history unavailable");
  });

  test("FE25 — restricted candidate access is denied", async ({ page }) => {
    await openChart(page, { status: 403, contentType: "application/json", body: JSON.stringify({ detail: "restricted_candidate" }) });
    await expect(page.locator("#chart-status")).toHaveText("Access denied");
  });
});
