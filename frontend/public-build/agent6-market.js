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

let snapshotGeneration = 0;
async function loadAgent6(){
  const statusEl=$("a6-status"), out=$("a6-out");
  if(!statusEl||!out)return;
  const request = ++snapshotGeneration;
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
    if(request !== snapshotGeneration)return;
    render(st,sn);
    const withheld=Object.entries(st.datasets||{}).filter(([,d])=>d.status!=="ok").map(([k])=>k);
    statusEl.textContent=`Feed ${st.status} · decision ${sn.decision_date||"—"} · freshness ${sn.freshness&&sn.freshness.status||"?"}`+
      (withheld.length?` · withheld: ${withheld.join(", ")}`:"")+" · research only";
  }catch(e){
    if(request !== snapshotGeneration)return;
    statusEl.textContent="Agent-6 market intelligence unavailable — "+e.message;
    out.innerHTML="";
  }
}

function tile(label,value,note){
  return `<div class="a6-tile"><small>${esc(label)}</small><strong>${esc(value)}</strong>${note?`<span>${esc(note)}</span>`:""}</div>`;
}

function render(st,sn){
  const out=$("a6-out");if(!out)return;
  const row=k=>{const d=sn[k];return d&&d.status==="ok"&&d.row?d.row:null;};
  const rg=row("regime"),rk=row("risk_dashboard"),ex=row("exposure_rules"),br=row("breadth");
  const rot=sn.sector_rotation&&sn.sector_rotation.status==="ok"?sn.sector_rotation:null;
  const s={}; // unified view across dataset rows
  if(rg){s.market_health_score=rg.health_score_0_100;s.score_coverage_weight=rg.score_coverage_weight;
    s.regime=rg.regime_v2;s.mandatory_health_ok=rg.mandatory_health_ok;}
  if(rk){s.risk_level=rk.risk_level;s.components_available=rk.components_available;
    s.volatility_20d_ann=rk.volatility_20d_ann;s.drawdown_from_52w_high=rk.drawdown_from_52w_high;
    s.turnover_vs_prior20d_avg=rk.turnover_vs_prior20d_avg;s.n_risk_flags=rk.n_risk_flags;}
  if(ex){s.exposure_rule=ex.exposure_rule;}
  if(br){const a=parseFloat(br.advancing),d=parseFloat(br.declining);
    s.advancing=br.advancing;s.declining=br.declining;
    s.advance_decline_ratio=(isFinite(a)&&isFinite(d)&&d>0)?a/d:null;
    s.pct_above_50dma=br.pct_above50;s.dma50_coverage=br.dma50_coverage;}
  const fresh=sn.freshness||{};
  const warn=(sn.withheld_reasons||[]).concat(
    ["breadth","regime","risk_dashboard","exposure_rules","sector_rotation"]
      .filter(k=>sn[k]&&sn[k].status&&sn[k].status!=="ok")
      .map(k=>`${k}:${sn[k].reason||sn[k].status}`));
  let html=`<div class="a6-badges">
    <span class="a6-badge a6-${(fresh.status||"unknown").toLowerCase()}">${esc(FRESHNESS_LABEL[fresh.status]||fresh.status||"UNKNOWN")}</span>
    <span class="a6-badge">research_only · admitted_records=0</span>
    ${sn.status==="partial"?'<span class="a6-badge a6-warn">PARTIAL — some datasets withheld</span>':""}
    ${sn.status==="withheld"?'<span class="a6-badge a6-warn">WITHHELD</span>':""}
  </div>`;
  html+=`<div class="a6-tiles">
    ${tile("Market health",fmt(s.market_health_score,1),`coverage ${fmt(s.score_coverage_weight,2)}`)}
    ${tile("Regime",s.regime||"—",(s.mandatory_health_ok===false||s.mandatory_health_ok==="False")?"mandatory health incomplete":"")}
    ${tile("Risk level",s.risk_level||"—",`components ${fmt(s.components_available,0)}/6`)}
    ${tile("Exposure rule",s.exposure_rule||"—","research classification only")}
    ${tile("A/D ratio",fmt(s.advance_decline_ratio,3),s.advancing!=null?`${s.advancing} adv / ${s.declining} dec`:"")}
    ${tile("% above 50DMA",fmt(s.pct_above_50dma==null?null:s.pct_above_50dma*100,1)+"%",`eligible coverage ${fmt(s.dma50_coverage==null?null:s.dma50_coverage*100,1)}%`)}
    ${tile("Volatility 20d (ann.)",fmt(s.volatility_20d_ann,3),`drawdown ${fmt(s.drawdown_from_52w_high,3)}`)}
    ${tile("Turnover vs 20d avg",fmt(s.turnover_vs_prior20d_avg,3))}
  </div>`;
  if(fresh.latest_certified_session)html+=`<p class="a6-note">Latest certified session: ${esc(fresh.latest_certified_session)} · producer decision: ${esc(fresh.latest_producer_decision_date||"—")}</p>`;
  // sector rotation table sorted by 1M RS rank (heatmap via rank intensity)
  const secs=rot?Object.values(rot.sectors||{}).map(r=>({name:r.sector,...r}))
    .sort((a,b)=>(parseFloat(b.rank_pct_1M)||0)-(parseFloat(a.rank_pct_1M)||0)):[];
  if(secs.length){
    html+=`<h4>Sector relative strength — ${esc(rot.decision_date||"")} (${secs.length} sectors)</h4>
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
  // Owner-testing: connect Agent-6 market intelligence on dashboard load
  // (was click-only, leaving the panel empty). Failures render the
  // panel's own unavailable state; nothing is fabricated.
  loadAgent6();
});
})();
