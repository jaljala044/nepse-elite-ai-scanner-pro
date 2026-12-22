"use strict";
/* V3.1 research engines panel: horizon screen, market health, sector
   rotation, trade plans, risk gates, investment review and signal
   history. All calls are research-only POST/GET contracts; missing or
   malformed evidence renders explicit unavailable states — nothing is
   fabricated client-side. */
(() => {
const $=id=>document.getElementById(id);
const post=(path,body)=>fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),cache:"no-store",signal:AbortSignal.timeout(60000)});
const get=path=>fetch(path,{cache:"no-store",signal:AbortSignal.timeout(30000)});
const esc=v=>{const d=document.createElement("div");d.textContent=String(v??"—");return d.innerHTML;};
const table=(headers,rows)=>{if(!rows.length)return "<p class='v31-empty'>No rows.</p>";return "<table class='v31-table'><thead><tr>"+headers.map(h=>"<th>"+esc(h)+"</th>").join("")+"</tr></thead><tbody>"+rows.map(r=>"<tr>"+r.map(c=>"<td>"+esc(c)+"</td>").join("")+"</tr>").join("")+"</tbody></table>";};

function readJsonFile(input){return new Promise((res,rej)=>{const f=input.files&&input.files[0];if(!f)return res(null);const r=new FileReader();r.onload=()=>{try{res(JSON.parse(r.result))}catch(e){rej(new Error("invalid JSON file"))}};r.onerror=()=>rej(new Error("file read failed"));r.readAsText(f);});}

function setStatus(id,msg){const el=$(id);if(el)el.textContent=msg;}
const requests = new Map();
function beginPanel(statusId,outId,message){
  const request=(requests.get(statusId)||0)+1;
  requests.set(statusId,request);
  $(outId)?.replaceChildren();
  setStatus(statusId,message);
  return ()=>requests.get(statusId)===request;
}


/* ---------- horizon screen ---------- */
async function runHorizonScreen(){
  const current=beginPanel("v31-hs-status","v31-hs-out","Evaluating…");
  try{
    const payload=await readJsonFile($("v31-hs-file"));
    if(!current())return;
    if(!payload){setStatus("v31-hs-status","Provide a candidates JSON file: {\"decision_time\":...,\"candidates\":{...}}.");return;}
    const body=payload.decision_time?payload:{decision_time:new Date().toISOString(),candidates:payload};
    const resp=await post("/v1/research/horizon-screen",body);
    if(!resp.ok)throw new Error("HTTP "+resp.status);
    const data=await resp.json();
    if(!current())return;
    renderHorizonScreen(data);
    setStatus("v31-hs-status",data.symbols_evaluated+" symbols · "+data.symbols_scored+" scored · "+data.symbols_withheld+" withheld · research only");
  }catch(e){if(!current())return;setStatus("v31-hs-status","Horizon screen unavailable — "+e.message);$("v31-hs-out").innerHTML="";}
}
function renderHorizonScreen(d){
  const host=$("v31-hs-out");if(!host)return;
  let html="";
  html+="<h4>Top 20</h4>"+table(["Symbol","Best composite","Coverage"],(d.top_20||[]).map(r=>[r.symbol,r.best_composite_score,r.coverage_status]));
  html+="<h4>Top 10 watchlist</h4>"+table(["Symbol","Best composite","Coverage"],(d.top_10_watchlist||[]).map(r=>[r.symbol,r.best_composite_score,r.coverage_status]));
  html+="<h4>Top 5 profiles</h4>"+table(["Symbol","T+2","Swing","Positional","Investment"],(d.top_5_profiles||[]).map(p=>[p.symbol,...["t_plus_2","swing","positional","investment"].map(h=>{const x=(p.horizons||{})[h]||{};return (x.action||"UNKNOWN")+"/"+(x.coverage_status||"—");})]));
  const syms=Object.keys(d.per_symbol||{}).slice(0,10);
  html+="<h4>Per-horizon detail (first 10 symbols)</h4>"+table(["Symbol","Horizon","Action","Status","Reasons"],syms.flatMap(s=>["t_plus_2","swing","positional","investment"].map(h=>{const x=((d.per_symbol[s].horizons||{})[h])||{};return[s,h,x.horizon_action||"UNKNOWN",x.status||"withheld",(x.reasons||[]).join("; ")];})));
  host.innerHTML=html;
}

/* ---------- market health ---------- */
async function runMarketHealth(){
  const current=beginPanel("v31-mh-status","v31-mh-out","Evaluating…");
  try{
    const payload=await readJsonFile($("v31-mh-file"));
    if(!current())return;
    if(!payload){setStatus("v31-mh-status","Provide market-health evidence JSON: {index_rows, equity_ohlcv_rows, as_of, ...}.");return;}
    const resp=await post("/v1/research/market-health",payload);
    if(!resp.ok)throw new Error("HTTP "+resp.status);
    const d=await resp.json();
    if(!current())return;
    const host=$("v31-mh-out");if(host)host.innerHTML="<pre class='v31-pre'>"+esc(JSON.stringify(d.market_health||d,null,1).slice(0,6000))+"</pre>";
    setStatus("v31-mh-status","Status: "+(d.status||(d.market_health&&d.market_health.status)||"returned"));
  }catch(e){if(!current())return;setStatus("v31-mh-status","Market health unavailable — "+e.message);const h=$("v31-mh-out");if(h)h.innerHTML="";}
}

/* ---------- investment review ---------- */
async function runInvestmentReview(){
  const current=beginPanel("v31-ir-status","v31-ir-out","Reviewing…");
  try{
    const payload=await readJsonFile($("v31-ir-file"));
    if(!current())return;
    if(!payload){setStatus("v31-ir-status","Provide investment-review JSON: {as_of_date, snapshot:{symbol,...}, fundamentals_record_ids?, valuation_record_ids?}.");return;}
    const resp=await post("/v1/research/investment-review",payload);
    if(!resp.ok)throw new Error("HTTP "+resp.status);
    const d=await resp.json();
    if(!current())return;
    const host=$("v31-ir-out");if(host)host.innerHTML="<pre class='v31-pre'>"+esc(JSON.stringify(d,null,1).slice(0,6000))+"</pre>";
    setStatus("v31-ir-status","Status: "+(d.status||"returned")+" · action: "+(d.action||"—")+" · production_eligible: "+String(d.production_eligible));
  }catch(e){if(!current())return;setStatus("v31-ir-status","Investment review unavailable — "+e.message);const h=$("v31-ir-out");if(h)h.innerHTML="";}
}

/* ---------- signal history ---------- */
async function runSignalHistory(){
  const current=beginPanel("v31-sg-status","v31-sg-out","Loading…");
  try{
    const resp=await get("/v1/research/signals?limit=100");
    if(!resp.ok)throw new Error("HTTP "+resp.status);
    const d=await resp.json();
    if(!current())return;
    const rows=(d.signals||[]).map(s=>{const r=s.record||s;return[s.symbol,r.horizon,r.action||r.classification,r.decision_time];});
    const host=$("v31-sg-out");if(host)host.innerHTML=table(["Symbol","Horizon","Action","Decision time"],rows);
    setStatus("v31-sg-status",(d.count||0)+" frozen research signals · outcomes tracked separately · no execution records");
  }catch(e){if(!current())return;setStatus("v31-sg-status","Signal history unavailable — "+e.message);const h=$("v31-sg-out");if(h)h.innerHTML="";}
}

/* ---------- sector rotation / risk gates / trade plan ---------- */
async function postTo(path,fileId,statusId,outId,label){
  const current=beginPanel(statusId,outId,"Evaluating…");
  try{
    const payload=await readJsonFile($(fileId));
    if(!current())return;
    if(!payload){setStatus(statusId,"Provide "+label+" evidence JSON file.");return;}
    const resp=await post(path,payload);
    if(!resp.ok)throw new Error("HTTP "+resp.status);
    const d=await resp.json();
    if(!current())return;
    const host=$(outId);if(host)host.innerHTML="<pre class='v31-pre'>"+esc(JSON.stringify(d,null,1).slice(0,6000))+"</pre>";
    setStatus(statusId,label+" evaluated · research only");
  }catch(e){if(!current())return;setStatus(statusId,label+" unavailable — "+e.message);const h=$(outId);if(h)h.innerHTML="";}
}

function wire(id,fn){const el=$(id);if(el)el.addEventListener("click",fn);}
wire("v31-hs-run",runHorizonScreen);
wire("v31-mh-run",runMarketHealth);
wire("v31-ir-run",runInvestmentReview);
wire("v31-sg-run",runSignalHistory);
wire("v31-sr-run",()=>postTo("/v1/research/sector-rotation","v31-sr-file","v31-sr-status","v31-sr-out","Sector rotation"));
wire("v31-rg-run",()=>postTo("/v1/research/risk-gates","v31-rg-file","v31-rg-status","v31-rg-out","Risk gates"));
wire("v31-tp-run",()=>postTo("/v1/research/trade-plan","v31-tp-file","v31-tp-status","v31-tp-out","Trade plan"));
})();
