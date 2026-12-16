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
  app.includes('score===null||score===undefined?"UNKNOWN":String(score)'),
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
assert.equal(html.split('src="phase1-shell.js"').length - 1, 1, "Phase 1 shell script must be loaded exactly once");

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
  assert.equal(byId("overview-indices").children[0].children[2].textContent, "Unavailable (+1.20%)");
  assert.equal(byId("overview-sectors").children[0].children[2].textContent, "Unavailable");
  assert.equal(byId("overview-sectors").children[1].children[2].textContent, "Unavailable");
  assert.equal(byId("overview-breadth").textContent, "Unavailable");
  assert.equal(byId("overview-tops").children[0].children[0].children[2].textContent, "Unavailable");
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

function evidencePanel(name, fetch) {
  const elements = new Map(), events = {};
  function element() {
    return {children:[], handlers:{}, attributes:{}, dataset:{}, style:{}, value:"", textContent:"",
      classList:{toggle(){}}, querySelectorAll(){return [];},
      append(...nodes){this.children.push(...nodes);}, replaceChildren(...nodes){this.children=nodes;},
      addEventListener(k,f){this.handlers[k]=f;}, setAttribute(k,v){this.attributes[k]=v;},
      createTHead(){const n=element();this.append(n);return n;},
      createTBody(){const n=element();this.append(n);return n;},
      insertRow(){const n=element();this.append(n);return n;}
    };
  }
  const byId=id=>{if(!elements.has(id))elements.set(id,element());return elements.get(id);};
  const document={getElementById:byId,createElement:element,createElementNS:element,
    addEventListener(k,f){events[k]=f;}};
  vm.runInNewContext(fs.readFileSync(path.join(root,name),"utf8"),{
    document,window:{},fetch,AbortController,AbortSignal,URLSearchParams,setTimeout,clearTimeout
  });
  return {byId,events};
}
const candle={date:"2024-02-29",open:"10.5",high:12,low:9,close:"11",volume:80};
const intradayCandle={...candle,interval:"1m",ambiguous_ties:0,bucket_min:660,first_time:"11:00:00"};
function candidatePayload(row, intraday=false){
  return {symbol:"NABIL",research_only:true,certified:false,admitted_records:0,
    production_promotion_allowed:false,status:"RESEARCH_ONLY",
    data_class:intraday?"research_candidate_intraday":"research_candidate",
    ...(intraday?{session_date:"2024-02-29",interval:"1m",source:"fixture",withheld_ambiguous_buckets:0}:{}),
    rows:[row]};
}
async function drawEvidence(row,intraday=false,session="2024-02-29"){
  let calls=0;
  const {byId,events}=evidencePanel("stock-details.js",async url=>{
    if(url.includes("/intraday/")){calls++;return response(candidatePayload(row,true));}
    return response(candidatePayload(intraday?candle:row));
  });
  events["nepse:symbol-open"]({detail:{symbol:"NABIL"}});
  await tick();
  if(intraday){
    byId("sd-intraday-date").value=session;
    byId("sd-intraday-interval").value="1m";
    byId("sd-intraday-source").value="fixture";
    await byId("sd-intraday-load").handlers.click();
  }
  return {status:byId(intraday?"sd-intraday-status":"sd-chart-status").textContent,
    rendered:byId(intraday?"sd-intraday-chart":"sd-chart-container").children.length,calls};
}
test("candidate and intraday candles reject nonnumeric or nonfinite values in every OHLCV field",async()=>{
  for(const intraday of [false,true]){
    const base=intraday?intradayCandle:candle;
    for(const k of ["open","high","low","close","volume"]){
      for(const v of [true,false,[11],[],{},null,undefined,NaN,Infinity,-Infinity,"Infinity","1e999","0x10"," "]){
        const actual=await drawEvidence({...base,[k]:v},intraday);
        assert.match(actual.status,/^UNAVAILABLE/,k+" "+String(v));
        assert.equal(actual.rendered,0);
      }
    }
    const valid=await drawEvidence({...base,volume:"80"},intraday);
    assert.match(valid.status,/RESEARCH ONLY/);
    assert.equal(valid.rendered,1);
  }
});
test("candidate calendar dates and intraday session input reject impossible dates",async()=>{
  for(const date of ["2025-02-29","2024-02-30","2024-04-31","2024-13-01","2024-00-01","2024-01-00"]){
    const actual=await drawEvidence({...candle,date});
    assert.match(actual.status,/^UNAVAILABLE/);
    assert.equal(actual.rendered,0);
    const session=await drawEvidence(intradayCandle,true,date);
    assert.match(session.status,/valid historical session/);
    assert.equal(session.calls,0);
  }
  assert.equal((await drawEvidence(candle)).rendered,1);
  assert.equal((await drawEvidence({...candle,volume:0})).rendered,1);
});
test("financial count renderers preserve zero and reject missing or malformed counts",async()=>{
  const inputs=[undefined,null,true,false,[],{},-1,1.5,NaN,Infinity,"0","bad",0,12];
  for(const value of inputs){
    const q={quarantined_metrics:value,prior_conflicts:value,dataset:{quarantined_metrics_total:value,prior_conflicts_total:value}};
    const {byId}=evidencePanel("financial-dashboard.js",async url=>response(url.endsWith("financial-symbols")?
      {symbols:[{symbol:"NABIL",...q}],symbol_count:1}:{quarantine:q,production_eligible:false}));
    await tick();
    byId("financial-symbol").value="NABIL";
    await byId("financial-run").handlers.click();
    const expected=Number.isSafeInteger(value)&&value>=0?String(value):"unavailable";
    const overview=byId("financial-results").children.at(-1);
    for(const i of [1,3,5,7])assert.equal(overview.children[i].textContent,expected);
    const table=byId("financial-symbol-list").children.at(-1).children[0];
    const row=table.children[1].children[0];
    assert.equal(row.children[2].textContent,expected);
    assert.equal(row.children[3].textContent,expected);
    assert.match(row.children[0].children[0].title,new RegExp("quarantined="+expected+" prior_conflicts="+expected));
  }
});
test("equity evidence renderers match tracked public build",()=>{
  for(const name of ["stock-details.js","financial-dashboard.js"])
    assert.deepEqual(fs.readFileSync(path.join(root,name)),fs.readFileSync(path.join(root,"public-build",name)));
});
