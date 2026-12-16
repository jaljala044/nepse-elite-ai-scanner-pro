/* Company detail hub: one symbol context, no DOM snapshots or recursive hooks. */
"use strict";
(() => {
  const el = id => document.getElementById(id);
  const section = el("stock-details");
  if (!section) return;
  const tabs = [...section.querySelectorAll("[role=tab]")];
  const panels = [...section.querySelectorAll("[role=tabpanel]")];
  let symbol = "", generation = 0;
  let pending = null, intradayPending = null;
  const NS = "http://www.w3.org/2000/svg";

  function select(tab, focus = false) {
    tabs.forEach(t => {
      const active = t === tab;
      t.classList.toggle("active", active);
      t.setAttribute("aria-selected", String(active));
      t.tabIndex = active ? 0 : -1;
    });
    panels.forEach(p => {
      const active = p.id === tab.getAttribute("aria-controls");
      p.hidden = !active;
      p.classList.toggle("active", active);
    });
    if (focus) tab.focus();
  }
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => select(t));
    t.addEventListener("keydown", e => {
      let n;
      if (e.key === "ArrowRight") n = (i + 1) % tabs.length;
      else if (e.key === "ArrowLeft") n = (i + tabs.length - 1) % tabs.length;
      else if (e.key === "Home") n = 0;
      else if (e.key === "End") n = tabs.length - 1;
      else return;
      e.preventDefault(); select(tabs[n], true);
    });
  });

  function numeric(value) {
    if (typeof value !== "number" &&
        !(typeof value === "string" && /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(value.trim()))) {
      throw Error("invalid numeric OHLCV");
    }
    const n = Number(value);
    if (!Number.isFinite(n)) throw Error("nonfinite price");
    return n;
  }
  function calendarDate(value) {
    if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
    const date = new Date(value + "T00:00:00Z");
    return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
  }

  function authFailure(sym, kind, error) {
    const message = String(error?.message || error);
    if (message === "HTTP 401") {
      return "AUTHENTICATION REQUIRED — " + sym + " " + kind +
        " requires the trusted same-origin authenticated proxy session.";
    }
    if (message === "HTTP 403") {
      return "ACCESS DENIED — the authenticated session is not authorized to view " +
        sym + " " + kind + ".";
    }
    return "UNAVAILABLE — " + sym + " " + kind + ": " + message;
  }

  function make(parent, tag, attrs, text) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, String(v));
    if (text !== undefined) n.textContent = text;
    parent.append(n); return n;
  }
  function render(rows, hostId = "sd-chart-container", label = "research-only candidate candlesticks; observations only") {
    const host = el(hostId);
    host.replaceChildren();
    const data = rows.slice(-120);
    if (!data.length) return;
    const svg = make(host, "svg", {viewBox:"0 0 960 340", role:"img",
      "aria-label": symbol + " " + label});
    const lo = Math.min(...data.map(b => b.low)), hi = Math.max(...data.map(b => b.high));
    const span = hi-lo || Math.max(hi*.01,1), y = p => 255-(p-lo)/span*230;
    const step = 860/data.length, vmax = Math.max(1,...data.map(b=>b.volume));
    for (let i=0;i<=4;i++) {
      const price = lo+span*i/4;
      make(svg,"line",{x1:12,x2:872,y1:y(price),y2:y(price),stroke:"#293749"});
      make(svg,"text",{x:880,y:y(price)+4,fill:"#98a8bc","font-size":12},price.toFixed(2));
    }
    data.forEach((b,i)=>{
      const x=12+(i+.5)*step, color=b.close>=b.open?"#45d6a0":"#ef6874";
      const g=make(svg,"g",{"data-date":b.date});
      make(g,"title",{},b.date+" O "+b.open+" H "+b.high+" L "+b.low+" C "+b.close+" V "+b.volume);
      make(g,"line",{x1:x,x2:x,y1:y(b.high),y2:y(b.low),stroke:color});
      make(g,"rect",{x:x-step*.32,y:Math.min(y(b.open),y(b.close)),width:Math.max(1,step*.64),
        height:Math.max(1,Math.abs(y(b.open)-y(b.close))),fill:color});
      make(g,"rect",{x:x-step*.32,y:310-b.volume/vmax*44,width:Math.max(1,step*.64),
        height:b.volume/vmax*44,fill:color,opacity:.55});
    });
    make(svg,"text",{x:12,y:331,fill:"#98a8bc","font-size":12},data[0].date);
    make(svg,"text",{x:872,y:331,fill:"#98a8bc","font-size":12,"text-anchor":"end"},data.at(-1).date);
  }

  async function loadCandidates(sym, id) {
    const status=el("sd-chart-status"), summary=el("sd-candidate-summary"), host=el("sd-chart-container");
    status.textContent=summary.textContent="Loading "+sym+" candidate history…";
    host.replaceChildren();
    if(pending) pending.abort();
    const request = new AbortController(); pending=request;
    const timeout = setTimeout(()=>request.abort(),12000);
    try {
      const response=await fetch("/v1/research/candidate-history/"+encodeURIComponent(sym),
        {cache:"no-store",credentials:"same-origin",signal:request.signal});
      if(!response.ok) throw Error("HTTP "+response.status);
      const d=await response.json();
      if(id!==generation)return;
      if(d.symbol!==sym || d.research_only!==true || d.certified!==false ||
          d.admitted_records!==0 || d.data_class!=="research_candidate" || d.production_promotion_allowed!==false ||
          d.status!=="RESEARCH_ONLY" || !Array.isArray(d.rows) || !d.rows.length){
        const reason=Array.isArray(d.reasons)?d.reasons.join("; "):"no supported observations";
        status.textContent=summary.textContent="UNAVAILABLE — "+sym+" candidate history: "+reason;
        return;
      }
      const seen=new Set();
      const rows=d.rows.map(b=>{
        if(!b || !calendarDate(b.date) ||
            b.date<"2015-01-01" || seen.has(b.date))throw Error("invalid or duplicate date");
        const x={date:b.date}; seen.add(b.date);
        for(const k of ["open","high","low","close","volume"]){
          x[k]=numeric(b[k]);
        }
        if(x.low<=0||x.high<Math.max(x.open,x.close,x.low)||x.low>Math.min(x.open,x.close)||
            x.volume<0||!Number.isInteger(x.volume))throw Error("invalid candle");
        return x;
      }).sort((a,b)=>a.date.localeCompare(b.date));
      const missing=Array.isArray(d.missing_partitions)&&d.missing_partitions.length ? " · missing partitions: "+d.missing_partitions.join(", ") : "";
      const conflicts=Array.isArray(d.conflicting_dates_withheld)?d.conflicting_dates_withheld.length:0;
      const withheld=Number.isInteger(d.invalid_rows)&&d.invalid_rows>0?" · "+d.invalid_rows+" source rows withheld":"";
      const text=sym+" · "+rows.length+" candidate observations · "+rows[0].date+" to "+rows.at(-1).date+
        " · RESEARCH ONLY / UNCERTIFIED · "+conflicts+" conflicting dates withheld"+withheld+missing;
      summary.textContent=text;status.textContent=text+" · showing last "+Math.min(rows.length,120)+" observed candles; no certified session spacing.";
      render(rows);
    } catch(e) {
      if(id!==generation)return;
      host.replaceChildren();
      status.textContent=summary.textContent=authFailure(sym,"candidate history",e);
    } finally {clearTimeout(timeout);if(pending===request)pending=null;}
  }

  async function loadIntraday() {
    if (!symbol) return;
    const sym=symbol, id=generation, session=el("sd-intraday-date").value,
          interval=el("sd-intraday-interval").value, source=el("sd-intraday-source").value,
          status=el("sd-intraday-status"), host=el("sd-intraday-chart");
    if(intradayPending) intradayPending.abort();
    host.replaceChildren();
    if(!calendarDate(session)){status.textContent="Select a valid historical session.";return;}
    const request=new AbortController(); intradayPending=request;
    const timeout=setTimeout(()=>request.abort(),12000);
    status.textContent="Loading "+sym+" timestamp-qualified evidence…";
    try {
      const q=new URLSearchParams({session_date:session,interval,source});
      const response=await fetch("/v1/research/intraday/"+encodeURIComponent(sym)+"?"+q,
        {cache:"no-store",credentials:"same-origin",signal:request.signal});
      if(!response.ok)throw Error("HTTP "+response.status);
      const d=await response.json();
      if(id!==generation || intradayPending!==request)return;
      if(d.symbol!==sym || d.session_date!==session || d.interval!==interval || d.source!==source ||
          d.data_class!=="research_candidate_intraday" || d.research_only!==true || d.certified!==false ||
          d.admitted_records!==0 || d.production_promotion_allowed!==false ||
          d.status!=="RESEARCH_ONLY" || !Array.isArray(d.rows) || !d.rows.length){
        status.textContent="UNAVAILABLE — "+sym+" · "+(Array.isArray(d.reasons)?d.reasons.join("; "):"no supported candles");
        return;
      }
      const seen=new Set(), rows=d.rows.map(b=>{
        if(!b || b.interval!==interval || b.ambiguous_ties!==0 || !Number.isInteger(b.bucket_min) ||
            b.bucket_min<0 || b.bucket_min>=1440 || seen.has(b.bucket_min) ||
            typeof b.first_time!=="string" || !/^\d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(b.first_time))
          throw Error("invalid candle identity or chronology");
        seen.add(b.bucket_min);
        const x={date:interval==="SESSION"?session:b.first_time.slice(0,8),bucket:b.bucket_min};
        for(const k of ["open","high","low","close","volume"]){
          x[k]=numeric(b[k]);
        }
        if(x.low<=0||x.high<Math.max(x.open,x.close)||x.low>Math.min(x.open,x.close)||
            x.volume<=0||!Number.isInteger(x.volume))throw Error("invalid candle geometry");
        return x;
      }).sort((a,b)=>a.bucket-b.bucket);
      render(rows,"sd-intraday-chart","research-only intraday observed candles; no inferred buckets");
      status.textContent=sym+" · "+session+" · "+interval+" · "+source+" · "+rows.length+
        " supported observations · "+d.withheld_ambiguous_buckets+
        " ambiguous buckets withheld · RESEARCH ONLY / UNCERTIFIED · observed order, not continuous spacing";
    }catch(e){
      if(id===generation && intradayPending===request){
        host.replaceChildren();status.textContent=authFailure(sym,"intraday history",e);
      }
    }finally{clearTimeout(timeout);if(intradayPending===request)intradayPending=null;}
  }
  el("sd-intraday-load").addEventListener("click",loadIntraday);
  ["sd-intraday-date","sd-intraday-interval","sd-intraday-source"].forEach(id=>
    el(id).addEventListener("change",()=>{
      if(intradayPending)intradayPending.abort();
      intradayPending=null;
      el("sd-intraday-chart").replaceChildren();
      el("sd-intraday-status").textContent="Selection changed. Load selected historical evidence.";
    }));

  document.addEventListener("nepse:symbol-open", event=>{
    const sym=String(event.detail?.symbol||"").trim().toUpperCase();
    if(!/^[A-Z0-9._-]{1,20}$/.test(sym))return;
    if(intradayPending)intradayPending.abort();
    intradayPending=null;
    el("sd-intraday-chart").replaceChildren();
    el("sd-intraday-status").textContent="Select session and interval for "+sym+".";
    symbol=sym;section.hidden=false;el("sd-symbol").textContent=sym;
    const profile=el("company-profile");
    if(profile)el("sd-profile-content").append(profile);
    select(tabs[0]);
    loadCandidates(sym,++generation);
  });
  section.querySelectorAll("[data-jump]").forEach(b=>b.addEventListener("click",()=>{
    if(!symbol)return;
    for(const id of ["chart-symbol","broker-symbol","live-fs-symbol","financial-symbol","scan-symbols"]){
      const n=el(id);if(n)n.value=symbol;
    }
    if(b.dataset.jump==="broker"){
      const end=el("broker-end"),start=el("broker-start");
      if(end&&!end.value)end.value=new Date().toISOString().slice(0,10);
      if(start&&!start.value){const d=new Date();d.setUTCDate(d.getUTCDate()-120);start.value=d.toISOString().slice(0,10);}
    }
    const run=el(b.dataset.run);if(run)run.click();
    location.hash=b.dataset.jump;
  }));
  // Compatibility entrypoint calls the original owner of symbol context once.
  window.openStockDetails = sym => window.__nepseOpenSymbol?.(sym);
})();
