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

  function validBar(r){
    return r && ISO_DATE.test(r.date||"") &&
      ["open","high","low","close","volume"].every(k=>r[k]!=null) &&
      r.data_class==="research_candidate" &&
      r.eligibility_status==="RESEARCH_ONLY";
  }

  async function fetchDaily(symbol, opts){
    opts = opts || {};
    const sym = String(symbol||"").toUpperCase();
    if(!/^[A-Z0-9]{1,20}$/.test(sym))
      return {status:"UNAVAILABLE", symbol:sym, rows:[],
              reasons:["invalid_symbol"], admitted_records:0,
              certified:false};
    let qs = "";
    if(opts.start){ if(!ISO_DATE.test(opts.start))
        return {status:"UNAVAILABLE",symbol:sym,rows:[],
                reasons:["invalid_start"],admitted_records:0,
                certified:false};
      qs += "?start="+encodeURIComponent(opts.start);
    }
    if(opts.end){ if(!ISO_DATE.test(opts.end))
        return {status:"UNAVAILABLE",symbol:sym,rows:[],
                reasons:["invalid_end"],admitted_records:0,
                certified:false};
      qs += (qs?"&":"?")+"end="+encodeURIComponent(opts.end);
    }
    try{
      const res = await get("/v1/research/historical/"+sym+qs);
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
      const rows = Array.isArray(body.rows)?body.rows.filter(validBar):[];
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
