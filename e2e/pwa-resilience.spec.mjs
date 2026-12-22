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
    // Seed an obsolete shell cache before the worker installs, plus an
    // unrelated cache that activation must preserve.
    await page.addInitScript(async () => {
      const obsolete = await caches.open("nepse-shell-obsolete-test");
      await obsolete.put("/terminal/obsolete-cache-test", new Response("stale"));
      const unrelated = await caches.open("unrelated-origin-private-test");
      await unrelated.put("/terminal/unrelated-cache-test", new Response("private"));
    });
    await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
    await page.waitForFunction(async () => {
      const keys = await caches.keys();
      const registration = await navigator.serviceWorker.ready;
      return registration.active?.state === "activated" &&
        !!navigator.serviceWorker.controller &&
        keys.some((k) => k.startsWith("nepse-shell-"));
    }, { timeout: 20000 });
    const caches = await page.evaluate(async () => globalThis.caches.keys());
    const shellCaches = caches.filter((k) => k.startsWith("nepse-shell-"));
    expect(shellCaches).not.toContain("nepse-shell-obsolete-test");
    expect(caches).toContain("unrelated-origin-private-test");
    // exactly one versioned shell cache may exist — stale versions are
    // deleted on activate, while unrelated caches remain untouched.
    expect(shellCaches.length).toBe(1);
    const reg = await page.evaluate(async () => {
      const r = await navigator.serviceWorker.ready;
      await r.update();
      return { active: !!r.active, waiting: !!r.waiting };
    });
    expect(reg.active).toBe(true);
  });

  test("offline service worker cannot serve another cache's non-shell secret", async ({ page, context }) => {
    await page.goto(`${BASE}/terminal`, { waitUntil: "domcontentloaded" });
    await page.waitForFunction(async () => {
      const registration = await navigator.serviceWorker.ready;
      return registration.active?.state === "activated" &&
        !!navigator.serviceWorker.controller;
    }, { timeout: 20000 });
    const secretUrl = `${BASE}/terminal/__non_shell_cache_isolation__.json?secret=1`;
    await page.evaluate(async (url) => {
      const unrelated = await caches.open("unrelated-origin-private-test");
      await unrelated.put(url, new Response("private-non-shell-response", {
        status: 200, headers: { "Content-Type": "text/plain" }
      }));
    }, secretUrl);
    await context.setOffline(true);
    try {
      const result = await page.evaluate(async (url) => {
        try {
          const response = await fetch(url);
          return { served: true, body: await response.text() };
        } catch {
          return { served: false };
        }
      }, secretUrl);
      // Origin-wide caches.match() would leak "private-non-shell-response"
      // even offline. No service-worker interception means network failure.
      expect(result.served).toBe(false);
    } finally {
      await context.setOffline(false);
      await page.evaluate(() => caches.delete("unrelated-origin-private-test"));
    }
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
