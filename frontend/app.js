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
function reset(){for(const id of ["equities","reviewed","api-status"])set(id,"—");for(const id of ["universe-status","validation"])set(id,"Unknown");set("policy","UNKNOWN");set("production","Disabled");set("ai","OFF");set("ranking","OFF");set("market-health","UNKNOWN");set("market-health-note","No verified market-health score.");set("market-health-detail","Market-health evidence has not been loaded.");set("market-data-freshness","UNKNOWN");set("market-data-freshness-note","No verified session date returned.");byId("module-list").replaceChildren(document.createTextNode("Research readiness unavailable."));if(byId("universe-recon"))set("universe-recon","Universe reconciliation unavailable.");if(byId("record-counts"))set("record-counts","Record counts unavailable.");loadedSymbols=[];set("symbol-count","Unknown");renderSymbols();}
async function refresh(){const current=++generation;reset();set("connection","Connecting to research API…");const [health,readiness,market,symbols]=await Promise.allSettled([get("/health"),get("/v1/research/readiness"),get("/v1/market-health"),get("/v1/symbols")]);if(current!==generation)return;
if(health.status==="fulfilled"&&health.value?.status==="ok"){set("api-status","ONLINE");set("connection","Research API connected · "+(health.value.mode||"mode unknown")+".");}else{set("api-status","OFFLINE");set("connection","API health check failed. No live market data is displayed.");}
if(readiness.status==="fulfilled"&&readiness.value?.mode==="research_only"){const d=readiness.value;set("equities",Number.isInteger(d.candidate_equities)?d.candidate_equities:"—");set("reviewed",Number.isInteger(d.canonical_reviewed_rows)?d.canonical_reviewed_rows:"—");set("universe-status",d.universe_available===true?"Available":d.universe_available===false?"Unavailable":"Unknown");set("validation",d.independent_strategy_validation===true?"Reported validated":d.independent_strategy_validation===false?"Not certified":"Unknown");set("policy",d.missing_evidence_policy||"UNKNOWN");set("production",d.production_recommendations_enabled===true?"Enabled":"Disabled");set("ai",d.ai_recommendations_enabled===true?"ON":"OFF");set("ranking",d.ranking_enabled===true?"ON":"OFF");
const ur=d.universe_reconciliation||{};const rc=d.record_counts||{};
const fmtN=v=>Number.isInteger(v)?v.toLocaleString("en-US"):"UNKNOWN";
if(byId("universe-recon"))set("universe-recon","Universe: "+fmtN(ur.candidate_equities)+" candidates · "+fmtN(ur.symbols_with_loaded_price_history)+" with verified price history"+(ur.without_price_history!=null?" · "+fmtN(ur.without_price_history)+" awaiting admitted price evidence":"")+" — candidates without bars stay excluded, never estimated.");
if(byId("record-counts"))set("record-counts","Records: "+fmtN(rc.loaded_price_bars)+" loaded price bars · "+fmtN(rc.certification_rows)+" certification rows · "+fmtN(rc.eligible_records)+" eligible · "+fmtN(rc.held_records)+" held/restricted · "+fmtN(rc.turnover_rows)+" turnover sidecar"+(rc.gap_fill_rows!=null?" · "+fmtN(rc.gap_fill_rows)+" gap-fill (research)":"")+" · latest session "+(rc.latest_session||"UNKNOWN")+" · admitted "+fmtN(rc.admitted_records??0));const fragment=document.createDocumentFragment();for(const [key,label] of Object.entries(labels)){const card=document.createElement("article");const heading=document.createElement("h3");heading.textContent=label;const p=document.createElement("p");p.textContent=typeof d.modules?.[key]==="string"?d.modules[key].replaceAll("_"," "):"Unavailable";card.append(heading,p);fragment.append(card);}byId("module-list").replaceChildren(fragment);}else{byId("module-list").replaceChildren(document.createTextNode("Research readiness unavailable."));}
if(market.status==="fulfilled"){const m=market.value||{};const score=m.market_health_score;set("market-health",score===null||score===undefined?"UNKNOWN":String(score));set("market-health-note",(m.score_kind==="research_composite_descriptive_only"?"research composite (descriptive) · ":"")+(m.coverage_status||m.status||"No coverage status"));const session=m.decision_session;set("market-data-freshness",typeof session==="string"&&session.trim()&&session!=="UNKNOWN"?session:"UNKNOWN");const ts=typeof m.data_timestamp==="string"&&m.data_timestamp.trim()?m.data_timestamp:"not supplied";set("market-data-freshness-note",(typeof session==="string"&&session.trim()&&session!=="UNKNOWN"?"Latest verified trading session from loaded data; payload generated "+ts+".":"No verified market-data session is connected to the API.")+" Values are research-only.");const missing=Array.isArray(m.missing_components)?m.missing_components.join(", "):"none";const comps=m.components&&typeof m.components==="object"?Object.entries(m.components).map(([k,c])=>k+":"+(c&&c.status||"?")).join(" · "):"";set("market-health-detail","Regime: "+(m.regime||"unknown")+" · Confidence: "+(m.confidence||"unknown")+" · Coverage: "+(m.coverage_pct??"unknown")+"% · Components: "+comps+" · Missing: "+missing+". "+(m.note||""));}else{set("market-health","UNKNOWN");set("market-health-note","Market-health endpoint unavailable.");set("market-health-detail","Could not retrieve market-health evidence.");set("market-data-freshness","UNKNOWN");set("market-data-freshness-note","Freshness cannot be verified while the market-health endpoint is unavailable.");}
if(symbols.status==="fulfilled"&&Array.isArray(symbols.value?.symbols)){loadedSymbols=[...new Set(symbols.value.symbols.filter(s=>typeof s==="string"))].sort();set("symbol-count",loadedSymbols.length+" loaded symbols");renderSymbols();}else{set("symbol-count","Symbol service unavailable");}}
byId("refresh").addEventListener("click",refresh);byId("filter").addEventListener("input",renderSymbols);refresh();