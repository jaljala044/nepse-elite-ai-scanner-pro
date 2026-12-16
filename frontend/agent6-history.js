"use strict";
/* Agent-6 historical daily OHLCV client (isolated module).
   GET /v1/research/historical/{symbol}?start=&end= — research-only
   typed bars with provenance, calendar validity, lifecycle
   restrictions and missing-session reporting. Fail-closed: any
   transport/HTTP/shape error yields status UNAVAILABLE, never a
   synthesized series. Does not touch shared navigation or chart
   architecture; consumers may bind the returned rows to any chart. */
window.Agent6History = (() => {
  const get = path => fetch(path, {cache:"no-store",
    signal:AbortSignal.timeout(30000),
    headers:{"Accept":"application/json"}});

  const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

  function validBar(r, verifiedGeneration){
    if(!r || !ISO_DATE.test(r.date||"") || r.data_class!=="research_candidate") return false;
    const values = ["open","high","low","close","volume"].map(k=>
      typeof r[k]==="number" || (typeof r[k]==="string" && /^[+-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?$/i.test(r[k]))
        ? Number(r[k]) : NaN);
    const [open, high, low, close, volume] = values;
    return values.every(Number.isFinite) && low>0 && volume>=0 &&
      high>=Math.max(open,close,low) && low<=Math.min(open,close) &&
      (r.eligibility_status==="RESEARCH_ONLY" ||
        (verifiedGeneration && r.eligibility_status==="ELIGIBLE" &&
          Array.isArray(r.restriction_flags) && r.restriction_flags.length===0));
  }

  const ISO_DT = /^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?)?$/;
  async function fetchDaily(symbol, opts){
    opts = opts || {};
    const sym = String(symbol||"").toUpperCase();
    const bad = r=>({status:"UNAVAILABLE", symbol:sym, rows:[],
              reasons:[r], admitted_records:0, certified:false});
    if(!/^[A-Z0-9]{1,20}$/.test(sym)) return bad("invalid_symbol");
    // GPT-P0-04: explicit decision cutoff is mandatory.
    if(!opts.decision_cutoff || !ISO_DT.test(String(opts.decision_cutoff)))
      return bad("missing_or_invalid_decision_cutoff");
    let qs = "decision_cutoff="+encodeURIComponent(opts.decision_cutoff);
    if(opts.start){ if(!ISO_DATE.test(opts.start)) return bad("invalid_start");
      qs += "&start="+encodeURIComponent(opts.start); }
    if(opts.end){ if(!ISO_DATE.test(opts.end)) return bad("invalid_end");
      qs += "&end="+encodeURIComponent(opts.end); }
    if(opts.generation_id)
      qs += "&generation_id="+encodeURIComponent(opts.generation_id);
    if(opts.release_id)
      qs += "&release_id="+encodeURIComponent(opts.release_id);
    try{
      const res = await get("/v1/research/historical/"+sym+"?"+qs);
      if(res.status===404){
        const body = await res.json().catch(()=>({}));
        return {status:"UNAVAILABLE", symbol:sym, rows:[],
                reasons:body.reasons||["not_found"],
                withheld_by_reason:body.withheld_by_reason||{},
                admitted_records:0, certified:false,
                research_only:true};
      }
      if(!res.ok) throw new Error("HTTP "+res.status);
      const body = await res.json();
      const verifiedGeneration = Boolean(opts.generation_id && opts.release_id &&
        body.generation_scoped===true && body.generation_id===opts.generation_id &&
        body.release_id===opts.release_id && body.admitted_records===0 &&
        body.production_promotion_allowed===false);
      if(opts.generation_id && !verifiedGeneration) return bad("generation_scope_unverified");
      const rows = Array.isArray(body.rows)?body.rows.filter(r=>validBar(r,verifiedGeneration)):[];
      return {status: rows.length? "RESEARCH_ONLY":"UNAVAILABLE",
              symbol:sym, rows:rows,
              restrictions:body.restrictions||[],
              missing_sessions_in_observed_span:
                body.missing_sessions_in_observed_span||[],
              missing_session_count:
                body.missing_session_count||0,
              withheld_by_reason:body.withheld_by_reason||{},
              provenance: body.rows && body.rows[0] &&
                body.rows[0].provenance || null,
              admitted_records:0,
              certified:body.certified===true,
              production_promotion_allowed:
                body.production_promotion_allowed===true,
              research_only:true};
    }catch(e){
      return {status:"UNAVAILABLE", symbol:sym, rows:[],
              reasons:["transport_error"], admitted_records:0,
              certified:false, research_only:true};
    }
  }

  // Chart-ready OHLC tuple series: [timestampMs,o,h,l,c,v]
  function toCandles(rows){
    return (rows||[]).map(r=>[
      Date.parse(r.date+"T00:00:00Z"),
      Number(r.open), Number(r.high), Number(r.low),
      Number(r.close), Number(r.volume)]);
  }

  return {fetchDaily, toCandles, validBar};
})();
