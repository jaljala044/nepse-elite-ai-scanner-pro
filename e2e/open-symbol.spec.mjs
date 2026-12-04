// Regression: "Open symbol" must open the unified company profile for
// every candidate equity — including candidate_only symbols without
// certified price history (owner P0, NABIL navigation failure).
// Run: BASE_URL=http://127.0.0.1:18000 npx playwright test e2e/open-symbol.spec.mjs
import { test, expect } from "@playwright/test";

const BASE = process.env.BASE_URL || "http://127.0.0.1:18000";
const HEADERS = {
  "x-nepse-proxy-secret": process.env.NEPSE_PROXY_SECRET || "",
  "x-nepse-subject": "ci-reviewer",
};

test.describe("open symbol -> company profile", () => {
  test.use({ viewport: { width: 1440, height: 900 }, extraHTTPHeaders: HEADERS });

  async function universe(page) {
    const res = await page.request.get(`${BASE}/v1/universe/symbols`, { headers: HEADERS });
    expect(res.ok()).toBeTruthy();
    return (await res.json()).symbols || [];
  }

  async function openSymbol(page, symbol) {
    await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
    // Wait until the candidate universe has loaded into the search box.
    await expect(page.locator("#phase1-symbol-options option").first())
      .toBeAttached({ timeout: 30000 });
    await page.fill("#phase1-symbol-search", symbol);
    await page.locator(".phase1-search button[type=submit]").click();
  }

  test("candidate-only equity opens profile without certified history", async ({ page }) => {
    const symbols = await universe(page);
    const candidateOnly = symbols.find(s => s.price_history !== "loaded");
    test.skip(!candidateOnly, "no candidate-only symbol in this dataset");
    const sym = candidateOnly.symbol;
    await openSymbol(page, sym);
    const profile = page.locator("#company-profile");
    await expect(profile).toBeVisible({ timeout: 30000 });
    await expect(profile).toContainText(sym);
    // The per-symbol workspace must open with the same selected symbol.
    await expect(page.locator("#stock-details")).toBeVisible();
    await expect(page.locator("#sd-symbol")).toHaveText(sym);
    // Profile must render an honest state, not a fabricated quote:
    // either a live quote or an explicit unavailable reason.
    await expect(profile).toContainText(/LTP|No live quote|unavailable/i);
  });

  test("loaded equity opens profile and keeps chart path", async ({ page }) => {
    const symbols = await universe(page);
    const loaded = symbols.find(s => s.price_history === "loaded");
    test.skip(!loaded, "no loaded symbol in this dataset");
    const sym = loaded.symbol;
    await openSymbol(page, sym);
    const profile = page.locator("#company-profile");
    await expect(profile).toBeVisible({ timeout: 30000 });
    await expect(profile).toContainText(sym);
    // The per-symbol workspace must open without a recursive symbol hook.
    await expect(page.locator("#stock-details")).toBeVisible();
    await expect(page.locator("#sd-symbol")).toHaveText(sym);
    // Certified chart path still attempted for loaded symbols.
    await expect(page.locator("#chart-symbol")).toHaveValue(sym);
  });

  test("unknown symbol still refuses to fabricate", async ({ page }) => {
    await openSymbol(page, "ZZZNOSUCH");
    await expect(page.locator("#phase1-search-status"))
      .toContainText(/not found/i, { timeout: 10000 });
    await expect(page.locator("#company-profile")).toBeHidden();
  });
});
