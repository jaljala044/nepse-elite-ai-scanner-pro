"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {test} = require("node:test");
const vm = require("node:vm");

const root = __dirname;
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const app = fs.readFileSync(path.join(root, "app.js"), "utf8");

const portfolio = fs.readFileSync(path.join(root, "portfolio.js"), "utf8");
const portfolioIds = new Set(
  [...portfolio.matchAll(/byId\(["']([^"']+)["']\)/g)].map(match => match[1])
);
for (const id of ["portfolio-create-name", "portfolio-edit-name"]) portfolioIds.add(id);
for (const id of portfolioIds) {
  assert.match(html, new RegExp('id="' + id + '"'), "portfolio.js requires #" + id);
}
assert.match(html, /<div id="portfolio-entry" hidden>/,
  "portfolio-only controls must remain hidden until an owner-scoped portfolio is selected");
assert.ok(html.indexOf('id="portfolio-create"') < html.indexOf('id="portfolio-entry"'),
  "portfolio creation must remain available when the account has no portfolios");

for (const id of [
  "api-status",
  "market-health",
  "market-health-note",
  "market-health-detail",
  "market-data-freshness",
  "market-data-freshness-note",
  "connection",
  "equities",
  "reviewed"
]) {
  assert.match(html, new RegExp('id="' + id + '"'), "dashboard is missing #" + id);
}

for (const endpoint of [
  'get("/health")',
  'get("/v1/research/readiness")',
  'get("/v1/market-health")',
  'get("/v1/symbols")'
]) {
  assert.ok(app.includes(endpoint), "dashboard must fetch " + endpoint);
}

assert.ok(
  app.includes('Number.isFinite(score)&&score>=0&&score<=100?String(score):"UNKNOWN"'),
  "null market-health score must remain UNKNOWN"
);
assert.ok(
  app.includes('d.production_recommendations_enabled===true?"Enabled":"Disabled"'),
  "recommendation state must follow backend authorization"
);
assert.ok(
  app.includes('d.ranking_enabled===true?"ON":"OFF"'),
  "ranking state must follow backend authorization"
);

assert.equal(html.split('href="phase1-shell.css"').length - 1, 1, "Phase 1 stylesheet must be loaded exactly once");
assert.equal((html.match(/<script\\b[^>]*src="phase1-shell\\.js(?:\\?[^"]*)?"[^>]*>/g)||[]).length, 1, "Phase 1 shell script must be loaded exactly once");

const packageJson = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
assert.equal(
  packageJson.scripts.check.split("node --check phase1-shell.js").length - 1,
  1,
  "Phase 1 shell syntax check must be registered exactly once"
);

console.log("Dashboard API contract smoke checks passed.");

function loadPanel(source, fetch, window = {}, documentHandlers = {}){
  const elements = new Map();
  function element(){
    return {
      children: [], handlers: {}, attributes: {}, value: "", textContent: "",
      get innerHTML(){return this.markup ?? this.textContent;},
      set innerHTML(value){this.markup = value;},
      append(...children){this.children.push(...children);},
      replaceChildren(...children){this.children = children;},
      addEventListener(name, fn){this.handlers[name] = fn;},
      setAttribute(name, value){this.attributes[name] = value;}
    };
  }
  const getElementById = id => {
    if(!elements.has(id))elements.set(id, element());
    return elements.get(id);
  };
  const document = {
    getElementById, createElement: element, createElementNS: element,
    addEventListener(name, fn){documentHandlers[name] = fn;},
    createDocumentFragment: element, createTextNode: text => ({textContent: text})
  };
  vm.runInNewContext(source, {document, fetch, window, navigator: {},
    addEventListener(){}, AbortSignal});
  return getElementById;
}

const response = body => ({ok: true, json: async () => body});
const tick = () => new Promise(setImmediate);

test("overview finishes failed cards and preserves missing values", async () => {
  let live = {
    indices: {data: [{index: "NEPSE & market", change: null, perChange: 1.2}]},
    sector_values: [
      {indexName: "Banking", value: null, previous_value: 100},
      {indexName: "NegativePrev", value: 10, previous_value: -5}
    ],
    top_stocks: {data: {top_gainer: [{symbol: "EBL", percentageChange: null}]}}
  };
  const byId = loadPanel(app, async url => {
    if(url === "/v1/live/market")return live ? response(live) : {ok: false, status: 503};
    if(url === "/v1/market-health")return response({market_health_score: 42});
    return response({});
  });
  await tick();
  assert.equal(byId("overview-indices").children[0].children[0].textContent, "NEPSE & market");
  assert.equal(byId("overview-indices").children[0].children[2].textContent, "Unavailable · Unavailable (+1.20%)");
  assert.match(byId("overview-sectors").children[0].textContent,/2 sector values unavailable/);
  assert.equal(byId("overview-breadth").textContent, "Unavailable");
  assert.equal(byId("overview-tops").children[0].children[0].children[1].children[2].textContent, "Unavailable");
  assert.equal(byId("health-gauge").children[0].attributes["aria-label"], "Market health 42.0 of 100");
  live = null;
  await byId("refresh").handlers.click();
  for(const id of ["overview-indices", "overview-sectors", "overview-breadth", "overview-tops"]){
    assert.equal(byId(id).textContent, "Unavailable");
  }
});

test("financial overview ignores superseded success and failure", async () => {
  const source = fs.readFileSync(path.join(root, "financial-dashboard.js"), "utf8");
  const pending = new Map();
  const byId = loadPanel(source, url => {
    if(url === "/v1/research/financial-symbols")return Promise.resolve({ok: false});
    const symbol = new URL(url, "http://fixture.invalid").searchParams.get("symbol");
    return new Promise((resolve, reject) => pending.set(symbol, {resolve, reject}));
  });
  const load = symbol => {
    byId("financial-symbol").value = symbol;
    return byId("financial-run").handlers.click();
  };
  const old = load("OLD");
  const older = load("OLDER");
  const latest = load("LATEST");
  pending.get("LATEST").resolve(response({fundamentals: {status: "OK", metrics: {revenue_growth: 3}}}));
  await latest;
  const rendered = byId("financial-results").children;
  pending.get("OLD").resolve(response({}));
  pending.get("OLDER").reject(new Error("obsolete failure"));
  await Promise.all([old, older]);
  assert.equal(byId("financial-results").children, rendered);
  assert.match(byId("financial-status").textContent, /^Loaded LATEST/);
  const metric = rendered[2].children[1].children[0];
  assert.equal(metric.textContent, "Revenue Growth");
});

test("automatic market snapshot cannot overwrite a selected historical date", async () => {
  const source = fs.readFileSync(path.join(root, "agent6-market.js"), "utf8");
  let releaseAuto;
  const handlers = {};
  const byId = loadPanel(source, url => {
    if(url.endsWith("decision_date=2025-01-02"))return Promise.resolve(response({decision_date:"2025-01-02"}));
    if(url.endsWith("/snapshot"))return new Promise(resolve => { releaseAuto = resolve; });
    return Promise.resolve(response({status:"ok", datasets:{}}));
  }, {}, handlers);
  handlers.DOMContentLoaded();
  byId("a6-date").value = "2025-01-02";
  await byId("a6-date").handlers.change();
  releaseAuto(response({decision_date:"2026-12-01"}));
  await tick();
  assert.match(byId("a6-status").textContent,/decision 2025-01-02/);
});

test("historical client accepts decimal-string bars only within the bound research contract", async () => {
  const source = fs.readFileSync(path.join(root, "agent6-history.js"), "utf8");
  const window = {};
  const row = {date:"2025-01-02", open:"10", high:"12", low:"9", close:"11", volume:"80",
    data_class:"research_candidate", eligibility_status:"ELIGIBLE", restriction_flags:[]};
  const payload = {generation_scoped:true, generation_id:"gen", release_id:"rel",
    admitted_records:0, production_promotion_allowed:false,
    rows:[row, {...row, high:"malformed"}, {...row, restriction_flags:["PENDING_REVIEW"]}]};
  loadPanel(source, async () => response(payload), window);
  const opts = {generation_id:"gen", release_id:"rel", decision_cutoff:"2025-01-03"};
  const result = await window.Agent6History.fetchDaily("ABCD", opts);
  assert.equal(result.rows.length, 1);
  assert.equal(result.status, "RESEARCH_ONLY");
  assert.equal(result.admitted_records, 0);
  payload.generation_id = "wrong";
  assert.equal((await window.Agent6History.fetchDaily("ABCD", opts)).rows.length, 0);
});

test("unified coverage rejects malformed rows before rendering", async () => {
  const source = fs.readFileSync(path.join(root, "unified-coverage.js"), "utf8");
  for (const rows of [[null], [{symbol: 123}], [{symbol:"NABIL",as_of:"2026-12-01",trend_status:{bad:true}}], [{symbol:"NABIL",as_of:"2026-12-02"}], [{symbol:"NABIL",as_of:"2026-12-01"},{symbol:"NABIL",as_of:"2026-12-01"}]]) {
    const byId = loadPanel(source, async () => response({status:"archive_research_only",production_eligible:false,summary:{as_of:"2026-12-01"},rows}));
    await tick();
    assert.match(byId("unified-status").textContent,/^UNKNOWN/);
    assert.equal(byId("unified-results").children.length,0);
    assert.doesNotThrow(() => byId("unified-filter").handlers.input());
  }
});
test("unified coverage preserves partial values, empty results and HTTP errors", async () => {
  const source = fs.readFileSync(path.join(root, "unified-coverage.js"), "utf8");
  const payload = {status:"archive_research_only",production_eligible:false,summary:{as_of:"2026-12-01"},rows:[{symbol:"NABIL",as_of:"2026-12-01",contiguous_observed_rows:0}]};
  const byId = loadPanel(source, async () => response(payload));
  await tick();
  const cells = byId("unified-results").children[0].children[1].children;
  assert.equal(cells[0].textContent,"NABIL");
  assert.equal(cells[1].textContent,"0");
  assert.equal(cells[2].textContent,"UNKNOWN");
  byId("unified-filter").value="OTHER";
  byId("unified-filter").handlers.input();
  assert.equal(byId("unified-results").textContent,"No matching symbols.");
  const empty = loadPanel(source, async () => response({...payload,rows:[]}));
  await tick();
  assert.match(empty("unified-status").textContent,/^No candidate equity rows/);
  const failed = loadPanel(source, async () => ({ok:false,status:503}));
  await tick();
  assert.match(failed("unified-status").textContent,/UNKNOWN.*HTTP 503/);
});
test("unified coverage tracked build is byte-identical to source", () => {
  assert.deepEqual(fs.readFileSync(path.join(root,"unified-coverage.js")),fs.readFileSync(path.join(root,"public-build","unified-coverage.js")));
});

test("breadth bar requires complete nonnegative counts and actual index levels", async () => {
  let market = {indices:{data:[{index:"NEPSE",currentValue:2600,change:0,perChange:0}]},
    breadth:{advancing:120,declining:80,unchanged:20}};
  const byId=loadPanel(app,async url=>response(url==="/v1/live/market"?market:{}));
  await tick();
  const index=byId("overview-indices").children[0].children[2];
  assert.equal(index.textContent,"2600.00 · +0.00 (+0.00%)");
  assert.equal(index.className,undefined);
  const bar=byId("overview-breadth").children[1];
  assert.equal(bar.attributes["aria-label"],"Advancing: 120, Declining: 80, Unchanged: 20");
  assert.equal(bar.children.length,3);
  for(const breadth of [{advancing:12,declining:null,unchanged:0},{advancing:12,declining:-1,unchanged:2},{advancing:0,declining:0,unchanged:0}]){
    market={breadth};
    await byId("refresh").handlers.click();
    assert.equal(byId("overview-breadth").children.length,1);
  }
});
test("invalid health scores do not render a numerical gauge", async () => {
  for(const value of [-1,101,"42",true,null]){
    const byId=loadPanel(app,async url=>response(url==="/v1/market-health"?{market_health_score:value}:{}));
    await tick();
    assert.match(byId("health-gauge").children[0].textContent,/Gauge unavailable/);
    assert.equal(byId("market-health").textContent,"UNKNOWN");
  }
});
test("scanner table never borrows an action from another horizon", () => {
  const source=fs.readFileSync(path.join(root,"scanner.js"),"utf8");
  assert.ok(source.includes('result.horizon_actions[horizonMode] ?? "Unavailable"'));
  assert.ok(!source.includes('result.horizon_actions[horizonMode ==='));
});
test("clean market UI tracked assets match source", () => {
  for(const name of ["app.js","scanner.js","index.html","phase1-shell.css","sw.js"]){
    assert.deepEqual(fs.readFileSync(path.join(root,name)),fs.readFileSync(path.join(root,"public-build",name)));
  }
});

test("daily top lists display up to ten source-published entries without inventing transaction counts", async () => {
  const rows=Array.from({length:12},(_,i)=>({symbol:"S"+i,percentageChange:12-i,turnover:1000-i,shareTraded:100-i}));
  const market={top_stocks:{status:"ok",data:{top_gainer:rows,top_loser:[],top_turnover:rows,top_trade:rows}}};
  const byId=loadPanel(app,async url=>response(url==="/v1/live/market"?market:{}));
  await tick();
  const groups=byId("overview-tops").children[0].children;
  assert.equal(groups.length,5);
  assert.equal(groups[0].children[1].children[0].textContent,"1. S0");
  const extra=groups[0].children[6];
  assert.equal(extra.children[0].textContent,"View all 10");
  assert.equal(extra.children.length,6);
  assert.equal(extra.children[5].children[0].textContent,"10. S9");
  assert.equal(groups[2].children[1].children[2].textContent,"1000.00");
  assert.equal(groups[3].children[1].children[2].textContent,"100.00");
  assert.match(groups[4].children[1].textContent,/Unavailable/);
});

test("home summary uses reported totals and never treats assembly time as a session date", async () => {
  const market={summary:{status:"ok",data:[{detail:"Total Turnover",value:1000000},{detail:"Total Trades",value:null},{detail:"Total Volume",value:-1}]},generated_at_npt:"2026-12-10T15:00:00+05:45"};
  const byId=loadPanel(app,async url=>response(url==="/v1/live/market"?market:{}));
  await tick();
  const tiles=byId("home-summary").children;
  assert.equal(tiles.length,3);
  assert.equal(tiles[0].children[1].textContent,"1,000,000");
  assert.equal(tiles[1].children[1].textContent,"Unavailable");
  assert.equal(tiles[2].children[1].textContent,"Unavailable");
  assert.match(byId("home-market-timestamp").textContent,/not a trading-session date/);
  market.summary={status:"unavailable",data:[{detail:"Total Turnover",value:1}]};
  await byId("refresh").handlers.click();
  assert.equal(byId("home-summary").textContent,"Unavailable");
});
test("sector ranking uses percentage change, sorts descending, and caps at ten", async () => {
  const sector_values=Array.from({length:12},(_,i)=>({indexName:"Sector "+i,value:100+i,previous_value:100}));
  sector_values.push({indexName:"Invalid",value:100,previous_value:0});
  const byId=loadPanel(app,async url=>response(url==="/v1/live/market"?{sector_values}:{}));
  await tick();
  const rows=byId("overview-sectors").children;
  assert.equal(rows.length,11);
  assert.equal(rows[0].children[0].textContent,"1. Sector 11");
  assert.equal(rows[9].children[0].textContent,"10. Sector 2");
  assert.match(rows[10].textContent,/1 sector values unavailable/);
});
test("home ranking opens the selected stock profile", async () => {
  let opened=null;
  const market={top_stocks:{status:"ok",data:{top_gainer:[{symbol:"NABIL",percentageChange:2}]}}};
  const byId=loadPanel(app,async url=>response(url==="/v1/live/market"?market:{}),{__nepseOpenSymbol:s=>{opened=s;}});
  await tick();
  byId("overview-tops").children[0].children[0].children[1].children[3].handlers.click();
  assert.equal(opened,"NABIL");
});
test("historical performance is accessible from Home and Market without fake rows",()=>{
  assert.match(html,/id="market-performance"/);
  assert.equal((html.match(/href="#market-performance"/g)||[]).length,2);
  assert.match(html,/id="performance-period"/);
  assert.match(html,/No qualified results available/);
});
