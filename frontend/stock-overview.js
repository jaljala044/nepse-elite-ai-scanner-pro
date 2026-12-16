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
  function summarize(rows){
    validRows(rows);
    const latest=rows[rows.length-1],end=Date.parse(latest.date+"T00:00:00Z"),start=end-363*86400000;
    const startDate=new Date(start).toISOString().slice(0,10);
    const windowRows=rows.filter(row=>row.date>=startDate);
    const covered=rows[0].date<=startDate;
    if(!covered)return {status:"insufficient_history",latest:{...latest},range:null,required_start:startDate,available_start:rows[0].date};
    const high=Math.max(...windowRows.map(row=>row.high)),low=Math.min(...windowRows.map(row=>row.low));
    const position=high===low?50:Math.max(0,Math.min(100,(latest.close-low)/(high-low)*100));
    return {status:"available",latest:{...latest},range:{start:startDate,end:latest.date,high,low,position},required_start:startDate,available_start:rows[0].date};
  }
  function render(result,symbol){
    const byId=id=>root.document.getElementById(id);
    const set=(id,value)=>{const node=byId(id);if(node)node.textContent=String(value);};
    const fmt=value=>new Intl.NumberFormat("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2}).format(value);
    const clear=message=>{
      set("stock-overview-status",message);
      for(const id of ["date","open","high","low","close"])set("stock-overview-"+id,"—");
      set("stock-range-values","Unavailable");set("stock-range-low","Low —");set("stock-range-high","High —");
      set("stock-range-note","A full 364-day observed window is required. No prior symbol values are retained.");
      const track=byId("stock-range-track");if(track)track.setAttribute("aria-label","52-week range unavailable. A full 364-day observed window is required.");
      const marker=byId("stock-range-marker");if(marker)marker.hidden=true;
    };
    if(!result){clear("Select a symbol and load observed daily history.");return;}
    set("stock-overview-date",result.latest.date);
    for(const key of ["open","high","low","close"])set("stock-overview-"+key,fmt(result.latest[key]));
    if(result.status!=="available"){
      set("stock-overview-status",symbol+" · latest available daily session; 52-week range unavailable.");
      set("stock-range-values","Insufficient history");
      set("stock-range-low","Low —");set("stock-range-high","High —");
      set("stock-range-note","Available history begins "+result.available_start+"; a full 364-day window from "+result.required_start+" is required. No range is inferred.");
      const track=byId("stock-range-track");if(track)track.setAttribute("aria-label","52-week range unavailable because history is shorter than 364 calendar days.");
      const marker=byId("stock-range-marker");if(marker)marker.hidden=true;
      return;
    }
    const range=result.range;
    set("stock-overview-status",symbol+" · observed daily OHLC; latest session "+result.latest.date+".");
    set("stock-range-values",fmt(range.low)+" – "+fmt(range.high));
    set("stock-range-low","Low "+fmt(range.low));set("stock-range-high","High "+fmt(range.high));
    set("stock-range-note","Observed 364-day window "+range.start+" to "+range.end+". Source coverage and session completeness are not independently certified.");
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
