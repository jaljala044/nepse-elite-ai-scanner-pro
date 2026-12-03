/* Canonical release status panel (L4/T13).
   Renders /v1/research/release-status verbatim — every value comes
   from the API; UNAVAILABLE fields are shown as UNKNOWN, never as
   success. Research-only; production recommendations stay disabled. */
(async()=>{
const el=id=>document.getElementById(id);
const host=el("release-status-results");
const statusEl=el("release-status-status");
if(!host||!statusEl)return;
const fmt=v=>v===null||v===undefined?"UNKNOWN":(typeof v==="object"?JSON.stringify(v):String(v));
function row(k,v){const tr=document.createElement("tr");const a=document.createElement("td");a.textContent=k;const b=document.createElement("td");b.textContent=fmt(v);tr.append(a,b);return tr;}
try{
 const r=await fetch("/v1/research/release-status",{cache:"no-store",signal:AbortSignal.timeout(15000)});
 if(!r.ok)throw Error("http_"+r.status);
 const d=await r.json();
 const t=document.createElement("table");
 const cert=d.certification_coverage||{};
 const pend=(d.pending_human_decisions&&typeof d.pending_human_decisions==="object")?d.pending_human_decisions:{};
 const turn=d.turnover_coverage||{};
 const layers=(d.certification_layers&&typeof d.certification_layers==="object")?d.certification_layers:{};
 [
  ["Active generation",d.active_generation],
  ["Previous generation",d.previous_generation],
  ["Latest certified session",(d.latest_certified_session||{}).latest_certified_session??(d.latest_certified_session&&d.latest_certified_session.status)],
  ["Eligible records",cert.eligible_records??(cert.status||"UNKNOWN")],
  ["Blocked/unverified records",cert.blocked_or_unverified??"UNKNOWN"],
  ["Ledger rows",cert.ledger_rows??"UNKNOWN"],
  ["Authorized records",d.authorized_records],
  ["Admitted records",d.admitted_records],
  ["Restricted records",d.restricted_records],
  ["Pending human decisions",pend.total??(pend.status||"UNKNOWN")],
  ["Undecided (default DEFER)",pend.pending_defer??"UNKNOWN"],
  ["Unresolved decisions",pend.unresolved??"UNKNOWN"],
  ["Turnover sidecar rows",turn.sidecar_rows??(turn.sidecar_status||"UNKNOWN")],
  ["Turnover corroborated (EXACT_AGREE)",turn.corroboration_exact_agree??(turn.corroboration_status||"UNKNOWN")],
  ["Factual-complete records",(layers.factual_completeness||{}).COMPLETE??"UNKNOWN"],
  ["Mandatory-cert blocked",((layers.mandatory_certification||{}).BLOCKED_MISSING_MANDATORY_EVIDENCE)??"UNKNOWN"],
  ["Research only",d.research_only],
  ["Production recommendations",d.production_recommendations],
 ].forEach(([k,v])=>t.append(row(k,v)));
 host.replaceChildren(t);
 const warns=(d.missing_data_warnings||[]);
 statusEl.textContent="Release status loaded · "+warns.length+" data warnings · production recommendations DISABLED";
 if(warns.length){const w=document.createElement("ul");warns.forEach(x=>{const li=document.createElement("li");li.textContent=x;w.append(li);});host.after(w);}
}catch(e){
 statusEl.textContent="UNKNOWN — release status unavailable or invalid.";
 host.replaceChildren();
}
})();
