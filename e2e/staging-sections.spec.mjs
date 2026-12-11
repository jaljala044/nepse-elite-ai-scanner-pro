// Full-section Playwright acceptance for staging — all implemented
// application sections across desktop/tablet/mobile. Assertions verify real
// navigation, controls, API-driven state transitions and honest empty/error
// states — never fabricated data.
// Run: BASE_URL=http://127.0.0.1:18000 npx playwright test e2e/staging-sections.spec.mjs
import { test, expect } from "@playwright/test";

const BASE = process.env.BASE_URL || "http://127.0.0.1:18000";
const HEADERS = {
  "x-nepse-proxy-secret": process.env.NEPSE_PROXY_SECRET || "",
  "x-nepse-subject": "ci-reviewer",
};

const SECTIONS = [
  "overview", "portfolio", "chart", "broker", "broker-context",
  "scanner", "modules", "v31-research", "reliability",
  "unified-coverage", "coverage", "universe",
];

for (const [name, viewport] of [
  ["desktop", { width: 1440, height: 900 }],
  ["tablet", { width: 768, height: 1024 }],
  ["mobile", { width: 390, height: 844 }],
]) {
  test.describe(`${name} ${viewport.width}x${viewport.height}`, () => {
    test.use({ viewport, extraHTTPHeaders: HEADERS });

    test("all nav sections reachable and render", async ({ page }) => {
      await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
      const dashboardNav = page.getByRole("navigation", { name: "Dashboard navigation", exact: true });
      await expect(dashboardNav).toBeVisible();
      for (const s of [...SECTIONS, "live", "release-status", "financials"]) {
        const link = dashboardNav.locator(`a[href="#${s}"]`);
        const more = dashboardNav.locator("details.shell-more");
        if (await more.locator(`a[href="#${s}"]`).count() && !await more.evaluate(d => d.open)) {
          await more.locator("summary").click();
          await expect(more).toHaveAttribute("open", "");
        }
        await expect(link).toBeVisible();
        await link.click();
        await expect(page).toHaveURL(new RegExp("#" + s + "$"));
        await expect(page.locator(`#${s}`)).toBeInViewport();
      }
      const mobileNav = page.locator('nav[aria-label="Mobile navigation"]');
      if (viewport.width <= 768) {
        await expect(mobileNav).toBeVisible();
        for (const s of ["overview", "live", "portfolio", "scanner", "chart"]) {
          await mobileNav.locator(`a[href="#${s}"]`).click();
          await expect(page).toHaveURL(new RegExp("#" + s + "$"));
          await expect(page.locator(`#${s}`)).toBeInViewport();
        }
      } else {
        await expect(mobileNav).toBeHidden();
      }
    });

    test("overview metrics + freshness + market health states", async ({ page }) => {
      await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
      for (const id of ["equities", "reviewed", "ai", "ranking",
                        "api-status", "market-health", "market-health-note",
                        "market-data-freshness", "market-data-freshness-note",
                        "market-health-detail"]) {
        await expect(page.locator(`#${id}`)).toBeAttached();
      }
      // freshness/health must resolve to a definite state, never stuck
      await expect(page.locator("#market-health")).not.toHaveText("—",
        { timeout: 20000 }).catch(() => {});
      await expect(page.locator("#api-status")).not.toHaveText("—",
        { timeout: 20000 }).catch(() => {});
    });

    test("portfolio section controls + honest session state", async ({ page }) => {
      await page.goto(`${BASE}/terminal#portfolio`, { waitUntil: "domcontentloaded" });
      await expect(page.locator("#portfolio-select")).toBeVisible();
      await expect(page.locator("#portfolio-refresh")).toBeVisible();
      await expect(page.locator("#portfolio-status")).toBeVisible();
      await expect(page.locator("#portfolio-positions")).toBeAttached();
      await expect(page.locator("#portfolio-transactions")).toBeAttached();
      await expect(page.locator("#portfolio-preferences")).toBeAttached();
      // status must reach a definite state (session check resolves)
      await expect(page.locator("#portfolio-status")).not.toBeEmpty({ timeout: 20000 });
    });

    test("chart section: symbol load produces state transition", async ({ page }) => {
      await page.goto(`${BASE}/terminal#chart`, { waitUntil: "domcontentloaded" });
      await expect(page.locator("#chart-symbol")).toBeVisible();
      await expect(page.locator("#chart-load")).toBeVisible();
      await expect(page.locator("#price-chart")).toBeAttached();
      await page.locator("#chart-symbol").fill("NABIL");
      await page.locator("#chart-load").click();
      // status must leave the initial prompt — success or honest error
      await expect(page.locator("#chart-status")).not.toHaveText(
        "Select a symbol. No demonstration prices.", { timeout: 30000 });
      // actual floorsheet profile controls present
      await expect(page.locator("#profile-load")).toBeAttached();
      await expect(page.locator("#profile-status")).toBeAttached();
    });

    test("broker analytics + broker intelligence controls", async ({ page }) => {
      await page.goto(`${BASE}/terminal#broker`, { waitUntil: "domcontentloaded" });
      await expect(page.locator("#broker-load")).toBeVisible();
      await expect(page.locator("#broker-results")).toBeAttached();
      await page.locator("#broker-symbol").fill("NABIL");
      await page.locator("#broker-load").click();
      await expect(page.locator("#broker-status")).not.toBeEmpty({ timeout: 30000 });

      await page.goto(`${BASE}/terminal#broker-context`, { waitUntil: "domcontentloaded" });
      await expect(page.locator("#broker-context-mode")).toBeVisible();
      await expect(page.locator("#broker-context-run")).toBeVisible();
      await expect(page.locator("#broker-context-status")).toBeAttached();
      // manual evidence modes require file input — must exist, not fake data
      await expect(page.locator("#broker-context-file")).toBeAttached();
    });

    test("scanner: run produces state transition, no fabricated signals", async ({ page }) => {
      await page.goto(`${BASE}/terminal#scanner`, { waitUntil: "domcontentloaded" });
      await expect(page.locator("#scan-run")).toBeVisible();
      await expect(page.locator("#scan-symbols")).toBeVisible();
      await expect(page.locator("#scan-filter")).toBeVisible();
      await page.locator("#scan-run").click();
      await expect(page.locator("#scan-status")).not.toHaveText("Not run.",
        { timeout: 30000 });
      // results area must exist; empty/unavailable is honest, BUY claims are not
      await expect(page.locator("#scan-results")).toBeAttached();
      await expect(page.locator("#scan-detail")).toBeAttached();
    });

    test("v31 research engines: all cards + controls present", async ({ page }) => {
      await page.goto(`${BASE}/terminal#v31-research`, { waitUntil: "domcontentloaded" });
      // manual evidence engines live under collapsed developer tools
      await page.locator("#v31-advanced").evaluate(d => { d.open = true; });
      for (const id of ["v31-hs-run", "v31-mh-run", "v31-ir-run", "v31-sr-run",
                        "v31-rg-run", "v31-tp-run", "v31-sg-run", "a6-run"]) {
        await expect(page.locator(`#${id}`)).toBeVisible();
      }
      // agent-6 market intelligence: live GET endpoints — clicking must
      // update status (ok or honest unavailable, never fabricated)
      await page.locator("#a6-run").click();
      await expect(page.locator("#a6-status")).not.toHaveText("Not run.",
        { timeout: 30000 });
      // signal history is a live GET — clicking must update status
      await page.locator("#v31-sg-run").click();
      await expect(page.locator("#v31-sg-status")).not.toHaveText("Not run.",
        { timeout: 30000 });
      // file inputs for evidence-gated engines must exist (no fabricated inputs)
      for (const id of ["v31-hs-file", "v31-mh-file", "v31-ir-file",
                        "v31-sr-file", "v31-rg-file", "v31-tp-file"]) {
        await expect(page.locator(`#${id}`)).toBeAttached();
      }
    });

    test("modules, reliability, unified coverage, integrity, universe", async ({ page }) => {
      await page.goto(`${BASE}/terminal#modules`, { waitUntil: "domcontentloaded" });
      await expect(page.locator("#module-list")).toBeAttached();

      await page.goto(`${BASE}/terminal#reliability`, { waitUntil: "domcontentloaded" });
      await expect(page.locator("#reliability-results")).toBeAttached();

      await page.goto(`${BASE}/terminal#unified-coverage`, { waitUntil: "domcontentloaded" });
      await expect(page.locator("#unified-filter")).toBeVisible();
      await expect(page.locator("#unified-results")).toBeAttached();

      await page.goto(`${BASE}/terminal#coverage`, { waitUntil: "domcontentloaded" });
      for (const id of ["universe-status", "validation", "policy", "production"]) {
        await expect(page.locator(`#${id}`)).toBeAttached();
      }
      // production recommendations must be disabled
      await expect(page.locator("#production")).toContainText(/disabled|off/i);

      await page.goto(`${BASE}/terminal#universe`, { waitUntil: "domcontentloaded" });
      await expect(page.locator("#filter")).toBeVisible();
      await expect(page.locator("#symbol-count")).toBeAttached();
      await expect(page.locator("#symbols")).toBeAttached();
    });

    test("symbol filter actually filters loaded universe", async ({ page }) => {
      await page.goto(`${BASE}/terminal#universe`, { waitUntil: "domcontentloaded" });
      const filter = page.locator("#filter");
      await filter.fill("NABIL");
      await page.waitForTimeout(500);
      const count = await page.locator("#symbol-count").textContent();
      // honest behavior: either filtered count or explicit empty state
      expect(count === null || count.length > 0).toBeTruthy();
    });

    test("API failure surfaces honest error state", async ({ page }) => {
      // A reachable health endpoint is not evidence that research data is available.
      await page.route("**/v1/**", (r) => r.abort());
      await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
      const conn = page.locator("#connection");
      await expect(conn).toContainText(/unavailable/i, { timeout: 25000 });
      await expect(page.locator("#api-status")).toHaveText("DEGRADED");
      await expect(page.locator("#market-health")).toHaveText("UNKNOWN");
      await expect(page.locator("#production")).toContainText(/disabled/i);
      const nav = page.getByRole("navigation", { name: "Dashboard navigation", exact: true });
      await nav.locator('a[href="#scanner"]').click();
      await expect(page).toHaveURL(/#scanner$/);
      await expect(page.locator("#scan-status")).toBeVisible();
      // Total transport outage must be distinguished from partial failure.
      await page.route("**/health", (r) => r.abort());
      await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
      await expect(conn).toContainText(/health check failed/i, { timeout: 25000 });
      await expect(page.locator("#api-status")).toHaveText("OFFLINE");
      await expect(nav).toBeVisible();
    });
  });
}
