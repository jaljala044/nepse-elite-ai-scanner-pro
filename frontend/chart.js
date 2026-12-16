"use strict";
(() => {
const el=id=>document.getElementById(id), svg=el("price-chart");
const ns="http://www.w3.org/2000/svg";
let reviewed=false, drawings=[], anchor=null, scenarioPlan=null; let rows=[],events=[],symbol="",generation=0,structureGeneration=0;
function status(id,msg){const target=el(id);if(target)target.textContent=msg;}
function node(tag,attrs,text){const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;svg.append(n);return n;}
function bucket(day,frame){if(frame==="monthly")return day.slice(0,7);const d=new Date(day+"T00:00:00Z");const shift=day<"2026-04-06"?d.getUTCDay():(d.getUTCDay()+6)%7;d.setUTCDate(d.getUTCDate()-shift);return d.toISOString().slice(0,10);}
function aggregate(frame){if(frame==="daily")return rows;const m=new Map();for(const r of rows){const k=bucket(r.date,frame),a=m.get(k);if(a){a.high=Math.max(a.high,r.high);a.low=Math.min(a.low,r.low);a.close=r.close;a.volume+=r.volume;a.date=r.date;}else m.set(k,{...r});}return [...m.values()].slice(0,-1);}
function renderIndicatorPanel(host,p,count){
 const make=(tag,attrs,text)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;return n;};
 const heading=document.createElement("h4");heading.textContent=p.label;host.append(heading);
 const series=p.series.map(s=>({...s,values:s.values.slice(-count)}));
 const vals=series.flatMap(s=>s.values.filter(Number.isFinite));
 const note=document.createElement("p");note.textContent=series.map(s=>s.label+": "+(Number.isFinite(s.values.at(-1))?s.values.at(-1).toFixed(2):"Insufficient history")).join(" · ");host.append(note);
 if(!vals.length)return;
 const guides=p.guides||[],min=p.bounds?.[0]??Math.min(...vals,...guides),max=p.bounds?.[1]??Math.max(...vals,...guides),span=max-min||1;
 const y=v=>110-(v-min)/span*90,x=i=>10+920/count*(i+.5);
 const graph=make("svg",{viewBox:"0 0 1000 125",width:"100%",role:"img","aria-label":p.label+" over same visible observations as price"});
 for(const v of guides)graph.append(make("line",{x1:10,x2:930,y1:y(v),y2:y(v),stroke:"#64748b","stroke-dasharray":"4 4"}));
 for(const s of series){let d="",started=false;s.values.forEach((v,i)=>{if(!Number.isFinite(v)){started=false;return;}if(s.histogram){graph.append(make("rect",{x:x(i)-920/count*.3,y:Math.min(y(0),y(v)),width:920/count*.6,height:Math.abs(y(v)-y(0)),fill:v>=0?"#45d6a0":"#ef6874",opacity:.55}));return;}d+=(started?" L":" M")+x(i)+" "+y(v);started=true;});if(d)graph.append(make("path",{d,fill:"none",stroke:s.color,"stroke-width":1.7}));}
 graph.append(make("text",{x:935,y:24,fill:"#98a8bc","font-size":12},max.toFixed(2)),make("text",{x:935,y:110,fill:"#98a8bc","font-size":12},min.toFixed(2)));
 host.append(graph);
}
const periodDefaults=Object.freeze({"ema9":9,"ema21":21,"ema200":200,"ema55":55,"ema20":20,"ema50":50,"sma50":50,"wma20":20,"vwma20":20,"bands":20,"rsi":14,"rsi-smoothing":14,"atr":14,"rvol":20,"macd-fast":12,"macd-slow":26,"macd-signal":9}), colorDefaults=Object.freeze({"ema9":"#eab308","ema21":"#fb923c","ema200":"#f472b6","ema55":"#60a5fa","ema20":"#45d6a0","ema50":"#f0d78e","sma50":"#c084fc","wma20":"#f97316","vwma20":"#14b8a6","bands":"#a78bfa"});
let periods={...periodDefaults}, colors={...colorDefaults}, bandMultiplier=2, psarStep=0.02, psarMax=0.2;
const settingsKey="nepse-chart-indicator-settings-v1";
const visibilityIds=["chart-price-markers","chart-ema9","chart-ema21","chart-ema200","chart-psar","chart-ema55","chart-ema20","chart-ema50","chart-sma50","chart-wma20","chart-vwma20","chart-bands","chart-rsi","chart-macd","chart-atr","chart-rvol","chart-obv","chart-mfi","chart-swings","chart-adx","chart-supertrend","chart-levels","chart-profile"];
const visibilityDefaults=Object.freeze(Object.fromEntries(visibilityIds.map(id=>[id,!!el(id)?.checked])));
const defaultSettings=()=>({version:1,periods:{...periodDefaults},colors:{...colorDefaults},bandMultiplier:2,psar:{step:0.02,max:0.2},visibility:{...visibilityDefaults}});
const cloneSettings=r=>({version:1,periods:{...periodDefaults,...r.periods},colors:{...colorDefaults,...r.colors},bandMultiplier:r.bandMultiplier,psar:{step:r.psar?.step??0.02,max:r.psar?.max??0.2},visibility:{...visibilityDefaults,...r.visibility}});
let savedSettings=defaultSettings();
function validSettings(record){
 if(!record||typeof record!=="object"||Array.isArray(record)||record.version!==1||!record.periods||!record.colors||!record.visibility)return false;
 const periodValid=k=>Number.isInteger(record.periods[k])&&record.periods[k]>=1&&record.periods[k]<=1000;
 const colorValid=k=>typeof record.colors[k]==="string"&&/^#[0-9a-f]{6}$/i.test(record.colors[k]);
 const oldPeriods=Object.keys(periodDefaults).filter(k=>!["ema21","ema200"].includes(k));
 const oldColors=Object.keys(colorDefaults).filter(k=>!["ema21","ema200"].includes(k));
 const oldVisibility=visibilityIds.filter(id=>!["chart-ema21","chart-ema200","chart-psar"].includes(id));
 return oldPeriods.every(periodValid)&&Object.keys(record.periods).every(k=>Object.hasOwn(periodDefaults,k)&&periodValid(k))
 &&record.periods["macd-fast"]<record.periods["macd-slow"]
 &&oldColors.every(colorValid)&&Object.keys(record.colors).every(k=>Object.hasOwn(colorDefaults,k)&&colorValid(k))
 &&Number.isFinite(record.bandMultiplier)&&record.bandMultiplier>=0.1&&record.bandMultiplier<=10
 &&oldVisibility.every(id=>typeof record.visibility[id]==="boolean")
 &&Object.keys(record.visibility).every(id=>visibilityIds.includes(id))
 &&(!record.psar||(Number.isFinite(record.psar.step)&&record.psar.step>0&&Number.isFinite(record.psar.max)&&record.psar.max>=record.psar.step&&record.psar.max<=1));
}
function syncSettings(record,updateControls=false){
 const normalized=cloneSettings(record);
 const previous=savedSettings;
 if(updateControls){
  for(const [key,value] of Object.entries(normalized.periods)){const input=el("chart-period-"+key);if(input&&(input.value===""||Number(input.value)===previous.periods[key]))input.value=value;}
  for(const [key,value] of Object.entries(normalized.colors)){const input=el("chart-color-"+key);if(input&&typeof input.value==="string"&&input.value.toLowerCase()===previous.colors[key].toLowerCase())input.value=value;}
  const multiplier=el("chart-band-multiplier");if(multiplier&&(multiplier.value===""||Number(multiplier.value)===previous.bandMultiplier))multiplier.value=normalized.bandMultiplier;
  const step=el("chart-psar-step"),max=el("chart-psar-max");if(step&&(step.value===""||Number(step.value)===previous.psar.step))step.value=normalized.psar.step;if(max&&(max.value===""||Number(max.value)===previous.psar.max))max.value=normalized.psar.max;
  for(const id of visibilityIds){const input=el(id);if(input)input.checked=normalized.visibility[id];}
 }
 periods={...normalized.periods};colors={...normalized.colors};bandMultiplier=normalized.bandMultiplier;psarStep=normalized.psar.step;psarMax=normalized.psar.max;savedSettings=cloneSettings(normalized);
}
function persistSettingsPatch(patch){
 try{
  const raw=localStorage.getItem(settingsKey);let latest=defaultSettings();
  if(raw!==null){const parsed=JSON.parse(raw);if(!validSettings(parsed))return false;latest=cloneSettings(parsed);}
  const merged={version:1,periods:{...latest.periods,...(patch.periods||{})},colors:{...latest.colors,...(patch.colors||{})},bandMultiplier:patch.bandMultiplier??latest.bandMultiplier,psar:{...latest.psar,...(patch.psar||{})},visibility:{...latest.visibility,...(patch.visibility||{})}};
  if(!validSettings(merged))return false;
  localStorage.setItem(settingsKey,JSON.stringify(merged));syncSettings(merged,true);return true;
 }catch{return false;}
}
function restoreIndicatorSettings(){
 try{
  const raw=localStorage.getItem(settingsKey);
  if(raw===null){syncSettings(defaultSettings(),true);return;}
  const record=JSON.parse(raw);
  if(!validSettings(record)){syncSettings(defaultSettings(),true);status("chart-settings-status","Saved indicator settings invalid or unsupported; factory defaults retained.");return;}
  syncSettings(record,true);status("chart-settings-status","Saved browser indicator settings restored. Scanner strategy unchanged.");
 }catch{syncSettings(defaultSettings(),true);status("chart-settings-status","Saved indicator settings unavailable; factory defaults retained.");}
}
function visibilityChanged(id){
 const saved=persistSettingsPatch({visibility:{[id]:!!el(id)?.checked}});
 status("chart-settings-status",saved?"Chart visibility saved without replacing other tabs' settings.":"Chart visibility applied in memory; browser storage unavailable.");draw();
}
if(typeof globalThis.addEventListener==="function")globalThis.addEventListener("storage",event=>{
 if(event.key!==settingsKey&&event.key!==null)return;
 try{const record=event.newValue===null?defaultSettings():JSON.parse(event.newValue);if(!validSettings(record))return;syncSettings(record,true);draw();}catch{}
});
function applyIndicatorSettings(){
 const next={...periods};
 for(const key of Object.keys(periodDefaults)){
  const input=el("chart-period-"+key),raw=input?.value;
  const v=input&&raw!==""?Number(raw):periods[key];
  if(!Number.isInteger(v)||v<1||v>1000){status("chart-settings-status","Invalid period: "+key+". Previous settings retained.");return;}
  next[key]=v;
 }
 const multiplierInput=el("chart-band-multiplier"),m=multiplierInput&&multiplierInput.value!==""?Number(multiplierInput.value):bandMultiplier;
 if(!Number.isFinite(m)||m<0.1||m>10||next["macd-fast"]>=next["macd-slow"]){status("chart-settings-status","Invalid multiplier or MACD periods. Previous settings retained.");return;}
 const stepInput=el("chart-psar-step"),maxInput=el("chart-psar-max"),step=stepInput&&stepInput.value!==""?Number(stepInput.value):psarStep,max=maxInput&&maxInput.value!==""?Number(maxInput.value):psarMax;
  if(!Number.isFinite(step)||!Number.isFinite(max)||step<0.001||max<step||max>1){status("chart-settings-status","Invalid PSAR acceleration. Previous settings retained.");return;}
  if(el("chart-psar")?.checked&&typeof globalThis.NepseIndicators?.psar!=="function"){status("chart-settings-status","Parabolic SAR unavailable in the loaded indicator library.");return;}
  const nextColors={...colors};
 for(const key of Object.keys(colorDefaults)){const input=el("chart-color-"+key);if(!input)continue;const v=input.value;if(!/^#[0-9a-f]{6}$/i.test(v)){status("chart-settings-status","Invalid color. Previous settings retained.");return;}nextColors[key]=v;}
 const changedPeriods={},changedColors={};
 for(const key of Object.keys(periodDefaults))if(next[key]!==savedSettings.periods[key])changedPeriods[key]=next[key];
 for(const key of Object.keys(colorDefaults))if(nextColors[key].toLowerCase()!==savedSettings.colors[key].toLowerCase())changedColors[key]=nextColors[key];
 const patch={periods:changedPeriods,colors:changedColors};if(m!==savedSettings.bandMultiplier)patch.bandMultiplier=m;if(step!==savedSettings.psar.step||max!==savedSettings.psar.max)patch.psar={step,max};
  periods=next;colors=nextColors;bandMultiplier=m;psarStep=step;psarMax=max;
 const saved=persistSettingsPatch(patch);
 status("chart-settings-status",saved?"Chart-only settings saved and merged with the latest browser state. Scanner strategy unchanged.":"Chart-only settings applied in memory; browser storage unavailable. Scanner strategy unchanged.");draw();
}
function resetIndicatorSettings(){
 for(const [key,v] of Object.entries(periodDefaults)){const input=el("chart-period-"+key);if(input)input.value=v;}
 for(const [key,v] of Object.entries(colorDefaults)){const input=el("chart-color-"+key);if(input)input.value=v;}
 const multiplier=el("chart-band-multiplier");if(multiplier)multiplier.value=2;
  if(el("chart-psar-step"))el("chart-psar-step").value=0.02;if(el("chart-psar-max"))el("chart-psar-max").value=0.2;
 for(const id of visibilityIds){const input=el(id);if(input)input.checked=visibilityDefaults[id];}
 const defaults=defaultSettings();periods={...defaults.periods};colors={...defaults.colors};bandMultiplier=2;psarStep=0.02;psarMax=0.2;
 const saved=persistSettingsPatch(defaults);
 status("chart-settings-status",saved?"Factory defaults restored and saved.":"Factory defaults restored in memory; browser storage unavailable.");draw();
}

function zoneLifecycle(input){
 const map=new Map();
 for(const e of input){
  if(!e||typeof e.zone_id!=="string"||!e.zone_id||typeof e.date!=="string")continue;
  if(["fvg","order_block"].includes(e.type)){
   if(map.has(e.zone_id)||!Number.isFinite(e.lower)||!Number.isFinite(e.upper)||e.lower<=0||e.lower>e.upper||!["bullish","bearish"].includes(e.direction))continue;
   map.set(e.zone_id,{...e,state:"untested",lastDate:e.date,lastEvidence:e.evidence});
  }else{
   const z=map.get(e.zone_id);
   if(!z||z.state==="invalidated"||e.date<z.lastDate)continue;
   if(e.type==="zone_invalidated"||e.type==="zone_retest"){
    z.state=e.type==="zone_invalidated"?"invalidated":"tested";z.lastDate=e.date;z.lastEvidence=e.evidence;
   }
  }
 }
 return [...map.values()];
}
function filteredZones(){
 const kind=el("chart-zone-type")?.value||"all",state=el("chart-zone-state")?.value||"active";
 return zoneLifecycle(events).filter(z=>(kind==="all"||z.type===kind)&&(state==="all"||(state==="active"&&z.state!=="invalidated")||state===z.state));
}
function showZoneEvidence(zones,frame){
 const host=el("chart-zone-evidence"),summary=el("chart-zone-summary");
 if(!host||!summary)return;
 host.replaceChildren();
 if(!reviewed||frame!=="daily"){summary.textContent=frame!=="daily"?"Reviewed daily zones are not projected onto weekly or monthly charts.":"Reviewed evidence unavailable. Load structure.";return;}
 summary.textContent=zones.length+" matching zones · latest reviewed event state · showing up to 100";
 if(!zones.length)return;
 const table=document.createElement("table");table.className="v31-table";
 const head=document.createElement("thead"),hr=document.createElement("tr");
 for(const value of ["Type","Direction","Range","Formed","Status","Last event","Evidence references"]){const cell=document.createElement("th");cell.textContent=value;hr.append(cell);}head.append(hr);table.append(head);
 const body=document.createElement("tbody");
 for(const z of zones.slice(-100).reverse()){
  const row=document.createElement("tr");
  const evidence=[...(z.evidence||[]),...(z.lastEvidence||[])].filter(x=>x&&typeof x==="object").map(x=>[x.date,x.source_id,x.evidence_id].filter(v=>typeof v==="string").join(" / "));
  for(const value of [z.type,z.direction,z.lower.toFixed(2)+" – "+z.upper.toFixed(2),z.date,z.state,z.lastDate,[...new Set(evidence)].slice(0,8).join("; ")||"Unavailable"]){const cell=document.createElement("td");cell.textContent=value;row.append(cell);}body.append(row);
 }
 table.append(body);host.append(table);
}
function draw(){svg.onclick=svg.onpointermove=svg.onpointerleave=null;svg.replaceChildren();status("chart-readout","");const frame=el("chart-frame").value, history=aggregate(frame), data=history.slice(-Number(el("chart-count").value));
const zones=reviewed&&frame==="daily"?filteredZones():[];showZoneEvidence(zones,frame);
const I=globalThis.NepseIndicators, overlays=[];
const close=history.map(r=>r.close), volume=history.map(r=>r.volume);
const panels=[];
const panelHost=el("chart-indicator-panels");
if(panelHost)panelHost.replaceChildren();
const indicatorStatus=el("chart-indicator-status");
const structureHost=el("chart-level-summary");
const levels=I&&history.length&&el("chart-levels")?.checked?I.structureLevels(history):null;
 const markers=I&&el("chart-price-markers")?.checked?I.priceMarkers(rows,data):null;
 const markerHost=el("chart-price-marker-summary");
 if(markerHost)markerHost.textContent=markers?"Latest observed daily session "+markers.session.date+": H "+markers.session.high.toFixed(2)+" / L "+markers.session.low.toFixed(2)+" / Close "+markers.session.close.toFixed(2)+" · Previous observed close "+(markers.previous?markers.previous.close.toFixed(2)+" ("+markers.previous.date+")":"Unavailable")+" · Visible "+frame+" range H "+markers.visible.high.toFixed(2)+" / L "+markers.visible.low.toFixed(2)+" · Last plotted close "+markers.visible.lastClose.toFixed(2)+" ("+markers.visible.lastDate+") · Not a live quote":(el("chart-price-markers")?.checked?"Load observed history to inspect price markers.":"Price markers hidden.");
if(structureHost)structureHost.textContent=levels?["support","resistance"].map(k=>k+": "+(levels[k]?levels[k].price.toFixed(2)+" (confirmed "+levels[k].confirmedDate+")":"Unavailable")).join(" · ")+" · Inferred chart levels":"Enable confirmed levels to inspect structure.";
const visiblePlan=frame==="daily"&&scenarioPlan?.symbol===symbol&&scenarioPlan?.date===rows.at(-1)?.date?scenarioPlan.geometry:null;

if(indicatorStatus)indicatorStatus.textContent=data.length?(I?"Observed bars only; not certified.":"Indicator library unavailable."):"Load history to calculate indicators.";
if(I&&data.length){for(const [id,fn,n,color] of [["chart-ema9","ema",9,"#eab308"],["chart-ema21","ema",21,"#fb923c"],["chart-ema200","ema",200,"#f472b6"],["chart-ema55","ema",55,"#60a5fa"],["chart-ema20","ema",20,"#45d6a0"],["chart-ema50","ema",50,"#f0d78e"],["chart-sma50","sma",50,"#c084fc"]]){if(el(id)?.checked){const key=id.slice(6),p=periods[key];overlays.push({label:fn.toUpperCase()+" "+p,values:I[fn](close,p).slice(-data.length),color:colors[key]});}}}
 if(I&&data.length&&el("chart-wma20")?.checked)overlays.push({label:"WMA "+periods.wma20,values:I.wma(close,periods.wma20).slice(-data.length),color:colors.wma20});
 if(I&&data.length&&el("chart-vwma20")?.checked)overlays.push({label:"VWMA "+periods.vwma20,values:I.vwma(close,volume,periods.vwma20).slice(-data.length),color:colors.vwma20});
if(I&&data.length){
 if(el("chart-bands")?.checked){const b=I.bands(close,periods.bands,bandMultiplier);for(const k of ["upper","middle","lower"])overlays.push({label:"BB "+periods.bands+" / "+bandMultiplier+" "+k,values:b[k].slice(-data.length),color:colors.bands});}
 if(el("chart-supertrend")?.checked){const st=I.supertrend(history);overlays.push({label:"Supertrend 10 / 3",values:st.line.slice(-data.length),color:"#2dd4bf"});}
  if(el("chart-psar")?.checked){const p=I.psar(history,psarStep,psarMax);overlays.push({label:"Parabolic SAR "+psarStep+" / "+psarMax,values:p.line.slice(-data.length),color:"#fbbf24",dots:true});}
 if(el("chart-rsi")?.checked){
   if(typeof I.rsi==="function"){
    const rsi=I.rsi(close,periods.rsi),series=[{label:"RSI",values:rsi,color:"#a78bfa"}];
    if(typeof I.wilder==="function")series.push({label:"SMMA",values:I.wilder(rsi,periods["rsi-smoothing"]),color:"#eab308"});
    panels.push({label:"RSI "+periods.rsi+(typeof I.wilder==="function"?" / SMMA "+periods["rsi-smoothing"]:" / SMMA unavailable in cached indicator library"),series,bounds:[0,100],guides:[30,70]});
   }else if(indicatorStatus)indicatorStatus.textContent="RSI unavailable in cached indicator library; price chart remains available.";
  }
 if(el("chart-macd")?.checked){const m=I.macd(close,periods["macd-fast"],periods["macd-slow"],periods["macd-signal"]);panels.push({label:"MACD "+["macd-fast","macd-slow","macd-signal"].map(k=>periods[k]).join(" / "),series:[{label:"MACD",values:m.line,color:"#60a5fa"},{label:"Signal",values:m.signal,color:"#eab308"},{label:"Histogram",values:m.histogram,color:"#94a3b8",histogram:true}],guides:[0]});}
 if(el("chart-atr")?.checked)panels.push({label:"ATR "+periods.atr,series:[{label:"ATR",values:I.atr(history,periods.atr),color:"#f0d78e"}]});
 if(el("chart-rvol")?.checked)panels.push({label:"Relative volume "+periods.rvol,series:[{label:"RVOL",values:I.rvol(history,periods.rvol),color:"#45d6a0"}],guides:[1]});
 if(el("chart-obv")?.checked)panels.push({label:"On-balance volume",series:[{label:"OBV",values:I.obv(history),color:"#60a5fa"}]});
 if(el("chart-mfi")?.checked)panels.push({label:"Money flow index 14",series:[{label:"MFI",values:I.mfi(history,14),color:"#a78bfa"}],bounds:[0,100],guides:[20,80]});
 if(el("chart-adx")?.checked){const d=I.adx(history);panels.push({label:"ADX 14 / directional movement",series:[{label:"ADX",values:d.adx,color:"#f0d78e"},{label:"+DI",values:d.diPlus,color:"#45d6a0"},{label:"-DI",values:d.diMinus,color:"#ef6874"}],bounds:[0,100],guides:[25]});}
 if(panelHost)for(const p of panels)renderIndicatorPanel(panelHost,p,data.length);
}
if(indicatorStatus&&overlays.length)indicatorStatus.textContent=overlays.map(o=>o.label+": "+(Number.isFinite(o.values.at(-1))?o.values.at(-1).toFixed(2):"Insufficient history")).join(" · ")+" · Research only";document.dispatchEvent(new CustomEvent("nepse-chart-data",{detail:{rows:data.map(r=>({...r})),frame}}));if(!data.length)return;const markerPrices=markers&&frame==="daily"&&markers.previous?[markers.previous.close]:[],W=920, top=20, bottom=310, lo=Math.min(...data.map(r=>r.low),...overlays.flatMap(o=>o.values.filter(Number.isFinite)),...(visiblePlan?[visiblePlan.stop]:[]),...markerPrices),hi=Math.max(...data.map(r=>r.high),...overlays.flatMap(o=>o.values.filter(Number.isFinite)),...(visiblePlan?[visiblePlan.target]:[]),...markerPrices),span=hi-lo||Math.max(1,hi*.01),y=p=>bottom-(p-lo)/span*(bottom-top),step=W/data.length,vmax=Math.max(1,...data.map(r=>r.volume));for(let i=0;i<=5;i++){const p=lo+span*i/5;node("line",{x1:10,x2:930,y1:y(p),y2:y(p),stroke:"#293749"});node("text",{x:935,y:y(p)+4,fill:"#98a8bc","font-size":12},p.toFixed(2));}
data.forEach((r,i)=>{const x=10+step*(i+.5),c=r.close>=r.open?"#45d6a0":"#ef6874";node("line",{x1:x,x2:x,y1:y(r.high),y2:y(r.low),stroke:c});node("rect",{x:x-step*.32,y:Math.min(y(r.open),y(r.close)),width:Math.max(1,step*.64),height:Math.max(1,Math.abs(y(r.close)-y(r.open))),fill:c});node("rect",{x:x-step*.32,y:410-r.volume/vmax*75,width:Math.max(1,step*.64),height:r.volume/vmax*75,fill:c,opacity:.65});if(i%Math.max(1,Math.floor(data.length/5))===0)node("text",{x,y:430,fill:"#98a8bc","font-size":11},r.date);});
for(const o of overlays){let d="",started=false;o.values.forEach((v,i)=>{if(!Number.isFinite(v)){started=false;return;}if(o.dots){node("circle",{cx:10+step*(i+.5),cy:y(v),r:2.6,fill:o.color,"pointer-events":"none","data-indicator":o.label});return;}d+=(started?" L":" M")+(10+step*(i+.5))+" "+y(v);started=true;});if(d)node("path",{d,fill:"none",stroke:o.color,"stroke-width":1.7,"pointer-events":"none","data-indicator":o.label});}
if(markers&&el("chart-price-markers")?.checked){
  const v=markers.visible;
  for(const [kind,i,p,color] of [["Visible high",v.highIndex,v.high,"#f0d78e"],["Visible low",v.lowIndex,v.low,"#45d6a0"]]){
   const x=10+step*(i+.5),yy=y(p);
   node("circle",{cx:x,cy:yy,r:3.5,fill:color,"data-price-marker":kind,"pointer-events":"none"});
   node("text",{x:x+6,y:Math.max(12,Math.min(326,yy+(kind==="Visible high"?-7:14))),fill:color,"font-size":11,"pointer-events":"none"},kind+" "+p.toFixed(2));
  }
  if(frame==="daily"&&markers.previous){const p=markers.previous.close;node("line",{x1:10,x2:930,y1:y(p),y2:y(p),stroke:"#94a3b8","stroke-dasharray":"5 4","data-price-marker":"previous-observed-close","pointer-events":"none"});node("text",{x:15,y:Math.max(12,y(p)-5),fill:"#94a3b8","font-size":11,"pointer-events":"none"},"Prev observed close "+p.toFixed(2));}
  const p=v.lastClose;node("line",{x1:10+step*(data.length-.5),x2:930,y1:y(p),y2:y(p),stroke:"#60a5fa","data-price-marker":"last-plotted-close","pointer-events":"none"});node("text",{x:925,y:Math.max(12,y(p)-5),"text-anchor":"end",fill:"#60a5fa","font-size":11,"pointer-events":"none"},"Last close "+p.toFixed(2));
 }
 if(I&&el("chart-swings")?.checked){const offset=history.length-data.length;for(const pivot of I.swings(history,3)){const i=pivot.index-offset;if(i<0||i>=data.length)continue;const x=10+step*(i+.5);node("circle",{cx:x,cy:y(pivot.price),r:3,fill:pivot.type==="high"?"#f0d78e":"#45d6a0","data-pivot":pivot.type,"data-confirmed-date":pivot.confirmedDate});node("text",{x,y:y(pivot.price)+(pivot.type==="high"?-6:14),fill:"#cbd5e1","font-size":10},pivot.type==="high"?"SH":"SL");}}
if(reviewed&&frame==="daily"){
 const index=new Map(data.map((r,i)=>[r.date,i])),first=data[0].date,last=data.at(-1).date;
 for(const e of events){
  const i=index.get(e.date);if(i===undefined)continue;
  const x=10+step*(i+.5);
  if(["bos","choch"].includes(e.type)&&Number.isFinite(e.level)&&e.level>=lo&&e.level<=hi)node("text",{x,y:Math.max(12,y(e.level)-5),fill:"#f0d78e","font-size":10},e.type.toUpperCase());
  if(el("chart-liquidity")?.checked){
   if(["equal_highs","equal_lows"].includes(e.type)&&Number.isFinite(e.lower)&&Number.isFinite(e.upper)&&e.lower<=e.upper){
    const p=e.type==="equal_highs"?e.upper:e.lower;
    if(p>=lo&&p<=hi){node("line",{x1:x,x2:930,y1:y(p),y2:y(p),stroke:"#a78bfa","stroke-dasharray":"4 4","pointer-events":"none"});node("text",{x,y:y(p)-4,fill:"#a78bfa","font-size":10},e.type==="equal_highs"?"EQH":"EQL");}
   }
   if(e.type==="liquidity_sweep"&&Number.isFinite(e.level)&&e.level>=lo&&e.level<=hi)node("text",{x,y:y(e.level)+12,fill:"#f0d78e","font-size":10},e.side==="high"?"High sweep":"Low sweep");
  }
 }
 for(const z of zones){
  if(z.date>last||(z.state==="invalidated"&&z.lastDate<first))continue;
  const start=z.date<first?10:index.has(z.date)?10+step*(index.get(z.date)+.5):null;
  const end=z.state==="invalidated"&&z.lastDate<=last?(index.has(z.lastDate)?10+step*(index.get(z.lastDate)+.5):null):930;
  const lower=Math.max(lo,z.lower),upper=Math.min(hi,z.upper);
  if(start===null||end===null||end<=start||upper<lower)continue;
  const color=z.state==="invalidated"?"#64748b":z.direction==="bullish"?"#45d6a0":"#ef6874";
  const rect=node("rect",{x:start,y:y(upper),width:end-start,height:Math.max(1,y(lower)-y(upper)),fill:color,opacity:z.state==="tested"?.22:.12,stroke:color,"stroke-dasharray":z.state==="untested"?"4 3":"none","pointer-events":"none","data-zone-state":z.state});
  const tip=document.createElementNS(ns,"title");tip.textContent=z.type+" · "+z.state+" · "+z.date+" · inferred chart zone";rect.append?.(tip);
 }
}
const xAt=i=>10+step*(i+.5);
const line=(x1,y1,x2,y2,color="#b2a5ff")=>node("line",{x1,y1,x2,y2,stroke:color,"stroke-width":1.2,"pointer-events":"none"});
const label=(x,p,t,color="#b2a5ff")=>{if(p>=lo&&p<=hi)node("text",{x,y:y(p)-3,fill:color,"font-size":11},t);};
if(levels){for(const [k,p,color] of [["Support",levels.support,"#45d6a0"],["Resistance",levels.resistance,"#f0d78e"]]){if(p&&p.price>=lo&&p.price<=hi){line(10,y(p.price),930,y(p.price),color);label(15,p.price,k+" "+p.price.toFixed(2),color);}}}
if(visiblePlan){for(const [name,price,color] of [["Hyp. entry",visiblePlan.entry,"#60a5fa"],["Hyp. stop",visiblePlan.stop,"#ef6874"],["Hyp. target",visiblePlan.target,"#45d6a0"]]){line(10,y(price),930,y(price),color);label(15,price,name+" "+price.toFixed(2),color);}}
const ipda=Number(el("chart-ipda").value);
if(ipda&&reviewed&&frame==="daily"&&rows.length>=ipda){const w=rows.slice(-ipda),h=Math.max(...w.map(r=>r.high)),l=Math.min(...w.map(r=>r.low)),m=(h+l)/2;for(const [p,t] of [[h,"Range high"],[m,"Equilibrium"],[l,"Range low"]]){if(p>=lo&&p<=hi){line(10,y(p),930,y(p),"#f0d78e");label(15,p,t+" "+ipda,"#f0d78e");}}for(const [a,b,color] of [[m,h,"#ef6874"],[l,m,"#45d6a0"]]){const aa=Math.max(lo,a),bb=Math.min(hi,b);if(bb>aa)node("rect",{x:10,y:y(bb),width:920,height:y(aa)-y(bb),fill:color,opacity:.07,"pointer-events":"none"});}}
if(el("chart-profile").checked){const priceLo=Math.min(...data.map(r=>r.low)),priceHi=Math.max(...data.map(r=>r.high)),priceSpan=priceHi-priceLo||Math.max(1,priceHi*.01);const bins=Array(24).fill(0);for(const r of data){const a=Math.max(0,Math.min(23,Math.floor((r.low-priceLo)/priceSpan*24))),b=Math.max(a,Math.min(23,Math.floor((r.high-priceLo)/priceSpan*24)));for(let j=a;j<=b;j++)bins[j]+=r.volume/(b-a+1);}const max=Math.max(...bins),total=bins.reduce((a,b)=>a+b,0);if(max>0){const poc=bins.indexOf(max);let a=poc,b=poc,v=max;while(v<total*.7&&(a>0||b<23)){if(a>0&&(b===23||bins[a-1]>=bins[b+1]))v+=bins[--a];else v+=bins[++b];}bins.forEach((v,i)=>node("rect",{x:930-140*v/max,y:y(priceLo+priceSpan*(i+1)/24),width:140*v/max,height:Math.abs(y(priceLo+priceSpan/24)-y(priceLo)),fill:i>=a&&i<=b?"#648bd9":"#64748b",opacity:.36,"pointer-events":"none"}));for(const [p,t] of [[priceLo+priceSpan*(poc+.5)/24,"POC"],[priceLo+priceSpan*a/24,"VAL"],[priceLo+priceSpan*(b+1)/24,"VAH"]]){line(790,y(p),930,y(p),"#9dbbff");label(730,p,t,"#9dbbff");}}}
for(const d of drawings.filter(d=>d.frame===frame)){const a=data.findIndex(r=>r.date===d.a.date),b=data.findIndex(r=>r.date===d.b.date);if(a<0||b<0)continue;const x1=xAt(a),x2=xAt(b),y1=y(d.a.price),y2=y(d.b.price);if(d.tool==="horizontal")line(10,y1,930,y1);if(d.tool==="trend")line(x1,y1,x2,y2);if(d.tool==="rectangle")node("rect",{x:Math.min(x1,x2),y:Math.min(y1,y2),width:Math.abs(x2-x1),height:Math.abs(y2-y1),fill:"#b2a5ff",opacity:.18,stroke:"#b2a5ff"});if(d.tool==="channel"){line(x1,y1,x2,y2);line(x1,y1+Math.abs(y2-y1)*.25,x2,y2+Math.abs(y2-y1)*.25);}if(d.tool==="fib"){for(const f of [0,.236,.382,.5,.618,.786,1]){const p=d.b.price+(d.a.price-d.b.price)*f;line(Math.min(x1,x2),y(p),930,y(p));label(Math.min(x1,x2),p,(f*100).toFixed(1)+"% "+p.toFixed(2));}}}
svg.onclick=ev=>{const tool=el("chart-tool").value;if(tool==="none")return;const point=svg.createSVGPoint();point.x=ev.clientX;point.y=ev.clientY;const p=point.matrixTransform(svg.getScreenCTM().inverse());if(p.x<10||p.x>930||p.y<20||p.y>310)return;const i=Math.min(data.length-1,Math.floor((p.x-10)/step)),a={date:data[i].date,price:lo+(bottom-p.y)/(bottom-top)*span};if(tool==="horizontal"){drawings.push({tool,frame,a,b:a});draw();return;}if(!anchor){anchor=a;status("drawing-status","Select second point.");}else{drawings.push({tool,frame,a:anchor,b:a});anchor=null;status("drawing-status","Drawing added.");draw();}};
const cross=node("line",{x1:0,x2:0,y1:10,y2:410,stroke:"#98a8bc","stroke-dasharray":"4 4",visibility:"hidden"});svg.onpointermove=ev=>{const rect=svg.getBoundingClientRect(),px=(ev.clientX-rect.left)*1000/rect.width,i=Math.max(0,Math.min(data.length-1,Math.floor((px-10)/step))),r=data[i],x=10+step*(i+.5);cross.setAttribute("x1",x);cross.setAttribute("x2",x);cross.setAttribute("visibility","visible");status("chart-readout",r.date+"  O "+r.open+"  H "+r.high+"  L "+r.low+"  C "+r.close+"  V "+r.volume);};svg.onpointerleave=()=>cross.setAttribute("visibility","hidden");}
function resetScenario(){scenarioPlan=null;for(const id of ["chart-plan-entry","chart-plan-stop","chart-plan-target"])if(el(id))el(id).value="";if(el("chart-plan-status"))status("chart-plan-status","No hypothetical plan. Enter levels after loading daily history.");}
function clearHistory(){resetScenario();++generation;++structureGeneration;rows=[];events=[];symbol="";reviewed=false;drawings=[];anchor=null;draw();status("chart-status","Historical observations not loaded.");status("structure-status","Structural evidence not loaded.");}
document.addEventListener("nepse:symbol-open",event=>{if(event.detail?.symbol!==symbol)clearHistory();});
async function load(){clearHistory();const id=generation;const s=el("chart-symbol").value.trim().toUpperCase();if(!/^[A-Z0-9]{1,20}$/.test(s)){status("chart-status","Enter a valid equity symbol.");return;}status("chart-status","Loading historical observations…");try{const response=await fetch("/v1/data/"+encodeURIComponent(s),{cache:"no-store",signal:AbortSignal.timeout(10000)});if(!response.ok)throw Error("History unavailable");const d=await response.json();if(id!==generation)return;if(!Array.isArray(d.rows))throw Error("Invalid history");const seen=new Set();const normalized=d.rows.map(r=>{const a={date:String(r.date)};for(const k of ["open","high","low","close","volume"])a[k]=r[k];if(!/^\d{4}-\d{2}-\d{2}$/.test(a.date)||seen.has(a.date)||!["open","high","low","close","volume"].every(k=>Number.isFinite(a[k]))||a.low<=0||a.volume<0||a.high<Math.max(a.open,a.close,a.low)||a.low>Math.min(a.open,a.close))throw Error("Invalid or duplicate OHLCV");seen.add(a.date);return a;}).sort((a,b)=>a.date.localeCompare(b.date));if(!normalized.length)throw Error("No historical data");rows=normalized.filter(r=>r.date>="2015-01-01");if(!rows.length)throw Error("No primary history (2015 onward); older archive is not charted.");symbol=s;status("chart-status",s+" · "+rows.length+" raw observed candles · primary history 2015 onward · "+(normalized.length-rows.length)+" older rows withheld · not independently certified");draw();}catch(e){if(id===generation)status("chart-status",e.message);}}
async function structure(){if(!symbol||!rows.length)return;const id=generation,request=++structureGeneration;events=[];reviewed=false;draw();status("structure-status","Checking reviewed evidence…");try{const res=await fetch("/v1/scan",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({symbols:[symbol],as_of:rows.at(-1).date}),signal:AbortSignal.timeout(15000)});if(!res.ok)throw Error("Structure unavailable");const d=await res.json();if(id!==generation||request!==structureGeneration)return;const r=d.results?.[0];if(r?.symbol!==symbol||r?.eligibility?.eligible!==true||r?.market_structure?.status!=="screened"){status("structure-status","UNKNOWN — reviewed evidence unavailable; overlays withheld.");return;}reviewed=true;events=(Array.isArray(r.market_structure.events)?r.market_structure.events:[]).filter(e=>e&&typeof e.date==="string"&&e.date<=rows.at(-1).date&&Array.isArray(e.evidence)&&e.evidence.length>0).sort((a,b)=>a.date.localeCompare(b.date));status("structure-status",events.length+" reviewed structural events; daily overlays only.");draw();}catch(e){if(id===generation&&request===structureGeneration)status("structure-status","UNKNOWN — "+e.message);}}
restoreIndicatorSettings();
el("chart-settings-apply").addEventListener("click",applyIndicatorSettings);
el("chart-settings-reset").addEventListener("click",resetIndicatorSettings);
for(const id of visibilityIds)el(id)?.addEventListener("change",()=>visibilityChanged(id));
for(const id of ["chart-zone-type","chart-zone-state","chart-liquidity"])el(id)?.addEventListener("change",draw);
el("chart-plan-run")?.addEventListener("click",()=>{
  scenarioPlan=null;
  const values=["chart-plan-entry","chart-plan-stop","chart-plan-target"].map(id=>Number(el(id)?.value));
  const geometry=globalThis.NepseIndicators?.scenario(...values);
  if(!symbol||!rows.length||el("chart-frame").value!=="daily"||!geometry){status("chart-plan-status","Load daily history and enter positive prices with stop < entry < target.");draw();return;}
  scenarioPlan={symbol,date:rows.at(-1).date,geometry};
  status("chart-plan-status",symbol+" · "+scenarioPlan.date+" · Hypothetical only · gross R:R "+geometry.rr.toFixed(2)+":1 · price risk "+geometry.riskPct.toFixed(2)+"% · "+(geometry.rr<2?"Below 2:1 research threshold.":"Gross threshold only; costs and eligibility not verified.")+" No entry, fill or stop event inferred.");
  draw();
});
el("chart-plan-clear")?.addEventListener("click",()=>{resetScenario();draw();});
for(const id of ["chart-plan-entry","chart-plan-stop","chart-plan-target"])el(id)?.addEventListener("input",()=>{scenarioPlan=null;status("chart-plan-status","Inputs changed — recalculate hypothetical geometry.");draw();});

el("chart-ipda").addEventListener("change",()=>{status("drawing-status",reviewed?"IPDA uses reviewed daily bars only.":"Load reviewed structure before IPDA overlays.");draw();});el("chart-tool").addEventListener("change",()=>{anchor=null;status("drawing-status","Select chart points.");});el("chart-clear").addEventListener("click",()=>{drawings=[];anchor=null;draw();});el("chart-frame").addEventListener("change",()=>{anchor=null;resetScenario();});el("chart-load").addEventListener("click",load);el("chart-frame").addEventListener("change",draw);el("chart-count").addEventListener("input",draw);el("chart-structure").addEventListener("click",structure);el("chart-full").addEventListener("click",async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await el("chart-panel").requestFullscreen();}catch{status("chart-status","Full screen unavailable in this browser.");}});
})();