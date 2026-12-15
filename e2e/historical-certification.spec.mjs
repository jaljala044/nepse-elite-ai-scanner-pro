import { test, expect } from "@playwright/test";

const base = process.env.BASE_URL || "http://127.0.0.1:18000";
const endpoint = "/v1/research/historical-certification";
test.use({
  extraHTTPHeaders: {
    "x-nepse-proxy-secret": process.env.NEPSE_PROXY_SECRET || "",
    "x-nepse-subject": "ci-reviewer",
  },
});

for (const width of [1440, 768, 390]) {
  test.describe(`historical certification at ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });

    test("renders the actual report with navigable provenance and no panel overflow", async ({ page }) => {
      const responsePromise = page.waitForResponse(response => new URL(response.url()).pathname === endpoint);
      await page.goto(`${base}/terminal#release-status`, { waitUntil: "domcontentloaded" });
      await page.getByRole("link", { name: "Historical certification evidence", exact: true }).click();
      await expect(page).toHaveURL(/#historical-certification$/);
      const response = await responsePromise;
      expect(response.status()).toBe(200);
      const report = await response.json();
      const panel = page.getByRole("region", { name: "Historical certification evidence" });
      const format = new Intl.NumberFormat("en");
      const valueFor = label => panel.locator("dt").filter({ hasText: label }).locator("xpath=following-sibling::dd[1]");
      await expect(valueFor(/^Raw OHLC with existing ledger attestation$/)).toHaveText(format.format(report.raw_ohlc_ledger_attested));
      await expect(valueFor(/^Volume unverified$/)).toHaveText(format.format(report.volume_unverified));
      await expect(valueFor(/^Owner verification$/)).toHaveText("Not reported");
      await expect(valueFor(/^Independent provider verification$/)).toHaveText("Not reported");
      await expect(valueFor(/^Supplied pending verification$/)).toHaveText(format.format(report.owner_dispositions.supplied_pending));
      await expect(valueFor(/^Possible repeats on hold$/)).toHaveText(format.format(report.owner_dispositions.repeat_holds));
      await expect(valueFor(/^Owner value conflicts on hold$/)).toHaveText(format.format(report.owner_dispositions.conflict_holds));
      await expect(valueFor(/^Owner no-trade assertions on hold$/)).toHaveText(format.format(report.owner_dispositions.no_trade_holds));
      await expect(valueFor(/^Official corroboration$/)).toHaveText(format.format(report.turnover.official_corroborated));
      await expect(valueFor(/^Conflicts$/)).toHaveText(format.format(report.turnover.conflicts));
      await expect(valueFor(/^Corporate action clearance unverified$/)).toHaveText(format.format(report.ca_unverified));
      await expect(valueFor(/^Point-in-time availability unverified$/)).toHaveText(format.format(report.pit_unverified));
      await expect(valueFor(/^Adjusted series unverified$/)).toHaveText(format.format(report.adjusted_series_unverified));
      await expect(valueFor(/^Diagnostic clear candidates$/)).toHaveText("0");
      await expect(valueFor(/^Restricted owner-approved turnover$/)).toHaveText("590");
      await expect(valueFor(/^Owner-selected Chukul$/)).toHaveText("1,044");
      await expect(valueFor(/^Unresolved in this policy register$/)).toHaveText("3,319");
      await expect(valueFor(/^Identity mismatches held$/)).toHaveText("2");
      await expect(valueFor(/^Owner policy CI$/)).toHaveText("FAILED");
      await expect(valueFor(/^Later owner closure files$/)).toHaveText("Unavailable");
      await expect(valueFor(/^Policy records independently certified$/)).toHaveText("0");
      await expect(valueFor(/^Policy records admitted$/)).toHaveText("0");
      await expect(valueFor(/^Admitted$/)).toHaveText("0");
      await expect(valueFor(/^Production$/)).toHaveText("HOLD");
      await expect(valueFor(/^Production AI$/)).toHaveText("DISABLED");
      await expect(valueFor(/^Production BUY$/)).toHaveText("DISABLED");
      await expect(panel.getByRole("link", { name: /Master-data diagnostic/ })).toHaveAttribute(
        "href", `https://github.com/${report.source.repository}/actions/runs/${report.source.workflow_run}`
      );
      expect(await panel.evaluate(node => node.scrollWidth <= node.clientWidth)).toBe(true);
    });
  });
}

test("shows an unavailable state without evidence counts on API failure", async ({ page }) => {
  await page.route(`**${endpoint}`, route => route.fulfill({ status: 503 }));
  await page.goto(`${base}/terminal#historical-certification`, { waitUntil: "domcontentloaded" });
  const panel = page.getByRole("region", { name: "Historical certification evidence" });
  await expect(panel.getByRole("status")).toHaveText("Historical certification evidence unavailable.");
  await expect(panel.locator("dd")).toHaveCount(0);
  await expect(panel.getByRole("link")).toHaveCount(0);
});


test("refresh requests fresh evidence and clears prior values on failure", async ({ page }) => {
  await page.goto(`${base}/terminal#historical-certification`, { waitUntil: "domcontentloaded" });
  const panel = page.getByRole("region", { name: "Historical certification evidence" });
  await expect(panel.getByRole("link", { name: /Master-data diagnostic/ })).toBeVisible();
  await page.route(`**${endpoint}`, route => route.fulfill({ status: 503 }));
  const response = page.waitForResponse(r => new URL(r.url()).pathname === endpoint);
  await panel.getByRole("button", { name: "Refresh certification evidence" }).click();
  expect((await response).status()).toBe(503);
  await expect(panel.getByRole("status")).toHaveText("Historical certification evidence unavailable.");
  await expect(panel.locator("dd")).toHaveCount(0);
  await expect(panel.getByRole("link")).toHaveCount(0);
  await expect(panel.getByRole("button", { name: "Refresh certification evidence" })).toBeEnabled();
});
