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
      {indexName: "NegativePrev", value: 10, previous_value: -5},
      {indexName: "FormingBanking", value: null, previous_value: 100,
        intraday_forming: true, as_of: "2026-12-16"}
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
  assert.match(byId("overview-sectors").children[2].children[2].textContent, /^FORMING — current-session close withheld · 2026-12-16$/);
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


function loadStockDetails(fetchImpl){
  const elements=new Map(), documentHandlers={};
  const tabNames=["overview","chart","scanner","financials","broker","floorsheet"];
  function node(id="",tag="div"){
    const attributes={};
    return {id,tagName:tag.toLowerCase(),children:[],handlers:{},attributes,dataset:{},value:"",textContent:"",
      hidden:false,tabIndex:0,disabled:false,classList:{values:new Set(),toggle(name,on){if(on)this.values.add(name);else this.values.delete(name);}},
      append(...children){this.children.push(...children);},replaceChildren(...children){this.children=children;},
      addEventListener(name,fn){this.handlers[name]=fn;},setAttribute(name,value){attributes[name]=String(value);},
      getAttribute(name){return attributes[name]??null;},focus(){this.focused=true;},
      querySelectorAll(selector){if(this.id==="stock-details"&&selector==="[role=tab]")return tabs;
        if(this.id==="stock-details"&&selector==="[role=tabpanel]")return panels;return [];}
    };
  }
  const tabs=tabNames.map(name=>{const n=node("sd-button-"+name,"button");n.setAttribute("aria-controls","sd-tab-"+name);n.setAttribute("aria-selected",String(name==="overview"));return n;});
  const panels=tabNames.map(name=>node("sd-tab-"+name));
  for(const n of [...tabs,...panels])elements.set(n.id,n);
  const byId=id=>{if(!elements.has(id))elements.set(id,node(id));return elements.get(id);};
  const document={getElementById:byId,createElement:(tag)=>node("",tag),createElementNS:(_ns,tag)=>node("",tag),
    addEventListener(name,fn){documentHandlers[name]=fn;}};
  vm.runInNewContext(fs.readFileSync(path.join(root,"stock-details.js"),"utf8"),{
    document,window:{},fetch:fetchImpl,AbortController,AbortSignal,URLSearchParams,
    setTimeout,clearTimeout,location:{hash:""}
  });
  return {byId,tabs,panels,documentHandlers};
}

function loadScanner(fetchImpl){
  const elements=new Map(),documentHandlers={};
  function node(tag="div"){
    return {tagName:tag.toLowerCase(),children:[],handlers:{},attributes:{},value:"",textContent:"",disabled:false,
      append(...children){this.children.push(...children);},replaceChildren(...children){this.children=children;},
      addEventListener(name,fn){this.handlers[name]=fn;},setAttribute(name,value){this.attributes[name]=String(value);},
      focus(){this.focused=true;},createCaption(){const n=node("caption");this.append(n);return n;},
      createTHead(){const n=node("thead");n.insertRow=()=>{const row=node("tr");n.append(row);return row;};this.append(n);return n;},
      createTBody(){const n=node("tbody");n.insertRow=()=>{const row=node("tr");n.append(row);return row;};this.append(n);return n;}
    };
  }
  const byId=id=>{if(!elements.has(id))elements.set(id,node());return elements.get(id);};
  const document={getElementById:byId,createElement:node,addEventListener(name,fn){documentHandlers[name]=fn;}};
  vm.runInNewContext(fs.readFileSync(path.join(root,"scanner.js"),"utf8"),{document,fetch:fetchImpl,AbortController,AbortSignal});
  return {byId,documentHandlers};
}

function textTree(n){
  return [n.textContent||"",...(n.children||[]).map(textTree)].join(" ");
}



test("all six equity detail tabs preserve exclusive accessible selection",async()=>{
  const h=loadStockDetails(async()=>({ok:false,status:401}));
  for(let i=0;i<h.tabs.length;i++){
    h.tabs[i].handlers.click();
    for(let j=0;j<h.tabs.length;j++){
      assert.equal(h.tabs[j].attributes["aria-selected"],String(i===j));
      assert.equal(h.panels[j].hidden,i!==j);
      assert.equal(h.tabs[j].tabIndex,i===j?0:-1);
    }
  }
  let prevented=false;
  h.tabs[0].handlers.keydown({key:"ArrowRight",preventDefault(){prevented=true;}});
  assert.equal(prevented,true);
  assert.equal(h.tabs[1].attributes["aria-selected"],"true");
});

test("scanner renders four independent horizon actions and never substitutes another horizon",async()=>{
  const result={symbol:"NABIL",result_bucket:"research_only",data_status:"RESEARCH_ONLY",
    horizon_actions:{
      t_plus_2:{status:"withheld",horizon_action:"UNKNOWN"},
      swing:{status:"ok",horizon_action:"WATCH"},
      investment:{status:"ok",horizon_action:"HOLD"}
    }};
  const h=loadScanner(async()=>({ok:true,json:async()=>({mode:"research_only",results:[result]})}));
  h.byId("scan-symbols").value="NABIL";
  h.byId("strategy-mode").value="positional";
  await h.byId("scan-run").handlers.click();
  const table=h.byId("scan-results").children.find(x=>x.tagName==="table");
  const body=table.children.find(x=>x.tagName==="tbody");
  const row=body.children[0];
  assert.deepEqual(row.children.slice(4,8).map(x=>x.textContent),["UNKNOWN","WATCH","Unavailable","HOLD"]);
  row.children[8].children[0].handlers.click();
  const detail=textTree(h.byId("scan-detail"));
  for(const label of ["T+2 action","Swing action","Positional action","Investment action"])assert.ok(detail.includes(label));
  assert.ok(detail.includes("Unavailable"));
});

test("live feed freshness distinguishes stale source quotes from upstream request failure",async()=>{
  let live={data_class:"live_provisional",generated_at_npt:"2026-12-16T14:00:00+05:45",
    live:{status:"ok"},freshness:{status:"computed",observed_at_utc:"2026-12-16T08:00:00Z",
      symbols_with_timestamp:10,stale_symbols_gt_15min:3,newest_age_seconds:120}};
  const h=loadPanel(app,async url=>{
    if(url==="/health")return response({status:"ok"});
    if(url==="/v1/research/readiness")return response({mode:"research_only"});
    if(url==="/v1/market-health")return response({market_health_score:null,decision_session:"2026-12-15",data_timestamp:"2026-12-16T08:00:00Z"});
    if(url==="/v1/symbols")return response({symbols:[]});
    if(url==="/v1/live/market")return live?response(live):{ok:false,status:503};
    return response({});
  });
  await tick();
  assert.match(h("live-freshness-note").textContent,/STALE — 3 symbols older than 15 minutes as of 2026-12-16T08:00:00Z/);
  assert.match(h("live-freshness-note").textContent,/assembled at 2026-12-16T14:00:00\+05:45/);
  assert.equal(h("market-data-freshness").textContent,"2026-12-15");
  assert.match(h("market-data-freshness-note").textContent,/payload generated 2026-12-16T08:00:00Z/);
  live=null;
  await h("refresh").handlers.click();
  assert.match(h("live-freshness-note").textContent,/LIVE FEED UNAVAILABLE — HTTP 503/);
});

test("dashboard labels forming sector observations without calculating a return",async()=>{
  const h=loadPanel(app,async url=>{
    if(url==="/health")return response({status:"ok"});
    if(url==="/v1/research/readiness")return response({mode:"research_only"});
    if(url==="/v1/market-health")return response({});
    if(url==="/v1/symbols")return response({symbols:[]});
    if(url==="/v1/live/market")return response({sector_values:[
      {indexName:"Banking",value:null,previous_value:100,intraday_forming:true,as_of:"2026-12-16"}
    ]});
    return response({});
  });
  await tick();
  assert.equal(h("overview-sectors").children[0].children[2].textContent,"FORMING — current-session close withheld · 2026-12-16");
});

test("equity detail, scanner and dashboard tracked builds match their sources",()=>{
  for(const name of ["stock-details.js","scanner.js","app.js","live.js","chart.js","financial-dashboard.js"])
    assert.deepEqual(fs.readFileSync(path.join(root,name)),fs.readFileSync(path.join(root,"public-build",name)));
});


function loadLive(fetchImpl, scriptPath = "live.js"){
  const elements=new Map();
  function node(id=""){
    return {id,children:[],handlers:{},attributes:{},value:"",textContent:"",innerHTML:"",hidden:false,dataset:{},
      append(...children){this.children.push(...children);},replaceChildren(...children){this.children=children;},
      addEventListener(name,fn){this.handlers[name]=fn;},setAttribute(name,value){this.attributes[name]=String(value);},
      getAttribute(name){return this.attributes[name]??null;},querySelectorAll(){return [];},scrollIntoView(){},
    };
  }
  const byId=id=>{if(!elements.has(id))elements.set(id,node(id));return elements.get(id);};
  const document={readyState:"complete",getElementById:byId,createElement:()=>node(),createTextNode:text=>({textContent:text}),
    addEventListener(){},dispatchEvent(){},querySelector(){return null;}};
  vm.runInNewContext(fs.readFileSync(path.join(root,scriptPath),"utf8"),{
    document,window:{},fetch:fetchImpl,URLSearchParams,AbortSignal,AbortController,CustomEvent:class{constructor(type,init){this.type=type;Object.assign(this,init||{});}},
    setInterval:()=>1,clearInterval(){},setTimeout,clearTimeout
  });
  return byId;
}

test("floorsheet UI distinguishes verified zero, partial rows and missing transaction evidence",async()=>{
  const cases=[
    [{status:"no_contracts",symbol:"NABIL",session:"2026-12-15",
      session_totals:{market_trades:4},symbol_totals:{qty:0,amount:0,trades:0},
      validation:{total:0,accepted:4},transactions:[]},/VERIFIED ZERO IN SUPPLIED PROVISIONAL FEED/],
    [{status:"no_contracts",symbol:"NABIL",session:"2026-12-15",
      session_totals:{market_trades:4},symbol_totals:{qty:0,amount:0,trades:0},
      validation:{total:1,accepted:3},transactions:[]},/PARTIAL COVERAGE/],
    [{status:"no_contracts",symbol:"NABIL",session:"2026-12-15",
      session_totals:{market_trades:4},symbol_totals:{qty:0,amount:0,trades:0},
      validation:{accepted:4},transactions:[]},/PARTIAL COVERAGE/],
    [{status:"ok",symbol:"NABIL",session:"2026-12-15",symbol_totals:{qty:10,amount:5000,trades:5},validation:{total:0,accepted:4},session_totals:{market_trades:4},transactions:[{time:"11:00",contract_id:"1",buyer:{name:"B1"},seller:{name:"S1"},qty:2,rate:500,amount:1000}]},/PARTIAL COVERAGE/],
    [{status:"ok",symbol:"NABIL",session:"2026-12-15",symbol_totals:{qty:0,amount:0,trades:0},validation:{total:1,accepted:3},session_totals:{market_trades:4},transactions:[]},/PARTIAL COVERAGE/],
    [{status:"ok",symbol:"NABIL",session:"2026-12-15",symbol_totals:{qty:0,amount:0,trades:0},validation:{},session_totals:{market_trades:4},transactions:[]},/PARTIAL COVERAGE/],
    [{status:"ok",symbol:"NABIL",session:"2026-12-15",symbol_totals:{qty:0,amount:0,trades:0},validation:{total:"0",accepted:4},session_totals:{market_trades:4},transactions:[]},/PARTIAL COVERAGE/],
    [{status:"ok",symbol:"NABIL",session:"2026-12-15",symbol_totals:{qty:10,amount:5000,trades:5},validation:{total:0,accepted:4},session_totals:{market_trades:4}},/UNAVAILABLE — floorsheet transaction coverage/],
    [{status:"unavailable",symbol:"NABIL",reason:"session_not_available"},/UNAVAILABLE — session_not_available/],
    [{status:"ok",symbol:"NABIL",session:"2026-12-15",symbol_totals:{qty:0,amount:0,trades:-1},validation:{total:0,accepted:4},session_totals:{market_trades:4},transactions:[]},/UNAVAILABLE — floorsheet transaction coverage/]
  ];
  for(const scriptPath of ["live.js","public-build/live.js"]){
    for(const [payload,expected] of cases){
      const byId=loadLive(async url=>{
        if(url==="/v1/live/status")return response({market:{scheduled_session:"CLOSED"}});
        if(url==="/v1/live/market")return response({});
        if(url==="/v1/live/floorsheet/NABIL")return response(payload);
        return response({});
      },scriptPath);
      byId("live-fs-symbol").value="NABIL";
      await tick();
      await byId("live-fs-run").handlers.click();
      assert.match(byId("live-fs-status").textContent,expected,scriptPath);
      if(payload.status==="no_contracts"&&payload.validation?.total===0){
        assert.match(byId("live-fs-status").textContent,/not certification of full-market completeness/);
      }
    }
  }
});




test("company and live quote panels reject impossible dates in source and public build",async()=>{
  for(const scriptPath of ["live.js","public-build/live.js"]){
    const quote={symbol:"NABIL",intraday:{status:"ok",ltp:500,change:0,percent_change:0,
      open:500,high:501,low:499,volume:100,turnover:50000,trades:2,previous_close:500},freshness:{}};
    const byId=loadLive(async url=>{
      if(url==="/v1/live/status")return response({market:{scheduled_session:"CLOSED"}});
      if(url==="/v1/live/market")return response({});
      if(url==="/v1/universe/symbols")return response({symbols:[]});
      if(url.startsWith("/v1/live/quote/"))return response({...quote,symbol:url.split("/").pop()});
      if(url==="/v1/research/financial-overview?symbol=NABIL")return response({symbol:"NABIL"});
      if(url==="/v1/scan")return response({mode:"research_only",results:[]});
      if(url.startsWith("/v1/live/floorsheet/"))return response({status:"unavailable",reason:"no_session"});
      return response({});
    },scriptPath);
    byId("chart-symbol").value="NABIL";
    await byId("chart-symbol").handlers.change();
    await tick();
    await tick();
    assert.match(byId("live-quote-strip").innerHTML,/FRESHNESS UNKNOWN — source timestamp unavailable or invalid/);
    assert.match(byId("company-profile").innerHTML,/FRESHNESS UNKNOWN — source timestamp unavailable or invalid/);
    quote.freshness={last_updated:"2026-12-16T10:00:00Z",age_seconds:1800,stale:true};
    byId("chart-symbol").value="ADBL";
    await byId("chart-symbol").handlers.change();
    await tick();
    await tick();
    assert.match(byId("live-quote-strip").innerHTML,/as of 2026-12-16T10:00:00Z · 30m old · STALE/);
    assert.match(byId("company-profile").innerHTML,/as of 2026-12-16T10:00:00Z · 30m old · STALE/);
    quote.freshness={last_updated:"2026-02-30T10:00:00Z",age_seconds:null,stale:true};
    byId("chart-symbol").value="CFCL";
    await byId("chart-symbol").handlers.change();
    await tick();
    await tick();
    assert.match(byId("live-quote-strip").innerHTML,/FRESHNESS UNKNOWN — source timestamp unavailable or invalid/);
    assert.match(byId("company-profile").innerHTML,/FRESHNESS UNKNOWN — source timestamp unavailable or invalid/);
  }
});


test("financial dashboard preserves source units, periods and provenance without applying unverified hints",async()=>{
  const payload={
    symbol:"NABIL",production_eligible:false,action:"RESEARCH_REVIEW_ONLY",
    review:{status:"UNAVAILABLE",policy:"research_only"},
    fundamentals:{
      status:"OK",reporting_period:"2083Q2",reporting_period_label:"Q2 FY2083",
      metrics:{revenue:"1234567.50",eps:"12.3456",market_value:{value:"2500000.00",unit:"NPR"}},
      published_dates:["2026-11-15"],fetched_at:"2026-11-16T01:00:00Z",available_at:"2026-11-16T02:00:00Z",
      source_sha256:"source-sha",source_payload_sha256:"payload-sha",fetch_id:"fund-fetch",
      parser_version:"parser-1",finality_status:"preliminary",source_validation_status:"verified",
      coverage:"partial",unit:null,unit_hint:"NPR thousands",unit_normalization_factor:null,
      unit_status:"unresolved_source_unit_mapping",figures_basis:"reported"
    },
    valuation:{
      status:"OK",metrics:{pe_ratio:"12.50"},metric_kind:{pe_ratio:"multiple"},
      completeness:{coverage:"partial",partial:true},
      timestamps:{published_at:"2026-11-15T00:00:00Z",acquired_at:"2026-11-16T01:00:00Z",
        available_at:"2026-11-16T02:00:00Z",decision_at:"2026-11-17T00:00:00Z"},
      inputs:{price:"500",price_date:"2026-11-16",price_source_sha256:"price-sha",
        price_evidence_tier:"research",identity:{isin:"NP0000000000",instrument_type:"equity"},
        security_identity_status:"verified"},
      trust_tier:"research_only",fetch_id:"valuation-fetch",parser_version:"parser-2",
      finality_status:"preliminary",authentication:{binding:{authenticated:true,checks_performed:2}}
    },
    quarantine:{quarantined_metrics:0,prior_conflicts:0,dataset:{quarantined_metrics_total:0,prior_conflicts_total:0}}
  };
  let overviewRequest;
  const {byId}=evidencePanel("financial-dashboard.js",async(url,options)=>{
    if(url.endsWith("financial-symbols"))return response({symbols:[],symbol_count:0});
    overviewRequest={url,options};return response(payload);
  });
  await tick();
  byId("financial-symbol").value="NABIL";
  await byId("financial-run").handlers.click();
  const rendered=textTree(byId("financial-results"));
  assert.equal(overviewRequest.options.credentials,"same-origin");
  assert.match(rendered,/Q2 FY2083/);
  assert.match(rendered,/1,234,567\.5/);
  assert.match(rendered,/12\.3456/);
  assert.match(rendered,/2,500,000 NPR/);
  assert.match(rendered,/Metric unit mapping unavailable/);
  assert.match(rendered,/unresolved_source_unit_mapping/);

  assert.match(rendered,/Unverified unit hint \(not applied\) NPR thousands/);
  assert.match(rendered,/Unit normalization factor \(not applied\) unavailable/);
  assert.match(rendered,/reported/);
  for(const token of ["source-sha","payload-sha","fund-fetch","parser-1","valuation-fetch","price-sha","Acquired / source available at","Decision at"])
    assert.ok(rendered.includes(token),token);
});

test("cached quote feed is labelled degraded even when cached freshness appears recent",async()=>{
  const payload={data_class:"live_provisional",generated_at_npt:"2026-12-16T14:00:00+05:45",
    live:{status:"ok",degraded:true,served_stale:true},
    freshness:{status:"computed",observed_at_utc:"2026-12-16T08:00:00Z",
      symbols_with_timestamp:10,stale_symbols_gt_15min:0,newest_age_seconds:10}};
  const h=loadPanel(app,async url=>{
    if(url==="/health")return response({status:"ok"});
    if(url==="/v1/research/readiness")return response({mode:"research_only"});
    if(url==="/v1/market-health")return response({});
    if(url==="/v1/symbols")return response({symbols:[]});
    if(url==="/v1/live/market")return response(payload);
    return response({});
  });
  await tick();
  assert.match(h("live-freshness-note").textContent,/LIVE FEED DEGRADED — cached quote rows were served after an upstream fetch failure/);
  assert.doesNotMatch(h("live-freshness-note").textContent,/No stale symbols reported/);
});

test("missing quote-feed metadata is not inferred from response assembly",async()=>{
  const payload={data_class:"live_provisional",generated_at_npt:"2026-12-16T14:00:00+05:45",
    freshness:{status:"computed",observed_at_utc:"2026-12-16T08:00:00Z",
      symbols_with_timestamp:10,stale_symbols_gt_15min:0,newest_age_seconds:10}};
  const h=loadPanel(app,async url=>{
    if(url==="/health")return response({status:"ok"});
    if(url==="/v1/research/readiness")return response({mode:"research_only"});
    if(url==="/v1/market-health")return response({});
    if(url==="/v1/symbols")return response({symbols:[]});
    if(url==="/v1/live/market")return response(payload);
    return response({});
  });
  await tick();
  assert.match(h("live-freshness-note").textContent,/LIVE FEED SOURCE STATUS UNKNOWN/);
  assert.match(h("live-freshness-note").textContent,/assembled at 2026-12-16T14:00:00\+05:45/);
  assert.doesNotMatch(h("live-freshness-note").textContent,/No stale symbols reported/);
});

test("unavailable quote source is distinct from successful feed with unknown freshness",async()=>{
  const payload={data_class:"live_provisional",generated_at_npt:"2026-12-16T14:00:00+05:45",
    live:{status:"unavailable",reason:"fetch_failed"},
    freshness:{status:"unknown"}};
  const h=loadPanel(app,async url=>{
    if(url==="/health")return response({status:"ok"});
    if(url==="/v1/research/readiness")return response({mode:"research_only"});
    if(url==="/v1/market-health")return response({});
    if(url==="/v1/symbols")return response({symbols:[]});
    if(url==="/v1/live/market")return response(payload);
    return response({});
  });
  await tick();
  assert.match(h("live-freshness-note").textContent,/LIVE FEED UNAVAILABLE — fetch_failed/);
});

test("freshness snapshots without valid observation timestamps are never shown as current",async()=>{
  for(const observation of [undefined,"2026-02-30T10:00:00Z"]){
    const freshness={status:"computed",symbols_with_timestamp:10,
      stale_symbols_gt_15min:0,newest_age_seconds:10};
    if(observation!==undefined)freshness.observed_at_utc=observation;
    const live={data_class:"live_provisional",generated_at_npt:"2026-12-16T14:00:00+05:45",live:{status:"ok"},freshness};
    const h=loadPanel(app,async url=>{
      if(url==="/health")return response({status:"ok"});
      if(url==="/v1/research/readiness")return response({mode:"research_only"});
      if(url==="/v1/market-health")return response({});
      if(url==="/v1/symbols")return response({symbols:[]});
      if(url==="/v1/live/market")return response(live);
      return response({});
    });
    await tick();
    assert.match(h("live-freshness-note").textContent,/FRESHNESS UNKNOWN — freshness observation time is missing or invalid/);
    assert.match(h("live-freshness-note").textContent,/cached ages are not treated as current/);
  }
});

test("live polling and initial refresh use one freshness-note renderer",()=>{
  const appSource=fs.readFileSync(path.join(root,"app.js"),"utf8");
  const liveSource=fs.readFileSync(path.join(root,"live.js"),"utf8");
  assert.ok(appSource.includes("window.renderLiveFreshness=renderLiveFreshness"));
  assert.ok(liveSource.includes('window.renderLiveFreshness({ status: "fulfilled", value: m })'));
  assert.ok(liveSource.includes('window.renderLiveFreshness({ status: "rejected", reason: e })'));
  assert.ok(!liveSource.includes("lfn.textContent"));
});
test("service worker cache version changes to invalidate cached frontend scripts",()=>{
  const worker=fs.readFileSync(path.join(root,"sw.js"),"utf8");
  const publicWorker=fs.readFileSync(path.join(root,"public-build","sw.js"),"utf8");
  assert.deepEqual(Buffer.from(worker),Buffer.from(publicWorker));
  assert.match(worker,/const CACHE = "nepse-shell-v14"/);
});
