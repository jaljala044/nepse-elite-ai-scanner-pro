"use strict";
const byId = id => document.getElementById(id);
// PWA: register the versioned shell service worker. The worker never caches
// API responses; offline use shows the app's honest unavailable states.
if ("serviceWorker" in navigator) {
  addEventListener("load", () => { navigator.serviceWorker.register("sw.js").catch(() => {}); });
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
  const ids=["overview-indices","overview-breadth","overview-tops","overview-sectors"];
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
  const trend=Number.isFinite(direction)?(direction>=0?"up":"down"):"";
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
  const rawIndices=marketData?.indices?.data;
  const indices=Array.isArray(rawIndices)?rawIndices.slice(0,4)
    .filter(i=>i&&typeof i==="object")
    .map(i=>overviewRow("index-item",i.index,
      overviewNumber(i.change,"",true)+" ("+overviewNumber(i.perChange,"%",true)+")",i.change)):[];
  showOverviewCard("overview-indices",indices);

  const breadth=marketData?.breadth;
  const counts=[breadth?.advancing,breadth?.declining,breadth?.unchanged];
  const breadthRows=[];
  if(counts.some(Number.isFinite)){
    const row=overviewNode("div","","breadth-item");
    row.append(...counts.map((value,i)=>overviewNode("span",
      ["▲ ","▼ ","— "][i]+(Number.isFinite(value)?value:"Unavailable"),["up","down",""][i])));
    breadthRows.push(row);
  }
  showOverviewCard("overview-breadth",breadthRows);

  const tops=marketData?.top_stocks?.data;
  const movers=["top_gainer","top_loser"].flatMap(key=>Array.isArray(tops?.[key])
    ?tops[key].slice(0,5).filter(s=>s&&typeof s==="object")
      .map(s=>overviewRow("mover-item",s.symbol,overviewNumber(s.percentageChange,"%",true),s.percentageChange)) : []);
  const moverGrid=overviewNode("div","","movers-grid");
  moverGrid.append(...movers);
  showOverviewCard("overview-tops",movers.length?[moverGrid]:[]);

  const rawSectors=marketData?.sector_values;
  const sectors=Array.isArray(rawSectors)?rawSectors.slice(0,6)
    .filter(s=>s&&typeof s==="object").map(s=>{
      const forming=s.intraday_forming===true;
      const change=!forming&&Number.isFinite(s.value)&&Number.isFinite(s.previous_value)&&s.previous_value>0
        ?(s.value-s.previous_value)/s.previous_value*100:null;
      const value=forming
        ? "FORMING — current-session close withheld"+(typeof s.as_of==="string"&&s.as_of.trim()?" · "+s.as_of:"")
        : overviewNumber(change,"%",true);
      return overviewRow("sector-item",s.indexName,value,forming?null:change);
    }):[];
  showOverviewCard("overview-sectors",sectors);
}
function validFreshnessObservationTimestamp(raw){
  if(typeof raw!=="string")return null;
  const m=raw.match(/^(\d{4})-(\d{2})-(\d{2})T([01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,9})?(Z|[+-](?:0\d|1[0-4]):[0-5]\d)$/);
  if(!m)return null;
  const year=Number(m[1]),month=Number(m[2]),day=Number(m[3]),offset=m[5];
  if(year<1||month<1||month>12||day<1||day>new Date(Date.UTC(year,month,0)).getUTCDate())return null;
  if(offset!=="Z"&&offset.slice(1,3)==="14"&&offset.slice(4)!=="00")return null;
  return Number.isFinite(Date.parse(raw))?raw:null;
}
function renderLiveFreshness(result){
  if(!byId("live-freshness-note"))return;
  if(result.status!=="fulfilled"){
    const message=result.reason&&result.reason.message;
    const detail=typeof message==="string"&&/^HTTP \d{3}$/.test(message)?message:"upstream request failed";
    set("live-freshness-note","LIVE FEED UNAVAILABLE — "+detail+". No stale fallback is displayed.");
    return;
  }
  const data=result.value&&typeof result.value==="object"?result.value:{};
  const freshness=data.freshness&&typeof data.freshness==="object"?data.freshness:{};
  const assembled=typeof data.generated_at_npt==="string"&&data.generated_at_npt.trim()
    ?"assembled at "+data.generated_at_npt:"assembly timestamp unavailable";
  // The producer must bind feed state separately from the freshness snapshot.
  // The current API omits this envelope, so fail closed instead of inferring
  // a successful fetch from a newly assembled response.
  const liveSource=data.live&&typeof data.live==="object"?data.live:null;
  if(!liveSource){
    set("live-freshness-note","LIVE FEED SOURCE STATUS UNKNOWN — the response did not include the quote-feed status; freshness is not shown; "+assembled+".");
    return;
  }
  if(liveSource.status==="unavailable"){
    const reason=typeof liveSource.reason==="string"&&liveSource.reason.trim()?liveSource.reason:"quote source unavailable";
    set("live-freshness-note","LIVE FEED UNAVAILABLE — "+reason+". No cached freshness is presented; "+assembled+".");
    return;
  }
  if(liveSource.served_stale===true||liveSource.degraded===true){
    set("live-freshness-note","LIVE FEED DEGRADED — cached quote rows were served after an upstream fetch failure; freshness is not current; "+assembled+".");
    return;
  }
  if(liveSource.status!=="ok"){
    set("live-freshness-note","LIVE FEED SOURCE STATUS UNKNOWN — quote-feed status is not verified; freshness is not shown; "+assembled+".");
    return;
  }
  if(freshness.status!=="computed"){
    set("live-freshness-note","LIVE FEED FRESHNESS UNKNOWN — no source timestamps are available; "+assembled+".");
    return;
  }
  const observedRaw=freshness.observed_at_utc||freshness.computed_at_utc||data.freshness_observed_at_utc;
  const observed=validFreshnessObservationTimestamp(observedRaw);
  if(!observed||Date.parse(observed)>Date.now()){
    set("live-freshness-note","LIVE FEED FRESHNESS UNKNOWN — freshness observation time is missing or invalid; cached ages are not treated as current; "+assembled+".");
    return;
  }
  const count=Number.isSafeInteger(freshness.symbols_with_timestamp)&&freshness.symbols_with_timestamp>=0
    ?freshness.symbols_with_timestamp:"UNKNOWN";
  const stale=Number.isSafeInteger(freshness.stale_symbols_gt_15min)&&freshness.stale_symbols_gt_15min>=0
    ?freshness.stale_symbols_gt_15min:"UNKNOWN";
  const newest=Number.isFinite(freshness.newest_age_seconds)&&freshness.newest_age_seconds>=0
    ?Math.round(freshness.newest_age_seconds/60)+"m":"UNKNOWN";
  const staleText=stale==="UNKNOWN"?"STALE COUNT UNKNOWN":stale>0
    ?"STALE — "+stale+" symbols older than 15 minutes as of "+observed
    :"No stale symbols reported as of "+observed;
  set("live-freshness-note",staleText+" · "+count+" timestamped symbols · newest quote age "+newest+
    " at observation time · observed "+observed+" · "+assembled+" · provisional research only.");
}
window.renderLiveFreshness=renderLiveFreshness;
function renderHealthGauge(score, label="Score"){
  const host=byId("health-gauge"); if(!host)return;
  host.replaceChildren();
  const v=Number(score);
  if(score===null||score===undefined||score===""||!isFinite(v)){const s=document.createElement("span");s.className="health-gauge-empty";s.textContent="Gauge unavailable — no verified score";host.append(s);return;}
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
if(market.status==="fulfilled"){const m=market.value||{};const score=m.market_health_score;set("market-health",score===null||score===undefined?"UNKNOWN":String(score));set("market-health-note",(m.score_kind==="research_composite_descriptive_only"?"research composite (descriptive) · ":"")+(m.coverage_status||m.status||"No coverage status"));const session=m.decision_session;set("market-data-freshness",typeof session==="string"&&session.trim()&&session!=="UNKNOWN"?session:"UNKNOWN");const ts=typeof m.data_timestamp==="string"&&m.data_timestamp.trim()?m.data_timestamp:"not supplied";set("market-data-freshness-note",(typeof session==="string"&&session.trim()&&session!=="UNKNOWN"?"Latest verified trading session from loaded data; payload generated "+ts+".":"No verified market-data session is connected to the API.")+" Values are research-only.");const missing=Array.isArray(m.missing_components)?m.missing_components.join(", "):"none";const comps=m.components&&typeof m.components==="object"?Object.entries(m.components).map(([k,c])=>k+":"+(c&&c.status||"?")).join(" · "):"";set("market-health-detail","Regime: "+(m.regime||"unknown")+" · Confidence: "+(m.confidence||"unknown")+" · Coverage: "+(m.coverage_pct??"unknown")+"% · Components: "+comps+" · Missing: "+missing+". Methodology: equal-weight descriptive research composite over the listed components at decision_session "+(m.decision_session||"unknown")+"; observation dates differ per component. A different score in the Agent-6 regime panel (e.g. 42.1) is the frozen engine v3.1 regime score at its own decision date — a different methodology, not interchangeable with this composite. "+(m.note||""))+renderHealthGauge(score,"Market health");}else{set("market-health","UNKNOWN");set("market-health-note","Market-health endpoint unavailable.");set("market-health-detail","Could not retrieve market-health evidence.");set("market-data-freshness","UNKNOWN");set("market-data-freshness-note","Freshness cannot be verified while the market-health endpoint is unavailable.");renderHealthGauge(null);}
if(symbols.status==="fulfilled"&&Array.isArray(symbols.value?.symbols)){loadedSymbols=[...new Set(symbols.value.symbols.filter(s=>typeof s==="string"))].sort();set("symbol-count",loadedSymbols.length+" loaded symbols");renderSymbols();}else{set("symbol-count","Symbol service unavailable");}
populateDashboardCards(liveMarket.status==="fulfilled"?liveMarket.value:null);
renderLiveFreshness(liveMarket);
}
byId("refresh").addEventListener("click",refresh);byId("filter").addEventListener("input",renderSymbols);refresh();