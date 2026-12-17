"use strict";
(function(root){
  function validRows(rows){
    if(!Array.isArray(rows)||!rows.length)throw new TypeError("Daily history is unavailable");
    let previous="";
    for(const row of rows){
      if(!row||typeof row.date!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(row.date)||row.date<=previous)throw new TypeError("Daily history must be ordered and unique");
      const t=Date.parse(row.date+"T00:00:00Z");
      if(!Number.isFinite(t)||new Date(t).toISOString().slice(0,10)!==row.date)throw new TypeError("Invalid session date");
      const {open,high,low,close}=row;
      if(![open,high,low,close].every(Number.isFinite)||low<=0||high<Math.max(open,close)||low>Math.min(open,close))throw new TypeError("Invalid daily OHLC");
      previous=row.date;
    }
  }
  function nepalToday(){
    const parts=new Intl.DateTimeFormat("en-US",{timeZone:"Asia/Kathmandu",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date()),values=Object.fromEntries(parts.map(part=>[part.type,part.value]));
    return values.year+"-"+values.month+"-"+values.day;
  }
  function summarize(rows,asOfDate=nepalToday()){
    validRows(rows);
    const asOf=typeof asOfDate==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(asOfDate)?Date.parse(asOfDate+"T00:00:00Z"):NaN;
    if(!Number.isFinite(asOf)||new Date(asOf).toISOString().slice(0,10)!==asOfDate)throw new TypeError("Invalid as-of date");
    const latest=rows[rows.length-1];if(latest.date>asOfDate)throw new TypeError("Future-dated daily history is ineligible");
    const end=Date.parse(latest.date+"T00:00:00Z"),start=end-363*86400000;
    const startDate=new Date(start).toISOString().slice(0,10);
    const windowRows=rows.filter(row=>row.date>=startDate);
    // Trading sessions do not occur every calendar day. Require an observed
    // session near the start of the requested 364-day window; a lone old row
    // plus today's row must not masquerade as full-window coverage.
    const firstWindowDate=windowRows[0]?.date;
    const firstWindowTime=firstWindowDate?Date.parse(firstWindowDate+"T00:00:00Z"):NaN;
    const covered=Number.isFinite(firstWindowTime)
      && firstWindowTime>=start
      && firstWindowTime-start<=14*86400000
      && windowRows.length>=200;
    if(!covered)return {status:"insufficient_history",latest:{...latest},range:null,required_start:startDate,available_start:rows[0].date,window_start_observed:firstWindowDate||null,window_session_count:windowRows.length};
    const high=Math.max(...windowRows.map(row=>row.high)),low=Math.min(...windowRows.map(row=>row.low));
    const position=high===low?50:Math.max(0,Math.min(100,(latest.close-low)/(high-low)*100));
    return {status:"available",latest:{...latest},range:{start:startDate,end:latest.date,high,low,position},required_start:startDate,available_start:rows[0].date,window_session_count:windowRows.length};
  }
  function render(result,symbol){
    const byId=id=>root.document.getElementById(id);
    const set=(id,value)=>{const node=byId(id);if(node)node.textContent=String(value);};
    const fmt=value=>new Intl.NumberFormat("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2}).format(value);
    const clear=message=>{
      set("stock-overview-status",message);
      for(const id of ["date","open","high","low","close"])set("stock-overview-"+id,"—");
      set("stock-range-values","Unavailable");set("stock-range-low","Low —");set("stock-range-high","High —");
      set("stock-range-note","The loaded observations must span the full inclusive 364-calendar-day window. No prior symbol values are retained.");
      const track=byId("stock-range-track");if(track)track.setAttribute("aria-label","52-week range position unavailable. A full 364-day observed window is required.");
      const marker=byId("stock-range-marker");if(marker)marker.hidden=true;
    };
    if(!result){clear("Select a symbol and load observed daily history.");return;}
    set("stock-overview-date",result.latest.date);
    for(const key of ["open","high","low","close"])set("stock-overview-"+key,fmt(result.latest[key]));
    if(result.status!=="available"){
      set("stock-overview-status",symbol+" · latest available daily session; 52-week range unavailable.");
      set("stock-range-values","Insufficient history");
      set("stock-range-low","Low —");set("stock-range-high","High —");
      set("stock-range-note","Available history begins "+result.available_start+"; a full 364-day window requires an observed session within its first 14 days and at least 200 in-window sessions; received "+result.window_session_count+". No range is inferred.");
      const track=byId("stock-range-track");if(track)track.setAttribute("aria-label","52-week range position unavailable because history is shorter than 364 calendar days.");
      const marker=byId("stock-range-marker");if(marker)marker.hidden=true;
      return;
    }
    const range=result.range;
    set("stock-overview-status",symbol+" · observed daily OHLC; latest session "+result.latest.date+".");
    set("stock-range-values",fmt(range.low)+" – "+fmt(range.high));
    set("stock-range-low","Low "+fmt(range.low));set("stock-range-high","High "+fmt(range.high));
    set("stock-range-note","Observed 364-day window "+range.start+" to "+range.end+" with "+result.window_session_count+" sessions. Source provenance and independent session completeness are not certified.");
    const track=byId("stock-range-track");if(track)track.setAttribute("aria-label","52-week range position: latest close "+fmt(result.latest.close)+", "+range.position.toFixed(1)+" percent of observed range from "+fmt(range.low)+" to "+fmt(range.high)+".");
    const marker=byId("stock-range-marker");if(marker){marker.hidden=false;marker.style.left=range.position+"%";}
  }
  const api=Object.freeze({summarize,validRows});
  if(typeof module==="object"&&module.exports)module.exports=api;else root.NepseStockOverview=api;
  if(root.document?.addEventListener)root.document.addEventListener("nepse-chart-data-error",event=>{const detail=event.detail||{};const symbol=typeof detail.symbol==="string"?detail.symbol:"Selected symbol";const message=typeof detail.message==="string"?detail.message:"Daily history unavailable";render(null,"");const status=root.document.getElementById("stock-overview-status");if(status)status.textContent=symbol+" · UNKNOWN — "+message;});
  if(root.document?.addEventListener)root.document.addEventListener("nepse-chart-data",event=>{
    const detail=event.detail||{};
    try{render(summarize(detail.dailyRows||[]),detail.symbol||"");}
    catch(error){render(null,"");const status=root.document.getElementById("stock-overview-status");if(status)status.textContent="UNKNOWN — "+error.message;}
  });
})(typeof globalThis==="object"?globalThis:this);
