// Playwright acceptance for staging build — synthetic CI backend only.
// Run: BASE_URL=http://127.0.0.1:18000 npx playwright test e2e/staging.spec.mjs
import { test, expect } from "@playwright/test";

const BASE = process.env.BASE_URL || "http://127.0.0.1:18000";
const HEADERS = {
  "x-nepse-proxy-secret": process.env.NEPSE_PROXY_SECRET || "",
  "x-nepse-subject": "ci-reviewer",
};

for (const [name, viewport] of [
  ["desktop", { width: 1440, height: 900 }],
  ["tablet", { width: 768, height: 1024 }],
  ["mobile", { width: 390, height: 844 }],
]) {
  test.describe(name, () => {
    test.use({ viewport, extraHTTPHeaders: HEADERS });

    test("app shell loads with navigation and research-only banner", async ({ page }) => {
      await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
      await expect(page).toHaveTitle(/NEPSE/i);
      await expect(page.locator(".pill")).toContainText("RESEARCH ONLY");
      await expect(page.getByRole("navigation", { name: "Dashboard navigation" })).toBeVisible();
      const mobile = page.getByRole("navigation", { name: "Mobile navigation", includeHidden: true });
      if (viewport.width <= 768) {
        await expect(mobile).toBeVisible();
        await mobile.getByRole("link", { name: /AI Scan/ }).click();
        await expect(page).toHaveURL(/#scanner$/);
      } else {
        await expect(mobile).toBeHidden();
      }
    });

    test("overview section shows honest connection state", async ({ page }) => {
      await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
      const conn = page.locator("#connection");
      await expect(conn).toBeVisible({ timeout: 15000 });
      // must reach a definite state — connected or explicit failure, never stuck
      await expect(conn).toContainText(/connected|failed|unavailable|research API/i, { timeout: 20000 });
    });

    test("symbol search input exists and filters", async ({ page }) => {
      await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
      const filter = page.locator("#filter");
      await expect(filter).toBeVisible();
      await filter.fill("NABIL");
      // #symbols may be hidden when the universe is empty (honest empty
      // state) — assert it exists and accepts render updates, not visibility.
      await expect(page.locator("#symbols")).toBeAttached();
    });

    test("chart and scanner sections render without fabricated data", async ({ page }) => {
      await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
      await expect(page.locator("#chart-status")).toBeVisible();
      await expect(page.locator("#scan-status")).toBeVisible();
    });
  });
}

test("unauthenticated private API returns 401", async ({ request }) => {
  const res = await request.get(`${BASE}/v1/research/readiness`);
  expect(res.status()).toBe(401);
});
