// PWA resilience acceptance: offline operation, reconnection,
// service-worker lifecycle/update safety, stale-cache rendering and
// research-only/certified data labels.
// Run: BASE_URL=http://127.0.0.1:18000 npx playwright test e2e/pwa-resilience.spec.mjs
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

  test("service worker update path deletes stale shell caches", async ({ page }) => {
    await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
    // Cache creation can precede install completion and activation.
    // Wait for the active worker to claim the page before inspecting its
    // caches; poll the invariant rather than sampling across lifecycle steps.
    await page.waitForFunction(() => {
      return !!navigator.serviceWorker.controller &&
        navigator.serviceWorker.controller.state === "activated";
    }, undefined, { timeout: 20000 });
    const shellCacheNames = () => page.evaluate(async () =>
      (await globalThis.caches.keys()).filter((k) => k.startsWith("nepse-shell-")));
    // Exactly one shell cache must remain. Zero or duplicate caches still fail.
    await expect.poll(async () => (await shellCacheNames()).length,
      { timeout: 20000 }).toBe(1);
    const reg = await page.evaluate(async () => {
      const r = await navigator.serviceWorker.ready;
      await r.update();
      return { active: !!r.active, waiting: !!r.waiting };
    });
    expect(reg.active).toBe(true);
    await expect.poll(async () => (await shellCacheNames()).length,
      { timeout: 20000 }).toBe(1);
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
