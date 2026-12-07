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
        return r.fulfill({json:{
          mode:"research_only",
          results:(body?.symbols||[]).map(symbol=>({
            symbol,result_bucket:"research_only",data_status:"UNKNOWN",
            horizon_actions:{
              t_plus_2:"UNKNOWN",swing:"UNKNOWN",positional:"UNKNOWN",investment:"UNKNOWN"
            },
            market_structure:{bias:"unavailable"}
          }))
        }});
      });
      await page.route("**/v1/broker/summary/NABIL?*",r=>{
        const url=new URL(r.request().url());
        return r.fulfill({json:{
          status:"research_only",symbol:"NABIL",
          start:url.searchParams.get("start"),end:url.searchParams.get("end"),
          brokers:[],top3_gross_share_pct:0
        }});
      });
      await page.route("**/v1/live/floorsheet/NABIL*",r=>r.fulfill({json:{
        status:"ok",symbol:"NABIL",session:"2026-11-27",
        symbol_totals:{qty:100,amount:5500,trades:1},
        validation:{rejected:0},top_buyers:[],top_sellers:[],
        transactions:[{time:"11:00:00",contract_id:"fixture-contract-1",
          buyer:{name:"Buyer channel"},seller:{name:"Seller channel"},
          qty:100,rate:55,amount:5500}]
      }}));
      await page.route("**/v1/research/candidate-history/*",async r=>{
        const symbol=r.request().url().split("/").at(-1);
        if(symbol==="NABIL")await new Promise(resolve=>setTimeout(resolve,250));
        const close=symbol==="NABIL"?"105":"205";
        try {await r.fulfill({json:{symbol,status:"RESEARCH_ONLY",research_only:true,certified:false,admitted_records:0,
          data_class:"research_candidate",production_promotion_allowed:false,rows:[{date:"2025-01-01",open:close,high:close,low:close,close,volume:"100"}]}});}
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
    test("candidate profile and chart use matching evidence",async ({page})=>{
      await open(page,"NABIL");
      await expect(page.locator("#company-profile")).toBeVisible();
      await expect(page.locator("#company-profile")).toContainText("EPS");
      await expect(page.locator("#company-profile")).toContainText("12");
      await expect(page.locator("#company-profile")).toContainText("O —");
      await expect(page.locator("#sd-candidate-summary")).toContainText("NABIL · 1 candidate");
      await page.getByRole("tab",{name:"Chart",exact:true}).click();
      await expect(page.locator("#sd-chart-container svg")).toBeVisible();
      await expect(page.locator("#sd-chart-container [data-date] title")).toContainText("C 105");
      await expect(page.locator("#sd-chart-status")).toContainText("UNCERTIFIED");
      await page.getByRole("tab",{name:"Financials",exact:true}).click();
      await expect(page.getByRole("button",{name:"Open financial evidence for symbol"})).toBeVisible();
      await page.getByRole("button",{name:"Open financial evidence for symbol"}).click();
      await expect(page).toHaveURL(/#financials$/);
      await expect(page.locator("#financial-symbol")).toHaveValue("NABIL");
      await expect(page.locator("#financial-status")).toContainText("Loaded NABIL",{timeout:20000});
    });
    test("all six company detail tabs navigate and load their scoped evidence",async ({page})=>{
      await open(page,"NABIL");
      const tabs=[
        ["Overview","#sd-tab-overview"],
        ["Chart","#sd-tab-chart"],
        ["AI Scanner","#sd-tab-scanner"],
        ["Financials","#sd-tab-financials"],
        ["Broker Activity","#sd-tab-broker"],
        ["Floorsheet","#sd-tab-floorsheet"]
      ];
      for(const [name,panel] of tabs){
        const tab=page.getByRole("tab",{name,exact:true});
        await tab.click();
        await expect(tab).toHaveAttribute("aria-selected","true");
        await expect(page.locator(panel)).toBeVisible();
      }

      await page.getByRole("tab",{name:"AI Scanner",exact:true}).click();
      const scanResponsePromise=page.waitForResponse(response=>
        response.url().includes("/v1/scan") && response.ok()
      );
      await page.getByRole("button",{name:"Open research scanner for symbol"}).click();
      await expect(page).toHaveURL(/#scanner$/);
      await expect(page.locator("#scan-symbols")).toHaveValue("NABIL");
      await expect(page.locator("#scan-status")).toContainText("Scan complete",{timeout:20000});
      await expect(page.locator("#scan-results")).toContainText("NABIL");
      const scanPayload=await (await scanResponsePromise).json();
      expect(scanPayload.results[0].horizon_actions).toEqual({
        t_plus_2:"UNKNOWN",swing:"UNKNOWN",positional:"UNKNOWN",investment:"UNKNOWN"
      });

      await page.getByRole("tab",{name:"Broker Activity",exact:true}).click();
      await page.getByRole("button",{name:"Open broker analytics for symbol"}).click();
      await expect(page).toHaveURL(/#broker$/);
      await expect(page.locator("#broker-symbol")).toHaveValue("NABIL");
      await expect(page.locator("#broker-status")).toContainText("0 broker codes",{timeout:20000});

      await page.getByRole("tab",{name:"Floorsheet",exact:true}).click();
      await page.getByRole("button",{name:"Open floorsheet for symbol"}).click();
      await expect(page).toHaveURL(/#live$/);
      await expect(page.locator("#live-fs-symbol")).toHaveValue("NABIL");
      await expect(page.locator("#live-fs-status")).toContainText("1 contracts",{timeout:20000});
      await expect(page.locator("#live-fs-results")).toContainText("fixture-contract-1");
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
      await open(page,"ADBL");
      await expect(page.locator("#sd-candidate-summary")).toContainText("ADBL · 1 candidate");
      await page.getByRole("tab",{name:"Chart",exact:true}).click();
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
