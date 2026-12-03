"use strict";
/* Agent-6 frozen market-intelligence consumer panel.
   Reads GET /v1/research/agent6-market-intelligence{,/snapshot} —
   research-only producer artifacts (admitted_records=0). Missing or
   withheld datasets render explicit unavailable states; nothing is
   fabricated client-side. Supports historical decision-date selection
   and certified-session freshness display. */
(() => {
const $=id=>document.getElementById(id);
const get=path=>fetch(path,{cache:"no-store",signal:AbortSignal.timeout(30000)});
const esc=v=>{const d=document.createElement("div");d.textContent=String(v??"—");return d.innerHTML;};
const fmt=(v,d=4)=>v==null?"—":(typeof v==="number"?v.toFixed(d):v);

const FRESHNESS_LABEL={CURRENT:"CURRENT",HISTORICAL:"HISTORICAL (point-in-time)",
  STALE:"STALE — beyond certified sessions",UNKNOWN:"UNKNOWN — calendar unbound"};

async function loadAgent6(){
  const statusEl=$("a6-status"), out=$("a6-out");
  if(!statusEl||!out)return;
  const dateEl=$("a6-date");
  const decision=dateEl&&dateEl.value?dateEl.value:null;
  statusEl.textContent="Loading…";
  try{
    const qs=decision?`?decision_date=${encodeURIComponent(decision)}`:"";
    const [stResp,snResp]=await Promise.all([
      get("/v1/research/agent6-market-intelligence"),
      get("/v1/research/agent6-market-intelligence/snapshot"+qs)]);
    if(!stResp.ok||!snResp.ok)throw new Error("HTTP "+(stResp.status||snResp.status));
    const st=await stResp.json(), sn=await snResp.json();
    render(st,sn);
    const withheld=Object.entries(st.datasets||{}).filter(([,d])=>d.status!=="ok").map(([k])=>k);
    statusEl.textContent=`Feed ${st.status} · decision ${sn.decision_date||"—"} · freshness ${sn.freshness&&sn.freshness.status||"?"}`+
      (withheld.length?` · withheld: ${withheld.join(", ")}`:"")+" · research only";
  }catch(e){
    statusEl.textContent="Agent-6 market intelligence unavailable — "+e.message;
    out.innerHTML="";
  }
}

function tile(label,value,note){
  return `<div class="a6-tile"><small>${esc(label)}</small><strong>${esc(value)}</strong>${note?`<span>${esc(note)}</span>`:""}</div>`;
}

function render(st,sn){
  const out=$("a6-out");if(!out)return;
  const s=sn.summary||{};
  const fresh=sn.freshness||{};
  const warn=(sn.withheld_reasons||[]).concat(
    Object.entries(sn).filter(([k,v])=>v&&typeof v==="object"&&v.status&&v.status!=="ok"&&!["breadth","regime","risk_dashboard","exposure_rules","sector_rotation","freshness","summary","point_in_time"].includes(k)).map(([k,v])=>`${k}:${v.reason||v.status}`));
  let html=`<div class="a6-badges">
    <span class="a6-badge a6-${(fresh.status||"unknown").toLowerCase()}">${esc(FRESHNESS_LABEL[fresh.status]||fresh.status||"UNKNOWN")}</span>
    <span class="a6-badge">research_only · admitted_records=0</span>
    ${sn.status==="partial"?'<span class="a6-badge a6-warn">PARTIAL — some datasets withheld</span>':""}
    ${sn.status==="withheld"?'<span class="a6-badge a6-warn">WITHHELD</span>':""}
  </div>`;
  html+=`<div class="a6-tiles">
    ${tile("Market health",fmt(s.market_health_score,1),`coverage ${fmt(s.score_coverage_weight,2)}`)}
    ${tile("Regime",s.regime||"—",s.mandatory_health_ok===false?"mandatory health incomplete":"")}
    ${tile("Risk level",s.risk_level||"—",`components ${fmt(s.components_available,0)}/6`)}
    ${tile("Exposure rule",s.exposure_rule||"—","research classification only")}
    ${tile("A/D ratio",fmt(s.advance_decline_ratio,3))}
    ${tile("% above 50DMA",fmt(s.pct_above_50dma==null?null:s.pct_above_50dma*100,1)+"%",`eligible coverage ${fmt(s.dma50_coverage==null?null:s.dma50_coverage*100,1)}%`)}
  </div>`;
  if(fresh.latest_certified_session)html+=`<p class="a6-note">Latest certified session: ${esc(fresh.latest_certified_session)} · producer decision: ${esc(fresh.latest_producer_decision_date||"—")}</p>`;
  // sector rotation table sorted by 1M RS rank (heatmap via rank intensity)
  const rot=(sn.sector_rotation&&sn.sector_rotation.sectors)||{};
  const secs=Object.entries(rot).map(([name,r])=>({name,...r}))
    .sort((a,b)=>(parseFloat(b.rank_pct_1M)||0)-(parseFloat(a.rank_pct_1M)||0));
  if(secs.length){
    html+=`<h4>Sector relative strength — ${esc(sn.sector_rotation.decision_date||"")} (${secs.length} sectors)</h4>
    <table class="v31-table a6-sector"><thead><tr><th>Sector</th><th>1M ret</th><th>RS 1M</th><th>Rank</th><th>1W RS</th><th>Rotation</th><th>Turnover share</th></tr></thead><tbody>`+
    secs.map(r=>{
      const rk=parseFloat(r.rank_pct_1M);
      const intensity=isFinite(rk)?Math.round(rk*100):0;
      const style=isFinite(rk)?` style="background:rgba(46,160,67,${(intensity/100*0.35).toFixed(2)})"`:"";
      return `<tr${style}><td>${esc(r.name)}</td><td>${fmt(parseFloat(r.ret_1M),4)}</td><td>${fmt(parseFloat(r.rs_1M),3)}</td><td>${isFinite(rk)?(intensity+"%"):"—"}</td><td>${fmt(parseFloat(r.rs_1W),3)}</td><td>${esc(r.rotation_transition||"—")}</td><td>${fmt(parseFloat(r.turnover_share),3)}</td></tr>`;
    }).join("")+"</tbody></table>";
  }
  // per-dataset status + withheld reasons (missing-data warnings)
  const ds=st.datasets||{};
  html+=`<h4>Dataset status</h4><table class="v31-table"><thead><tr><th>Dataset</th><th>Status</th><th>Rows</th><th>Latest</th></tr></thead><tbody>`+
    Object.entries(ds).map(([k,d])=>`<tr><td>${esc(k)}</td><td>${esc(d.status)}${d.reason?` — ${esc(d.reason)}`:""}</td><td>${esc(d.row_count??"—")}</td><td>${esc(d.latest_date||"—")}</td></tr>`).join("")+"</tbody></table>";
  if(warn.length)html+=`<p class="a6-warn">Withheld/missing inputs: ${esc(warn.slice(0,8).join("; ")+(warn.length>8?" …":""))}</p>`;
  html+=`<p class="a6-note">Producer: nepse-master-data ${esc((st.producer||{}).frozen_engine_sha||"").slice(0,8)} · manifest ${esc(st.manifest||"absent")} · exposure classifications never authorize trading.</p>`;
  out.innerHTML=html;
}

document.addEventListener("DOMContentLoaded",()=>{
  const btn=$("a6-run");if(btn)btn.addEventListener("click",loadAgent6);
  const dateEl=$("a6-date");if(dateEl)dateEl.addEventListener("change",loadAgent6);
});
})();
