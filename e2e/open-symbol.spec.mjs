// Synthetic browser regression: candidate navigation, separate chart, stale responses.
// No fixture prices or identities are live market evidence.
import { test, expect } from "@playwright/test";
const BASE=process.env.BASE_URL||"http://127.0.0.1:18000";
const HEADERS={"x-nepse-proxy-secret":process.env.NEPSE_PROXY_SECRET||"","x-nepse-subject":"ci-reviewer"};
const entries=[{symbol:"NABIL",name:"Nabil fixture",price_history:"candidate_only"},{symbol:"ADBL",name:"ADBL fixture",price_history:"candidate_only"}];
for(const viewport of [{width:1440,height:900},{width:390,height:844}]){
  test.describe("company details "+viewport.width,()=>{
    test.use({viewport,extraHTTPHeaders:HEADERS,serviceWorkers:"block"});
    test.beforeEach(async ({page})=>{
      await page.route("**/v1/universe/symbols",r=>r.fulfill({json:{symbols:entries}}));
      await page.route("**/v1/live/quote/*",r=>{
        const symbol=r.request().url().split("/").at(-1);
        return r.fulfill({json:{symbol,intraday:{status:"ok",ltp:55,high:56,low:54,open:null},freshness:{last_updated:"fixture"}}});
      });
      await page.route("**/v1/research/financial-overview?*",r=>{
        const symbol=new URL(r.request().url()).searchParams.get("symbol");
        return r.fulfill({json:{symbol,production_eligible:false,fundamentals:{status:"OK",metrics:{eps:12}},valuation:{status:"OK",metrics:{pe_ratio:10}}}});
      });
      await page.route("**/v1/scan",r=>{
        const body=r.request().postDataJSON();
        return r.fulfill({json:{results:(body?.symbols||[]).map(symbol=>({symbol,horizon_actions:{swing:"UNKNOWN"}}))}});
      });
      await page.route("**/v1/live/floorsheet/*",r=>r.fulfill({json:{status:"unavailable",reason:"fixture"}}));
      await page.route("**/v1/research/historical/*",async r=>{
        const url=new URL(r.request().url()),symbol=url.pathname.split("/").at(-1);
        if(symbol==="NABIL")await new Promise(resolve=>setTimeout(resolve,250));
        const close=symbol==="NABIL"?"105":"205";
        try {await r.fulfill({json:{symbol,status:"RESEARCH_ONLY",generation_id:url.searchParams.get("generation_id"),
          release_id:url.searchParams.get("release_id"),research_only:true,certified:false,admitted_records:0,
          data_class:"research_candidate",production_promotion_allowed:false,restrictions:[],
          missing_sessions_in_range:[],missing_session_count:0,withheld_by_reason:{},
          rows:[{date:"2025-01-01",open:close,high:close,low:close,close,volume:"100",
            data_class:"research_candidate",eligibility_status:"RESEARCH_ONLY",price_basis:"raw",
            adjusted:false,restriction_flags:[],provenance:{}}]}});}
        catch(e){if(!/closed|intercept|aborted|Target/i.test(String(e)))throw e;}
      });
      await page.goto(BASE+"/terminal",{waitUntil:"domcontentloaded"});
      await expect(page.locator("#phase1-symbol-options option")).toHaveCount(2);
    });
    async function open(page,symbol){
      await page.locator("#phase1-symbol-search").fill(symbol);
      await page.locator(".phase1-search button[type=submit]").click();
      await expect(page.locator("#sd-symbol")).toHaveText(symbol);
    }
    async function loadHistory(page,symbol){
      await page.locator("#sd-history-cutoff").fill("2025-01-01");
      await page.locator("#sd-history-generation").fill("gen-fixture");
      await page.locator("#sd-history-release").fill("rel-fixture");
      await page.locator("#sd-history-load").click();
      await expect(page.locator("#sd-chart-status")).toContainText(symbol+" · 1 generation-bound observations");
    }
    test("candidate profile and chart use matching evidence",async ({page})=>{
      await open(page,"NABIL");
      await expect(page.locator("#company-profile")).toBeVisible();
      await expect(page.locator("#company-profile")).toContainText("EPS");
      await expect(page.locator("#company-profile")).toContainText("12");
      await expect(page.locator("#company-profile")).toContainText("O —");
      await expect(page.locator("#sd-candidate-summary")).toContainText("No historical observations loaded.");
      await page.getByRole("tab",{name:"Chart",exact:true}).click();
      await loadHistory(page,"NABIL");
      await expect(page.locator("#sd-chart-container svg")).toBeVisible();
      await expect(page.locator("#sd-chart-container [data-date] title")).toContainText("C 105");
      await expect(page.locator("#sd-chart-status")).toContainText("UNCERTIFIED");
      await page.getByRole("tab",{name:"Financials",exact:true}).click();
      await expect(page.getByRole("button",{name:"Open financial evidence for symbol"})).toBeVisible();
    });
    test("actual archived candle endpoint renders and refuses 1m",async ({page})=>{
      await open(page,"NABIL");
      await page.getByRole("tab",{name:"Chart",exact:true}).click();
      await page.locator("#sd-intraday-load").click();
      await expect(page.locator("#sd-intraday-status")).toContainText("RESEARCH ONLY / UNCERTIFIED",{timeout:20000});
      await expect(page.locator("#sd-intraday-chart svg")).toBeVisible();
      await expect(page.locator("#sd-intraday-status")).toContainText("2026-11-27");
      await page.locator("#sd-intraday-interval").selectOption("1m");
      await page.locator("#sd-intraday-load").click();
      await expect(page.locator("#sd-intraday-status")).toContainText("unsupported_interval");
      await expect(page.locator("#sd-intraday-chart svg")).toHaveCount(0);
    });
    test("rapid symbol switch cannot display previous chart",async ({page})=>{
      await open(page,"NABIL");
      await page.getByRole("tab",{name:"Chart",exact:true}).click();
      await page.locator("#sd-history-cutoff").fill("2025-01-01");
      await page.locator("#sd-history-generation").fill("gen-fixture");
      await page.locator("#sd-history-release").fill("rel-fixture");
      await page.locator("#sd-history-load").click();
      await open(page,"ADBL");
      await page.getByRole("tab",{name:"Chart",exact:true}).click();
      await loadHistory(page,"ADBL");
      await expect(page.locator("#sd-candidate-summary")).toContainText("ADBL · 1 generation-bound observations");
      await expect(page.locator("#sd-chart-container [data-date] title")).toContainText("C 205");
      await page.waitForTimeout(400);
      await expect(page.locator("#sd-chart-status")).toContainText("ADBL");
      await expect(page.locator("#sd-chart-container [data-date] title")).toContainText("C 205");
    });
    test("unknown candidate refuses to fabricate a profile",async ({page})=>{
      await page.locator("#phase1-symbol-search").fill("ZZZNOSUCH");
      await page.locator(".phase1-search button[type=submit]").click();
      await expect(page.locator("#phase1-search-status")).toContainText(/not found/i);
      await expect(page.locator("#stock-details")).toBeHidden();
    });
  });
}
