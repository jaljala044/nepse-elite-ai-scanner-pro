"use strict";
(() => {
const el=id=>document.getElementById(id), svg=el("price-chart");
const ns="http://www.w3.org/2000/svg";
let reviewed=false, drawings=[], anchor=null; let rows=[],events=[],symbol="",generation=0,structureGeneration=0;
function status(id,msg){el(id).textContent=msg;}
function node(tag,attrs,text){const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;svg.append(n);return n;}
function bucket(day,frame){if(frame==="monthly")return day.slice(0,7);const d=new Date(day+"T00:00:00Z");const shift=day<"2026-04-06"?d.getUTCDay():(d.getUTCDay()+6)%7;d.setUTCDate(d.getUTCDate()-shift);return d.toISOString().slice(0,10);}
function aggregate(frame){if(frame==="daily")return rows;const m=new Map();for(const r of rows){const k=bucket(r.date,frame),a=m.get(k);if(a){a.high=Math.max(a.high,r.high);a.low=Math.min(a.low,r.low);a.close=r.close;a.volume+=r.volume;a.date=r.date;}else m.set(k,{...r});}return [...m.values()].slice(0,-1);}
function draw(){svg.replaceChildren();status("chart-readout","");const frame=el("chart-frame").value, data=aggregate(frame).slice(-Number(el("chart-count").value));document.dispatchEvent(new CustomEvent("nepse-chart-data",{detail:{rows:data.map(r=>({...r})),frame}}));if(!data.length)return;const W=920, top=20, bottom=310, lo=Math.min(...data.map(r=>r.low)),hi=Math.max(...data.map(r=>r.high)),span=hi-lo||Math.max(1,hi*.01),y=p=>bottom-(p-lo)/span*(bottom-top),step=W/data.length,vmax=Math.max(1,...data.map(r=>r.volume));for(let i=0;i<=5;i++){const p=lo+span*i/5;node("line",{x1:10,x2:930,y1:y(p),y2:y(p),stroke:"#293749"});node("text",{x:935,y:y(p)+4,fill:"#98a8bc","font-size":12},p.toFixed(2));}
data.forEach((r,i)=>{const x=10+step*(i+.5),c=r.close>=r.open?"#45d6a0":"#ef6874";node("line",{x1:x,x2:x,y1:y(r.high),y2:y(r.low),stroke:c});node("rect",{x:x-step*.32,y:Math.min(y(r.open),y(r.close)),width:Math.max(1,step*.64),height:Math.max(1,Math.abs(y(r.close)-y(r.open))),fill:c});node("rect",{x:x-step*.32,y:410-r.volume/vmax*75,width:Math.max(1,step*.64),height:r.volume/vmax*75,fill:c,opacity:.65});if(i%Math.max(1,Math.floor(data.length/5))===0)node("text",{x,y:430,fill:"#98a8bc","font-size":11},r.date);});
if(frame==="daily"){for(const e of events){const i=data.findIndex(r=>r.date===e.date);if(i<0)continue;const x=10+step*(i+.5);if(["bos","choch"].includes(e.type)&&Number.isFinite(e.level)){node("text",{x,y:Math.max(12,y(e.level)-5),fill:"#f0d78e","font-size":10},e.type.toUpperCase());}if(["fvg","order_block"].includes(e.type)&&Number.isFinite(e.lower)&&Number.isFinite(e.upper)){const end=events.find(z=>z.zone_id===e.zone_id&&z.type==="zone_invalidated");const endIndex=end?data.findIndex(r=>r.date===end.date):-1;const x2=endIndex>=0?10+step*(endIndex+.5):930;node("rect",{x,y:y(e.upper),width:Math.max(0,x2-x),height:Math.max(1,y(e.lower)-y(e.upper)),fill:e.direction==="bullish"?"#45d6a0":"#ef6874",opacity:.14});}}}
const xAt=i=>10+step*(i+.5);
const line=(x1,y1,x2,y2,color="#b2a5ff")=>node("line",{x1,y1,x2,y2,stroke:color,"stroke-width":1.2,"pointer-events":"none"});
const label=(x,p,t,color="#b2a5ff")=>{if(p>=lo&&p<=hi)node("text",{x,y:y(p)-3,fill:color,"font-size":11},t);};
const ipda=Number(el("chart-ipda").value);
if(ipda&&reviewed&&frame==="daily"&&rows.length>=ipda){const w=rows.slice(-ipda),h=Math.max(...w.map(r=>r.high)),l=Math.min(...w.map(r=>r.low)),m=(h+l)/2;for(const [p,t] of [[h,"Range high"],[m,"Equilibrium"],[l,"Range low"]]){if(p>=lo&&p<=hi){line(10,y(p),930,y(p),"#f0d78e");label(15,p,t+" "+ipda,"#f0d78e");}}for(const [a,b,color] of [[m,h,"#ef6874"],[l,m,"#45d6a0"]]){const aa=Math.max(lo,a),bb=Math.min(hi,b);if(bb>aa)node("rect",{x:10,y:y(bb),width:920,height:y(aa)-y(bb),fill:color,opacity:.07,"pointer-events":"none"});}}
if(el("chart-profile").checked){const bins=Array(24).fill(0);for(const r of data){const a=Math.max(0,Math.min(23,Math.floor((r.low-lo)/span*24))),b=Math.max(a,Math.min(23,Math.floor((r.high-lo)/span*24)));for(let j=a;j<=b;j++)bins[j]+=r.volume/(b-a+1);}const max=Math.max(...bins),total=bins.reduce((a,b)=>a+b,0);if(max>0){const poc=bins.indexOf(max);let a=poc,b=poc,v=max;while(v<total*.7&&(a>0||b<23)){if(a>0&&(b===23||bins[a-1]>=bins[b+1]))v+=bins[--a];else v+=bins[++b];}bins.forEach((v,i)=>node("rect",{x:930-140*v/max,y:y(lo+span*(i+1)/24),width:140*v/max,height:290/24,fill:i>=a&&i<=b?"#648bd9":"#64748b",opacity:.36,"pointer-events":"none"}));for(const [p,t] of [[lo+span*(poc+.5)/24,"POC"],[lo+span*a/24,"VAL"],[lo+span*(b+1)/24,"VAH"]]){line(790,y(p),930,y(p),"#9dbbff");label(730,p,t,"#9dbbff");}}}
for(const d of drawings.filter(d=>d.frame===frame)){const a=data.findIndex(r=>r.date===d.a.date),b=data.findIndex(r=>r.date===d.b.date);if(a<0||b<0)continue;const x1=xAt(a),x2=xAt(b),y1=y(d.a.price),y2=y(d.b.price);if(d.tool==="horizontal")line(10,y1,930,y1);if(d.tool==="trend")line(x1,y1,x2,y2);if(d.tool==="rectangle")node("rect",{x:Math.min(x1,x2),y:Math.min(y1,y2),width:Math.abs(x2-x1),height:Math.abs(y2-y1),fill:"#b2a5ff",opacity:.18,stroke:"#b2a5ff"});if(d.tool==="channel"){line(x1,y1,x2,y2);line(x1,y1+Math.abs(y2-y1)*.25,x2,y2+Math.abs(y2-y1)*.25);}if(d.tool==="fib"){for(const f of [0,.236,.382,.5,.618,.786,1]){const p=d.b.price+(d.a.price-d.b.price)*f;line(Math.min(x1,x2),y(p),930,y(p));label(Math.min(x1,x2),p,(f*100).toFixed(1)+"% "+p.toFixed(2));}}}
svg.onclick=ev=>{const tool=el("chart-tool").value;if(tool==="none")return;const point=svg.createSVGPoint();point.x=ev.clientX;point.y=ev.clientY;const p=point.matrixTransform(svg.getScreenCTM().inverse());if(p.x<10||p.x>930||p.y<20||p.y>310)return;const i=Math.min(data.length-1,Math.floor((p.x-10)/step)),a={date:data[i].date,price:lo+(bottom-p.y)/(bottom-top)*span};if(tool==="horizontal"){drawings.push({tool,frame,a,b:a});draw();return;}if(!anchor){anchor=a;status("drawing-status","Select second point.");}else{drawings.push({tool,frame,a:anchor,b:a});anchor=null;status("drawing-status","Drawing added.");draw();}};
const cross=node("line",{x1:0,x2:0,y1:10,y2:410,stroke:"#98a8bc","stroke-dasharray":"4 4",visibility:"hidden"});svg.onpointermove=ev=>{const rect=svg.getBoundingClientRect(),px=(ev.clientX-rect.left)*1000/rect.width,i=Math.max(0,Math.min(data.length-1,Math.floor((px-10)/step))),r=data[i],x=10+step*(i+.5);cross.setAttribute("x1",x);cross.setAttribute("x2",x);cross.setAttribute("visibility","visible");status("chart-readout",r.date+"  O "+r.open+"  H "+r.high+"  L "+r.low+"  C "+r.close+"  V "+r.volume);};svg.onpointerleave=()=>cross.setAttribute("visibility","hidden");}
let historyModulePromise=null, historyRequest=null, historyResearchOnly=false;
function ensureHistoryModule(){
 if(window.Agent6History)return Promise.resolve(window.Agent6History);
 if(!historyModulePromise)historyModulePromise=new Promise((resolve,reject)=>{
  const script=document.createElement("script");script.src="/terminal/agent6-history.js";script.async=true;
  script.onload=()=>{
   if(window.Agent6History)resolve(window.Agent6History);
   else{historyModulePromise=null;script.remove();reject(Error("history_module_unavailable"));}
  };
  script.onerror=()=>{historyModulePromise=null;script.remove();reject(Error("history_module_load_failed"));};
  document.head.append(script);
 });
 return historyModulePromise;
}
function chartHistoryControls(){
 let controls=el("chart-history-controls");if(controls)return controls;
 controls=document.createElement("div");controls.id="chart-history-controls";controls.className="sd-intraday-controls";
 const field=(id,label,type,placeholder)=>{
  const wrap=document.createElement("label");wrap.textContent=label+" ";
  const input=document.createElement("input");input.id=id;input.type=type;
  if(placeholder)input.placeholder=placeholder;wrap.append(input);controls.append(wrap);return input;
 };
 field("chart-history-cutoff","Decision cutoff (required)","date");
 field("chart-history-generation","Generation ID (required)","text","immutable generation");
 field("chart-history-release","Release ID (required)","text","immutable release");
 el("chart-status").insertAdjacentElement("beforebegin",controls);
 return controls;
}
async function load(){
 const id=++generation;++structureGeneration;
 if(historyRequest)historyRequest.abort();historyRequest=null;
 rows=[];events=[];symbol="";reviewed=false;historyResearchOnly=false;drawings=[];anchor=null;draw();
 status("structure-status","Structural evidence not loaded.");
 const s=el("chart-symbol").value.trim().toUpperCase();
 if(!/^[A-Z0-9]{1,20}$/.test(s)){status("chart-status","Enter a valid equity symbol.");return;}
 chartHistoryControls();
 const cutoff=el("chart-history-cutoff").value;
 const generationId=el("chart-history-generation").value.trim();
 const releaseId=el("chart-history-release").value.trim();
 if(!cutoff||!generationId||!releaseId){
  status("chart-status","UNAVAILABLE — enter decision cutoff, immutable generation ID and release ID. No unbound history fallback.");
  return;
 }
 const request=new AbortController();historyRequest=request;
 const timeout=setTimeout(()=>request.abort(),30000);
 status("chart-status","Loading generation-bound historical observations…");
 try{
  const modulePromise=ensureHistoryModule();
  const api=await new Promise((resolve,reject)=>{
   const onAbort=()=>{request.signal.removeEventListener("abort",onAbort);reject(Error("history_module_timeout"));};
   request.signal.addEventListener("abort",onAbort,{once:true});
   modulePromise.then(value=>{request.signal.removeEventListener("abort",onAbort);resolve(value);},
    error=>{request.signal.removeEventListener("abort",onAbort);reject(error);});
   if(request.signal.aborted)onAbort();
  });
  if(id!==generation)return;
  const result=await api.fetchDaily(s,{decision_cutoff:cutoff,generation_id:generationId,
   release_id:releaseId,signal:request.signal});
  if(id!==generation)return;
  if(result.status!=="RESEARCH_ONLY"||result.symbol!==s||result.generation_id!==generationId||
     result.release_id!==releaseId||result.admitted_records!==0||result.certified!==false||
     result.production_promotion_allowed!==false||!Array.isArray(result.rows)||!result.rows.length){
   throw Error((result.reasons||[]).join("; ")||"generation-bound research history unavailable");
  }
  const seen=new Set();
  const normalized=result.rows.map(r=>{
   if(!r||typeof r.date!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(r.date)||
      seen.has(r.date)||r.data_class!=="research_candidate"||r.eligibility_status!=="RESEARCH_ONLY"||
      r.price_basis!=="raw"||r.adjusted!==false)throw Error("invalid date, identity, eligibility or raw-price basis");
   const a={date:r.date};seen.add(r.date);
   for(const k of ["open","high","low","close","volume"])a[k]=Number(r[k]);
   if(!["open","high","low","close","volume"].every(k=>Number.isFinite(a[k]))||
      a.low<=0||a.volume<0||!Number.isInteger(a.volume)||
      a.high<Math.max(a.open,a.close)||a.low>Math.min(a.open,a.close))throw Error("invalid OHLCV");
   return a;
  }).sort((a,b)=>a.date.localeCompare(b.date));
  if(!normalized.length)throw Error("No observations available for this generation.");
  rows=normalized;symbol=s;historyResearchOnly=true;
  const withheld=Object.entries(result.withheld_by_reason||{}).map(([k,v])=>k+": "+v).join(", ");
  status("chart-status",s+" · "+rows.length+" generation-bound raw observations · "+rows[0].date+
   " to "+rows.at(-1).date+" · "+generationId+" / "+releaseId+
   " · RESEARCH ONLY / UNCERTIFIED · missing sessions: "+result.missing_session_count+
   " · "+(result.restrictions||[]).join(", ")+(withheld?" · withheld: "+withheld:""));
  draw();
 }catch(e){if(id===generation)status("chart-status","UNAVAILABLE — "+e.message);}
 finally{clearTimeout(timeout);if(historyRequest===request)historyRequest=null;}
}
async function structure(){if(!symbol||!rows.length)return;if(historyResearchOnly){status("structure-status","UNAVAILABLE — generation-bound RESEARCH_ONLY chart bars cannot be joined to reviewed structure overlays.");return;}const id=generation,request=++structureGeneration;events=[];reviewed=false;draw();status("structure-status","Checking reviewed evidence…");try{const res=await fetch("/v1/scan",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({symbols:[symbol],as_of:rows.at(-1).date}),signal:AbortSignal.timeout(15000)});if(!res.ok)throw Error("Structure unavailable");const d=await res.json();if(id!==generation||request!==structureGeneration)return;const r=d.results?.[0];if(r?.eligibility?.eligible!==true||r?.market_structure?.status!=="screened"){status("structure-status","UNKNOWN — reviewed evidence unavailable; overlays withheld.");return;}reviewed=true;events=(r.market_structure.events||[]).filter(e=>Array.isArray(e.evidence)&&e.evidence.length>0);status("structure-status",events.length+" reviewed structural events; daily overlays only.");draw();}catch(e){if(id===generation&&request===structureGeneration)status("structure-status","UNKNOWN — "+e.message);}}
chartHistoryControls();
el("chart-ipda").addEventListener("change",()=>{status("drawing-status",reviewed?"IPDA uses reviewed daily bars only.":"Load reviewed structure before IPDA overlays.");draw();});el("chart-profile").addEventListener("change",draw);el("chart-tool").addEventListener("change",()=>{anchor=null;status("drawing-status","Select chart points.");});el("chart-clear").addEventListener("click",()=>{drawings=[];anchor=null;draw();});el("chart-frame").addEventListener("change",()=>{anchor=null;});el("chart-load").addEventListener("click",load);el("chart-frame").addEventListener("change",draw);el("chart-count").addEventListener("input",draw);el("chart-structure").addEventListener("click",structure);el("chart-full").addEventListener("click",async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await el("chart-panel").requestFullscreen();}catch{status("chart-status","Full screen unavailable in this browser.");}});
})();