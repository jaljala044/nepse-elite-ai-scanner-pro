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
function resetDashboardCards(message="Loading…"){
  const ids=["overview-indices","overview-breadth","overview-tops","overview-sectors"];
  for(const id of ids){const el=byId(id);if(el)el.textContent=message;}
}
function populateDashboardCards(marketData){
  if(!marketData||typeof marketData!=="object")return;
  const make=(tag,className,text,host)=>{
    const el=document.createElement(tag);
    if(className)el.className=className;
    el.textContent=String(text);
    host.append(el);
    return el;
  };
  const stale=(host,source)=>{
    if(host&&(source?.served_stale===true||source?.degraded===true)){
      make("span","data-stale-indicator","STALE · cached fallback",host);
    }
  };
  const indices=byId("overview-indices");
  if(indices){
    indices.replaceChildren();
    if(Array.isArray(marketData.indices?.data)){
      for(const item of marketData.indices.data.slice(0,4)){
        const row=document.createElement("div");row.className="index-item";
        make("strong","",item.index??"Unavailable",row);
        const change=Number(item.change),pct=Number(item.perChange);
        const label=(Number.isFinite(change)?(change>=0?"+":"")+change.toFixed(2):"—")
          +" ("+(Number.isFinite(pct)?(pct>=0?"+":"")+pct.toFixed(2)+"%":"—")+")";
        make("span",Number.isFinite(change)?(change>=0?"up":"down"):"",label,row);
        indices.append(row);
      }
    }else{
      make("span","", "Unavailable",indices);
    }
    stale(indices,marketData.indices);
  }
  const breadth=byId("overview-breadth");
  if(breadth){
    breadth.replaceChildren();
    if(marketData.breadth&&marketData.breadth.status!=="unavailable"){
      const row=document.createElement("div");row.className="breadth-item";
      make("span","up","▲ "+(marketData.breadth.advancing??"—"),row);
      make("span","down","▼ "+(marketData.breadth.declining??"—"),row);
      make("span","","— "+(marketData.breadth.unchanged??"—"),row);
      breadth.append(row);
    }else{
      make("span","", "Unavailable",breadth);
    }
    stale(breadth,marketData.breadth);
  }
  const tops=byId("overview-tops");
  if(tops){
    tops.replaceChildren();
    if(marketData.top_stocks?.status==="ok"&&marketData.top_stocks.data){
      const grid=document.createElement("div");grid.className="movers-grid";
      const data=marketData.top_stocks.data||{};
      for(const [key,cls,sign] of [["top_gainer","up","+"],["top_loser","down",""]]){
        for(const item of (Array.isArray(data[key])?data[key]:[]).slice(0,5)){
          const row=document.createElement("div");row.className="mover-item "+cls;
          make("strong","",item.symbol??"—",row);
          const pct=Number(item.percentageChange);
          make("span","",Number.isFinite(pct)?sign+pct.toFixed(2)+"%":"—",row);
          grid.append(row);
        }
      }
      tops.append(grid);
    }else{
      make("span","", "Unavailable",tops);
    }
    stale(tops,marketData.top_stocks);
  }
  const sectors=byId("overview-sectors");
  if(sectors){
    sectors.replaceChildren();
    if(Array.isArray(marketData.sector_values)&&marketData.sector_values.length){
      for(const item of marketData.sector_values.slice(0,6)){
        const row=document.createElement("div");row.className="sector-item";
        make("strong","",item.indexName??"—",row);
        const current=item.value===null||item.value===undefined||item.value===""
          ?NaN:Number(item.value);
        const previous=item.previous_value===null||item.previous_value===undefined||item.previous_value===""
          ?NaN:Number(item.previous_value);
        const change=Number.isFinite(previous)&&previous>0&&Number.isFinite(current)
          ?(current-previous)/previous*100:null;
        make("span",change===null?"":(change>=0?"up":"down"),
          change===null?"—":(change>=0?"+":"")+change.toFixed(2)+"%",row);
        sectors.append(row);
      }
    }else{
      make("span","", "Unavailable",sectors);
    }
    stale(sectors,marketData.sector_indices);
  }
}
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
if(market.status==="fulfilled"){const m=market.value||{};const score=m.market_health_score;set("market-health",score===null||score===undefined?"UNKNOWN":String(score));set("market-health-note",(m.score_kind==="research_composite_descriptive_only"?"research composite (descriptive) · ":"")+(m.coverage_status||m.status||"No coverage status"));const session=m.decision_session;set("market-data-freshness",typeof session==="string"&&session.trim()&&session!=="UNKNOWN"?session:"UNKNOWN");const ts=typeof m.data_timestamp==="string"&&m.data_timestamp.trim()?m.data_timestamp:"not supplied";set("market-data-freshness-note",(typeof session==="string"&&session.trim()&&session!=="UNKNOWN"?"Latest verified trading session from loaded data; payload generated "+ts+".":"No verified market-data session is connected to the API.")+" Values are research-only.");const missing=Array.isArray(m.missing_components)?m.missing_components.join(", "):"none";const comps=m.components&&typeof m.components==="object"?Object.entries(m.components).map(([k,c])=>k+":"+(c&&c.status||"?")).join(" · "):"";set("market-health-detail","Regime: "+(m.regime||"unknown")+" · Confidence: "+(m.confidence||"unknown")+" · Coverage: "+(m.coverage_pct??"unknown")+"% · Components: "+comps+" · Missing: "+missing+". Methodology: equal-weight descriptive research composite over the listed components at decision_session "+(m.decision_session||"unknown")+"; observation dates differ per component. A different score in the Agent-6 regime panel (e.g. 42.1) is the frozen engine v3.1 regime score at its own decision date — a different methodology, not interchangeable with this composite. "+(m.note||""))+renderHealthGauge(score,m.score_kind==="research_composite_descriptive_only"?"Research composite":"Score");}else{set("market-health","UNKNOWN");set("market-health-note","Market-health endpoint unavailable.");set("market-health-detail","Could not retrieve market-health evidence.");set("market-data-freshness","UNKNOWN");set("market-data-freshness-note","Freshness cannot be verified while the market-health endpoint is unavailable.");renderHealthGauge(null);}
if(symbols.status==="fulfilled"&&Array.isArray(symbols.value?.symbols)){loadedSymbols=[...new Set(symbols.value.symbols.filter(s=>typeof s==="string"))].sort();set("symbol-count",loadedSymbols.length+" loaded symbols");renderSymbols();}else{set("symbol-count","Symbol service unavailable");}
if(liveMarket.status==="fulfilled"){populateDashboardCards(liveMarket.value);}else{resetDashboardCards("Unavailable — live market data could not be retrieved.");}
}
byId("refresh").addEventListener("click",refresh);byId("filter").addEventListener("input",renderSymbols);refresh();