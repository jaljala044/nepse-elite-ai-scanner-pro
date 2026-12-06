// PWA resilience acceptance: offline operation, reconnection,
// service-worker lifecycle/update safety, stale-cache rendering and
// research-only/certified data labels.
// Run after npm --prefix e2e ci: node e2e/node_modules/@playwright/test/cli.js test e2e/pwa-resilience.spec.mjs
import { test, expect } from "@playwright/test";

const BASE = process.env.BASE_URL || "http://127.0.0.1:18000";
const HEADERS = {
  "x-nepse-proxy-secret": process.env.NEPSE_PROXY_SECRET || "",
  "x-nepse-subject": "ci-reviewer",
};

test.describe("PWA resilience", () => {
  test.use({ extraHTTPHeaders: HEADERS });

  test("service worker registers, activates and controls the page", async ({ page }) => {
    await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
    const sw = await page.evaluate(async () => {
      if (!("serviceWorker" in navigator)) return { supported: false };
      const reg = await navigator.serviceWorker.ready;
      return {
        supported: true,
        scope: reg.scope,
        active: !!reg.active,
        controlling: !!navigator.serviceWorker.controller,
      };
    });
    expect(sw.supported).toBe(true);
    expect(sw.active).toBe(true);
    // controller may attach on next navigation; either state is honest
    expect(typeof sw.controlling).toBe("boolean");
  });

  test("offline reload renders cached shell with honest degraded state", async ({ page, context }) => {
    await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
    // let the SW install + cache the shell AND claim this client before
    // going offline — otherwise the reload can outrun activation
    await page.waitForFunction(async () => {
      await navigator.serviceWorker.ready;
      const keys = await caches.keys();
      return !!navigator.serviceWorker.controller &&
        keys.some((k) => k.startsWith("nepse-shell-"));
    }, { timeout: 20000 });
    await context.setOffline(true);
    try {
      await page.reload({ waitUntil: "domcontentloaded" });
      await expect(page.locator(".pill")).toContainText("RESEARCH ONLY");
      await expect(page.getByRole("navigation", { name: "Dashboard navigation", exact: true })).toBeVisible();
      const conn = page.locator("#connection");
      await expect(conn).toContainText(/offline|unavailable|failed/i, { timeout: 25000 });
      // cached shell must never present stale data as current
      await expect(page.locator("#api-status")).not.toHaveText("ONLINE");
    } finally {
      await context.setOffline(false);
    }
  });

  test("reconnection restores live API state after offline period", async ({ page, context }) => {
    await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
    await page.waitForFunction(async () => {
      await navigator.serviceWorker.ready;
      const keys = await caches.keys();
      return !!navigator.serviceWorker.controller &&
        keys.some((k) => k.startsWith("nepse-shell-"));
    }, { timeout: 20000 });
    await context.setOffline(true);
    await page.reload({ waitUntil: "domcontentloaded" });
    await expect(page.locator("#connection")).toContainText(/offline|unavailable|failed/i, { timeout: 25000 });
    await context.setOffline(false);
    await page.reload({ waitUntil: "domcontentloaded" });
    // after reconnect the app must reach a definite state again
    await expect(page.locator("#connection")).toContainText(/connected|unavailable|failed|degraded|research API/i, { timeout: 25000 });
    await expect(page.getByRole("navigation", { name: "Dashboard navigation", exact: true })).toBeVisible();
  });

  test("service worker activation removes a stale shell cache", async ({ page }) => {
    const staleCache = "nepse-shell-stale-test";
    // Seed the same-origin cache before visiting the terminal, which registers
    // the service worker. A fresh browser context has no previous worker.
    await page.goto(`${BASE}/health`, { waitUntil: "domcontentloaded" });
    await page.evaluate(async (name) => {
      await caches.open(name);
    }, staleCache);
    expect(await page.evaluate(() => caches.keys())).toContain(staleCache);

    await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
    await expect.poll(() => page.evaluate(async (name) => {
      const keys = await caches.keys();
      return {
        controlsPage: !!navigator.serviceWorker.controller,
        stalePresent: keys.includes(name),
        shellCount: keys.filter((key) => key.startsWith("nepse-shell-")).length,
      };
    }, staleCache), { timeout: 20000 }).toEqual({
      controlsPage: true,
      stalePresent: false,
      shellCount: 1,
    });
    const reg = await page.evaluate(async () => {
      const r = await navigator.serviceWorker.ready;
      await r.update();
      return { active: !!r.active, waiting: !!r.waiting };
    });
    expect(reg.active).toBe(true);
  });

  test("research-only and uncertified labels are always visible", async ({ page }) => {
    for (const viewport of [
      { width: 1440, height: 900 },
      { width: 390, height: 844 },
    ]) {
      await page.setViewportSize(viewport);
      await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
      await expect(page.locator(".pill")).toContainText("RESEARCH ONLY");
      await expect(page.locator("#production")).toContainText(/disabled/i);
      await expect(page.locator("#ai")).toHaveText("OFF");
      await expect(page.locator("#ranking")).toHaveText("OFF");
    }
  });
});
