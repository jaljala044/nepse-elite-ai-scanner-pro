"use strict";
const byId = id => document.getElementById(id);
// PWA: register the versioned shell service worker. The worker never caches
// API responses; offline use shows the app's honest unavailable states.
if ("serviceWorker" in navigator) {
  addEventListener("load", () => { navigator.serviceWorker.register("sw.js?v=32").catch(() => {}); });
}
// Offline/online status surfaced on the existing connection indicator.
function netStatus(){
  if (!navigator.onLine) set("connection","Offline — application shell loaded from cache; live market data is unavailable.");
  else if (byId("api-status") && byId("api-status").textContent === "OFFLINE") set("connection","API unreachable. No live market data is displayed.");
}
addEventListener("offline", netStatus);
addEventListener("online", () => { set("connection","Back online — refreshing…"); refresh(); });
// Local UI preference persistence (non-sensitive view settings only).
const PREFS = ["chart-frame", "strategy-mode", "broker-context-mode", "broker-filter"];
function restorePrefs(){
  try {
    const p = JSON.parse(localStorage.getItem("nepse-ui-prefs") || "{}");
    for (const id of PREFS) { const el = byId(id); if (el && typeof p[id] === "string" && el.tagName === "SELECT") el.value = p[id]; }
  } catch (e) { /* storage unavailable — ignore */ }
}
function savePref(id){
  try {
    const p = JSON.parse(localStorage.getItem("nepse-ui-prefs") || "{}");
    p[id] = byId(id).value; localStorage.setItem("nepse-ui-prefs", JSON.stringify(p));
  } catch (e) { /* storage unavailable — ignore */ }
}
restorePrefs();
for (const id of PREFS) { const el = byId(id); if (el) el.addEventListener("change", () => savePref(id)); }
const labels = {market_structure:"Market structure",ipda:"IPDA 20 / 40 / 60",zone_lifecycle:"FVG and order blocks",multitimeframe:"Multi-timeframe SMC",broker_confluence:"Broker footprint confluence",combined_strategy:"Combined strategy"};
let loadedSymbols = [];
let generation=0;
function set(id,value){byId(id).textContent=String(value);}
async function get(path){const response=await fetch(path,{cache:"no-store",signal:AbortSignal.timeout(10000)});if(!response.ok)throw new Error("HTTP "+response.status);return response.json();}
function renderSymbols(){const q=byId("filter").value.trim().toUpperCase();const fragment=document.createDocumentFragment();for(const symbol of loadedSymbols.filter(s=>s.includes(q))){const el=document.createElement("span");el.textContent=symbol;fragment.append(el);}byId("symbols").replaceChildren(fragment);}
function resetDashboardCards(){
  const ids=["overview-indices","overview-breadth","overview-tops","overview-sectors","home-summary","home-market-timestamp"];
  for(const id of ids){const el=byId(id);if(el)el.textContent="Loading…";}
}
function overviewNumber(value, suffix = "", signed = false){
  if(!Number.isFinite(value))return "Unavailable";
  return (signed&&value>=0?"+":"")+value.toFixed(2)+suffix;
}
function overviewNode(tag, label, className){
  const node=document.createElement(tag);
  if(className)node.className=className;
  node.textContent=label;
  return node;
}
function overviewRow(className, label, value, direction){
  const row=overviewNode("div","",className);
  const trend=Number.isFinite(direction)?(direction>0?"up":direction<0?"down":""):"";
  row.append(overviewNode("strong",label||"Unknown"),document.createTextNode(" "),overviewNode("span",value,trend));
  return row;
}
function showOverviewCard(id, rows){
  const card=byId(id);
  if(!card)return;
  if(rows.length)card.replaceChildren(...rows);
  else card.textContent="Unavailable";
}
function populateDashboardCards(marketData){
  const summary=marketData?.summary;
  const summaryRows=summary?.status==="ok"&&Array.isArray(summary.data)?summary.data.filter(x=>x&&typeof x.detail==="string"&&x.detail.trim()).slice(0,12).map(x=>{
    const tile=overviewNode("div","","home-stat");
    tile.append(overviewNode("small",x.detail),overviewNode("strong",Number.isFinite(x.value)&&x.value>=0?x.value.toLocaleString("en-US",{maximumFractionDigits:2}):"Unavailable"));
    return tile;
  }):[];
  showOverviewCard("home-summary",summaryRows);
  const timestamp=marketData?.generated_at_npt;
  const ts=typeof timestamp==="string"&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+05:45$/.test(timestamp)?timestamp:null;
  if(byId("home-market-timestamp"))set("home-market-timestamp",ts?"Snapshot assembled "+ts+" · not a trading-session date":"Snapshot time unavailable");
  const rawIndices=marketData?.indices?.data;
  const indices=Array.isArray(rawIndices)?rawIndices.slice(0,4)
    .filter(i=>i&&typeof i==="object")
    .map(i=>overviewRow("index-item",i.index,
      overviewNumber(i.currentValue ?? i.close)+" · "+overviewNumber(i.change,"",true)+" ("+overviewNumber(i.perChange,"%",true)+")",i.change)):[];
  showOverviewCard("overview-indices",indices);

  const breadth=marketData?.breadth;
  const counts=[breadth?.advancing,breadth?.declining,breadth?.unchanged];
  const breadthRows=[];
  const validCount = v => Number.isSafeInteger(v) && v >= 0;
  if(counts.some(validCount)){
    const row=overviewNode("div","","breadth-item");
    row.append(...counts.map((value,i)=>overviewNode("span",
      ["Advancing: ","Declining: ","Unchanged: "][i]+(validCount(value)?value:"Unavailable"),["up","down",""][i])));
    breadthRows.push(row);
    if(counts.every(validCount) && counts.reduce((a,b)=>a+b,0)>0){
      const total=counts.reduce((a,b)=>a+b,0);
      const bar=overviewNode("div","","breadth-bar");
      bar.setAttribute("role","img");
      bar.setAttribute("aria-label",counts.map((v,i)=>["Advancing","Declining","Unchanged"][i]+": "+v).join(", "));
      counts.forEach((v,i)=>{const segment=overviewNode("span","",["breadth-up","breadth-down","breadth-flat"][i]);segment.setAttribute("style","flex-grow:"+v/total);bar.append(segment);});
      breadthRows.push(bar);
    }
  }
  showOverviewCard("overview-breadth",breadthRows);

  const tops=marketData?.top_stocks?.status==="ok"||marketData?.top_stocks?.status===undefined?marketData?.top_stocks?.data:null;
  const moverGrid=overviewNode("div","","movers-grid");
  let moverCount=0;
  for(const [key,label,metric,suffix,signed] of [["top_gainer","Top gainers","percentageChange","%",true],["top_loser","Top losers","percentageChange","%",true],["top_turnover","Top turnover (NPR)","turnover","",false],["top_trade","Top volume (shares)","shareTraded","",false]]){
    const group=overviewNode("div","","mover-group");
    group.append(overviewNode("h4",label));
    const items=Array.isArray(tops?.[key])?tops[key].filter(s=>s&&typeof s==="object").slice(0,10):[];
    moverCount+=items.length;
    const extra=overviewNode("details","","home-ranking-extra");
    extra.append(overviewNode("summary","View all "+items.length));
    items.forEach((s,i)=>{
      const symbol=typeof s.symbol==="string"?s.symbol:"";
      const row=overviewRow("mover-item",(i+1)+". "+(symbol||"Unknown"),overviewNumber(s[metric],suffix,signed),signed?s[metric]:null);
      if(/^[A-Z0-9._-]{1,20}$/.test(symbol)){
        const open=overviewNode("button","Open "+symbol,"home-symbol-open");
        open.setAttribute("type","button");
        open.addEventListener("click",()=>{if(typeof window.__nepseOpenSymbol==="function")window.__nepseOpenSymbol(symbol);else if(byId("chart-symbol")){byId("chart-symbol").value=symbol;window.location.hash="chart";}});
        row.append(open);
      }
      if(i<5)group.append(row);else extra.append(row);
    });
    if(items.length>5)group.append(extra);
    if(!items.length)group.append(overviewNode("p","Unavailable"));
    moverGrid.append(group);
  }
  const active=overviewNode("div","","mover-group");active.append(overviewNode("h4","Most active (transactions)"),overviewNode("p","Unavailable — transaction-count ranking not provided by this feed."));moverGrid.append(active);
  showOverviewCard("overview-tops",moverCount?[moverGrid]:[]);

  const rawSectors=marketData?.sector_values;
  const sectorRows=Array.isArray(rawSectors)?rawSectors.filter(s=>s&&typeof s.indexName==="string"&&s.indexName.trim()).map(s=>({
    name:s.indexName, change:Number.isFinite(s.value)&&s.value>0&&Number.isFinite(s.previous_value)&&s.previous_value>0?(s.value/s.previous_value-1)*100:null
  })):[];
  const sectors=sectorRows.filter(s=>Number.isFinite(s.change)).sort((a,b)=>b.change-a.change||a.name.localeCompare(b.name)).slice(0,10).map((s,i)=>overviewRow("sector-item",(i+1)+". "+s.name,overviewNumber(s.change,"%",true),s.change));
  const missing=sectorRows.filter(s=>!Number.isFinite(s.change)).length;
  if(missing)sectors.push(overviewNode("p",missing+" sector values unavailable; excluded from ranking."));
  showOverviewCard("overview-sectors",sectors);
}
function renderHealthGauge(score, label="Score"){
  const host=byId("health-gauge"); if(!host)return;
  host.replaceChildren();
  const v=score;
  if(!Number.isFinite(v)||v<0||v>100){const s=document.createElement("span");s.className="health-gauge-empty";s.textContent="Gauge unavailable — no verified score";host.append(s);return;}
  const val=Math.max(0,Math.min(100,v));
  const NS="http://www.w3.org/2000/svg";
  const svg=document.createElementNS(NS,"svg");
  svg.setAttribute("viewBox","0 0 160 100");svg.setAttribute("class","health-gauge-svg");
  svg.setAttribute("role","img");svg.setAttribute("aria-label",(label||"Score")+" "+val.toFixed(1)+" of 100");
  const bg=document.createElementNS(NS,"path");
  bg.setAttribute("d","M10 85 A70 70 0 0 1 150 85");bg.setAttribute("fill","none");bg.setAttribute("stroke","#293749");bg.setAttribute("stroke-width","12");bg.setAttribute("stroke-linecap","round");
  const fg=document.createElementNS(NS,"path");
  const L=(Math.PI*70).toFixed(1);
  fg.setAttribute("d","M10 85 A70 70 0 0 1 150 85");fg.setAttribute("fill","none");
  fg.setAttribute("stroke",val>=70?"#45d6c5":val>=40?"#f0d78e":"#e0705f");
  fg.setAttribute("stroke-width","12");fg.setAttribute("stroke-linecap","round");
  fg.setAttribute("stroke-dasharray",(L*val/100).toFixed(1)+" "+L);
  const valTxt=document.createElementNS(NS,"text");
  valTxt.setAttribute("x","80");valTxt.setAttribute("y","65");valTxt.setAttribute("text-anchor","middle");valTxt.setAttribute("class","health-gauge-value");
  valTxt.textContent=val.toFixed(1);
  const lblTxt=document.createElementNS(NS,"text");
  lblTxt.setAttribute("x","80");lblTxt.setAttribute("y","82");lblTxt.setAttribute("text-anchor","middle");lblTxt.setAttribute("class","health-gauge-label");
  lblTxt.textContent=label||"Score";
  svg.append(bg,fg,valTxt,lblTxt);host.append(svg);
}
window.renderSpeedometerGauge=renderHealthGauge;
function reset(){for(const id of ["equities","reviewed","api-status"])set(id,"—");for(const id of ["universe-status","validation"])set(id,"Unknown");set("policy","UNKNOWN");set("production","Disabled");set("ai","OFF");set("ranking","OFF");set("market-health","UNKNOWN");set("market-health-note","No verified market-health score.");set("market-health-detail","Market-health evidence has not been loaded.");set("market-data-freshness","UNKNOWN");set("market-data-freshness-note","No verified session date returned.");renderHealthGauge(null);byId("module-list").replaceChildren(document.createTextNode("Research readiness unavailable."));if(byId("universe-recon"))set("universe-recon","Universe reconciliation unavailable.");if(byId("record-counts"))set("record-counts","Record counts unavailable.");loadedSymbols=[];set("symbol-count","Unknown");renderSymbols();resetDashboardCards();}
async function refresh(){const current=++generation;reset();set("connection","Connecting to research API…");const [health,readiness,market,symbols,liveMarket]=await Promise.allSettled([get("/health"),get("/v1/research/readiness"),get("/v1/market-health"),get("/v1/symbols"),get("/v1/live/market")]);if(current!==generation)return;
if(health.status==="fulfilled"&&health.value?.status==="ok"){if(readiness.status==="fulfilled"&&readiness.value?.mode==="research_only"){set("api-status","ONLINE");set("connection","Research API connected · "+(health.value.mode||"mode unknown")+".");}else{set("api-status","DEGRADED");set("connection","API health reachable, but research readiness is unavailable. Evidence coverage cannot be confirmed.");}}else{set("api-status","OFFLINE");set("connection","API health check failed. No live market data is displayed.");}
if(readiness.status==="fulfilled"&&readiness.value?.mode==="research_only"){const d=readiness.value;set("equities",Number.isInteger(d.candidate_equities)?d.candidate_equities:"—");set("reviewed",Number.isInteger(d.canonical_reviewed_rows)?d.canonical_reviewed_rows:"—");set("universe-status",d.universe_available===true?"Available":d.universe_available===false?"Unavailable":"Unknown");set("validation",d.independent_strategy_validation===true?"Reported validated":d.independent_strategy_validation===false?"Not certified":"Unknown");set("policy",d.missing_evidence_policy||"UNKNOWN");set("production",d.production_recommendations_enabled===true?"Enabled":"Disabled");set("ai",d.ai_recommendations_enabled===true?"ON":"OFF");set("ranking",d.ranking_enabled===true?"ON":"OFF");
const ur=d.universe_reconciliation||{};const rc=d.record_counts||{};
const fmtN=v=>Number.isInteger(v)?v.toLocaleString("en-US"):"UNKNOWN";
if(byId("universe-recon"))set("universe-recon","Universe: "+fmtN(ur.candidate_equities)+" candidates · "+fmtN(ur.symbols_with_loaded_price_history)+" with verified price history"+(ur.without_price_history!=null?" · "+fmtN(ur.without_price_history)+" awaiting admitted price evidence":"")+" — candidates without bars stay excluded, never estimated.");
if(byId("record-counts"))set("record-counts","Records: "+fmtN(rc.loaded_price_bars)+" loaded price bars · "+fmtN(rc.certification_rows)+" certification ledger rows (evaluated — not admitted/certified) · "+fmtN(rc.eligible_records)+" eligible · "+fmtN(rc.held_records)+" held/restricted · "+fmtN(rc.turnover_rows)+" turnover sidecar"+(rc.gap_fill_rows!=null?" · "+fmtN(rc.gap_fill_rows)+" gap-fill (research)":"")+" · latest session "+(rc.latest_session||"UNKNOWN")+" · admitted "+fmtN(rc.admitted_records??0));const fragment=document.createDocumentFragment();for(const [key,label] of Object.entries(labels)){const card=document.createElement("article");const heading=document.createElement("h3");heading.textContent=label;const p=document.createElement("p");p.textContent=typeof d.modules?.[key]==="string"?d.modules[key].replaceAll("_"," "):"Unavailable";card.append(heading,p);fragment.append(card);}byId("module-list").replaceChildren(fragment);}else{byId("module-list").replaceChildren(document.createTextNode("Research readiness unavailable."));}
if(market.status==="fulfilled"){const m=market.value||{};const score=m.market_health_score;set("market-health",Number.isFinite(score)&&score>=0&&score<=100?String(score):"UNKNOWN");set("market-health-note",(m.score_kind==="research_composite_descriptive_only"?"research composite (descriptive) · ":"")+(m.coverage_status||m.status||"No coverage status"));const session=m.decision_session;set("market-data-freshness",typeof session==="string"&&session.trim()&&session!=="UNKNOWN"?session:"UNKNOWN");const ts=typeof m.data_timestamp==="string"&&m.data_timestamp.trim()?m.data_timestamp:"not supplied";set("market-data-freshness-note",(typeof session==="string"&&session.trim()&&session!=="UNKNOWN"?"Latest verified trading session from loaded data; payload generated "+ts+".":"No verified market-data session is connected to the API.")+" Values are research-only.");const missing=Array.isArray(m.missing_components)?m.missing_components.join(", "):"none";const comps=m.components&&typeof m.components==="object"?Object.entries(m.components).map(([k,c])=>k+":"+(c&&c.status||"?")).join(" · "):"";set("market-health-detail","Regime: "+(m.regime||"unknown")+" · Confidence: "+(m.confidence||"unknown")+" · Coverage: "+(m.coverage_pct??"unknown")+"% · Components: "+comps+" · Missing: "+missing+". Methodology: equal-weight descriptive research composite over the listed components at decision_session "+(m.decision_session||"unknown")+"; observation dates differ per component. A different score in the Agent-6 regime panel (e.g. 42.1) is the frozen engine v3.1 regime score at its own decision date — a different methodology, not interchangeable with this composite. "+(m.note||""))+renderHealthGauge(score,"Market health");}else{set("market-health","UNKNOWN");set("market-health-note","Market-health endpoint unavailable.");set("market-health-detail","Could not retrieve market-health evidence.");set("market-data-freshness","UNKNOWN");set("market-data-freshness-note","Freshness cannot be verified while the market-health endpoint is unavailable.");renderHealthGauge(null);}
if(symbols.status==="fulfilled"&&Array.isArray(symbols.value?.symbols)){loadedSymbols=[...new Set(symbols.value.symbols.filter(s=>typeof s==="string"))].sort();set("symbol-count",loadedSymbols.length+" loaded symbols");renderSymbols();}else{set("symbol-count","Symbol service unavailable");}
populateDashboardCards(liveMarket.status==="fulfilled"?liveMarket.value:null);
}
function showPerformanceSelection(){
  const period=byId("performance-period")?.value, category=byId("performance-category")?.value;
  if(!["1W","1M","3M","6M","1Y"].includes(period)||!category)return;
  if(byId("performance-status"))set("performance-status",period+" · "+category+" — unavailable: qualified period-wide evidence and ranking endpoint not connected.");
}
for(const id of ["performance-period","performance-category"])byId(id)?.addEventListener("change",showPerformanceSelection);
byId("refresh").addEventListener("click",refresh);byId("filter").addEventListener("input",renderSymbols);refresh();